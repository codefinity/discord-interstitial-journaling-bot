"""Tasks: starting one, logging inside it, ending it, and taking a start or an end back."""

import asyncio
from datetime import timedelta

import pytest

from bot.core.domain.achievements import Achievement
from bot.core.domain.entry import EntryKind, Mood
from bot.core.domain.errors import (
    CannotUndoTask,
    CannotViewChannel,
    EntryNotFound,
    InvalidNextStep,
    InvalidTaskTitle,
    InvalidText,
    NoTaskRunning,
    NotAJournalChannel,
    TaskAlreadyRunning,
)
from bot.core.domain.rewards import BASE_XP, REPEAT_XP, Bonus
from bot.core.domain.task import RECENT_TASKS, TITLE_MAX_LENGTH, clean_title
from bot.core.ports.driving.commands.journaling import DeleteEntryRequest, LogEntryRequest
from bot.core.ports.driving.commands.tasks import EndTaskRequest, StartTaskRequest
from bot.core.ports.driving.queries.journaling import GetDayRequest, GetEntryReceiptRequest, GetLogPromptRequest
from tests.fakes import (
    CHANNEL_ID,
    GUILD_ID,
    HIDDEN_CHANNEL_ID,
    MEMBER_ID,
    OTHER_CHANNEL_ID,
    OTHER_MEMBER_ID,
    PLAIN_CHANNEL_ID,
    START,
)


def start(use_cases, title="Write the report", *, first_step=None, mood=None, user_id=MEMBER_ID, channel_id=CHANNEL_ID):
    request = StartTaskRequest(user_id=user_id, channel_id=channel_id, title=title, first_step=first_step, mood=mood)
    return asyncio.run(use_cases.start_task.execute(request))


def end(use_cases, *, done=None, next_step=None, mood=None, task_id=None, user_id=MEMBER_ID, channel_id=CHANNEL_ID):
    request = EndTaskRequest(
        user_id=user_id, channel_id=channel_id, task_id=task_id, done=done, next_step=next_step, mood=mood
    )
    return asyncio.run(use_cases.end_task.execute(request))


def log(use_cases, kind=EntryKind.NOTE, text="Outline done", *, user_id=MEMBER_ID):
    return asyncio.run(use_cases.log_entry.execute(LogEntryRequest(user_id, CHANNEL_ID, kind, text=text)))


def undo(use_cases, entry_id, user_id=MEMBER_ID):
    asyncio.run(use_cases.delete_entry.execute(DeleteEntryRequest(user_id=user_id, entry_id=entry_id)))


def receipt(use_cases, entry_id):
    return asyncio.run(use_cases.get_entry_receipt.execute(GetEntryReceiptRequest(MEMBER_ID, entry_id)))


def prompt(use_cases):
    return asyncio.run(use_cases.get_log_prompt.execute(GetLogPromptRequest(MEMBER_ID)))


def only_task(store):
    [task] = store.tasks.values()
    return task


# --- Starting ------------------------------------------------------------------------------


def test_starting_a_task_logs_its_start_inside_it(use_cases, store):
    entry_id = start(use_cases, "  Write   the report ", first_step=" open the doc ", mood=Mood.GOOD)

    task = only_task(store)
    assert (task.user_id, task.title, task.started_at, task.running) == (MEMBER_ID, "Write the report", START, True)
    entry = store.entries[entry_id]
    assert (entry.kind, entry.task_id, entry.text, entry.next_step) == (EntryKind.START, task.task_id, None, "open the doc")
    assert (entry.guild_id, entry.channel_id, entry.mood) == (GUILD_ID, CHANNEL_ID, Mood.GOOD)
    assert entry.bonuses == (Bonus.NEXT_STEP, Bonus.FEELING, Bonus.FIRST_TODAY)
    assert entry.xp == BASE_XP[EntryKind.START] + 5 + 3 + 10


def test_a_task_needs_a_name_on_one_line():
    assert clean_title("Reply\nto  Sam") == "Reply to Sam"
    for bad in (None, "", "   ", "x" * (TITLE_MAX_LENGTH + 1)):
        with pytest.raises(InvalidTaskTitle):
            clean_title(bad)


def test_a_start_is_checked_like_any_entry(use_cases, store):
    with pytest.raises(InvalidTaskTitle):
        start(use_cases, " ")
    with pytest.raises(InvalidNextStep):
        start(use_cases, first_step="x" * 201)
    with pytest.raises(NotAJournalChannel):
        start(use_cases, channel_id=PLAIN_CHANNEL_ID)
    with pytest.raises(CannotViewChannel):
        start(use_cases, channel_id=HIDDEN_CHANNEL_ID)
    assert store.tasks == {} and store.entries == {}


def test_one_task_at_a_time(use_cases, store):
    start(use_cases, "Write the report")
    with pytest.raises(TaskAlreadyRunning) as refused:
        start(use_cases, "Inbox zero", channel_id=OTHER_CHANNEL_ID)  # one journal across channels
    assert refused.value.title == "Write the report"
    start(use_cases, "Inbox zero", user_id=OTHER_MEMBER_ID)  # another member's task is theirs
    assert len(store.tasks) == 2


# --- Logging inside a task ------------------------------------------------------------------


@pytest.mark.parametrize("kind", [EntryKind.NOTE, EntryKind.BREAK, EntryKind.DRIFT])
def test_moments_breaks_and_drifts_need_a_running_task(use_cases, store, kind):
    with pytest.raises(NoTaskRunning):
        log(use_cases, kind)
    assert store.entries == {}


def test_logs_go_in_the_running_task_and_reviews_in_none(use_cases, store):
    start(use_cases)
    task = only_task(store)
    moment = log(use_cases)
    pause = log(use_cases, EntryKind.BREAK, None)
    wrap = log(use_cases, EntryKind.WRAP, "Good day")
    assert [store.entries[i].task_id for i in (moment, pause, wrap)] == [task.task_id, task.task_id, None]


def test_starts_and_ends_are_not_logged_as_plain_entries(use_cases):
    start(use_cases)
    for kind in (EntryKind.START, EntryKind.END):
        with pytest.raises(ValueError):
            log(use_cases, kind)


# --- Ending ---------------------------------------------------------------------------------


def test_ending_a_task_logs_what_got_done_and_whats_next(use_cases, store, clock):
    start(use_cases)
    clock.advance(minutes=50)
    entry_id = end(use_cases, done=" Drafted the intro ", next_step=" reply to Sam ", mood=Mood.GREAT)

    task = only_task(store)
    assert task.ended_at == START + timedelta(minutes=50) and not task.running
    entry = store.entries[entry_id]
    assert (entry.kind, entry.task_id, entry.text, entry.next_step, entry.mood) == (
        EntryKind.END, task.task_id, "Drafted the intro", "reply to Sam", Mood.GREAT
    )
    assert entry.xp == BASE_XP[EntryKind.END] + 5 + 3


def test_ending_takes_one_tap(use_cases, store, clock):
    start(use_cases)
    clock.advance(minutes=5)
    entry_id = end(use_cases)
    assert store.entries[entry_id].text is None
    assert store.entries[entry_id].xp == BASE_XP[EntryKind.END]


def test_a_task_ended_within_a_minute_earns_one_xp(use_cases, store, clock):
    start(use_cases)
    clock.advance(seconds=30)
    assert store.entries[end(use_cases, done="Oops")].xp == REPEAT_XP
    clock.advance(seconds=5)
    # Starting the next one at once is the whole point: full XP.
    assert store.entries[start(use_cases, "Next")].xp == BASE_XP[EntryKind.START]


def test_ending_needs_the_running_task(use_cases, store, clock):
    with pytest.raises(NoTaskRunning):
        end(use_cases)
    first = start(use_cases)
    first_task = store.entries[first].task_id
    end(use_cases)
    start(use_cases, "Inbox zero")
    with pytest.raises(NoTaskRunning):  # A form that showed the first task doesn't end the second.
        end(use_cases, task_id=first_task)
    with pytest.raises(InvalidText):
        end(use_cases, done="x" * 1001)
    assert store.tasks[first_task].ended_at is not None
    assert sum(1 for task in store.tasks.values() if task.running) == 1


def test_ending_then_starting_the_next_is_a_switch(use_cases, store, clock):
    start(use_cases, "Write the report")
    clock.advance(minutes=40)
    end(use_cases, next_step="Reply to Sam")
    clock.advance(minutes=2)
    after = prompt(use_cases)
    assert after.task is None
    assert after.last.kind is EntryKind.END and after.last.next_step == "Reply to Sam"
    start_id = start(use_cases, after.last.next_step)
    assert [task.title for task in store.tasks.values()] == ["Write the report", "Reply to Sam"]
    assert receipt(use_cases, start_id).switched_from is None  # the member ended it themselves, two minutes before


# --- Switching: starting a task while another runs --------------------------------------------


def switch(use_cases, title="Inbox zero", *, ending_task_id, first_step=None, mood=None):
    request = StartTaskRequest(
        MEMBER_ID, CHANNEL_ID, title, first_step=first_step, mood=mood, ending_task_id=ending_task_id
    )
    return asyncio.run(use_cases.start_task.execute(request))


def kinds(store):
    return [store.entries[entry_id].kind for entry_id in sorted(store.entries)]


def test_starting_during_a_task_ends_it_and_starts_the_new_one_at_one_moment(use_cases, store, clock):
    start(use_cases, "Write the report")
    old = only_task(store)
    clock.advance(minutes=47)
    start_id = switch(use_cases, ending_task_id=old.task_id, first_step="open the inbox", mood=Mood.GOOD)

    ended, new = store.tasks.values()
    assert (ended.title, ended.ended_at) == ("Write the report", START + timedelta(minutes=47))
    assert (new.title, new.running) == ("Inbox zero", True)
    *_, end_id, last_id = sorted(store.entries)
    the_end, the_start = store.entries[end_id], store.entries[last_id]
    assert last_id == start_id
    assert (the_end.kind, the_end.task_id, the_end.text, the_end.next_step, the_end.mood) == (
        EntryKind.END, ended.task_id, None, None, None
    )
    assert (the_start.kind, the_start.task_id, the_start.next_step, the_start.mood) == (
        EntryKind.START, new.task_id, "open the inbox", Mood.GOOD
    )
    assert the_end.logged_at == the_start.logged_at
    assert (the_end.xp, the_start.xp) == (BASE_XP[EntryKind.END], BASE_XP[EntryKind.START] + 5 + 3)


def test_a_switch_pays_the_days_bonuses_once(use_cases, store, clock):
    start(use_cases, "Write the report")  # and left running for days
    clock.advance(days=4)
    start_id = switch(use_cases, ending_task_id=only_task(store).task_id)
    the_end = store.entries[sorted(store.entries)[-2]]
    assert the_end.bonuses == (Bonus.FIRST_TODAY, Bonus.COMEBACK)
    assert store.entries[start_id].bonuses == ()


def test_a_switch_receipt_names_the_task_it_ended_and_counts_what_the_end_earned(use_cases, store, clock):
    start(use_cases, "Write the report")
    for _ in range(8):
        clock.advance(minutes=5)
        log(use_cases)
    clock.advance(minutes=5)
    start_id = switch(use_cases, ending_task_id=only_task(store).task_id)

    shown = receipt(use_cases, start_id)
    assert shown.switched_from.title == "Write the report" and not shown.switched_from.running
    assert shown.switched_from.moments == 8
    assert shown.previous.kind is EntryKind.END
    assert Achievement.ENTRIES_10 in shown.unlocked  # the end was the tenth entry
    assert store.badges[(MEMBER_ID, Achievement.ENTRIES_10)][0] == sorted(store.entries)[-2]


def test_a_switch_ends_only_the_task_its_form_showed(use_cases, store, clock):
    start(use_cases, "Write the report")
    shown = only_task(store).task_id
    clock.advance(minutes=10)
    end(use_cases)
    clock.advance(minutes=1)
    start(use_cases, "Inbox zero")  # started since the form opened
    with pytest.raises(TaskAlreadyRunning) as refused:
        switch(use_cases, "Call Sam", ending_task_id=shown)
    assert refused.value.title == "Inbox zero"
    assert [task.title for task in store.tasks.values() if task.running] == ["Inbox zero"]


def test_a_switch_from_a_task_that_has_ended_since_just_starts(use_cases, store, clock):
    start(use_cases, "Write the report")
    shown = only_task(store).task_id
    clock.advance(minutes=10)
    end(use_cases)
    clock.advance(minutes=1)
    switch(use_cases, "Call Sam", ending_task_id=shown)
    assert [task.title for task in store.tasks.values() if task.running] == ["Call Sam"]
    assert kinds(store) == [EntryKind.START, EntryKind.END, EntryKind.START]


def test_undoing_a_switch_puts_the_old_task_back_as_it_was(use_cases, store, clock):
    start(use_cases, "Write the report")
    old = only_task(store)
    clock.advance(minutes=30)
    log(use_cases)
    clock.advance(minutes=17)
    start_id = switch(use_cases, ending_task_id=old.task_id)

    undo(use_cases, start_id)
    assert list(store.tasks.values()) == [old]
    assert kinds(store) == [EntryKind.START, EntryKind.NOTE]


def test_undoing_a_start_keeps_the_end_the_member_wrote_before_it(use_cases, store, clock):
    start(use_cases, "Write the report")
    clock.advance(minutes=30)
    end(use_cases, done="Drafted it")
    clock.advance(seconds=20)
    start_id = start(use_cases, "Inbox zero")

    undo(use_cases, start_id)
    [task] = store.tasks.values()
    assert not task.running
    assert kinds(store) == [EntryKind.START, EntryKind.END]


# --- What the queries show -------------------------------------------------------------------


def test_the_prompt_knows_the_running_task_and_for_how_long(use_cases, clock):
    assert prompt(use_cases).task is None
    start(use_cases, first_step="open the doc")
    clock.advance(minutes=25)
    log(use_cases, EntryKind.BREAK, None)
    shown = prompt(use_cases)
    assert shown.task.title == "Write the report"
    assert shown.on_task_for == timedelta(minutes=25)
    assert (shown.task.breaks, shown.task.next_step) == (1, "open the doc")


def test_the_prompt_offers_the_last_20_tasks_by_name_newest_first(use_cases, clock):
    assert prompt(use_cases).recent_tasks == ()
    for number in range(1, 23):
        start(use_cases, f"Task {number}")
        clock.advance(minutes=5)
        end(use_cases)
        clock.advance(minutes=1)
    start(use_cases, "Task 21")  # again: offered once, first

    recent = prompt(use_cases).recent_tasks
    assert len(recent) == RECENT_TASKS == 20
    assert recent[:3] == ("Task 21", "Task 22", "Task 20")
    assert recent[-1] == "Task 3"  # 21, 22, then 20 down to 3: twenty names


def test_receipts_carry_their_task_and_the_end_counts_its_logs(use_cases, clock):
    started = start(use_cases, first_step="open the doc")
    for kind, text in [(EntryKind.NOTE, "Intro done"), (EntryKind.DRIFT, None), (EntryKind.NOTE, "Charts done")]:
        clock.advance(minutes=10)
        log(use_cases, kind, text)
    clock.advance(minutes=10)
    ended = end(use_cases, done="Report drafted", next_step="send it")

    assert receipt(use_cases, started).task.title == "Write the report"
    task = receipt(use_cases, ended).task
    assert (task.moments, task.breaks, task.drifts) == (2, 0, 1)
    assert task.ended_at - task.started_at == timedelta(minutes=40)
    assert task.next_step == "open the doc"  # what's next after the end is for the next task


def test_the_day_shows_each_entry_with_its_task_and_the_running_one(use_cases, clock):
    start(use_cases, "Write the report")
    clock.advance(minutes=30)
    end(use_cases)
    clock.advance(minutes=1)
    start(use_cases, "Inbox zero")
    clock.advance(minutes=5)
    log(use_cases)
    day = asyncio.run(use_cases.get_day.execute(GetDayRequest(MEMBER_ID)))
    assert [(entry.kind, entry.task_title) for entry in day.entries] == [
        (EntryKind.START, "Write the report"),
        (EntryKind.END, "Write the report"),
        (EntryKind.START, "Inbox zero"),
        (EntryKind.NOTE, "Inbox zero"),
    ]
    assert day.running_task.title == "Inbox zero"


# --- Undo -------------------------------------------------------------------------------------


def test_undoing_an_empty_tasks_start_takes_the_task_away(use_cases, store):
    entry_id = start(use_cases)
    undo(use_cases, entry_id)
    assert store.tasks == {} and store.entries == {}
    with pytest.raises(EntryNotFound):
        undo(use_cases, entry_id)


def test_a_start_with_logs_in_its_task_is_kept(use_cases, store):
    entry_id = start(use_cases)
    log(use_cases)
    with pytest.raises(CannotUndoTask):
        undo(use_cases, entry_id)
    assert len(store.entries) == 2 and only_task(store).running


def test_undoing_an_end_lets_the_task_run_again(use_cases, store, clock):
    start(use_cases)
    clock.advance(minutes=20)
    ended = end(use_cases)
    undo(use_cases, ended)
    assert only_task(store).running
    assert [entry.kind for entry in store.entries.values()] == [EntryKind.START]


def test_an_end_is_kept_once_another_task_runs(use_cases, store, clock):
    start(use_cases)
    ended = end(use_cases)
    start(use_cases, "Inbox zero")
    with pytest.raises(CannotUndoTask):
        undo(use_cases, ended)
    assert ended in store.entries


def test_a_task_is_only_its_members(use_cases, store):
    entry_id = start(use_cases)
    with pytest.raises(EntryNotFound):
        undo(use_cases, entry_id, user_id=OTHER_MEMBER_ID)
    with pytest.raises(NoTaskRunning):
        end(use_cases, user_id=OTHER_MEMBER_ID)
    assert only_task(store).running
