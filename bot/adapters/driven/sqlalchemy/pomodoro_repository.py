"""Stores members' pomodoro settings and timers with the SQLAlchemy ORM (write side; driven adapter for the
PomodoroRepository port).

The unique index on a member's running timer refuses a second one, even when
two starts arrive at once.
"""

from datetime import datetime

from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from bot.adapters.driven.sqlalchemy.database import from_column, to_column
from bot.adapters.driven.sqlalchemy.models import PomodoroSettingsRow, TimerRow
from bot.adapters.driven.sqlalchemy.profile_repository import profile_row, retry_once
from bot.core.domain.pomodoro import POMODORO_DEFAULTS, NewTimer, Phase, PomodoroSettings, Timer
from bot.core.ports.driven.pomodoro_repository import PomodoroRepository

# A timer that ran out closes at its end: then, and only then, it ran its full length.
_COMPLETED_FOCUS = (TimerRow.phase == Phase.FOCUS.value, TimerRow.closed_at == TimerRow.ends_at)


class SqlAlchemyPomodoroRepository(PomodoroRepository):
    def __init__(self, sessions: async_sessionmaker[AsyncSession]) -> None:
        self._sessions = sessions

    async def get_pomodoro(self, user_id: int) -> PomodoroSettings:
        async with self._sessions() as session:
            row = await session.get(PomodoroSettingsRow, user_id)
            return _to_settings(row) if row is not None else POMODORO_DEFAULTS

    async def save_pomodoro(self, user_id: int, settings: PomodoroSettings) -> None:
        async def attempt() -> None:
            async with self._sessions.begin() as session:
                await profile_row(session, user_id)
                row = await session.get(PomodoroSettingsRow, user_id)
                if row is None:
                    row = PomodoroSettingsRow(user_id=user_id)
                    session.add(row)
                row.enabled = settings.enabled
                row.focus_minutes = settings.focus_minutes
                row.short_break_minutes = settings.short_break_minutes
                row.long_break_minutes = settings.long_break_minutes

        await retry_once(attempt)

    async def live_timer(self, user_id: int) -> Timer | None:
        statement = select(TimerRow).where(TimerRow.user_id == user_id, TimerRow.closed_at.is_(None))
        async with self._sessions() as session:
            row = (await session.scalars(statement)).first()
            return _to_timer(row) if row is not None else None

    async def start_timer(self, timer: NewTimer) -> int | None:
        try:
            async with self._sessions.begin() as session:
                row = TimerRow(
                    user_id=timer.user_id,
                    task_id=timer.task_id,
                    guild_id=timer.guild_id,
                    channel_id=timer.channel_id,
                    phase=timer.phase.value,
                    round=timer.round,
                    started_at=to_column(timer.started_at),
                    ends_at=to_column(timer.ends_at),
                )
                session.add(row)
                await session.flush()  # assigns its ID, or fails on the running-timer index
                return row.id
        except IntegrityError:
            return None  # The member already has a timer running.

    async def close_timer(self, timer_id: int, *, at: datetime) -> bool:
        closing = (
            update(TimerRow)
            .where(TimerRow.id == timer_id, TimerRow.closed_at.is_(None))
            .values(closed_at=to_column(at))
            .execution_options(synchronize_session=False)
        )
        async with self._sessions.begin() as session:
            return (await session.execute(closing)).rowcount == 1

    async def completed_focuses(self, task_id: int) -> int:
        statement = select(func.count(TimerRow.id)).where(TimerRow.task_id == task_id, *_COMPLETED_FOCUS)
        async with self._sessions() as session:
            return (await session.execute(statement)).scalar_one()

    async def last_focus_completed_at(self, user_id: int) -> datetime | None:
        statement = select(func.max(TimerRow.ends_at)).where(TimerRow.user_id == user_id, *_COMPLETED_FOCUS)
        async with self._sessions() as session:
            return from_column((await session.execute(statement)).scalar_one())


def _to_settings(row: PomodoroSettingsRow) -> PomodoroSettings:
    return PomodoroSettings(
        enabled=row.enabled,
        focus_minutes=row.focus_minutes,
        short_break_minutes=row.short_break_minutes,
        long_break_minutes=row.long_break_minutes,
    )


def _to_timer(row: TimerRow) -> Timer:
    return Timer(
        timer_id=row.id,
        user_id=row.user_id,
        task_id=row.task_id,
        guild_id=row.guild_id,
        channel_id=row.channel_id,
        phase=Phase(row.phase),
        round=row.round,
        started_at=from_column(row.started_at),
        ends_at=from_column(row.ends_at),
        closed_at=from_column(row.closed_at),
    )
