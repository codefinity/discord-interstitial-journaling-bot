"""Every feature end to end, through main.build_use_cases, on the real database adapters.

Commands go through the write side (SQLAlchemy) and queries through the read
side (plain SQL), on one SQLite file, as when the bot runs. Only Discord and
the clock are faked.
"""

import asyncio
from datetime import timedelta

import pytest

from bot.core.domain.achievements import Achievement
from bot.core.domain.entry import EntryKind, Mood
from bot.core.domain.errors import CannotUndoTask, EntryNotFound, NoTaskRunning, TaskAlreadyRunning
from bot.core.domain.rewards import Bonus
from bot.core.ports.driving.commands.journaling import DeleteEntryRequest, LogEntryRequest
from bot.core.ports.driving.commands.tasks import EndTaskRequest, StartTaskRequest
from bot.core.ports.driving.commands.settings import (
    EraseJournalRequest,
    RecordNudgeSentRequest,
    SetNudgesRequest,
    SetTimezoneRequest,
    SnoozeNudgesRequest,
)
from bot.core.ports.driving.queries.journaling import GetDayRequest, GetEntryReceiptRequest, GetLogPromptRequest
from bot.core.ports.driving.queries.review import ExportJournalRequest, GetProgressRequest, GetWeekRequest
from bot.core.ports.driving.queries.settings import DueNudge, GetSettingsRequest, ListDueNudgesRequest
from main import build_use_cases
from tests.database import rows, with_adapters
from tests.fakes import CHANNEL_ID, JOURNAL_CHANNEL_IDS, MEMBER_ID, OTHER_CHANNEL_ID, START, FakeChatPlatform, FakeClock


def scenario(tmp_path, steps):
    """Run steps(use_cases, clock) with every use case wired to the real database at a temporary path."""
    clock = FakeClock()

    async def wired(a):
        use_cases = build_use_cases(
            platform=FakeChatPlatform(),
            entries=a.entries,
            profiles=a.profiles,
            achievements=a.achievements,
            tasks=a.tasks,
            pomodoros=a.pomodoros,
            reader=a.reader,
            clock=clock,
            journal_channel_ids=JOURNAL_CHANNEL_IDS,
        )
        return await steps(use_cases, clock)

    return with_adapters(tmp_path / "journal.db", wired)


def log_request(kind=EntryKind.NOTE, text="Finished the report", next_step=None, mood=None, channel_id=CHANNEL_ID):
    return LogEntryRequest(user_id=MEMBER_ID, channel_id=channel_id, kind=kind, text=text, next_step=next_step, mood=mood)


def start_request(title="Slides for Friday", first_step=None, mood=None):
    return StartTaskRequest(user_id=MEMBER_ID, channel_id=CHANNEL_ID, title=title, first_step=first_step, mood=mood)


def end_request(done=None, next_step=None, task_id=None):
    return EndTaskRequest(user_id=MEMBER_ID, channel_id=CHANNEL_ID, task_id=task_id, done=done, next_step=next_step)


async def receipt_of(use_cases, entry_id):
    return await use_cases.get_entry_receipt.execute(GetEntryReceiptRequest(user_id=MEMBER_ID, entry_id=entry_id))


def test_a_morning_of_switches(tmp_path):
    async def steps(use_cases, clock):
        first = await use_cases.start_task.execute(start_request(first_step="open the slides", mood=Mood.GOOD))
        first_receipt = await receipt_of(use_cases, first)

        clock.advance(minutes=42)
        prompt = await use_cases.get_log_prompt.execute(GetLogPromptRequest(user_id=MEMBER_ID))
        pause = await use_cases.log_entry.execute(log_request(EntryKind.BREAK, text=None))
        pause_receipt = await receipt_of(use_cases, pause)

        clock.advance(minutes=15)
        await use_cases.log_entry.execute(log_request(EntryKind.DRIFT, text=None, channel_id=OTHER_CHANNEL_ID))
        clock.advance(minutes=3)
        back = await use_cases.log_entry.execute(log_request(text="Back: slides", next_step="title slide"))
        clock.advance(minutes=20)
        done = await use_cases.end_task.execute(end_request(done="Slides drafted", next_step="email Sam"))
        done_receipt = await receipt_of(use_cases, done)

        day = await use_cases.get_day.execute(GetDayRequest(user_id=MEMBER_ID))
        progress = await use_cases.get_progress.execute(GetProgressRequest(user_id=MEMBER_ID))
        week = await use_cases.get_week.execute(GetWeekRequest(user_id=MEMBER_ID))

        await use_cases.delete_entry.execute(DeleteEntryRequest(user_id=MEMBER_ID, entry_id=back))
        with pytest.raises(EntryNotFound):
            await receipt_of(use_cases, back)
        export = await use_cases.export_journal.execute(ExportJournalRequest(user_id=MEMBER_ID))
        return first_receipt, prompt, pause_receipt, done_receipt, day, progress, week, export

    first_receipt, prompt, pause_receipt, done_receipt, day, progress, week, export = scenario(tmp_path, steps)

    assert first_receipt.first_ever
    assert first_receipt.entry.kind is EntryKind.START
    assert first_receipt.entry.bonuses == (Bonus.NEXT_STEP, Bonus.FEELING, Bonus.FIRST_TODAY)
    assert first_receipt.unlocked == (Achievement.FIRST_ENTRY, Achievement.FIRST_STEP)
    assert first_receipt.entry.logged_at == START
    assert first_receipt.task.title == "Slides for Friday" and first_receipt.task.running

    assert prompt.last.next_step == "open the slides"
    assert prompt.since_last == timedelta(minutes=42)
    assert prompt.task.title == "Slides for Friday" and prompt.on_task_for == timedelta(minutes=42)

    assert pause_receipt.previous.entry_id == first_receipt.entry.entry_id
    assert pause_receipt.entry.logged_at - pause_receipt.previous.logged_at == timedelta(minutes=42)
    assert pause_receipt.progress.entries_today == 2
    assert pause_receipt.task.task_id == first_receipt.task.task_id

    task = done_receipt.task
    assert task.ended_at == START + timedelta(minutes=80) and not task.running
    assert (task.moments, task.breaks, task.drifts, task.next_step) == (1, 1, 1, "title slide")
    assert done_receipt.entry.text == "Slides drafted" and done_receipt.entry.next_step == "email Sam"

    assert [entry.kind for entry in day.entries] == [
        EntryKind.START, EntryKind.BREAK, EntryKind.DRIFT, EntryKind.NOTE, EntryKind.END
    ]
    assert {(entry.task_id, entry.task_title) for entry in day.entries} == {(task.task_id, "Slides for Friday")}
    assert day.running_task is None
    assert progress.entries == 5 and progress.drifts == 1 and progress.next_steps == 3 and progress.tasks_done == 1
    assert progress.progress.streak.current == 1
    assert week.entries == 5 and week.busiest_hour == 9 and week.typical_gap_minutes == 18 and week.tasks_done == 1

    assert [entry.kind for entry in export.entries] == [EntryKind.START, EntryKind.BREAK, EntryKind.DRIFT, EntryKind.END]


def test_a_task_parents_its_logs_and_one_runs_at_a_time(tmp_path):
    async def steps(use_cases, clock):
        first = await use_cases.start_task.execute(start_request("Write the report"))
        report = (await receipt_of(use_cases, first)).task.task_id
        clock.advance(minutes=10)
        await use_cases.log_entry.execute(log_request(text="Outline done"))
        with pytest.raises(TaskAlreadyRunning) as refused:
            await use_cases.start_task.execute(start_request("Inbox"))
        clock.advance(minutes=10)
        ended = await use_cases.end_task.execute(end_request(task_id=report))

        clock.advance(minutes=1)
        inbox_start = await use_cases.start_task.execute(start_request("Inbox"))
        with pytest.raises(NoTaskRunning):  # A form showing the report must not end the inbox.
            await use_cases.end_task.execute(end_request(task_id=report))
        with pytest.raises(CannotUndoTask):  # The report can't run again while the inbox runs.
            await use_cases.delete_entry.execute(DeleteEntryRequest(user_id=MEMBER_ID, entry_id=ended))
        await use_cases.delete_entry.execute(DeleteEntryRequest(user_id=MEMBER_ID, entry_id=inbox_start))
        with pytest.raises(NoTaskRunning):  # Undoing the inbox's start took the inbox away.
            await use_cases.log_entry.execute(log_request(EntryKind.BREAK, text=None))

        await use_cases.delete_entry.execute(DeleteEntryRequest(user_id=MEMBER_ID, entry_id=ended))
        reopened = await use_cases.get_log_prompt.execute(GetLogPromptRequest(user_id=MEMBER_ID))
        with pytest.raises(CannotUndoTask):  # The report has a log in it now.
            await use_cases.delete_entry.execute(DeleteEntryRequest(user_id=MEMBER_ID, entry_id=first))
        return refused.value, reopened

    refused, reopened = scenario(tmp_path, steps)
    assert refused.title == "Write the report"
    assert reopened.task.title == "Write the report" and reopened.task.running and reopened.task.moments == 1

    path = tmp_path / "journal.db"
    assert rows(path, "SELECT title, ended_at FROM tasks") == [("Write the report", None)]
    assert rows(path, "SELECT kind FROM entries ORDER BY id") == [("start",), ("note",)]
    assert rows(path, "SELECT COUNT(DISTINCT task_id) FROM entries") == [(1,)]


def test_starting_during_a_task_switches_and_undo_takes_the_whole_switch_back(tmp_path):
    async def steps(use_cases, clock):
        first = await use_cases.start_task.execute(start_request("Write the report"))
        report = (await receipt_of(use_cases, first)).task.task_id
        clock.advance(minutes=47, microseconds=123_456)  # the moment must survive the round trip exactly
        switch = StartTaskRequest(MEMBER_ID, CHANNEL_ID, "Inbox zero", ending_task_id=report)
        inbox_start = await use_cases.start_task.execute(switch)
        shown = await receipt_of(use_cases, inbox_start)
        await use_cases.delete_entry.execute(DeleteEntryRequest(user_id=MEMBER_ID, entry_id=inbox_start))
        after = await use_cases.get_log_prompt.execute(GetLogPromptRequest(user_id=MEMBER_ID))
        return shown, after

    shown, after = scenario(tmp_path, steps)
    assert shown.switched_from.title == "Write the report"
    assert shown.switched_from.ended_at == START + timedelta(minutes=47, microseconds=123_456)
    assert shown.previous.kind is EntryKind.END and shown.previous.logged_at == shown.entry.logged_at
    assert after.task.title == "Write the report" and after.task.running

    path = tmp_path / "journal.db"
    assert rows(path, "SELECT title, ended_at FROM tasks") == [("Write the report", None)]
    assert rows(path, "SELECT kind FROM entries ORDER BY id") == [("start",)]


def test_days_streaks_and_a_comeback(tmp_path):
    async def steps(use_cases, clock):
        await use_cases.set_timezone.execute(SetTimezoneRequest(user_id=MEMBER_ID, timezone="New York"))  # 04:00 there
        early = await use_cases.start_task.execute(start_request("A long project"))
        for _ in range(2):
            clock.advance(days=1)
            await use_cases.log_entry.execute(log_request())
        clock.advance(days=2)  # a rest day: the streak survives
        await use_cases.log_entry.execute(log_request())
        on_streak = await use_cases.get_progress.execute(GetProgressRequest(user_id=MEMBER_ID))

        clock.advance(days=5)
        back = await use_cases.log_entry.execute(log_request())
        back_receipt = await use_cases.get_entry_receipt.execute(GetEntryReceiptRequest(user_id=MEMBER_ID, entry_id=back))
        early_receipt = await use_cases.get_entry_receipt.execute(GetEntryReceiptRequest(user_id=MEMBER_ID, entry_id=early))
        return on_streak, back_receipt, early_receipt

    on_streak, back_receipt, early_receipt = scenario(tmp_path, steps)
    assert on_streak.progress.streak.current == 4
    assert Achievement.STREAK_3 in [badge.achievement for badge in on_streak.unlocked]
    assert early_receipt.entry.local_day == (START - timedelta(hours=5)).date()
    assert early_receipt.entry.utc_offset_minutes == -300
    assert Achievement.EARLY_BIRD in early_receipt.unlocked
    assert Bonus.COMEBACK in back_receipt.entry.bonuses
    assert Achievement.COMEBACK in back_receipt.unlocked
    assert back_receipt.progress.streak.current == 1
    assert back_receipt.progress.streak.best == 4


def test_nudges_snooze_and_erase(tmp_path):
    async def steps(use_cases, clock):
        await use_cases.set_nudges.execute(
            SetNudgesRequest(user_id=MEMBER_ID, channel_id=CHANNEL_ID, interval_minutes=60, start_hour=9, end_hour=18)
        )
        clock.advance(minutes=60)
        first = await use_cases.list_due_nudges.execute(ListDueNudgesRequest())
        await use_cases.record_nudge_sent.execute(RecordNudgeSentRequest(user_id=MEMBER_ID))
        clock.advance(minutes=60)
        backed_off = await use_cases.list_due_nudges.execute(ListDueNudgesRequest())
        await use_cases.snooze_nudges.execute(SnoozeNudgesRequest(user_id=MEMBER_ID, minutes=240))
        snoozed = await use_cases.get_settings.execute(GetSettingsRequest(user_id=MEMBER_ID))
        await use_cases.start_task.execute(start_request())
        await use_cases.log_entry.execute(log_request())
        await use_cases.erase_journal.execute(EraseJournalRequest(user_id=MEMBER_ID))
        clock.advance(minutes=300)
        after = (
            await use_cases.get_settings.execute(GetSettingsRequest(user_id=MEMBER_ID)),
            await use_cases.get_progress.execute(GetProgressRequest(user_id=MEMBER_ID)),
            await use_cases.list_due_nudges.execute(ListDueNudgesRequest()),
        )
        return first, backed_off, snoozed, after

    first, backed_off, snoozed, (settings, progress, due) = scenario(tmp_path, steps)
    assert first == [DueNudge(user_id=MEMBER_ID, channel_id=CHANNEL_ID)]
    assert backed_off == []
    assert snoozed.snoozed_until == START + timedelta(minutes=120 + 240)
    assert not settings.nudges.enabled and settings.timezone is None
    assert progress.entries == 0 and progress.unlocked == ()
    assert rows(tmp_path / "journal.db", "SELECT COUNT(*) FROM tasks") == [(0,)]
    assert due == []
