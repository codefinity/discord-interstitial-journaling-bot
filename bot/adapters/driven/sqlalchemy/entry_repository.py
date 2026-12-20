"""Stores journal entries with the SQLAlchemy ORM (write side; driven adapter for the EntryRepository port)."""

from datetime import date

from sqlalchemy import case, delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from bot.adapters.driven.sqlalchemy.database import from_column, to_column
from bot.adapters.driven.sqlalchemy.models import EntryRow
from bot.core.domain.entry import Entry, EntryKind, Mood, NewEntry
from bot.core.ports.driven.entry_repository import EntryCounts, EntryRepository


class SqlAlchemyEntryRepository(EntryRepository):
    def __init__(self, sessions: async_sessionmaker[AsyncSession]) -> None:
        self._sessions = sessions

    async def add(self, entry: NewEntry) -> int:
        row = entry_row(entry)
        async with self._sessions.begin() as session:
            session.add(row)
            await session.flush()  # assigns the ID
            return row.id

    async def get(self, entry_id: int) -> Entry | None:
        async with self._sessions() as session:
            row = await session.get(EntryRow, entry_id)
            return _to_entry(row) if row is not None else None

    async def latest(self, user_id: int) -> Entry | None:
        statement = select(EntryRow).where(EntryRow.user_id == user_id).order_by(EntryRow.id.desc()).limit(1)
        async with self._sessions() as session:
            row = (await session.scalars(statement)).first()
            return _to_entry(row) if row is not None else None

    async def delete(self, entry_id: int) -> bool:
        # The database sets the entry_id of the badges it unlocked to NULL (ON DELETE SET NULL).
        statement = delete(EntryRow).where(EntryRow.id == entry_id).execution_options(synchronize_session=False)
        async with self._sessions.begin() as session:
            result = await session.execute(statement)
            return result.rowcount == 1

    async def counts(self, user_id: int, *, day: date) -> EntryCounts:
        def of_kind(kind: EntryKind):
            return func.coalesce(func.sum(case((EntryRow.kind == kind.value, 1), else_=0)), 0)

        totals = select(
            func.count(EntryRow.id),
            func.count(EntryRow.next_step),  # counts the entries whose next step is not NULL
            of_kind(EntryKind.DRIFT),
            of_kind(EntryKind.WRAP),
            of_kind(EntryKind.REFLECT),
            func.coalesce(func.sum(case((EntryRow.local_day == day, 1), else_=0)), 0),
        ).where(EntryRow.user_id == user_id)
        days = (
            select(EntryRow.local_day)
            .where(EntryRow.user_id == user_id)
            .distinct()
            .order_by(EntryRow.local_day)
        )
        async with self._sessions() as session:
            entries, next_steps, drifts, wraps, reflections, on_day = (await session.execute(totals)).one()
            active_days = tuple((await session.scalars(days)).all())
        return EntryCounts(
            entries=entries,
            next_steps=next_steps,
            drifts=drifts,
            wraps=wraps,
            reflections=reflections,
            entries_on_day=on_day,
            active_days=active_days,
        )


def entry_row(entry: NewEntry) -> EntryRow:
    """The row for a new entry. The task repository uses it too, to save a task's start and end."""
    return EntryRow(
        user_id=entry.user_id,
        guild_id=entry.guild_id,
        channel_id=entry.channel_id,
        kind=entry.kind.value,
        text=entry.text,
        next_step=entry.next_step,
        mood=int(entry.mood) if entry.mood is not None else None,
        logged_at=to_column(entry.logged_at),
        local_day=entry.local_day,
        utc_offset_minutes=entry.utc_offset_minutes,
        xp=entry.xp,
        bonuses=",".join(bonus.value for bonus in entry.bonuses),
        task_id=entry.task_id,
    )


def _to_entry(row: EntryRow) -> Entry:
    return Entry(
        entry_id=row.id,
        user_id=row.user_id,
        kind=EntryKind(row.kind),
        text=row.text,
        next_step=row.next_step,
        mood=Mood(row.mood) if row.mood is not None else None,
        logged_at=from_column(row.logged_at),
        local_day=row.local_day,
        task_id=row.task_id,
    )
