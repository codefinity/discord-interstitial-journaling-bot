"""The write side (SQLAlchemy) against a real SQLite file."""

import asyncio
import sqlite3
from datetime import UTC, date, timedelta

import pytest
from sqlalchemy.exc import IntegrityError

from bot.adapters.driven.sqlalchemy.database import Database, OutdatedDatabase
from bot.core.domain.achievements import Achievement
from bot.core.domain.entry import EntryKind, Mood
from bot.core.domain.nudges import NUDGES_OFF, NudgeSettings
from bot.core.domain.rewards import Bonus
from tests.database import (
    CHANNEL_ID,
    MEMBER_ID,
    MORNING,
    OTHER_MEMBER_ID,
    new_entry,
    rows,
    with_adapters,
)


@pytest.fixture
def path(tmp_path):
    return tmp_path / "journal.db"


def test_opening_creates_the_tables_in_wal_mode_with_foreign_keys(path):
    async def steps(a):
        async with a.database.engine.connect() as connection:
            foreign_keys = (await connection.exec_driver_sql("PRAGMA foreign_keys")).scalar()
        return foreign_keys

    assert with_adapters(path, steps) == 1
    tables = {name for (name,) in rows(path, "SELECT name FROM sqlite_master WHERE type = 'table'")}
    assert {"profiles", "entries", "achievements"} <= tables
    assert rows(path, "PRAGMA journal_mode") == [("wal",)]


def test_opening_again_keeps_everything(path):
    async def write(a):
        await a.profiles.get_or_create(MEMBER_ID)
        return await a.add_entry(new_entry())

    async def read(a):
        return await a.entries.get(entry_id)

    entry_id = with_adapters(path, write)
    assert with_adapters(path, read).entry_id == entry_id


def test_a_database_from_before_tasks_is_refused_and_left_as_it_was(path):
    # An entries table as the bot made it before tasks: no task_id.
    with sqlite3.connect(path) as connection:
        connection.execute("CREATE TABLE entries (id INTEGER PRIMARY KEY, user_id BIGINT NOT NULL, text TEXT)")
        connection.execute("INSERT INTO entries (user_id, text) VALUES (1, 'kept')")
    connection.close()

    with pytest.raises(OutdatedDatabase) as raised:
        asyncio.run(Database.open(path))
    assert "entries.task_id" in raised.value.missing
    assert "older version of the bot" in str(raised.value) and "entries.task_id" in str(raised.value)
    with sqlite3.connect(path) as connection:
        assert connection.execute("SELECT text FROM entries").fetchall() == [("kept",)]
        tables = connection.execute("SELECT name FROM sqlite_master WHERE type = 'table'").fetchall()
        assert tables == [("entries",)]  # nothing added to a database it refuses
    connection.close()


def test_an_entry_comes_back_as_it_went_in(path):
    async def steps(a):
        await a.profiles.get_or_create(MEMBER_ID)
        entry_id = await a.add_entry(
            new_entry(
                text="Wrote the intro\nand the outline",
                next_step="email Sam",
                mood=Mood.GREAT,
                day=date(2026, 12, 18),
                offset_minutes=-600,
                xp=28,
                bonuses=(Bonus.NEXT_STEP, Bonus.FEELING, Bonus.FIRST_TODAY),
            )
        )
        return entry_id, await a.entries.get(entry_id)

    entry_id, entry = with_adapters(path, steps)
    assert (entry.entry_id, entry.user_id, entry.kind) == (entry_id, MEMBER_ID, EntryKind.NOTE)
    assert (entry.text, entry.next_step, entry.mood) == ("Wrote the intro\nand the outline", "email Sam", Mood.GREAT)
    assert entry.logged_at == MORNING and entry.logged_at.tzinfo is UTC
    assert entry.local_day == date(2026, 12, 18)
    assert rows(path, "SELECT guild_id, channel_id, utc_offset_minutes, xp, bonuses FROM entries") == [
        (1234567890123456789, CHANNEL_ID, -600, 28, "next_step,feeling,first_today")
    ]


def test_an_entry_needs_a_profile(path):
    async def steps(a):
        await a.entries.add(new_entry(kind=EntryKind.WRAP))  # outside a task, which would need a profile too

    with pytest.raises(IntegrityError):
        with_adapters(path, steps)


def test_latest_is_the_members_newest_entry(path):
    async def steps(a):
        await a.profiles.get_or_create(MEMBER_ID)
        await a.profiles.get_or_create(OTHER_MEMBER_ID)
        await a.add_entry(new_entry())
        newest = await a.add_entry(new_entry(kind=EntryKind.BREAK, text=None, at=MORNING + timedelta(minutes=5)))
        await a.add_entry(new_entry(user_id=OTHER_MEMBER_ID, at=MORNING + timedelta(minutes=9)))
        return newest, await a.entries.latest(MEMBER_ID), await a.entries.latest(42)

    newest, latest, nobody = with_adapters(path, steps)
    assert latest.entry_id == newest
    assert latest.text is None
    assert nobody is None


def test_deleting_an_entry_keeps_its_badges(path):
    async def steps(a):
        await a.profiles.get_or_create(MEMBER_ID)
        entry_id = await a.add_entry(new_entry())
        await a.achievements.unlock(user_id=MEMBER_ID, achievement=Achievement.FIRST_ENTRY, entry_id=entry_id, xp=25, at=MORNING)
        return await a.entries.delete(entry_id), await a.entries.delete(entry_id), await a.achievements.unlocked(MEMBER_ID)

    first, again, unlocked = with_adapters(path, steps)
    assert (first, again) == (True, False)
    assert unlocked == {Achievement.FIRST_ENTRY}
    assert rows(path, "SELECT code, entry_id, xp FROM achievements") == [("first_entry", None, 25)]


def test_counts_cover_the_whole_journal_and_the_day(path):
    async def steps(a):
        await a.profiles.get_or_create(MEMBER_ID)
        await a.profiles.get_or_create(OTHER_MEMBER_ID)
        yesterday = MORNING - timedelta(days=1)
        await a.add_entry(new_entry(at=yesterday, next_step="step"))
        await a.add_entry(new_entry(kind=EntryKind.DRIFT, text=None))
        await a.add_entry(new_entry(kind=EntryKind.WRAP, next_step="start with the tests"))
        await a.add_entry(new_entry(kind=EntryKind.REFLECT))
        await a.add_entry(new_entry(user_id=OTHER_MEMBER_ID))
        return await a.entries.counts(MEMBER_ID, day=MORNING.date()), await a.entries.counts(42, day=MORNING.date())

    counts, nobody = with_adapters(path, steps)
    assert (counts.entries, counts.next_steps, counts.drifts, counts.wraps, counts.reflections) == (4, 2, 1, 1, 1)
    assert counts.entries_on_day == 3
    assert counts.active_days == (MORNING.date() - timedelta(days=1), MORNING.date())
    assert (nobody.entries, nobody.active_days) == (0, ())


def test_a_profile_starts_with_defaults_and_keeps_settings(path):
    later = MORNING + timedelta(hours=1)

    async def steps(a):
        fresh = await a.profiles.get_or_create(MEMBER_ID)
        again = await a.profiles.get_or_create(MEMBER_ID)
        await a.profiles.save_timezone(MEMBER_ID, "Asia/Kolkata")
        await a.profiles.save_nudges(MEMBER_ID, NudgeSettings(90, 8, 20), channel_id=CHANNEL_ID, now=MORNING)
        await a.profiles.snooze(MEMBER_ID, until=later)
        await a.profiles.record_nudge(MEMBER_ID, at=later)
        await a.profiles.record_nudge(MEMBER_ID, at=later)
        nudged = await a.profiles.get_or_create(MEMBER_ID)
        await a.profiles.reset_ignored_nudges(MEMBER_ID)
        return fresh, again, nudged, await a.profiles.get_or_create(MEMBER_ID)

    fresh, again, nudged, reset = with_adapters(path, steps)
    assert fresh == again
    assert (fresh.user_id, fresh.timezone, fresh.nudges, fresh.ignored_nudges) == (MEMBER_ID, None, NUDGES_OFF, 0)
    assert nudged.timezone == "Asia/Kolkata"
    assert (nudged.nudges, nudged.nudge_channel_id) == (NudgeSettings(90, 8, 20), CHANNEL_ID)
    assert (nudged.snoozed_until, nudged.last_nudged_at, nudged.ignored_nudges) == (later, later, 2)
    assert reset.ignored_nudges == 0


def test_saving_nudges_restarts_their_clock(path):
    async def steps(a):
        await a.profiles.save_nudges(MEMBER_ID, NudgeSettings(60), channel_id=CHANNEL_ID, now=MORNING)
        await a.profiles.snooze(MEMBER_ID, until=MORNING + timedelta(hours=2))
        await a.profiles.record_nudge(MEMBER_ID, at=MORNING)
        await a.profiles.save_nudges(MEMBER_ID, NUDGES_OFF, channel_id=None, now=MORNING + timedelta(hours=1))
        return await a.profiles.get_or_create(MEMBER_ID)

    profile = with_adapters(path, steps)
    assert (profile.nudges, profile.nudge_channel_id, profile.snoozed_until, profile.ignored_nudges) == (NUDGES_OFF, None, None, 0)
    assert profile.last_nudged_at == MORNING + timedelta(hours=1)


def test_nudges_without_a_channel_are_refused_by_the_database(path):
    with_adapters(path, lambda a: a.profiles.get_or_create(MEMBER_ID))
    with pytest.raises(sqlite3.IntegrityError):
        rows(path, "UPDATE profiles SET nudge_interval_minutes = 60, nudge_channel_id = NULL")


def test_a_badge_is_unlocked_once(path):
    async def steps(a):
        await a.profiles.get_or_create(MEMBER_ID)
        first = await a.achievements.unlock(user_id=MEMBER_ID, achievement=Achievement.STREAK_3, entry_id=None, xp=30, at=MORNING)
        again = await a.achievements.unlock(user_id=MEMBER_ID, achievement=Achievement.STREAK_3, entry_id=None, xp=30, at=MORNING)
        return first, again, await a.achievements.unlocked(MEMBER_ID), await a.achievements.unlocked(OTHER_MEMBER_ID)

    assert with_adapters(path, steps) == (True, False, {Achievement.STREAK_3}, set())


def test_erasing_takes_everything_of_the_member_and_nothing_else(path):
    async def steps(a):
        await a.profiles.save_nudges(MEMBER_ID, NudgeSettings(60), channel_id=CHANNEL_ID, now=MORNING)
        await a.profiles.get_or_create(OTHER_MEMBER_ID)
        entry_id = await a.add_entry(new_entry())
        await a.add_entry(new_entry(user_id=OTHER_MEMBER_ID))
        await a.achievements.unlock(user_id=MEMBER_ID, achievement=Achievement.FIRST_ENTRY, entry_id=entry_id, xp=25, at=MORNING)
        await a.achievements.unlock(user_id=OTHER_MEMBER_ID, achievement=Achievement.FIRST_ENTRY, entry_id=None, xp=25, at=MORNING)
        await a.profiles.erase(MEMBER_ID)
        await a.profiles.erase(42)  # nobody: nothing happens

    with_adapters(path, steps)
    assert rows(path, "SELECT user_id FROM profiles") == [(OTHER_MEMBER_ID,)]
    assert rows(path, "SELECT user_id FROM entries") == [(OTHER_MEMBER_ID,)]
    assert rows(path, "SELECT user_id FROM achievements") == [(OTHER_MEMBER_ID,)]


@pytest.mark.parametrize(
    "sql",
    [
        "INSERT INTO entries (user_id, guild_id, channel_id, kind, text, logged_at, local_day, utc_offset_minutes, xp, bonuses)"
        " VALUES (1, 1, 1, 'nap', 'x', '2026-12-19 09:00:00', '2026-12-19', 0, 1, '')",
        "INSERT INTO entries (user_id, guild_id, channel_id, kind, text, logged_at, local_day, utc_offset_minutes, xp, bonuses)"
        " VALUES (1, 1, 1, 'note', NULL, '2026-12-19 09:00:00', '2026-12-19', 0, 1, '')",
        "INSERT INTO entries (user_id, guild_id, channel_id, kind, mood, logged_at, local_day, utc_offset_minutes, xp, bonuses)"
        " VALUES (1, 1, 1, 'break', 6, '2026-12-19 09:00:00', '2026-12-19', 0, 1, '')",
        "INSERT INTO achievements (user_id, code, xp, unlocked_at) VALUES (1, 'made_up', 1, '2026-12-19 09:00:00')",
        "UPDATE profiles SET nudge_start_hour = 24",
    ],
)
def test_the_database_refuses_what_the_domain_forbids(path, sql):
    with_adapters(path, lambda a: a.profiles.get_or_create(1))
    with pytest.raises(sqlite3.IntegrityError):
        rows(path, sql)
