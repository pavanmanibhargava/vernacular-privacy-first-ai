"""The app's screens. The thinking is in understand.py, the model in model.py, voice in speech.py and
the database in storage.py.

Run from the project root:
    .venv\\Scripts\\python.exe -m streamlit run src\\app.py

Streamlit runs this file again from top to bottom after every click. What must be remembered
between runs (the draft being edited, messages) is in st.session_state.
"""

import traceback
from datetime import datetime

import streamlit as st
from streamlit.runtime.scriptrunner import get_script_run_ctx

import model
import speech
import storage
from date_time_rules import Repeat
from search import ANY_DAY, Search, find, find_lists, make_search, put_days, same_text
from understand import (CAN_SAVE, Draft, edit, label, make_draft, missed_words, open_questions, put, read_answer,
                        split_items)

SETTINGS = model.load_settings()
state = st.session_state
state.setdefault("draft", None)    # a set or add command being edited
state.setdefault("search", None)   # a query or remove command
state.setdefault("confirm", None)  # [((table, id), text)] waiting for "Yes, delete"
state.setdefault("message", None)  # (kind, text) shown once above the form
state.setdefault("box", 0)         # changes after each recording, which gives a new command box: see fill_box()
state.setdefault("heard", None)    # (kind, text) about the last recording, shown under the microphone
state.setdefault("recorder", 0)    # changes after each recording, which gives a new, empty recorder
state.setdefault("version", 0)     # changes when a button changes the draft, so the form shows the new values

ACTIONS = {"alarm_set": "Set alarm", "calendar_set": "Add event", "lists_createoradd": "Add to a list"}
REPEATS = [None, Repeat("day"), *(Repeat("week", weekdays=(d,)) for d in range(7)), Repeat("week"), Repeat("month"),
           Repeat("year")]
UNSUPPORTED = ("Sorry, I can only help with alarms, calendar events and lists.\n\n"
               "క్షమించండి, నేను అలారాలు, క్యాలెండర్ ఈవెంట్లు మరియు జాబితాల విషయంలో మాత్రమే సహాయం చేయగలను.")


# ---------------------------------------------------------------- what the buttons do

def start(draft: Draft | None, message: tuple | None = None, search: Search | None = None) -> None:
    state.draft, state.search, state.confirm, state.message = draft, search, None, message
    state.version += 1


def fill_box(text: str) -> None:
    """Put text into the command box, always as a new box.

    The browser remembers typing or clearing that was not sent yet. If we only changed the text of the
    same box, the user would see the new text, but Go would send that older edit (often an empty box).
    """
    state.box += 1
    state[f"said_{state.box}"] = text


def use_recording(recording) -> None:
    """Voice to text, into the command box. The recording is deleted whether or not this works."""
    # Shown only if a click stops this run before it ends
    state.heard = ("warning", "The recording was stopped before I finished. Please record it again.")
    try:
        with st.spinner("Writing down what you said..." if speech.is_loaded() else
                        "Loading the speech model for the first time..."):
            text = speech.transcribe(SETTINGS, recording.getvalue())
        fill_box(text)
        start(None)  # the form of the last command no longer fits the text in the box
        state.heard = ("info", "This is what I heard. Please check it, fix any mistakes, then press Go.")
    except speech.SpeechError as e:
        state.heard = ("error", str(e))
    finally:
        delete_recording(recording)
    st.rerun()


def delete_recording(recording) -> None:
    """Streamlit keeps a recording in memory (never on disk) until the page closes. We do not wait for that."""
    session = get_script_run_ctx()
    if session:
        session.uploaded_file_mgr.remove_file(session.session_id, recording.file_id)
    state.recorder += 1


def go(said: str) -> None:
    """Go was pressed. Whatever happens, the user sees a form, records or a message, never nothing."""
    if not said:
        start(None, ("warning", "The command box is empty. Speak or type a command, then press Go."))
        return
    # Buttons of the last command are still on the screen while we wait: with no draft they do nothing.
    # The message is shown only if a click stops this run before it ends.
    start(None, ("warning", "I stopped before I finished. Your text is still in the box: press Go again."))
    try:
        understand_command(said)
    except model.ModelError as e:
        start(None, ("error", str(e)))
    except Exception as e:  # a mistake in our code: say so, and keep the details in the terminal
        traceback.print_exc()
        start(None, ("error", f"Something went wrong ({type(e).__name__}). Nothing was saved. Your text is still in "
                              "the box: try again, or say it another way."))


def understand_command(said: str) -> None:
    with st.spinner("Thinking..."):
        model.ensure_server(SETTINGS)
        raw = model.ask(SETTINGS, said)
    result = read_answer(raw, said)
    if result is None:
        start(Draft("alarm_set", said), ("warning", "I did not understand that. You can fill in the form yourself."))
        return
    (checked, notes), now = result, datetime.now()
    if checked["intent"] == "unsupported":
        start(None, ("info", UNSUPPORTED))
    elif checked["intent"] in CAN_SAVE:
        start(make_draft(checked, said, now, notes))
    else:
        missed = missed_words({k: v for k, v in checked.items() if k != "intent"}, said)[0]
        start(None, search=make_search(checked, said, now, notes, missed))


def answer(field: str, value) -> None:
    if state.draft is None:
        return
    put(state.draft, field, value, datetime.now())
    state.version += 1


def changed(field: str, widget: str) -> None:
    if state.draft is None:
        return
    value = state[widget]
    edit(state.draft, field, value or "" if field in ("title", "people", "place", "list_name", "items") else value)
    if field in ("at", "all_day"):
        state.version += 1  # these two change each other


def save() -> None:
    d, now = state.draft, datetime.now()
    if d is None or open_questions(d, now, list_names()):  # for example, the time passed while the form was open
        return
    try:
        if d.intent == "lists_createoradd":
            name = next((x for x in list_names() if same_text(x, d.list_name)), d.list_name.strip())
            added, there = storage.add_to_list(SETTINGS.database, name=name, items=split_items(d.items), said=d.said, now=now)
            text = f"Added to {name}: {', '.join(added)}." if added else "" if there else f"Made the list {name}."
            start(None, ("success", f"{text} Already on {name}: {', '.join(there)}.".strip() if there else text))
            return
        if d.intent == "alarm_set":
            storage.add_alarm(SETTINGS.database, day=d.day, at=d.at, repeat=d.repeat, said=d.said, now=now)
        else:
            storage.add_event(SETTINGS.database, title=d.title, day=d.day, at=d.at, repeat=d.repeat,
                              people=d.people, place=d.place, said=d.said, now=now)
    except storage.sqlite3.Error as e:
        state.message = ("error", f"Could not save: {e}. Nothing was changed.")
        return
    start(None, ("success", f"Saved: {describe(d.title if d.intent == 'calendar_set' else 'Alarm', d.day, d.at, d.repeat)}"))


def choose_days(value) -> None:
    if state.search:
        put_days(state.search, value)
        state.confirm = None
        state.version += 1


def ask_to_delete(choices: list) -> None:
    """choices: [(checkbox key, (table, id), text)]. Only remembers the ticked ones: nothing is deleted yet."""
    state.confirm = [(what, text) for k, what, text in choices if state.get(k)] or None


def forget_confirm() -> None:
    state.confirm = None  # a tick changed after "Delete ticked": ask again


def delete_confirmed() -> None:
    if not state.confirm:
        return
    try:
        count = storage.delete(SETTINGS.database, [what for what, _ in state.confirm])
    except storage.sqlite3.Error as e:
        state.message = ("error", f"Could not delete: {e}. Nothing was changed.")
        return
    start(None, ("success", f"Deleted {count}: {'; '.join(text for _, text in state.confirm)}"))


# ---------------------------------------------------------------- the screens

def list_names() -> list[str]:
    return [x["name"] for x in storage.all_lists(SETTINGS.database)]


def describe_record(table: str, r: dict) -> str:
    text = describe(r["title"] if table == "events" else "Alarm", r["date"], r["time"], r["repeat"])
    return text + (" (all its repeats)" if r["repeat"] else "")


def show_missed(words: list[str], lists: bool) -> None:
    if words:
        said = ", ".join(f'"{w}"' for w in words)
        st.warning(f"You said {said}, but lists do not keep dates or times, so I did not use it." if lists else
                   f"You said {said}, but the model left it out. Please check the details below.", icon=":material/warning:")


def describe(title: str, day, at, repeat) -> str:
    when = [label(day)] if day else []
    when.append(label(at) if at else "all day")
    if repeat:
        text = label(repeat)
        when.append(text[0].lower() + text[1:] if day else text)
    return f"{title}, {', '.join(when)}"


def show_questions(d: Draft, questions: list) -> None:
    for q in questions:
        with st.container(border=True):
            st.markdown(f"**{q.text}**")
            if q.options:
                with st.container(horizontal=True):
                    for i, (text, value) in enumerate(q.options):
                        st.button(text, key=f"answer_{q.field}_{i}_{state.version}", on_click=answer, args=(q.field, value))
            if q.field not in ("title", "items", "list"):
                st.caption("You can also choose it in the form below.")


def show_form(d: Draft) -> None:
    def widget(make, name: str, title: str, words: str = "", **options) -> None:
        """One form field. A change goes straight into the draft."""
        k = f"{name}_{state.version}"
        said = d.words.get(words)
        make(title, key=k, on_change=changed, args=(name, k), help=None, **options)
        if said:
            st.caption(f"You said: {said}")

    widget(st.selectbox, "intent", "Action", options=list(ACTIONS), index=list(ACTIONS).index(d.intent),
           format_func=ACTIONS.get)
    if d.intent == "lists_createoradd":
        widget(st.text_input, "list_name", "List", "list_text", value=d.list_name)
        widget(st.text_input, "items", "Items", "item_text", value=d.items)
        st.caption("Put commas between several items.")
        return
    if d.intent == "calendar_set":
        widget(st.text_input, "title", "Event", "event_text", value=d.title)
    left, right = st.columns(2)
    with left:
        widget(st.date_input, "day", "Date", "date_text", value=d.day, format="DD/MM/YYYY", min_value=None)
    with right:
        widget(st.time_input, "at", "Time", "time_text", value=d.at, step=300)
        if d.intent == "calendar_set":
            widget(st.checkbox, "all_day", "All day", value=d.all_day)
    choices = REPEATS if d.repeat in REPEATS else [*REPEATS, d.repeat]
    widget(st.selectbox, "repeat", "Repeat", "repeat_text", options=choices, index=choices.index(d.repeat),
           format_func=label)
    if d.intent == "calendar_set":
        left, right = st.columns(2)
        with left:
            widget(st.text_input, "people", "People", "people_text", value=d.people)
        with right:
            widget(st.text_input, "place", "Place", "place_text", value=d.place)


def show_search(s: Search) -> None:
    """The records a query or remove command found."""
    for note in s.notes:
        st.info(note)
    show_missed(s.missed, s.table == "lists")
    if s.question:
        text, options = s.question
        with st.container(border=True):
            st.markdown(f"**{text}**")
            with st.container(horizontal=True):
                for i, value in enumerate((*options, ANY_DAY)):
                    st.button(label(value).capitalize() if value == ANY_DAY else label(value),
                              key=f"days_{i}_{state.version}", on_click=choose_days, args=(value,))
        return
    if s.table == "lists":
        found, note = find_lists(s, storage.all_lists(SETTINGS.database))
    else:
        found, note = find(s, storage.all_records(SETTINGS.database, s.table))
    if s.days:
        st.caption(f"Looking on {label(s.days.start) if s.days.start == s.days.end else label(s.days)}")
    if note:
        st.info(note)
    if not found:
        st.info({"alarms": "No alarms found.", "events": "No events found.", "lists": "No lists found."}[s.table])
    elif s.removing:
        show_remove(s, found)
    elif s.table == "lists":
        show_lists(found)
    else:
        show_table(s.table, found)
    st.button("Close", on_click=start, args=(None,))


def show_remove(s: Search, found: list[dict]) -> None:
    """A checkbox for each record, none ticked, then one more question before anything is deleted."""
    if s.table == "lists":
        rows = []
        for x in found:
            rows += [(("list_items", i["id"]), f"{i['item']} (from {x['name']})") for i in x["items"]]
            whole = next(y for y in storage.all_lists(SETTINGS.database) if y["id"] == x["id"])
            rows.append((("lists", x["id"]), f"The whole list {x['name']}, with everything on it ({len(whole['items'])})"))
    else:
        rows = [((s.table, r["id"]), describe_record(s.table, r)) for r in found]
    st.markdown("**What should I delete?**")
    choices = []
    for what, text in rows:
        k = f"tick_{what[0]}_{what[1]}_{state.version}"
        st.checkbox(text, key=k, on_change=forget_confirm)
        choices.append((k, what, text))
    ticked = any(state.get(k) for k, _, _ in choices)
    if not state.confirm:
        st.button("Delete ticked", on_click=ask_to_delete, args=(choices,), disabled=not ticked)
        return
    with st.container(border=True):
        st.markdown(f"**Delete {len(state.confirm)}? This cannot be undone.**")
        for _, text in state.confirm:
            st.text(text)
        with st.container(horizontal=True):
            st.button("Yes, delete", type="primary", on_click=delete_confirmed)
            st.button("No, keep", on_click=forget_confirm)


# Python cannot see the microphone, only the browser can. This small script runs in the page and shows
# a message if the microphone is blocked or missing. It sends nothing anywhere.
MICROPHONE_CHECK = st.components.v2.component("microphone_check", html='<div id="note" role="alert"></div>', css="""
#note:not(:empty) {
  background: var(--st-red-background-color); color: var(--st-red-text-color);
  border-radius: var(--st-base-radius); padding: 1rem; font-family: var(--st-font);
}
""", js="""
export default function ({ parentElement }) {
  const note = parentElement.querySelector("#note")
  const typing = " You can still type your command."
  let stopped = false, status = null

  async function check() {
    let text = ""
    if (!navigator.mediaDevices) {
      text = "This browser cannot record. Open the app at http://127.0.0.1:8501." + typing
    } else {
      try { status = status || await navigator.permissions.query({ name: "microphone" }) } catch { /* old browser */ }
      const devices = await navigator.mediaDevices.enumerateDevices()
      if (status && status.state === "denied") {
        text = "The microphone is blocked. Click the icon to the left of the address bar, allow the microphone, " +
               "and reload the page." + typing
      } else if (!devices.some((d) => d.kind === "audioinput")) {
        text = "No microphone was found. Connect one, or turn it on in Windows Settings > Privacy & security > " +
               "Microphone." + typing
      }
    }
    if (stopped) return
    if (note.textContent !== text) note.textContent = text
    if (status) status.onchange = check
  }

  check()
  if (navigator.mediaDevices) navigator.mediaDevices.addEventListener("devicechange", check)
  return () => {
    stopped = true
    if (status) status.onchange = null
    if (navigator.mediaDevices) navigator.mediaDevices.removeEventListener("devicechange", check)
  }
}
""")


def voice_screen() -> None:
    recording = st.audio_input("Speak a command in Telugu", key=f"recording_{state.recorder}")
    MICROPHONE_CHECK(key="microphone_check")
    if recording is not None:
        use_recording(recording)
    if state.heard:
        kind, text = state.heard
        getattr(st, kind)(text)


def command_screen() -> None:
    voice_screen()
    with st.form("command", clear_on_submit=False):
        said = st.text_input("Type a command in Telugu, English letters or a mix", key=f"said_{state.box}",
                             placeholder="repu udayam 7 ki alarm pettu")
        pressed = st.form_submit_button("Go", type="primary", on_click=state.update, kwargs={"heard": None})
    if pressed:
        go(said.strip())

    if state.message:
        kind, text = state.message
        getattr(st, kind)(text)
    if state.search:
        show_search(state.search)
    d = state.draft
    if d is None:
        return
    for note in d.notes:
        st.info(note)
    show_missed(d.missed, d.intent == "lists_createoradd")
    questions = open_questions(d, datetime.now(), list_names())
    show_questions(d, questions)
    show_form(d)
    with st.container(horizontal=True):
        st.button("Save", type="primary", on_click=save, disabled=bool(questions))
        st.button("Cancel", on_click=start, args=(None,))
    if questions:
        st.caption("Save turns on when every question is answered.")


def show_table(table: str, records: list[dict]) -> None:
    st.table([{**({"Event": r["title"]} if table == "events" else {}),
               "Date": label(r["date"]) if r["date"] else "",
               "Time": label(r["time"]) if r["time"] else "All day",
               "Repeat": label(r["repeat"]),
               **({"People": r["people"] or "", "Place": r["place"] or ""} if table == "events" else {}),
               "You said": r["said"]} for r in records])


def show_lists(lists: list[dict]) -> None:
    for x in lists:
        with st.container(border=True):
            st.text(x["name"])
            if x["items"]:
                st.table([{"Item": i["item"]} for i in x["items"]])
            else:
                st.caption("This list is empty.")


def saved_screen() -> None:
    for table, title in (("alarms", "Alarms"), ("events", "Events")):
        st.subheader(title)
        records = storage.all_records(SETTINGS.database, table)
        if records:
            show_table(table, records)
        else:
            st.caption("Nothing saved yet.")
    st.subheader("Lists")
    lists = storage.all_lists(SETTINGS.database)
    if lists:
        show_lists(lists)
    else:
        st.caption("Nothing saved yet.")


def load_model() -> None:
    """Load the model when the app opens, so the first command does not wait for it."""
    try:
        if model.is_ready(SETTINGS):
            return
        with st.spinner("Loading the model. This can take a minute or two..."):
            model.ensure_server(SETTINGS)
    except model.ModelError as e:
        st.error(str(e))
        st.button("Try again")  # any click runs this file again


def main() -> None:
    st.set_page_config(page_title="Telugu Assistant", page_icon=":material/alarm:")
    st.title("Telugu Assistant")
    st.caption("Alarms are saved, but they do not ring.")
    command, saved = st.tabs(["Command", "Saved"])
    with command:
        status = st.container()
        command_screen()
    with saved:
        saved_screen()  # works even if the model cannot be loaded
    with status:
        load_model()
        if (model.free_at_load or SETTINGS.good_free_gb) < SETTINGS.good_free_gb:
            st.caption("Memory is low, so answers may be slow. Closing other programs helps.")


main()
