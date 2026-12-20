"""Reads the journal with plain SQL (read side; driven adapter for the JournalReader port).

The queries read the tables the write side defines in
adapters/driven/sqlalchemy/models.py, and build read models straight from the
rows. The connection is opened with PRAGMA query_only, so SQLite itself refuses
any write that slips in here.

SQLAlchemy keeps times as text in UTC, such as '2026-12-20 09:30:00.000000',
and days as '2026-12-20'; both compare correctly as text.
"""

from datetime import UTC, date, datetime
from pathlib import Path
from typing import Self

import aiosqlite

from bot.core.domain.achievements import Achievement
from bot.core.domain.entry import EntryKind, Mood
from bot.core.domain.nudges import NudgeSettings
from bot.core.domain.rewards import Bonus
from bot.core.ports.driven.journal_reader import (
    AchievementRecord,
    JournalReader,
    JournalTotals,
    NudgeCandidate,
    ProfileRecord,
)
from bot.core.ports.driving.queries.journaling import EntryView

# Column order matches EntryView's fields; _to_entry relies on it.
_ENTRY_SQL = """
SELECT
    e.id, e.channel_id, e.kind, e.text, e.next_step, e.mood,
    e.logged_at, e.local_day, e.utc_offset_minutes, e.xp, e.bonuses
FROM entries AS e
"""
_ONE_SQL = _ENTRY_SQL + "WHERE e.id = :entry_id AND e.user_id = :user_id"
_BEFORE_SQL = _ENTRY_SQL + "WHERE e.user_id = :user_id AND e.id < :entry_id\nORDER BY e.id DESC\nLIMIT 1"
_LATEST_SQL = _ENTRY_SQL + "WHERE e.user_id = :user_id\nORDER BY e.id DESC\nLIMIT 1"
_BETWEEN_SQL = (
    _ENTRY_SQL + "WHERE e.user_id = :user_id AND e.local_day BETWEEN :first_day AND :last_day\nORDER BY e.id"
)
_ALL_SQL = _ENTRY_SQL + "WHERE e.user_id = :user_id\nORDER BY e.id"

_ACHIEVEMENTS_SQL = """
SELECT a.code, a.unlocked_at, a.entry_id, a.xp
FROM achievements AS a
WHERE a.user_id = :user_id
ORDER BY a.unlocked_at, a.entry_id, a.code
"""

_TOTALS_SQL = """
SELECT
    COUNT(*),
    COALESCE(SUM(e.xp), 0)
        + (SELECT COALESCE(SUM(a.xp), 0) FROM achievements AS a WHERE a.user_id = :user_id),
    COUNT(e.next_step),
    COALESCE(SUM(e.kind = 'drift'), 0),
    COALESCE(SUM(e.kind = 'break'), 0),
    COALESCE(SUM(e.local_day = :today), 0)
FROM entries AS e
WHERE e.user_id = :user_id
"""

_ACTIVE_DAYS_SQL = """
SELECT DISTINCT e.local_day
FROM entries AS e
WHERE e.user_id = :user_id
ORDER BY e.local_day
"""

# Column order matches ProfileRecord's; _to_profile relies on it.
_PROFILE_COLUMNS = """
    p.timezone, p.nudge_interval_minutes, p.nudge_start_hour, p.nudge_end_hour,
    p.nudge_channel_id, p.last_nudged_at, p.snoozed_until, p.ignored_nudges
"""
_PROFILE_SQL = f"SELECT {_PROFILE_COLUMNS} FROM profiles AS p WHERE p.user_id = :user_id"
_NUDGE_CANDIDATES_SQL = f"""
SELECT
    p.user_id,
    {_PROFILE_COLUMNS},
    (SELECT MAX(e.logged_at) FROM entries AS e WHERE e.user_id = p.user_id) AS last_entry_at
FROM profiles AS p
WHERE p.nudge_interval_minutes IS NOT NULL
ORDER BY p.user_id
"""

_KNOWN_ACHIEVEMENTS = {achievement.value for achievement in Achievement}
_KNOWN_BONUSES = {bonus.value for bonus in Bonus}


class SqliteJournalReader(JournalReader):
    def __init__(self, connection: aiosqlite.Connection) -> None:
        self._db = connection

    @classmethod
    async def open(cls, path: Path | str) -> Self:
        """Open the database file for reading. The write side must have created its tables first."""
        connection = await aiosqlite.connect(path)
        try:
            await connection.execute("PRAGMA query_only = ON")
        except BaseException:
            await connection.close()
            raise
        return cls(connection)

    async def close(self) -> None:
        await self._db.close()

    async def entry(self, *, user_id: int, entry_id: int) -> EntryView | None:
        return await self._one_entry(_ONE_SQL, {"user_id": user_id, "entry_id": entry_id})

    async def entry_before(self, *, user_id: int, entry_id: int) -> EntryView | None:
        return await self._one_entry(_BEFORE_SQL, {"user_id": user_id, "entry_id": entry_id})

    async def latest_entry(self, user_id: int) -> EntryView | None:
        return await self._one_entry(_LATEST_SQL, {"user_id": user_id})

    async def entries_between(self, user_id: int, first_day: date, last_day: date) -> list[EntryView]:
        parameters = {"user_id": user_id, "first_day": first_day.isoformat(), "last_day": last_day.isoformat()}
        return await self._entries(_BETWEEN_SQL, parameters)

    async def all_entries(self, user_id: int) -> list[EntryView]:
        return await self._entries(_ALL_SQL, {"user_id": user_id})

    async def achievements(self, user_id: int) -> list[AchievementRecord]:
        async with self._db.execute(_ACHIEVEMENTS_SQL, {"user_id": user_id}) as cursor:
            rows = await cursor.fetchall()
        return [
            AchievementRecord(
                achievement=Achievement(code), unlocked_at=_utc(unlocked_at), entry_id=entry_id, xp=xp
            )
            for code, unlocked_at, entry_id, xp in rows
            if code in _KNOWN_ACHIEVEMENTS
        ]

    async def totals(self, user_id: int, *, today: date) -> JournalTotals:
        parameters = {"user_id": user_id, "today": today.isoformat()}
        async with self._db.execute(_TOTALS_SQL, parameters) as cursor:
            entries, xp, next_steps, drifts, breaks, entries_today = await cursor.fetchone()
        async with self._db.execute(_ACTIVE_DAYS_SQL, {"user_id": user_id}) as cursor:
            active_days = tuple(date.fromisoformat(day) for (day,) in await cursor.fetchall())
        return JournalTotals(
            entries=entries,
            xp=xp,
            next_steps=next_steps,
            drifts=drifts,
            breaks=breaks,
            active_days=active_days,
            entries_today=entries_today,
        )

    async def profile(self, user_id: int) -> ProfileRecord | None:
        async with self._db.execute(_PROFILE_SQL, {"user_id": user_id}) as cursor:
            row = await cursor.fetchone()
        return _to_profile(row) if row is not None else None

    async def nudge_candidates(self) -> list[NudgeCandidate]:
        async with self._db.execute(_NUDGE_CANDIDATES_SQL) as cursor:
            rows = await cursor.fetchall()
        return [
            NudgeCandidate(
                user_id=row[0],
                profile=_to_profile(row[1:-1]),
                last_entry_at=_utc(row[-1]) if row[-1] is not None else None,
            )
            for row in rows
        ]

    async def _one_entry(self, sql: str, parameters: dict) -> EntryView | None:
        async with self._db.execute(sql, parameters) as cursor:
            row = await cursor.fetchone()
        return _to_entry(row) if row is not None else None

    async def _entries(self, sql: str, parameters: dict) -> list[EntryView]:
        async with self._db.execute(sql, parameters) as cursor:
            rows = await cursor.fetchall()
        return [_to_entry(row) for row in rows]


def _to_entry(row: aiosqlite.Row | tuple) -> EntryView:
    (
        entry_id,
        channel_id,
        kind,
        text,
        next_step,
        mood,
        logged_at,
        local_day,
        utc_offset_minutes,
        xp,
        bonuses,
    ) = row
    return EntryView(
        entry_id=entry_id,
        channel_id=channel_id,
        kind=EntryKind(kind),
        text=text,
        next_step=next_step,
        mood=Mood(mood) if mood is not None else None,
        logged_at=_utc(logged_at),
        local_day=date.fromisoformat(local_day),
        utc_offset_minutes=utc_offset_minutes,
        xp=xp,
        bonuses=tuple(Bonus(code) for code in (bonuses or "").split(",") if code in _KNOWN_BONUSES),
    )


def _to_profile(row: aiosqlite.Row | tuple) -> ProfileRecord:
    (
        timezone,
        interval_minutes,
        start_hour,
        end_hour,
        nudge_channel_id,
        last_nudged_at,
        snoozed_until,
        ignored_nudges,
    ) = row
    return ProfileRecord(
        timezone=timezone,
        nudges=NudgeSettings(interval_minutes=interval_minutes, start_hour=start_hour, end_hour=end_hour),
        nudge_channel_id=nudge_channel_id,
        last_nudged_at=_utc(last_nudged_at) if last_nudged_at is not None else None,
        snoozed_until=_utc(snoozed_until) if snoozed_until is not None else None,
        ignored_nudges=ignored_nudges,
    )


def _utc(text: str) -> datetime:
    """A time as the write side keeps it, as an aware datetime in UTC."""
    return datetime.fromisoformat(text).replace(tzinfo=UTC)
