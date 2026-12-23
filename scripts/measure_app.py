"""Measure the speed and memory of the real app (src/app.py) with the model in settings.toml.

The app's own code runs from start to end with Streamlit's test tool: this script fills in the box and
presses Go. Only three things differ from normal use:
    - the database is a new temporary file, so the saved alarms are never touched
    - the microphone is replaced by data/raw/test_clip.m4a
    - no browser is open, so the browser's own time and memory are not counted

What it measures:
    loading  the text model (it also reads the long fixed prompt once), and Shruti
    typed    20 dev rows, from pressing Go to the checked record on the form
    voice    the same clip 5 times. Speech = clip to text in the box. Model = the text model's answer.
             The time a user spends checking the text in between is not counted.
    memory   "working set" = the RAM a program really holds, for the app and llama-server, every 0.1 s

The first command of each kind is kept apart, and the median and slowest are of the others.
The test split and friends' clips are never read. Nothing is saved with the Save button.

Each run is saved to its own file, results/speed_memory_<date>_<time>.json, so no run overwrites another.
A run with too little free memory (below good_free_gb in settings.toml) or on battery is marked provisional.

Run from the project root with the project's .venv, with the app closed:
    .venv\\Scripts\\python.exe scripts\\measure_app.py
"""

import ctypes
import json
import socket
import statistics
import subprocess
import sys
import tempfile
import threading
import time
from ctypes import wintypes
from dataclasses import replace
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace

import streamlit as st
from streamlit.testing.v1 import AppTest

import run_baseline as rb

sys.path.insert(0, str(rb.PROJECT_ROOT / "src"))
import model  # noqa: E402
import speech  # noqa: E402

CLIP = rb.PROJECT_ROOT / "data" / "raw" / "test_clip.m4a"
TYPED_ROWS, VOICE_RUNS = 20, 5
GB = 1024 ** 3


# ---------------------------------------------------------------- memory

class Counters(ctypes.Structure):
    """What Windows returns about the memory of one program."""
    _fields_ = [("size", wintypes.DWORD), ("page_faults", wintypes.DWORD)] + [
        (name, ctypes.c_size_t) for name in ("peak_working_set", "working_set", "a", "b", "c", "d", "e", "f")]


def working_set_gb(handle: int) -> float:
    c = Counters(size=ctypes.sizeof(Counters))
    if not ctypes.windll.kernel32.K32GetProcessMemoryInfo(wintypes.HANDLE(handle), ctypes.byref(c), c.size):
        raise ctypes.WinError()
    return c.working_set / GB


def plugged_in() -> bool:
    """Is the charger connected? On battery, Windows may slow the processor down."""
    status = (ctypes.c_ubyte * 12)()  # the first byte is 1 when the charger is connected
    ctypes.windll.kernel32.GetSystemPowerStatus(status)
    return status[0] == 1


class Memory(threading.Thread):
    """Looks at the memory every 0.1 s and remembers the highest values of the current phase."""

    def __init__(self):
        super().__init__(daemon=True)
        self.programs = {"app": -1}  # -1 is Windows' name for "this program": the app runs inside it
        self.stop, self.lock = threading.Event(), threading.Lock()
        self.new_phase()

    def new_phase(self) -> None:
        self.peak = {}

    def look(self) -> dict:
        with self.lock:
            now = {name: working_set_gb(h) for name, h in self.programs.items()}
            now["total"] = sum(now.values())  # the peak total is a real moment, not a sum of separate peaks
            for name, gb in now.items():
                self.peak[name] = max(gb, self.peak.get(name, 0))
        return now

    def run(self) -> None:
        while not self.stop.wait(0.1):
            self.look()

    def report(self) -> dict:
        now = self.look()
        return {"in_use_gb": {k: round(v, 2) for k, v in now.items()},
                "peak_gb": {k: round(v, 2) for k, v in self.peak.items()}}


# ---------------------------------------------------------------- driving the app

class App:
    """The real app, with a timer around the functions that do the slow work."""

    def __init__(self, database: Path, memory: Memory):
        self.seconds, self.recording, self.server = {}, None, None
        self.settings = replace(model.load_settings(), database=database)
        self.plain_ask = model.ask

        def popen(*args, **options):  # the app starts llama-server itself: remember it, to read its memory
            self.server = subprocess.Popen(*args, **options)
            memory.programs["llama_server"] = int(self.server._handle)
            return self.server

        # Only model.py gets this Popen; every other library keeps the normal one
        model.subprocess = SimpleNamespace(Popen=popen, STDOUT=subprocess.STDOUT, CREATE_NO_WINDOW=subprocess.CREATE_NO_WINDOW)
        for target, name, new in (
                (model, "load_settings", lambda: self.settings), (st, "audio_input", self.audio_input),
                (model, "ensure_server", self.timed("load_model", model.ensure_server)),
                (model, "ask", self.timed("model", model.ask)), (speech, "load", self.timed("load_speech", speech.load)),
                (speech, "transcribe", self.timed("speech", speech.transcribe))):
            setattr(target, name, new)
        self.page = AppTest.from_file(str(rb.PROJECT_ROOT / "src" / "app.py"), default_timeout=400)

    def timed(self, name: str, function):
        def wrapper(*args, **options):
            start = time.perf_counter()
            try:
                return function(*args, **options)
            finally:
                self.seconds[name] = self.seconds.get(name, 0) + time.perf_counter() - start
        return wrapper

    def audio_input(self, *args, **options):
        """The microphone: it gives the recording once."""
        data, self.recording = self.recording, None
        return SimpleNamespace(getvalue=lambda: data, file_id="clip") if data else None

    def run(self) -> float:
        """Run the page once, as Streamlit does after a click. Returns the seconds. Stops on any error."""
        self.seconds.clear()
        start = time.perf_counter()
        self.page.run()
        seconds = time.perf_counter() - start
        errors = [e.value for e in self.page.error] + [e.value for e in self.page.exception]
        if errors:
            sys.exit(f"The app showed an error: {errors}")
        return seconds

    @property
    def box(self):
        return next(x for x in self.page.text_input if x.label.startswith("Type a command"))

    def go(self) -> dict:
        """Press Go and wait for the checked record. Returns the times and what the app showed."""
        next(b for b in self.page.button if b.label == "Go").click()
        total = self.run()
        state = self.page.session_state
        message = state["message"][1] if state["message"] else ""
        shown = ("not understood" if "did not understand" in message else "form" if state["draft"] else
                 "records" if state["search"] else "unsupported" if message.startswith("Sorry") else None)
        if shown is None:
            sys.exit(f"The app gave no answer. Its message: {message!r}")
        return {"total": total, "model": self.seconds["model"], "shown": shown}


def measure_typed(app: App) -> list[dict]:
    rows = [r for r in rb.load_rows(rb.GOLD_PATH) if r["split"] == "dev"]
    runs = []
    for r in rb.pick_sample(rows, TYPED_ROWS):  # the same mix of intents as in the 100 dev rows
        app.box.set_value(r["text"])
        runs.append({"id": r["id"], "intent": r["output"]["intent"], **app.go()})
        print(f"  typed {len(runs)}/{TYPED_ROWS}: {runs[-1]['total']:.1f} s, {runs[-1]['shown']}", flush=True)
    return runs


def measure_voice(app: App) -> tuple[list[dict], float]:
    """Returns the runs and the seconds Shruti took to load (in the first run, and not part of its times)."""
    runs, loading = [], 0.0
    for n in range(VOICE_RUNS):
        # llama-server remembers the last command, so the same words again would be too fast.
        # "hello" (not timed) makes it forget them, as after another command
        app.plain_ask(app.settings, "hello")
        app.recording = CLIP.read_bytes()
        to_text = app.run()
        if n == 0:
            loading = app.seconds["load_speech"]
            to_text -= loading
        heard, spoken = app.seconds["speech"] - (loading if n == 0 else 0), app.box.value
        answer = app.go()
        runs.append({"heard": spoken, "speech": heard, **answer, "total": to_text + answer["total"]})
        print(f"  voice {n + 1}/{VOICE_RUNS}: {runs[-1]['total']:.1f} s, {runs[-1]['shown']}", flush=True)
    return runs, loading


# ---------------------------------------------------------------- results

def summary(runs: list[dict], names: tuple) -> dict:
    """First command alone, then the median and slowest of the others."""
    return {n: {"first": runs[0][n], "median": statistics.median(r[n] for r in runs[1:]),
                "slowest": max(r[n] for r in runs[1:])} for n in names}


def rounded(value):
    if isinstance(value, dict):
        return {k: rounded(v) for k, v in value.items()}
    if isinstance(value, list):
        return [rounded(v) for v in value]
    return round(value, 2) if isinstance(value, float) else value


def show(res: dict) -> None:
    print(f"\nModel: {res['model']}   free memory before loading: {res['free_gb_before']:.1f} GB   "
          f"power: {'charger' if res['plugged_in'] else 'battery'}")
    print(f"Loading: text model {res['loading']['text_model']:.1f} s, Shruti {res['loading']['shruti']:.1f} s\n")
    print(f"{'Seconds':<34}{'First':>8}{'Median':>8}{'Slowest':>9}")
    for title, part, name in (("Typed: Go to checked record", "typed", "total"), ("  of which the text model", "typed", "model"),
                              ("Voice: clip to checked record", "voice", "total"), ("  of which speech to text", "voice", "speech"),
                              ("  of which the text model", "voice", "model")):
        s = res[part]["seconds"][name]
        print(f"{title:<34}{s['first']:>8.1f}{s['median']:>8.1f}{s['slowest']:>9.1f}")
    print(f"\n{'Memory, GB':<34}{'App':>8}{'Server':>8}{'Total':>9}")
    for title, phase, kind in (("Typed only, in use after", "typed_only", "in_use_gb"), ("Typed only, peak", "typed_only", "peak_gb"),
                               ("Voice loaded, in use after", "with_voice", "in_use_gb"), ("Voice loaded, peak", "with_voice", "peak_gb")):
        m = res["memory"][phase][kind]
        print(f"{title:<34}{m['app']:>8.2f}{m['llama_server']:>8.2f}{m['total']:>9.2f}")


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    settings = model.load_settings()
    for port in (settings.port, 8501):  # llama-server and Streamlit
        with socket.socket() as s:
            if s.connect_ex((model.HOST, port)) == 0:
                sys.exit(f"The app is still running (port {port} answers). Press Ctrl+C in its terminal first: "
                         "closing the browser tab is not enough.")
    free = model.free_memory_gb()
    if free < settings.good_free_gb:
        print(f"Warning: only {free:.1f} GB of memory is free. Below {settings.good_free_gb:.0f} GB the app can be slow, so this run is marked provisional.")
    charger = plugged_in()
    if not charger:
        print("Warning: the laptop is on battery, which can slow it down, so this run is marked provisional.")

    memory = Memory()
    with tempfile.TemporaryDirectory() as folder:
        app = App(Path(folder) / "test.db", memory)
        try:
            memory.start()
            print("Opening the app and loading the model ...", flush=True)
            app.run()
            loading_model = app.seconds["load_model"]
            typed = measure_typed(app)
            typed_memory = memory.report()
            memory.new_phase()
            voice, loading_speech = measure_voice(app)
            voice_memory = memory.report()
        finally:
            memory.stop.set()
            if memory.is_alive():
                memory.join()
            if app.server:
                app.server.terminate()
                app.server.wait()

    now = datetime.now()
    res = rounded({
        "measured_at": now.isoformat(timespec="seconds"),
        "provisional": free < settings.good_free_gb or not charger, "model": settings.model_path.name,
        "free_gb_before": free, "enough_free_memory": free >= settings.good_free_gb, "plugged_in": charger,
        "loading": {"text_model": loading_model, "shruti": loading_speech},
        "typed": {"seconds": summary(typed, ("total", "model")), "runs": typed},
        "voice": {"seconds": summary(voice, ("total", "speech", "model")), "runs": voice},
        "memory": {"typed_only": typed_memory, "with_voice": voice_memory}})
    show(res)
    path = rb.RESULTS_DIR / f"speed_memory_{now:%Y-%m-%d_%H%M%S}.json"
    with path.open("x", encoding="utf-8", newline="\n") as f:  # "x" refuses to write over an existing file
        f.write(json.dumps(res, indent=2, ensure_ascii=False) + "\n")
    print(f"\nSaved {path.name} in {path.parent.name}/" + (" (provisional)" if res["provisional"] else ""))


if __name__ == "__main__":
    main()
