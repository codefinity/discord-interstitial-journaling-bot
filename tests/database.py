"""The real database adapters over one SQLite file, as main.py opens them, for the tests that need a database."""

import asyncio
import sqlite3
from collections.abc import Awaitable, Callable
from contextlib import closing
from datetime import UTC, date, datetime
from pathlib import Path

from bot.adapters.driven.sqlalchemy.achievement_repository import SqlAlchemyAchievementRepository
from bot.adapters.driven.sqlalchemy.database import Database
from bot.adapters.driven.sqlalchemy.entry_repository import SqlAlchemyEntryRepository
from bot.adapters.driven.sqlalchemy.profile_repository import SqlAlchemyProfileRepository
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
        self.reader = reader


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
    )


def rows(path: Path, sql: str, parameters: tuple = ()) -> list[tuple]:
    """Look in the file directly, as a person with the sqlite3 shell would."""
    with closing(sqlite3.connect(path)) as connection, connection:
        return connection.execute(sql, parameters).fetchall()
