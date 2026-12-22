"""Run our trained text model with llama-server, on this laptop only.

The app calls ensure_server() and then ask(). The model is loaded once and stays loaded until
the app is closed. If the app was closed suddenly and left its llama-server running, the next
start uses it again instead of loading a second copy.
"""

import atexit
import ctypes
import json
import subprocess
import sys
import tempfile
import threading
import time
import tomllib
import urllib.request
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
from run_baseline import MAX_TOKENS, SYSTEM_PROMPT  # noqa: E402  the exact prompt the model was trained with

HOST = "127.0.0.1"
LOG_PATH = Path(tempfile.gettempdir()) / "telugu_assistant_llama_server.log"


class ModelError(Exception):
    """The message is written for the user."""


class NotEnoughMemory(ModelError):
    pass


@dataclass(frozen=True)
class Settings:
    model_path: Path
    llama_server: Path
    port: int
    min_free_gb: float
    good_free_gb: float
    database: Path
    speech_model: Path
    speech_min_free_gb: float


def load_settings(path: Path = ROOT / "settings.toml") -> Settings:
    with path.open("rb") as f:
        s = tomllib.load(f)
    return Settings(Path(s["model_path"]), Path(s["llama_server"]), s["port"],
                    s["min_free_gb"], s["good_free_gb"], ROOT / s["database"],
                    Path(s["speech_model"]), s["speech_min_free_gb"])


def free_memory_gb() -> float:
    """Memory that Windows can give to a program right now."""
    class Status(ctypes.Structure):
        _fields_ = [("size", ctypes.c_ulong), ("load", ctypes.c_ulong)] + [
            (name, ctypes.c_ulonglong) for name in
            ("total", "available", "total_page", "available_page", "total_virtual", "available_virtual", "extended")]
    status = Status(size=ctypes.sizeof(Status))
    if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
        raise ModelError("Could not read the free memory of this laptop.")
    return status.available / 1024 ** 3


def check_memory(settings: Settings, free_gb: float) -> None:
    if free_gb < settings.min_free_gb:
        raise NotEnoughMemory(
            f"Not enough free memory to load the model: {free_gb:.1f} GB is free and at least "
            f"{settings.min_free_gb:.1f} GB is needed. Please close some programs, such as browser tabs, "
            "and try again.")


def get_json(settings: Settings, path: str) -> dict | None:
    try:
        with urllib.request.urlopen(f"http://{HOST}:{settings.port}{path}", timeout=2) as r:
            return json.load(r)
    except (OSError, ValueError):
        return None


def is_ready(settings: Settings) -> bool:
    """Is a llama-server with our model already answering?"""
    if get_json(settings, "/health") is None:
        return False
    running = (get_json(settings, "/props") or {}).get("model_path", "")
    if Path(running) != settings.model_path:
        raise ModelError(f"Another model is already running on port {settings.port}: {running or 'unknown'}. "
                         "Close llama-server.exe in Task Manager and try again.")
    return True


_lock = threading.Lock()  # two browser tabs must not load the model twice
free_at_load = None       # GB that were free just before loading; None if the model was already loaded


def ensure_server(settings: Settings) -> None:
    """Load the model if it is not loaded yet. Raises ModelError with a clear message."""
    global free_at_load
    with _lock:
        if is_ready(settings):
            return
        for name, path in (("model", settings.model_path), ("llama-server", settings.llama_server)):
            if not path.is_file():
                raise ModelError(f"The {name} file was not found: {path}. Check settings.toml.")
        free_gb = free_memory_gb()
        check_memory(settings, free_gb)
        with LOG_PATH.open("w", encoding="utf-8") as log:
            process = subprocess.Popen(
                [str(settings.llama_server), "-m", str(settings.model_path), "--host", HOST,
                 "--port", str(settings.port), "-c", "4096", "-np", "1", "--reasoning", "off", "--no-webui"],
                stdout=log, stderr=subprocess.STDOUT, creationflags=subprocess.CREATE_NO_WINDOW)
        atexit.register(process.terminate)
        try:
            for _ in range(180):  # up to 3 minutes
                if process.poll() is not None:
                    raise ModelError(f"The model stopped while loading. Details are in {LOG_PATH}.")
                if is_ready(settings):
                    ask(settings, "hello")  # reads the long fixed prompt once, so the first command is not slow
                    free_at_load = free_gb
                    return
                time.sleep(1)
            raise ModelError(f"The model took too long to load. Details are in {LOG_PATH}.")
        except BaseException:
            process.terminate()
            raise


def ask(settings: Settings, text: str) -> str:
    """Send one command. Returns the model's raw answer."""
    body = {"messages": [{"role": "system", "content": SYSTEM_PROMPT}, {"role": "user", "content": text}],
            "temperature": 0, "max_tokens": MAX_TOKENS}
    request = urllib.request.Request(f"http://{HOST}:{settings.port}/v1/chat/completions",
                                     data=json.dumps(body).encode("utf-8"),
                                     headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(request, timeout=180) as r:
            return json.load(r)["choices"][0]["message"]["content"]
    except (OSError, ValueError, KeyError) as e:
        raise ModelError("The model did not answer. Please try again.") from e
