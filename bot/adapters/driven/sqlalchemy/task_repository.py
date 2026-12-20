"""Stores members' tasks with the SQLAlchemy ORM (write side; driven adapter for the TaskRepository port).

Starting and ending a task save the task's change and its entry in one
transaction. The unique index on a member's running task refuses a second
start, even when two arrive at once.
"""

from dataclasses import replace

from sqlalchemy import delete, func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from bot.adapters.driven.sqlalchemy.database import from_column, to_column
from bot.adapters.driven.sqlalchemy.entry_repository import entry_row
from bot.adapters.driven.sqlalchemy.models import EntryRow, TaskRow
from bot.core.domain.entry import NewEntry
from bot.core.domain.task import NewTask, Task
from bot.core.ports.driven.task_repository import TaskRepository


class SqlAlchemyTaskRepository(TaskRepository):
    def __init__(self, sessions: async_sessionmaker[AsyncSession]) -> None:
        self._sessions = sessions

    async def running(self, user_id: int) -> Task | None:
        statement = select(TaskRow).where(TaskRow.user_id == user_id, TaskRow.ended_at.is_(None))
        async with self._sessions() as session:
            row = (await session.scalars(statement)).first()
            return _to_task(row) if row is not None else None

    async def start(self, task: NewTask, entry: NewEntry) -> int | None:
        try:
            async with self._sessions.begin() as session:
                task_row = TaskRow(
                    user_id=task.user_id,
                    guild_id=task.guild_id,
                    channel_id=task.channel_id,
                    title=task.title,
                    started_at=to_column(task.started_at),
                )
                session.add(task_row)
                await session.flush()  # assigns the task's ID, or fails on the running-task index
                row = entry_row(replace(entry, task_id=task_row.id))
                session.add(row)
                await session.flush()
                return row.id
        except IntegrityError:
            return None  # The member already has a task running.

    async def end(self, task_id: int, entry: NewEntry) -> int | None:
        ending = (
            update(TaskRow)
            .where(TaskRow.id == task_id, TaskRow.ended_at.is_(None))
            .values(ended_at=to_column(entry.logged_at))
            .execution_options(synchronize_session=False)
        )
        async with self._sessions.begin() as session:
            # Only the click that ends it logs its end.
            if (await session.execute(ending)).rowcount != 1:
                return None
            row = entry_row(replace(entry, task_id=task_id))
            session.add(row)
            await session.flush()
            return row.id

    async def count_entries(self, task_id: int) -> int:
        statement = select(func.count(EntryRow.id)).where(EntryRow.task_id == task_id)
        async with self._sessions() as session:
            return (await session.execute(statement)).scalar_one()

    async def delete_task(self, task_id: int) -> bool:
        # The database deletes its entries (ON DELETE CASCADE), and sets the
        # entry_id of the badges they unlocked to NULL (ON DELETE SET NULL).
        statement = delete(TaskRow).where(TaskRow.id == task_id).execution_options(synchronize_session=False)
        async with self._sessions.begin() as session:
            return (await session.execute(statement)).rowcount == 1

    async def reopen(self, task_id: int, *, end_entry_id: int) -> bool:
        removing = (
            delete(EntryRow)
            .where(EntryRow.id == end_entry_id, EntryRow.task_id == task_id)
            .execution_options(synchronize_session=False)
        )
        reopening = (
            update(TaskRow)
            .where(TaskRow.id == task_id)
            .values(ended_at=None)
            .execution_options(synchronize_session=False)
        )
        try:
            async with self._sessions.begin() as session:
                if (await session.execute(removing)).rowcount != 1:
                    return False
                # Fails on the running-task index if another task runs, which rolls back the delete too.
                return (await session.execute(reopening)).rowcount == 1
        except IntegrityError:
            return False


def _to_task(row: TaskRow) -> Task:
    return Task(
        task_id=row.id,
        user_id=row.user_id,
        title=row.title,
        started_at=from_column(row.started_at),
        ended_at=from_column(row.ended_at),
    )
