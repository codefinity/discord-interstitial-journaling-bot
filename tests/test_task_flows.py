"""Tasks through the Discord UI: the bot asks for the task, starts it, ends it, and asks about the next one."""

import asyncio
from dataclasses import replace
from datetime import timedelta

import pytest

from bot.adapters.driving.discord.ui import theme
from bot.adapters.driving.discord.ui.home import CARD_TITLE, card_view, show_command
from bot.adapters.driving.discord.ui.journal import (
    FREE_BREAK,
    NO_TASK_TO_END,
    DriftModal,
    EndTaskModal,
    LogButton,
    LogModal,
    NotNowButton,
    ShareButton,
    StartTaskModal,
    UndoButton,
    break_command,
    drift_command,
    end_command,
    log_command,
)
from bot.adapters.driving.discord.ui.nudges import NudgeButton
from bot.core.domain.entry import TEXT_MAX_LENGTH, EntryKind, Mood
from bot.core.ports.driving.queries.journaling import LogPrompt
from tests.discord_fakes import (
    FakeMessage,
    FakeTextChannel,
    click,
    connect,
    custom_ids,
    interact,
    picked,
    receipt_title,
    submit,
    typed,
)
from tests.fakes import CHANNEL_ID, MEMBER_ID, START, put_entry, put_task


@pytest.fixture
def channel():
    return FakeTextChannel(CHANNEL_ID)


@pytest.fixture
def client(platform, store, clock, channel):
    return connect(platform, store, clock, channel)


def fresh_prompt():
    return LogPrompt(last=None, first_today=True, since_last=None)


def start_the_task(client, title="Write the report", first_step="open the doc", **kwargs):
    def fill(modal):
        typed(modal.task_input, title)
        typed(modal.step_input, first_step)
        picked(modal.mood_input, str(int(Mood.GOOD)))

    return submit(client, lambda: StartTaskModal(CHANNEL_ID, fresh_prompt()), fill, **kwargs)


def running(store):
    return [task for task in store.tasks.values() if task.running]


def sent_view(interaction):
    [(_, sent)] = interaction.followup.sent or interaction.response.sent
    return sent["view"]


# --- The card --------------------------------------------------------------------------------


def test_the_card_leads_with_the_task(client):
    view = card_view()
    rows = {}
    for item in view.children:
        rows.setdefault(item.row, []).append(item.custom_id)
    assert rows[0] == ["journal:log:start", "journal:log:end"]
    assert rows[1] == ["journal:log:note", "journal:log:break", "journal:log:drift"]


# --- Starting ----------------------------------------------------------------------------------


def test_start_a_task_asks_for_the_task(client, store):
    interaction = click(client, lambda: LogButton(EntryKind.START))
    modal = interaction.response.modal
    assert isinstance(modal, StartTaskModal)
    assert modal.title == f"{theme.START_EMOJI} Start a task"
    assert modal.task_input.default is None
    assert store.tasks == {}


def test_sending_the_start_form_starts_the_task_and_offers_its_buttons(client, store):
    interaction = start_the_task(client)
    [task] = running(store)
    assert task.title == "Write the report"
    [entry] = store.entries.values()
    assert (entry.kind, entry.task_id, entry.next_step, entry.mood) == (EntryKind.START, task.task_id, "open the doc", Mood.GOOD)
    assert receipt_title(interaction) == f"{theme.START_EMOJI} Task started"
    ids = custom_ids(sent_view(interaction))
    assert ids[:4] == ["journal:log:note", "journal:log:break", "journal:log:drift", "journal:log:end"]
    assert "journal:share:1" in ids and "journal:undo:1" in ids


def test_start_during_a_task_asks_for_the_new_task_and_switches_to_it(client, store, clock):
    put_task(store, title="Write the report", at=START)
    clock.advance(minutes=47)
    interaction = click(client, lambda: LogButton(EntryKind.START))
    modal = interaction.response.modal
    assert isinstance(modal, StartTaskModal)
    assert modal.title == f"{theme.START_EMOJI} Switch to a new task"
    assert modal.children[0].description == "Starting it ends Write the report, 47 min in."

    def fill(form):
        typed(form.task_input, "Inbox zero")
        typed(form.step_input, "")
        picked(form.mood_input)

    switched = submit(client, lambda: modal, fill)
    assert [task.title for task in running(store)] == ["Inbox zero"]
    assert len(store.tasks) == 2
    [(_, sent)] = switched.followup.sent
    embed = sent["embed"]
    assert embed.title == f"{theme.START_EMOJI} Task started"
    assert f"{theme.DONE_EMOJI} Done: **Write the report** \N{MIDDLE DOT} 47 min" in embed.description
    [xp] = [field.name for field in embed.fields if field.name.startswith(theme.XP_EMOJI)]
    assert "Task done +" in xp


@pytest.mark.parametrize("kind", [EntryKind.NOTE, EntryKind.DRIFT])
def test_logging_with_no_task_asks_for_the_task_first(client, store, kind):
    interaction = click(client, lambda: LogButton(kind))
    modal = interaction.response.modal
    assert isinstance(modal, StartTaskModal)
    assert modal.title == f"{theme.START_EMOJI} First, what's your task?"
    assert store.entries == {}


def test_a_break_between_tasks_is_the_members_own(client, store):
    interaction = click(client, lambda: LogButton(EntryKind.BREAK))
    [(content, sent)] = interaction.response.sent
    assert content == FREE_BREAK and sent["ephemeral"] is True
    assert custom_ids(sent["view"]) == ["journal:log:start"]
    assert store.entries == {}


def test_the_show_command_shows_the_first_screen(client, store):
    assert show_command.name == "show"
    interaction = interact(client, show_command.callback)
    assert interaction.response.modal is None
    [(_, sent)] = interaction.response.sent
    assert sent["ephemeral"] is True
    assert sent["embed"].title == CARD_TITLE
    assert "Ready when you are" in sent["embed"].description
    assert custom_ids(sent["view"]) == custom_ids(card_view())
    assert store.tasks == {} and store.entries == {}

    # Its Start a task button asks for the task's name.
    form = click(client, lambda: LogButton(EntryKind.START)).response.modal
    assert isinstance(form, StartTaskModal) and form.title == f"{theme.START_EMOJI} Start a task"


def test_the_first_screen_says_which_task_is_running(client, store, clock):
    put_task(store, title="Write the report", at=START)
    clock.advance(minutes=25)
    interaction = interact(client, show_command.callback)
    [(_, sent)] = interaction.response.sent
    lines = sent["embed"].description.splitlines()
    assert lines[:3] == [
        f"{theme.START_EMOJI} **You're on Write the report** \N{MIDDLE DOT} 25 min in.",
        "Log as you go, **End task** when you're done, or **Start a task** to switch.",
        "So far: \N{MEMO} 0 moments \N{MIDDLE DOT} \N{HOT BEVERAGE} 0 breaks \N{MIDDLE DOT} \N{CYCLONE} 0 drifts",
    ]
    assert len(store.tasks) == 1  # showing the screen changes nothing


def first_screen_lines(client):
    [(_, sent)] = interact(client, show_command.callback).response.sent
    return sent["embed"].description.splitlines()


def test_the_first_screen_says_when_they_are_on_a_break(client, store, clock):
    task_id = put_task(store, title="Write the report", at=START)
    put_entry(store, kind=EntryKind.NOTE, at=START + timedelta(minutes=20), task_id=task_id)
    put_entry(store, kind=EntryKind.BREAK, text=None, at=START + timedelta(minutes=30), task_id=task_id)
    clock.advance(minutes=42)
    lines = first_screen_lines(client)
    assert lines[1] == "\N{HOT BEVERAGE} **On a break** \N{MIDDLE DOT} 12 min so far. Tap **Log a moment** when you're back."
    assert lines[2] == "So far: \N{MEMO} 1 moment \N{MIDDLE DOT} \N{HOT BEVERAGE} 1 break \N{MIDDLE DOT} \N{CYCLONE} 0 drifts"


def test_the_first_screen_says_when_they_drifted(client, store, clock):
    task_id = put_task(store, title="Write the report", at=START)
    put_entry(store, kind=EntryKind.DRIFT, text=None, at=START + timedelta(minutes=10), task_id=task_id)
    put_entry(store, kind=EntryKind.DRIFT, text=None, at=START + timedelta(minutes=20), task_id=task_id)
    clock.advance(minutes=23)
    lines = first_screen_lines(client)
    assert lines[1] == (
        "\N{CYCLONE} **You caught a drift** 3 min ago, and you're back on track. "
        "Log as you go, or **End task** when you're done."
    )
    assert lines[2].endswith("\N{CYCLONE} 2 drifts")


def test_a_switch_form_leaves_a_task_started_after_it_opened_running(client, store):
    first = put_task(store, title="Write the report")
    stale = StartTaskModal(
        CHANNEL_ID, LogPrompt(last=None, first_today=False, since_last=None, task=_view_of(store, first))
    )
    store.tasks[first] = replace(store.tasks[first], ended_at=START)
    put_task(store, title="Inbox zero")

    def fill(form):
        typed(form.task_input, "Call Sam")
        typed(form.step_input, "")
        picked(form.mood_input)

    interaction = submit(client, lambda: stale, fill)
    [(content, sent)] = interaction.followup.sent
    assert "You're on **Inbox zero** now" in content
    assert custom_ids(sent["view"]) == ["journal:log:start", "journal:log:end"]
    assert [task.title for task in running(store)] == ["Inbox zero"]


def test_break_and_drift_commands_without_a_note_do_what_the_buttons_do(client, store):
    async def take_a_break(interaction):
        await break_command.callback(interaction)

    async def drift(interaction):
        await drift_command.callback(interaction)

    assert interact(client, take_a_break).response.sent[0][0] == FREE_BREAK
    modal = interact(client, drift).response.modal
    assert isinstance(modal, StartTaskModal) and modal.title == f"{theme.START_EMOJI} First, what's your task?"
    assert store.entries == {}


def test_break_command_during_a_task_logs_at_once(client, store):
    task_id = put_task(store)

    async def take_a_break(interaction):
        await break_command.callback(interaction)

    interaction = interact(client, take_a_break)
    assert receipt_title(interaction) == "\N{HOT BEVERAGE} Break started"
    [entry] = store.entries.values()
    assert (entry.kind, entry.task_id) == (EntryKind.BREAK, task_id)


def test_log_with_text_and_no_task_offers_to_start_one(client, store):
    async def action(interaction):
        await log_command.callback(interaction, did="Reviewed PR #12")

    interaction = interact(client, action)
    [(content, sent)] = interaction.followup.sent
    assert "No task is running" in content
    assert custom_ids(sent["view"]) == ["journal:log:start"]
    assert store.entries == {}


# --- Logging inside the task -----------------------------------------------------------------


def test_the_log_form_names_the_running_task(client, store, clock):
    start_the_task(client)
    clock.advance(minutes=25)
    interaction = click(client, lambda: LogButton(EntryKind.NOTE))
    modal = interaction.response.modal
    assert isinstance(modal, LogModal)
    assert modal.children[0].description.startswith("On Write the report \N{MIDDLE DOT} 25 min in")
    assert modal.text_input.placeholder == "You planned: open the doc"


def test_i_drifted_opens_the_back_on_track_form_and_sending_it_logs_the_drift(client, store, clock):
    start_the_task(client)
    clock.advance(minutes=12)
    form = click(client, lambda: LogButton(EntryKind.DRIFT)).response.modal
    assert isinstance(form, DriftModal)
    assert form.title == f"{theme.NEXT_EMOJI} I'm back on track"
    assert [label.text for label in form.children] == [
        "What pulled you away?",
        "In your own words",
        "Your tiny step back",
        "How do you feel?",
    ]
    assert [option.label for option in form.pulled_input.options] == [label for _, label in theme.DISTRACTIONS]
    assert form.pulled_input.max_values == 3
    assert form.next_input.placeholder == "You planned: open the doc"  # the task's first step
    assert store.entries.keys() == {1}  # nothing logged until they send it

    def fill(modal):
        picked(modal.pulled_input)
        typed(modal.text_input, "My phone")
        typed(modal.next_input, "Reopen the doc")
        picked(modal.mood_input, str(int(Mood.OKAY)))

    back = submit(client, lambda: form, fill)
    assert receipt_title(back) == f"\N{CYCLONE} Drift caught: back on track! {theme.NEXT_EMOJI}"
    [task] = running(store)
    drift = store.entries[max(store.entries)]
    assert (drift.kind, drift.task_id, drift.text, drift.next_step, drift.mood) == (
        EntryKind.DRIFT, task.task_id, "My phone", "Reopen the doc", Mood.OKAY
    )
    [(_, sent)] = back.followup.sent
    assert "That's your only job now." in sent["embed"].description
    first_row = [item.custom_id for item in sent["view"].children if item.row == 0]
    assert first_row == ["journal:log:note", "journal:log:break", "journal:log:drift", "journal:log:end"]


def test_the_drift_form_can_be_sent_as_it_is(client, store):
    start_the_task(client)
    form = click(client, lambda: LogButton(EntryKind.DRIFT)).response.modal

    def fill(modal):
        picked(modal.pulled_input)
        typed(modal.text_input, "")
        typed(modal.next_input, "")
        picked(modal.mood_input)

    submit(client, lambda: form, fill)
    drift = store.entries[max(store.entries)]
    assert (drift.kind, drift.text, drift.next_step, drift.mood) == (EntryKind.DRIFT, None, None, None)


@pytest.mark.parametrize(
    ("picks", "words", "saved"),
    [
        (["Phone"], "", "Phone"),
        (["Phone", "Social media", "A rabbit hole online"], "", "Phone, social media, a rabbit hole online"),
        (["Stuck or overwhelmed"], "  The intro felt too big  ", "Stuck or overwhelmed: The intro felt too big"),
        ([], "My cat", "My cat"),
    ],
)
def test_the_drift_form_saves_the_distractions_picked_then_the_members_words(client, store, picks, words, saved):
    start_the_task(client)
    form = click(client, lambda: LogButton(EntryKind.DRIFT)).response.modal

    def fill(modal):
        picked(modal.pulled_input, *picks)
        typed(modal.text_input, words)
        typed(modal.next_input, "")
        picked(modal.mood_input)

    back = submit(client, lambda: form, fill)
    assert receipt_title(back) == f"\N{CYCLONE} Drift caught: back on track! {theme.NEXT_EMOJI}"
    assert store.entries[max(store.entries)].text == saved


def test_the_longest_picks_and_words_still_fit_in_a_drift(client, store):
    start_the_task(client)
    form = click(client, lambda: LogButton(EntryKind.DRIFT)).response.modal
    longest = sorted((label for _, label in theme.DISTRACTIONS), key=len)[-3:]

    def fill(modal):
        picked(modal.pulled_input, *longest)
        typed(modal.text_input, "x" * modal.text_input.max_length)
        typed(modal.next_input, "")
        picked(modal.mood_input)

    submit(client, lambda: form, fill)
    drift = store.entries[max(store.entries)]
    assert drift.kind is EntryKind.DRIFT
    assert len(drift.text) == TEXT_MAX_LENGTH


def test_the_drift_command_opens_the_form_and_with_a_note_logs_at_once(client, store):
    put_task(store)

    async def drift(interaction):
        await drift_command.callback(interaction)

    async def drift_with_a_note(interaction):
        await drift_command.callback(interaction, note="Email")

    assert isinstance(interact(client, drift).response.modal, DriftModal)
    noted = interact(client, drift_with_a_note)
    assert receipt_title(noted) == f"\N{CYCLONE} Drift caught: back on track! {theme.NEXT_EMOJI}"
    assert store.entries[max(store.entries)].text == "Email"


# --- Picking a recent task instead of typing it ------------------------------------------------


def start_form(client):
    form = click(client, lambda: LogButton(EntryKind.START)).response.modal
    assert isinstance(form, StartTaskModal)
    return form


def test_the_start_form_offers_recent_tasks_and_a_pick_wins_over_the_box(client, store, clock):
    put_task(store, title="Inbox zero", at=START, ended_at=START + timedelta(minutes=5))
    put_task(store, title="Write the report", at=START + timedelta(minutes=10), ended_at=START + timedelta(minutes=20))
    clock.advance(minutes=30)
    form = start_form(client)
    assert [label.text for label in form.children] == [
        "What's the task?",
        "Or pick a recent task",
        "Your tiny first step",
        "How do you feel?",
    ]
    assert [option.label for option in form.recent_input.options] == ["Write the report", "Inbox zero"]
    assert form.task_input.required is False

    def fill(modal):
        typed(modal.task_input, "Something typed")
        picked(modal.recent_input, "1")
        typed(modal.step_input, "")
        picked(modal.mood_input)

    started = submit(client, lambda: form, fill)
    assert receipt_title(started) == f"{theme.START_EMOJI} Task started"
    assert [task.title for task in running(store)] == ["Inbox zero"]


def test_a_switch_does_not_offer_the_task_it_ends(client, store, clock):
    put_task(store, title="Inbox zero", at=START, ended_at=START + timedelta(minutes=5))
    put_task(store, title="Write the report", at=START + timedelta(minutes=10))  # running
    clock.advance(minutes=30)
    assert [option.label for option in start_form(client).recent_input.options] == ["Inbox zero"]


def test_with_no_recent_tasks_the_name_must_be_typed(client, store):
    form = start_form(client)
    assert form.recent_input is None and form.task_input.required is True
    assert len(form.children) == 3


def test_neither_typed_nor_picked_asks_for_a_name(client, store):
    put_task(store, title="Inbox zero", ended_at=START)
    form = start_form(client)

    def fill(modal):
        typed(modal.task_input, "")
        picked(modal.recent_input)
        typed(modal.step_input, "")
        picked(modal.mood_input)

    interaction = submit(client, lambda: form, fill)
    assert "or pick a recent one" in interaction.followup.sent[0][0]
    assert running(store) == []


# --- Ending ----------------------------------------------------------------------------------


def test_end_task_with_no_task_says_theres_nothing_to_end(client, store):
    interaction = click(client, lambda: LogButton(EntryKind.END))
    [(content, sent)] = interaction.response.sent
    assert content == NO_TASK_TO_END
    assert custom_ids(sent["view"]) == ["journal:log:start"]


def test_end_task_opens_the_end_form_for_the_running_task(client, store, clock):
    task_id = put_task(store, title="Write the report", at=START)
    clock.advance(minutes=47)
    interaction = click(client, lambda: LogButton(EntryKind.END))
    modal = interaction.response.modal
    assert isinstance(modal, EndTaskModal)
    assert modal.title == f"{theme.END_EMOJI} Done: Write the report"
    assert modal.task_id == task_id
    assert modal.children[0].description.startswith("47 min on it.")


def test_ending_asks_whether_to_start_another(client, store, clock):
    start_the_task(client)
    clock.advance(minutes=40)
    task = running(store)[0]

    def fill(modal):
        typed(modal.done_input, "Drafted the intro")
        typed(modal.next_input, "Reply to Sam")
        picked(modal.mood_input)

    task_view = _view_of(store, task.task_id)
    interaction = submit(client, lambda: EndTaskModal(CHANNEL_ID, task_view, None), fill)
    assert running(store) == []
    assert receipt_title(interaction) == f"{theme.DONE_EMOJI} Task done!"
    [(_, sent)] = interaction.followup.sent
    assert "**Start another task?**" in sent["embed"].description
    assert "40 min" in sent["embed"].description
    end_id = max(store.entries)
    assert custom_ids(sent["view"])[:2] == ["journal:log:start", f"journal:later:{end_id}"]
    assert sent["view"].children[0].item.label == "Start another task"

    # Yes: the start form offers what they said was next.
    again = click(client, lambda: LogButton(EntryKind.START))
    assert isinstance(again.response.modal, StartTaskModal)
    assert again.response.modal.task_input.default == "Reply to Sam"


def test_not_now_redraws_the_end_without_the_question(client, store, clock):
    start_the_task(client)
    clock.advance(minutes=10)

    async def end_it(interaction):
        await end_command.callback(interaction, done="Done for now")

    interact(client, end_it)
    end_id = max(store.entries)
    interaction = click(client, lambda: NotNowButton(end_id))
    assert interaction.response.deferred == {}
    [edit] = interaction.edits
    assert "Start another task?" not in edit["embed"].description
    assert "No rush" in edit["embed"].description
    assert f"journal:later:{end_id}" not in custom_ids(edit["view"])


def test_end_without_words_opens_the_form(client, store):
    put_task(store)
    interaction = interact(client, end_command.callback)
    assert isinstance(interaction.response.modal, EndTaskModal)


def test_an_end_form_for_a_task_that_has_ended_ends_nothing_else(client, store):
    first = put_task(store, title="Write the report")
    old_form = EndTaskModal(CHANNEL_ID, _view_of(store, first), None)
    store.tasks[first] = replace(store.tasks[first], ended_at=START)
    put_task(store, title="Inbox zero")

    def fill(modal):
        typed(modal.done_input, "")
        typed(modal.next_input, "")
        picked(modal.mood_input)

    interaction = submit(client, lambda: old_form, fill)
    assert "No task is running (or that one has ended already)" in interaction.followup.sent[0][0]
    assert [task.title for task in running(store)] == ["Inbox zero"]


# --- Nudges, sharing and undo ------------------------------------------------------------------


def test_a_nudge_answered_with_no_task_asks_for_it_and_clears_the_nudge(client, store):
    nudge = FakeMessage()
    interaction = click(client, lambda: NudgeButton(MEMBER_ID, "log"), message=nudge)
    modal = interaction.response.modal
    assert isinstance(modal, StartTaskModal) and modal.done is nudge
    assert not nudge.deleted

    def fill(form):
        typed(form.task_input, "Write the report")
        typed(form.step_input, "")
        picked(form.mood_input)

    submit(client, lambda: modal, fill)
    assert nudge.deleted and len(running(store)) == 1


def test_a_nudges_break_between_tasks_clears_the_nudge(client, store):
    nudge = FakeMessage()
    interaction = click(client, lambda: NudgeButton(MEMBER_ID, "break"), message=nudge)
    assert interaction.response.sent[0][0] == FREE_BREAK
    assert nudge.deleted and store.entries == {}


def test_sharing_a_start_tells_the_channel_what_they_are_on(client, store, channel):
    start_the_task(client, title="Write the report")
    [start_id] = store.entries
    click(client, lambda: ShareButton(start_id), channel=channel)
    [post] = channel.sent
    assert post.embed.description.startswith("Starting: **Write the report**")


def test_undoing_a_start_takes_the_empty_task_away(client, store):
    start_the_task(client)
    [start_id] = store.entries
    interaction = click(client, lambda: UndoButton(start_id))
    assert store.tasks == {} and store.entries == {}
    assert "Undone" in interaction.replies()[0]


def _view_of(store, task_id):
    return asyncio.run(store.task(user_id=MEMBER_ID, task_id=task_id))
