"""The demo seed script: a week of entries in a dev database, logged as the bot would log them."""

import asyncio
from datetime import UTC, datetime

import pytest

from bot.core.domain.achievements import Achievement
from bot.core.domain.entry import EntryKind
from bot.core.ports.driving.queries.review import GetProgressRequest, GetWeekRequest
from main import build_use_cases
from scripts.seed_demo import DEMO_WEEK, main, seed
from tests.database import rows, with_adapters
from tests.fakes import CHANNEL_ID, JOURNAL_CHANNEL_IDS, MEMBER_ID, FakeChatPlatform, FakeClock

NOW = datetime(2026, 12, 19, 18, 0, tzinfo=UTC)


def seeded_progress_and_week(path):
    async def steps(a):
        use_cases = build_use_cases(
            platform=FakeChatPlatform(),
            entries=a.entries,
            profiles=a.profiles,
            achievements=a.achievements,
            tasks=a.tasks,
            pomodoros=a.pomodoros,
            reader=a.reader,
            clock=FakeClock(NOW),
            journal_channel_ids=JOURNAL_CHANNEL_IDS,
        )
        progress = await use_cases.get_progress.execute(GetProgressRequest(MEMBER_ID))
        week = await use_cases.get_week.execute(GetWeekRequest(MEMBER_ID))
        return progress, week

    return with_adapters(path, steps)


def test_seeds_a_week_with_a_forgiven_rest_day(tmp_path):
    path = tmp_path / "journal-dev.db"
    added = asyncio.run(seed(path, user_id=MEMBER_ID, channel_id=CHANNEL_ID, now=NOW))

    assert added == sum(len(day) for _, day in DEMO_WEEK)
    progress, week = seeded_progress_and_week(path)
    assert progress.entries == added
    assert progress.progress.streak.current == 6  # one rest day doesn't break it
    unlocked = {badge.achievement for badge in progress.unlocked}
    assert {Achievement.FIRST_ENTRY, Achievement.FIRST_WRAP, Achievement.STREAK_3, Achievement.ENTRIES_10} <= unlocked
    assert [day.entries for day in week.days] == [len(day) for _, day in DEMO_WEEK[:3]] + [0] + [len(day) for _, day in DEMO_WEEK[3:]]
    assert week.drifts == sum(1 for _, day in DEMO_WEEK for entry in day if entry[1] is EntryKind.DRIFT)


def test_todays_entries_stop_at_now(tmp_path):
    early = datetime(2026, 12, 19, 9, 30, tzinfo=UTC)
    added = asyncio.run(seed(tmp_path / "journal-dev.db", user_id=MEMBER_ID, channel_id=CHANNEL_ID, now=early))
    later_today = [entry for days_ago, day in DEMO_WEEK if days_ago == 0 for entry in day if entry[0] > "09:30"]
    assert later_today
    assert added == sum(len(day) for _, day in DEMO_WEEK) - len(later_today)


def test_every_log_is_in_a_task_and_todays_task_still_runs(tmp_path):
    path = tmp_path / "journal-dev.db"
    asyncio.run(seed(path, user_id=MEMBER_ID, channel_id=CHANNEL_ID, now=NOW))
    starts = sum(1 for _, day in DEMO_WEEK for entry in day if entry[1] is EntryKind.START)
    assert rows(path, "SELECT COUNT(*) FROM tasks") == [(starts,)]
    assert rows(path, "SELECT title FROM tasks WHERE ended_at IS NULL") == [("Prepare the demo",)]
    assert rows(path, "SELECT COUNT(*) FROM entries WHERE task_id IS NULL AND kind NOT IN ('wrap', 'reflect')") == [(0,)]


def test_times_are_on_the_members_clock(tmp_path):
    path = tmp_path / "journal-dev.db"
    asyncio.run(seed(path, user_id=MEMBER_ID, channel_id=CHANNEL_ID, timezone="Kolkata", now=NOW))
    _, week = seeded_progress_and_week(path)
    assert week.busiest_hour in (9, 10)  # local mornings, not UTC ones


def test_refuses_a_member_with_entries(tmp_path):
    path = tmp_path / "journal-dev.db"
    asyncio.run(seed(path, user_id=MEMBER_ID, channel_id=CHANNEL_ID, now=NOW))
    with pytest.raises(SystemExit, match="already has entries"):
        asyncio.run(seed(path, user_id=MEMBER_ID, channel_id=CHANNEL_ID, now=NOW))


def test_needs_a_profile():
    with pytest.raises(SystemExit):
        main(["--user", "1"])
