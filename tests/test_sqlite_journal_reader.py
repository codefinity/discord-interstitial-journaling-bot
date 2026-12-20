"""The read side (plain SQL) against tables that the write side (SQLAlchemy) created and filled.

This also checks that the read side's SQL still matches the schema in
adapters/driven/sqlalchemy/models.py.
"""

import sqlite3
from datetime import UTC, date, timedelta

import pytest

from bot.core.domain.achievements import Achievement
from bot.core.domain.entry import EntryKind, Mood
from bot.core.domain.nudges import NUDGES_OFF, NudgeSettings
from bot.core.domain.rewards import Bonus
from bot.core.domain.task import NewTask
from bot.core.ports.driving.queries.journaling import EntryView
from tests.database import (
    CHANNEL_ID,
    MEMBER_ID,
    MORNING,
    OTHER_CHANNEL_ID,
    OTHER_MEMBER_ID,
    new_entry,
    with_adapters,
)

TODAY = MORNING.date()


@pytest.fixture
def path(tmp_path):
    return tmp_path / "journal.db"


async def journal(a, *entries):
    """Write the entries through the write side and return their IDs."""
    for entry in entries:
        await a.profiles.get_or_create(entry.user_id)
    return [await a.add_entry(entry) for entry in entries]


def test_the_read_side_cannot_write(path):
    async def steps(a):
        await journal(a, new_entry())
        with pytest.raises(sqlite3.OperationalError):
            await a.reader._db.execute("DELETE FROM entries")
        return await a.reader.all_entries(MEMBER_ID)

    assert len(with_adapters(path, steps)) == 1


def test_an_entry_reads_back_as_written(path):
    async def steps(a):
        [entry_id] = await journal(
            a,
            new_entry(
                next_step="email Sam",
                mood=Mood.LOW,
                day=date(2026, 12, 18),
                offset_minutes=-600,
                xp=28,
                bonuses=(Bonus.NEXT_STEP, Bonus.FIRST_TODAY),
            ),
        )
        return entry_id, await a.running_task_id(), await a.reader.entry(user_id=MEMBER_ID, entry_id=entry_id)

    entry_id, task_id, view = with_adapters(path, steps)
    assert view == EntryView(
        entry_id=entry_id,
        channel_id=CHANNEL_ID,
        kind=EntryKind.NOTE,
        text="Finished the report",
        next_step="email Sam",
        mood=Mood.LOW,
        logged_at=MORNING,
        local_day=date(2026, 12, 18),
        utc_offset_minutes=-600,
        xp=28,
        bonuses=(Bonus.NEXT_STEP, Bonus.FIRST_TODAY),
        task_id=task_id,
        task_title="Write the report",
    )
    assert view.logged_at.tzinfo is UTC
    assert view.local_logged_at.strftime("%Y-%m-%d %H:%M") == "2026-12-18 23:00"


def test_an_entry_is_read_only_by_its_owner(path):
    async def steps(a):
        [entry_id] = await journal(a, new_entry())
        return await a.reader.entry(user_id=OTHER_MEMBER_ID, entry_id=entry_id), await a.reader.entry(user_id=MEMBER_ID, entry_id=999)

    assert with_adapters(path, steps) == (None, None)


def test_entries_in_order_before_latest_and_between_days(path):
    async def steps(a):
        ids = await journal(
            a,
            new_entry(at=MORNING - timedelta(days=2)),
            new_entry(user_id=OTHER_MEMBER_ID, at=MORNING - timedelta(days=1)),
            new_entry(kind=EntryKind.BREAK, text=None, at=MORNING - timedelta(days=1), channel_id=OTHER_CHANNEL_ID),
            new_entry(kind=EntryKind.DRIFT, text=None),
        )
        reader = a.reader
        return (
            ids,
            await reader.all_entries(MEMBER_ID),
            await reader.latest_entry(MEMBER_ID),
            await reader.latest_entry(42),
            await reader.entry_before(user_id=MEMBER_ID, entry_id=ids[3]),
            await reader.entry_before(user_id=MEMBER_ID, entry_id=ids[0]),
            await reader.entries_between(MEMBER_ID, TODAY - timedelta(days=1), TODAY),
            await reader.entries_between(MEMBER_ID, TODAY - timedelta(days=2), TODAY - timedelta(days=2)),
        )

    ids, everything, latest, nobody, before, first, recent, one_day = with_adapters(path, steps)
    mine = [ids[0], ids[2], ids[3]]
    assert [entry.entry_id for entry in everything] == mine
    assert latest.entry_id == ids[3] and nobody is None
    assert before.entry_id == ids[2]  # the other member's entry in between isn't theirs
    assert before.channel_id == OTHER_CHANNEL_ID
    assert first is None
    assert [entry.entry_id for entry in recent] == [ids[2], ids[3]]
    assert [entry.entry_id for entry in one_day] == [ids[0]]


def test_badges_read_back_even_after_their_entry_is_gone(path):
    async def steps(a):
        [entry_id] = await journal(a, new_entry())
        await a.achievements.unlock(user_id=MEMBER_ID, achievement=Achievement.FIRST_ENTRY, entry_id=entry_id, xp=25, at=MORNING)
        await a.achievements.unlock(
            user_id=MEMBER_ID, achievement=Achievement.STREAK_3, entry_id=None, xp=30, at=MORNING + timedelta(days=2)
        )
        before = await a.reader.achievements(MEMBER_ID)
        await a.entries.delete(entry_id)
        return entry_id, before, await a.reader.achievements(MEMBER_ID)

    entry_id, before, after = with_adapters(path, steps)
    assert [(record.achievement, record.entry_id, record.xp) for record in before] == [
        (Achievement.FIRST_ENTRY, entry_id, 25),
        (Achievement.STREAK_3, None, 30),
    ]
    assert before[0].unlocked_at == MORNING and before[0].unlocked_at.tzinfo is UTC
    assert [record.entry_id for record in after] == [None, None]


def test_totals_add_entry_xp_and_badge_xp(path):
    async def steps(a):
        await journal(
            a,
            new_entry(at=MORNING - timedelta(days=3), next_step="step", xp=20),
            new_entry(kind=EntryKind.DRIFT, text=None, xp=6),
            new_entry(kind=EntryKind.BREAK, text=None, xp=4),
            new_entry(user_id=OTHER_MEMBER_ID, xp=100),
        )
        await a.achievements.unlock(user_id=MEMBER_ID, achievement=Achievement.FIRST_ENTRY, entry_id=None, xp=25, at=MORNING)
        return await a.reader.totals(MEMBER_ID, today=TODAY), await a.reader.totals(42, today=TODAY)

    totals, nobody = with_adapters(path, steps)
    assert (totals.entries, totals.xp, totals.next_steps, totals.drifts, totals.breaks) == (3, 20 + 6 + 4 + 25, 1, 1, 1)
    assert totals.active_days == (TODAY - timedelta(days=3), TODAY)
    assert totals.entries_today == 2
    assert (nobody.entries, nobody.xp, nobody.active_days, nobody.entries_today) == (0, 0, (), 0)


def test_a_profile_reads_back_with_its_settings(path):
    async def steps(a):
        before = await a.reader.profile(MEMBER_ID)
        await a.profiles.get_or_create(MEMBER_ID)
        fresh = await a.reader.profile(MEMBER_ID)
        await a.profiles.save_timezone(MEMBER_ID, "UTC+05:30")
        await a.profiles.save_nudges(MEMBER_ID, NudgeSettings(45, 22, 2), channel_id=CHANNEL_ID, now=MORNING)
        await a.profiles.snooze(MEMBER_ID, until=MORNING + timedelta(hours=1))
        await a.profiles.record_nudge(MEMBER_ID, at=MORNING + timedelta(minutes=45))
        return before, fresh, await a.reader.profile(MEMBER_ID)

    before, fresh, profile = with_adapters(path, steps)
    assert before is None
    assert (fresh.timezone, fresh.nudges, fresh.nudge_channel_id, fresh.ignored_nudges) == (None, NUDGES_OFF, None, 0)
    assert profile.timezone == "UTC+05:30"
    assert (profile.nudges, profile.nudge_channel_id) == (NudgeSettings(45, 22, 2), CHANNEL_ID)
    assert profile.snoozed_until == MORNING + timedelta(hours=1)
    assert profile.last_nudged_at == MORNING + timedelta(minutes=45)
    assert profile.last_nudged_at.tzinfo is UTC
    assert profile.ignored_nudges == 1


def test_nudge_candidates_are_members_with_nudges_on_and_their_last_entry(path):
    async def steps(a):
        await a.profiles.save_nudges(MEMBER_ID, NudgeSettings(60), channel_id=CHANNEL_ID, now=MORNING)
        await a.profiles.save_nudges(OTHER_MEMBER_ID, NudgeSettings(30), channel_id=OTHER_CHANNEL_ID, now=MORNING)
        await a.profiles.get_or_create(7)  # nudges off
        await journal(a, new_entry(at=MORNING - timedelta(hours=2)), new_entry(at=MORNING - timedelta(hours=1)))
        return await a.reader.nudge_candidates()

    candidates = with_adapters(path, steps)
    assert [(c.user_id, c.profile.nudge_channel_id, c.last_entry_at) for c in candidates] == [
        (MEMBER_ID, CHANNEL_ID, MORNING - timedelta(hours=1)),
        (OTHER_MEMBER_ID, OTHER_CHANNEL_ID, None),
    ]


def test_recent_task_titles_are_each_name_once_newest_first(path):
    async def steps(a):
        async def task(title, minutes, *, user_id=MEMBER_ID, ended=True):
            at = MORNING + timedelta(minutes=minutes)
            await a.profiles.get_or_create(user_id)
            started = NewTask(user_id=user_id, guild_id=1, channel_id=CHANNEL_ID, title=title, started_at=at)
            await a.tasks.start(started, new_entry(user_id=user_id, kind=EntryKind.START, text=None, at=at))
            if ended:
                running = await a.tasks.running(user_id)
                end = new_entry(user_id=user_id, kind=EntryKind.END, text=None, at=at + timedelta(minutes=5))
                await a.tasks.end(running.task_id, end)

        await task("Inbox zero", 0)
        await task("Write the report", 10)
        await task("Inbox zero", 20)  # again: once, as its latest
        await task("Call Sam", 30, ended=False)  # running: still a recent task
        await task("Someone else's", 40, user_id=OTHER_MEMBER_ID)
        return (
            await a.reader.recent_task_titles(MEMBER_ID, limit=20),
            await a.reader.recent_task_titles(MEMBER_ID, limit=2),
            await a.reader.recent_task_titles(12345, limit=20),
        )

    everything, two, nobody = with_adapters(path, steps)
    assert everything == ["Call Sam", "Inbox zero", "Write the report"]
    assert two == ["Call Sam", "Inbox zero"]
    assert nobody == []


def test_the_reader_sees_what_is_written_after_it_opened(path):
    async def steps(a):
        assert await a.reader.latest_entry(MEMBER_ID) is None
        await journal(a, new_entry())
        return await a.reader.latest_entry(MEMBER_ID)

    assert with_adapters(path, steps) is not None
