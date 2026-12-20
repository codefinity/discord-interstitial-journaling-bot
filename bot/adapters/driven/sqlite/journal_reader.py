"""Reads the journal with plain SQL (read side; driven adapter for the JournalReader port).

The queries read the tables the write side defines in
adapters/driven/sqlalchemy/models.py, and build read models straight from the
rows. The connection is opened with PRAGMA query_only, so SQLite itself refuses
any write that slips in here.

SQLAlchemy keeps times as text in UTC, such as '2026-12-20 09:30:00.000000',
and days as '2026-12-20'; both compare correctly as text. A pomodoro timer
that ran out is closed at its end, so it ran its full length exactly when its
closed_at equals its ends_at.
"""

from datetime import UTC, date, datetime
from pathlib import Path
from typing import Self

import aiosqlite

from bot.core.domain.achievements import Achievement
from bot.core.domain.entry import EntryKind, Mood
from bot.core.domain.nudges import NudgeSettings
from bot.core.domain.pomodoro import POMODORO_DEFAULTS, Phase, PomodoroSettings
from bot.core.domain.rewards import Bonus
from bot.core.ports.driven.journal_reader import (
    AchievementRecord,
    JournalReader,
    JournalTotals,
    LiveTimerRecord,
    NudgeCandidate,
    ProfileRecord,
)
from bot.core.ports.driving.queries.journaling import EntryView, TaskView, TimerView

# Column order matches EntryView's fields; _to_entry relies on it.
_ENTRY_SQL = """
SELECT
    e.id, e.channel_id, e.kind, e.text, e.next_step, e.mood,
    e.logged_at, e.local_day, e.utc_offset_minutes, e.xp, e.bonuses,
    e.task_id, t.title
FROM entries AS e
LEFT JOIN tasks AS t ON t.id = e.task_id
"""
_ONE_SQL = _ENTRY_SQL + "WHERE e.id = :entry_id AND e.user_id = :user_id"
_BEFORE_SQL = _ENTRY_SQL + "WHERE e.user_id = :user_id AND e.id < :entry_id\nORDER BY e.id DESC\nLIMIT 1"
_LATEST_SQL = _ENTRY_SQL + "WHERE e.user_id = :user_id\nORDER BY e.id DESC\nLIMIT 1"
_BETWEEN_SQL = (
    _ENTRY_SQL + "WHERE e.user_id = :user_id AND e.local_day BETWEEN :first_day AND :last_day\nORDER BY e.id"
)
_ALL_SQL = _ENTRY_SQL + "WHERE e.user_id = :user_id\nORDER BY e.id"

_COMPLETED_FOCUS = "p.phase = 'focus' AND p.closed_at = p.ends_at"

# Column order matches TaskView's fields; _to_task relies on it.
_TASK_SQL = f"""
SELECT
    t.id, t.title, t.started_at, t.ended_at,
    COALESCE(SUM(e.kind = 'note'), 0),
    COALESCE(SUM(e.kind = 'break'), 0),
    COALESCE(SUM(e.kind = 'drift'), 0),
    (
        SELECT s.next_step FROM entries AS s
        WHERE s.task_id = t.id AND s.kind <> 'end' AND s.next_step IS NOT NULL
        ORDER BY s.id DESC
        LIMIT 1
    ),
    (SELECT COUNT(*) FROM timers AS p WHERE p.task_id = t.id AND {_COMPLETED_FOCUS})
FROM tasks AS t
LEFT JOIN entries AS e ON e.task_id = t.id
"""
_ONE_TASK_SQL = _TASK_SQL + "WHERE t.id = :task_id AND t.user_id = :user_id\nGROUP BY t.id"
_RUNNING_TASK_SQL = _TASK_SQL + "WHERE t.user_id = :user_id AND t.ended_at IS NULL\nGROUP BY t.id"
_RECENT_TITLES_SQL = """
SELECT t.title
FROM tasks AS t
WHERE t.user_id = :user_id
GROUP BY t.title
ORDER BY MAX(t.started_at) DESC, MAX(t.id) DESC
LIMIT :limit
"""

_ACHIEVEMENTS_SQL = """
SELECT a.code, a.unlocked_at, a.entry_id, a.xp
FROM achievements AS a
WHERE a.user_id = :user_id
ORDER BY a.unlocked_at, a.entry_id, a.code
"""

_TOTALS_SQL = f"""
SELECT
    COUNT(*),
    COALESCE(SUM(e.xp), 0)
        + (SELECT COALESCE(SUM(a.xp), 0) FROM achievements AS a WHERE a.user_id = :user_id),
    COUNT(e.next_step),
    COALESCE(SUM(e.kind = 'drift'), 0),
    COALESCE(SUM(e.kind = 'break'), 0),
    COALESCE(SUM(e.local_day = :today), 0),
    COALESCE(SUM(e.kind = 'end'), 0),
    (SELECT COUNT(*) FROM timers AS p WHERE p.user_id = :user_id AND {_COMPLETED_FOCUS})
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
    (SELECT MAX(e.logged_at) FROM entries AS e WHERE e.user_id = p.user_id) AS last_entry_at,
    EXISTS (SELECT 1 FROM timers AS r WHERE r.user_id = p.user_id AND r.closed_at IS NULL) AS timer_running
FROM profiles AS p
WHERE p.nudge_interval_minutes IS NOT NULL
ORDER BY p.user_id
"""

_POMODORO_SQL = """
SELECT s.enabled, s.focus_minutes, s.short_break_minutes, s.long_break_minutes
FROM pomodoro_settings AS s
WHERE s.user_id = :user_id
"""

# Column order matches TimerView's fields; _to_timer relies on it.
_TIMER_COLUMNS = "p.id, p.task_id, p.channel_id, p.phase, p.round, p.started_at, p.ends_at, p.closed_at"
_LATEST_TIMER_SQL = f"""
SELECT {_TIMER_COLUMNS}
FROM timers AS p
WHERE p.user_id = :user_id AND (:phase IS NULL OR p.phase = :phase)
ORDER BY p.id DESC
LIMIT 1
"""
_LIVE_TIMERS_SQL = f"""
SELECT p.user_id, {_TIMER_COLUMNS}
FROM timers AS p
WHERE p.closed_at IS NULL
ORDER BY p.ends_at, p.id
"""
_FOCUS_COUNTS_SQL = f"""
SELECT p.task_id, COUNT(*)
FROM timers AS p
WHERE p.user_id = :user_id AND {_COMPLETED_FOCUS}
GROUP BY p.task_id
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

    async def running_task(self, user_id: int) -> TaskView | None:
        return await self._one_task(_RUNNING_TASK_SQL, {"user_id": user_id})

    async def task(self, *, user_id: int, task_id: int) -> TaskView | None:
        return await self._one_task(_ONE_TASK_SQL, {"user_id": user_id, "task_id": task_id})

    async def recent_task_titles(self, user_id: int, *, limit: int) -> list[str]:
        async with self._db.execute(_RECENT_TITLES_SQL, {"user_id": user_id, "limit": limit}) as cursor:
            return [title for (title,) in await cursor.fetchall()]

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
            entries, xp, next_steps, drifts, breaks, entries_today, tasks_done, focuses = await cursor.fetchone()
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
            tasks_done=tasks_done,
            focuses=focuses,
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
                profile=_to_profile(row[1:-2]),
                last_entry_at=_utc(row[-2]) if row[-2] is not None else None,
                timer_running=bool(row[-1]),
            )
            for row in rows
        ]

    async def pomodoro_settings(self, user_id: int) -> PomodoroSettings:
        async with self._db.execute(_POMODORO_SQL, {"user_id": user_id}) as cursor:
            row = await cursor.fetchone()
        if row is None:
            return POMODORO_DEFAULTS
        enabled, focus_minutes, short_break_minutes, long_break_minutes = row
        return PomodoroSettings(
            enabled=bool(enabled),
            focus_minutes=focus_minutes,
            short_break_minutes=short_break_minutes,
            long_break_minutes=long_break_minutes,
        )

    async def latest_timer(self, user_id: int, *, phase: Phase | None = None) -> TimerView | None:
        parameters = {"user_id": user_id, "phase": phase.value if phase is not None else None}
        async with self._db.execute(_LATEST_TIMER_SQL, parameters) as cursor:
            row = await cursor.fetchone()
        return _to_timer(row) if row is not None else None

    async def live_timers(self) -> list[LiveTimerRecord]:
        async with self._db.execute(_LIVE_TIMERS_SQL) as cursor:
            rows = await cursor.fetchall()
        return [LiveTimerRecord(user_id=row[0], timer=_to_timer(row[1:])) for row in rows]

    async def focus_counts(self, user_id: int) -> dict[int, int]:
        async with self._db.execute(_FOCUS_COUNTS_SQL, {"user_id": user_id}) as cursor:
            return {task_id: count for task_id, count in await cursor.fetchall()}

    async def _one_entry(self, sql: str, parameters: dict) -> EntryView | None:
        async with self._db.execute(sql, parameters) as cursor:
            row = await cursor.fetchone()
        return _to_entry(row) if row is not None else None

    async def _entries(self, sql: str, parameters: dict) -> list[EntryView]:
        async with self._db.execute(sql, parameters) as cursor:
            rows = await cursor.fetchall()
        return [_to_entry(row) for row in rows]

    async def _one_task(self, sql: str, parameters: dict) -> TaskView | None:
        async with self._db.execute(sql, parameters) as cursor:
            row = await cursor.fetchone()
        return _to_task(row) if row is not None else None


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
        task_id,
        task_title,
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
        task_id=task_id,
        task_title=task_title,
    )


def _to_task(row: aiosqlite.Row | tuple) -> TaskView:
    task_id, title, started_at, ended_at, moments, breaks, drifts, next_step, focuses = row
    return TaskView(
        task_id=task_id,
        title=title,
        started_at=_utc(started_at),
        ended_at=_utc(ended_at) if ended_at is not None else None,
        moments=moments,
        breaks=breaks,
        drifts=drifts,
        next_step=next_step,
        focuses=focuses,
    )


def _to_timer(row: aiosqlite.Row | tuple) -> TimerView:
    timer_id, task_id, channel_id, phase, round_, started_at, ends_at, closed_at = row
    return TimerView(
        timer_id=timer_id,
        task_id=task_id,
        channel_id=channel_id,
        phase=Phase(phase),
        round=round_,
        started_at=_utc(started_at),
        ends_at=_utc(ends_at),
        closed_at=_utc(closed_at) if closed_at is not None else None,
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
