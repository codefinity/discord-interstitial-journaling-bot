"""Looking back: progress and badges, the weekly review, and the export."""

import asyncio
from datetime import date, timedelta

import pytest

from bot.core.domain.achievements import Achievement
from bot.core.domain.entry import EntryKind, Mood
from bot.core.ports.driving.commands.journaling import LogEntryRequest
from bot.core.ports.driving.commands.settings import SetTimezoneRequest
from bot.core.ports.driving.queries.review import ExportJournalRequest, GetProgressRequest, GetWeekRequest
from tests.fakes import CHANNEL_ID, MEMBER_ID, OTHER_MEMBER_ID, START, put_entry

# Moments, breaks and drifts are logged in a running task.
pytestmark = pytest.mark.usefixtures("on_task")

TODAY = START.date()


def progress(use_cases, user_id=MEMBER_ID):
    return asyncio.run(use_cases.get_progress.execute(GetProgressRequest(user_id=user_id)))


def week(use_cases):
    return asyncio.run(use_cases.get_week.execute(GetWeekRequest(user_id=MEMBER_ID)))


def test_a_new_member_has_everything_ahead(use_cases):
    card = progress(use_cases)
    assert (card.entries, card.active_days, card.first_day, card.unlocked) == (0, 0, None, ())
    assert card.progress.level.number == 1
    assert card.progress.streak.current == 0
    assert card.goals[0].achievement is Achievement.FIRST_ENTRY


def test_progress_counts_the_journey_and_points_to_the_nearest_badges(use_cases, store):
    for days_ago in (3, 1, 0):  # one rest day: the streak goes on
        put_entry(store, at=START - timedelta(days=days_ago), next_step="tiny step")
    asyncio.run(use_cases.log_entry.execute(LogEntryRequest(user_id=MEMBER_ID, channel_id=CHANNEL_ID, kind=EntryKind.DRIFT)))

    card = progress(use_cases)
    assert (card.entries, card.next_steps, card.drifts, card.active_days) == (4, 3, 1, 3)
    assert card.first_day == TODAY - timedelta(days=3)
    assert card.progress.streak.current == 3
    unlocked = [badge.achievement for badge in card.unlocked]
    assert Achievement.FIRST_ENTRY in unlocked and Achievement.STREAK_3 in unlocked
    assert all(goal.achievement not in unlocked for goal in card.goals)
    assert 0 < len(card.goals) <= 3


def test_progress_is_personal(use_cases, store):
    put_entry(store, user_id=OTHER_MEMBER_ID)
    assert progress(use_cases).entries == 0
    assert progress(use_cases, OTHER_MEMBER_ID).entries == 1


def test_the_week_covers_the_last_seven_days(use_cases, store):
    put_entry(store, at=START - timedelta(days=7))  # eight days ago: not this week
    put_entry(store, at=START - timedelta(days=6), mood=Mood.LOW)
    put_entry(store, at=START - timedelta(days=6, hours=-1), mood=Mood.GREAT)
    put_entry(store, at=START, kind=EntryKind.DRIFT, text=None)
    put_entry(store, at=START + timedelta(minutes=20), kind=EntryKind.BREAK, text=None, next_step="stretch")

    shown = week(use_cases)
    assert [summary.day for summary in shown.days] == [TODAY - timedelta(days=6 - n) for n in range(7)]
    assert (shown.entries, shown.drifts, shown.breaks, shown.next_steps) == (4, 1, 1, 1)
    assert shown.days[0].entries == 2
    assert shown.days[0].average_mood == 3.5  # low (2) and great (5)
    assert shown.days[-1].average_mood is None
    assert (shown.days[-1].drifts, shown.days[-1].breaks) == (1, 1)


def test_the_week_notices_when_you_log_and_how_long_you_go_between_switches(use_cases, store):
    for minutes in (0, 30, 50, 110):  # gaps of 30, 20 and 60 minutes: typically 30
        put_entry(store, at=START + timedelta(minutes=minutes))
    put_entry(store, at=START - timedelta(days=1, hours=-5))  # yesterday 14:00: the night isn't a gap

    shown = week(use_cases)
    assert shown.busiest_hour == 9
    assert shown.typical_gap_minutes == 30


def test_the_week_reads_hours_on_the_members_clock(use_cases, store):
    asyncio.run(use_cases.set_timezone.execute(SetTimezoneRequest(user_id=MEMBER_ID, timezone="Asia/Kolkata")))
    put_entry(store, at=START, day=TODAY, offset_minutes=330)  # 09:00 UTC is 14:30 in India
    assert week(use_cases).busiest_hour == 14


def test_an_empty_week_has_no_patterns_yet(use_cases):
    shown = week(use_cases)
    assert (shown.entries, shown.busiest_hour, shown.typical_gap_minutes) == (0, None, None)


def test_the_export_holds_every_entry_in_order(use_cases, store):
    first = put_entry(store, at=START - timedelta(days=40))
    second = put_entry(store, at=START)
    put_entry(store, user_id=OTHER_MEMBER_ID)
    asyncio.run(use_cases.set_timezone.execute(SetTimezoneRequest(user_id=MEMBER_ID, timezone="Berlin")))

    export = asyncio.run(use_cases.export_journal.execute(ExportJournalRequest(user_id=MEMBER_ID)))
    assert export.timezone == "Europe/Berlin"
    assert [entry.entry_id for entry in export.entries] == [first, second]
    assert export.entries[0].local_day == date(2026, 11, 9)
