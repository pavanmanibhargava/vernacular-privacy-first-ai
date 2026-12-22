"""The app's screens. The thinking is in understand.py, the model in model.py, the database in storage.py.

Run from the project root:
    .venv\\Scripts\\python.exe -m streamlit run src\\app.py

Streamlit runs this file again from top to bottom after every click. What must be remembered
between runs (the draft being edited, messages) is in st.session_state.
"""

from datetime import datetime

import streamlit as st

import model
import storage
from date_time_rules import Repeat
from understand import (CAN_SAVE, Draft, edit, label, make_draft, open_questions, put, read_answer)

SETTINGS = model.load_settings()
state = st.session_state
state.setdefault("draft", None)
state.setdefault("message", None)  # (kind, text) shown once above the form
state.setdefault("version", 0)     # changes when a button changes the draft, so the form shows the new values

ACTIONS = {"alarm_set": "Set alarm", "calendar_set": "Add event"}
REPEATS = [None, Repeat("day"), *(Repeat("week", weekdays=(d,)) for d in range(7)), Repeat("week"), Repeat("month"),
           Repeat("year")]
UNSUPPORTED = ("Sorry, I can only help with alarms, calendar events and lists.\n\n"
               "క్షమించండి, నేను అలారాలు, క్యాలెండర్ ఈవెంట్లు మరియు జాబితాల విషయంలో మాత్రమే సహాయం చేయగలను.")
NOT_READY = "I understood this, but this version of the app can only set alarms and add events."


# ---------------------------------------------------------------- what the buttons do

def start(draft: Draft | None, message: tuple | None = None) -> None:
    state.draft, state.message = draft, message
    state.version += 1


def understand_command(said: str) -> None:
    start(None)  # buttons of the last command are still on the screen while we wait: they must do nothing
    try:
        with st.spinner("Thinking..."):
            model.ensure_server(SETTINGS)
            raw = model.ask(SETTINGS, said)
    except model.ModelError as e:
        start(None, ("error", str(e)))
        return
    result = read_answer(raw, said)
    if result is None:
        start(Draft("alarm_set", said), ("warning", "I did not understand that. You can fill in the form yourself."))
        return
    draft = make_draft(result[0], said, datetime.now(), result[1])
    if draft.intent == "unsupported":
        start(None, ("info", UNSUPPORTED))
    elif draft.intent not in CAN_SAVE:
        start(None, ("info", NOT_READY))
    else:
        start(draft)


def answer(field: str, value) -> None:
    if state.draft is None:
        return
    put(state.draft, field, value, datetime.now())
    state.version += 1


def changed(field: str, widget: str) -> None:
    if state.draft is None:
        return
    value = state[widget]
    edit(state.draft, field, value or "" if field in ("title", "people", "place") else value)
    if field in ("at", "all_day"):
        state.version += 1  # these two change each other


def save() -> None:
    d, now = state.draft, datetime.now()
    if d is None or open_questions(d, now):  # for example, the time passed while the form was open
        return
    try:
        if d.intent == "alarm_set":
            storage.add_alarm(SETTINGS.database, day=d.day, at=d.at, repeat=d.repeat, said=d.said, now=now)
        else:
            storage.add_event(SETTINGS.database, title=d.title, day=d.day, at=d.at, repeat=d.repeat,
                              people=d.people, place=d.place, said=d.said, now=now)
    except storage.sqlite3.Error as e:
        state.message = ("error", f"Could not save: {e}. Nothing was changed.")
        return
    start(None, ("success", f"Saved: {describe(d.title if d.intent == 'calendar_set' else 'Alarm', d.day, d.at, d.repeat)}"))


# ---------------------------------------------------------------- the screens

def describe(title: str, day, at, repeat) -> str:
    when = [label(day)] if day else []
    when.append(label(at) if at else "all day")
    if repeat:
        when.append(label(repeat).lower() if day else label(repeat))
    return f"{title}, {', '.join(when)}"


def show_questions(d: Draft, questions: list) -> None:
    for q in questions:
        with st.container(border=True):
            st.markdown(f"**{q.text}**")
            if q.options:
                with st.container(horizontal=True):
                    for i, (text, value) in enumerate(q.options):
                        st.button(text, key=f"answer_{q.field}_{i}_{state.version}", on_click=answer, args=(q.field, value))
            if q.field != "title":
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


def command_screen() -> None:
    with st.form("command", clear_on_submit=False):
        said = st.text_input("Type a command in Telugu, English letters or a mix",
                             placeholder="repu udayam 7 ki alarm pettu")
        go = st.form_submit_button("Go", type="primary")
    if go and said.strip():
        understand_command(said.strip())

    if state.message:
        kind, text = state.message
        getattr(st, kind)(text)
    d = state.draft
    if d is None:
        return
    for note in d.notes:
        st.info(note)
    questions = open_questions(d, datetime.now())
    show_questions(d, questions)
    show_form(d)
    with st.container(horizontal=True):
        st.button("Save", type="primary", on_click=save, disabled=bool(questions))
        st.button("Cancel", on_click=start, args=(None,))
    if questions:
        st.caption("Save turns on when every question is answered.")


def saved_screen() -> None:
    for table, title in (("alarms", "Alarms"), ("events", "Events")):
        st.subheader(title)
        records = storage.all_records(SETTINGS.database, table)
        if not records:
            st.caption("Nothing saved yet.")
            continue
        st.table([{**({"Event": r["title"]} if table == "events" else {}),
                   "Date": label(r["date"]) if r["date"] else "",
                   "Time": label(r["time"]) if r["time"] else "All day",
                   "Repeat": label(r["repeat"]),
                   **({"People": r["people"] or "", "Place": r["place"] or ""} if table == "events" else {}),
                   "You said": r["said"]} for r in records])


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
