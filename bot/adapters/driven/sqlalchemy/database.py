"""The write side's connection to the database: SQLAlchemy's async engine and sessions.

Opening it creates any missing table from the models in models.py. Only main.py
(and the seed script) opens it, and passes its sessions to the repositories in
this folder.
"""

from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Self

from sqlalchemy import URL, event
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker, create_async_engine

from bot.adapters.driven.sqlalchemy.models import Base


class Database:
    def __init__(self, engine: AsyncEngine) -> None:
        self.engine = engine
        # Repositories turn rows into frozen domain objects before the session
        # ends, so nothing needs reloading after a commit.
        self.sessions: async_sessionmaker[AsyncSession] = async_sessionmaker(engine, expire_on_commit=False)

    @classmethod
    async def open(cls, path: Path | str) -> Self:
        """Open the SQLite file, creating it and its tables if they don't exist."""
        engine = create_async_engine(URL.create("sqlite+aiosqlite", database=str(path)))
        event.listen(engine.sync_engine, "connect", _configure_sqlite_connection)
        try:
            async with engine.begin() as connection:
                # Creates only the tables and indexes that are missing; it
                # never alters an existing table.
                await connection.run_sync(Base.metadata.create_all)
        except BaseException:
            await engine.dispose()
            raise
        return cls(engine)

    async def close(self) -> None:
        await self.engine.dispose()


def _configure_sqlite_connection(dbapi_connection: Any, _connection_record: Any) -> None:
    cursor = dbapi_connection.cursor()
    # SQLite ignores foreign keys (and ON DELETE SET NULL) unless each connection turns them on.
    cursor.execute("PRAGMA foreign_keys = ON")
    # Write-ahead logging lets the read side's connection read while this one writes.
    cursor.execute("PRAGMA journal_mode = WAL")
    cursor.close()


def to_column(moment: datetime) -> datetime:
    """An aware time as the columns keep it: UTC, without a timezone."""
    return moment.astimezone(UTC).replace(tzinfo=None)


def from_column(moment: datetime | None) -> datetime | None:
    """A time read from a column, as an aware datetime in UTC."""
    return moment.replace(tzinfo=UTC) if moment is not None else None
