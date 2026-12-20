"""The real database adapters over one SQLite file, as main.py opens them, for the tests that need a database."""

import asyncio
import sqlite3
from collections.abc import Awaitable, Callable
from contextlib import closing
from dataclasses import replace
from datetime import UTC, date, datetime
from pathlib import Path

from bot.adapters.driven.sqlalchemy.achievement_repository import SqlAlchemyAchievementRepository
from bot.adapters.driven.sqlalchemy.database import Database, to_column
from bot.adapters.driven.sqlalchemy.entry_repository import SqlAlchemyEntryRepository
from bot.adapters.driven.sqlalchemy.pomodoro_repository import SqlAlchemyPomodoroRepository
from bot.adapters.driven.sqlalchemy.models import TaskRow
from bot.adapters.driven.sqlalchemy.profile_repository import SqlAlchemyProfileRepository
from bot.adapters.driven.sqlalchemy.task_repository import SqlAlchemyTaskRepository
from bot.adapters.driven.sqlite.journal_reader import SqliteJournalReader
from bot.core.domain.entry import EntryKind, Mood, NewEntry
from bot.core.domain.rewards import Bonus

# Realistic 19-digit Discord IDs: they must survive the round trip through SQLite.
GUILD_ID = 1234567890123456789
CHANNEL_ID = 1234567890123456790
OTHER_CHANNEL_ID = 1234567890123456791
MEMBER_ID = 1234567890123456792
OTHER_MEMBER_ID = 1234567890123456793

MORNING = datetime(2026, 12, 19, 9, 0, tzinfo=UTC)


class Adapters:
    """The write side's repositories and the read side's reader, over the same file."""

    def __init__(self, database: Database, reader: SqliteJournalReader) -> None:
        self.database = database
        self.entries = SqlAlchemyEntryRepository(database.sessions)
        self.profiles = SqlAlchemyProfileRepository(database.sessions)
        self.achievements = SqlAlchemyAchievementRepository(database.sessions)
        self.tasks = SqlAlchemyTaskRepository(database.sessions)
        self.pomodoros = SqlAlchemyPomodoroRepository(database.sessions)
        self.reader = reader

    async def add_entry(self, entry: NewEntry) -> int:
        """Add the entry; a moment, a break or a drift goes in the member's running task, or a new one if none runs."""
        if entry.task_id is None and entry.kind.in_task:
            entry = replace(entry, task_id=await self.running_task_id(entry.user_id, at=entry.logged_at))
        return await self.entries.add(entry)

    async def running_task_id(self, user_id: int = MEMBER_ID, *, at: datetime = MORNING, title: str = "Write the report") -> int:
        """The member's running task, or a new one (a bare row, with no start entry). Creates their profile."""
        running = await self.tasks.running(user_id)
        if running is not None:
            return running.task_id
        await self.profiles.get_or_create(user_id)
        async with self.database.sessions.begin() as session:
            row = TaskRow(user_id=user_id, guild_id=GUILD_ID, channel_id=CHANNEL_ID, title=title, started_at=to_column(at))
            session.add(row)
            await session.flush()
            return row.id


def with_adapters[T](path: Path, steps: Callable[[Adapters], Awaitable[T]]) -> T:
    """Open the database at path, run steps(adapters), and close everything, even when a step fails."""

    async def run() -> T:
        database = await Database.open(path)
        try:
            reader = await SqliteJournalReader.open(path)
            try:
                return await steps(Adapters(database, reader))
            finally:
                await reader.close()
        finally:
            await database.close()

    return asyncio.run(run())


def new_entry(
    *,
    user_id: int = MEMBER_ID,
    channel_id: int = CHANNEL_ID,
    kind: EntryKind = EntryKind.NOTE,
    text: str | None = "Finished the report",
    next_step: str | None = None,
    mood: Mood | None = None,
    at: datetime = MORNING,
    day: date | None = None,
    offset_minutes: int = 0,
    xp: int = 10,
    bonuses: tuple[Bonus, ...] = (),
    task_id: int | None = None,
) -> NewEntry:
    return NewEntry(
        user_id=user_id,
        guild_id=GUILD_ID,
        channel_id=channel_id,
        kind=kind,
        text=text,
        next_step=next_step,
        mood=mood,
        logged_at=at,
        local_day=day or at.date(),
        utc_offset_minutes=offset_minutes,
        xp=xp,
        bonuses=bonuses,
        task_id=task_id,
    )


def rows(path: Path, sql: str, parameters: tuple = ()) -> list[tuple]:
    """Look in the file directly, as a person with the sqlite3 shell would."""
    with closing(sqlite3.connect(path)) as connection, connection:
        return connection.execute(sql, parameters).fetchall()
