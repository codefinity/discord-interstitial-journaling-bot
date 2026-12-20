"""Stores members' profiles with the SQLAlchemy ORM (write side; driven adapter for the ProfileRepository port)."""

from collections.abc import Awaitable, Callable
from datetime import datetime

from sqlalchemy import delete, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from bot.adapters.driven.sqlalchemy.database import from_column, to_column
from bot.adapters.driven.sqlalchemy.models import (
    AchievementRow,
    EntryRow,
    PomodoroSettingsRow,
    ProfileRow,
    TaskRow,
    TimerRow,
)
from bot.core.domain.nudges import DEFAULT_END_HOUR, DEFAULT_START_HOUR, NudgeSettings
from bot.core.domain.profile import Profile
from bot.core.ports.driven.profile_repository import ProfileRepository


class SqlAlchemyProfileRepository(ProfileRepository):
    def __init__(self, sessions: async_sessionmaker[AsyncSession]) -> None:
        self._sessions = sessions

    async def get_or_create(self, user_id: int) -> Profile:
        async def attempt() -> Profile:
            async with self._sessions.begin() as session:
                return _to_profile(await profile_row(session, user_id))

        return await retry_once(attempt)

    async def save_timezone(self, user_id: int, timezone: str) -> None:
        async def attempt() -> None:
            async with self._sessions.begin() as session:
                (await profile_row(session, user_id)).timezone = timezone

        await retry_once(attempt)

    async def save_nudges(
        self, user_id: int, settings: NudgeSettings, *, channel_id: int | None, now: datetime
    ) -> None:
        async def attempt() -> None:
            async with self._sessions.begin() as session:
                row = await profile_row(session, user_id)
                row.nudge_interval_minutes = settings.interval_minutes
                row.nudge_start_hour = settings.start_hour
                row.nudge_end_hour = settings.end_hour
                row.nudge_channel_id = channel_id
                row.last_nudged_at = to_column(now)  # The first nudge waits a whole interval.
                row.snoozed_until = None
                row.ignored_nudges = 0

        await retry_once(attempt)

    async def record_nudge(self, user_id: int, *, at: datetime) -> None:
        # One UPDATE, so a member's entry logged at the same moment isn't overwritten.
        statement = (
            update(ProfileRow)
            .where(ProfileRow.user_id == user_id)
            .values(last_nudged_at=to_column(at), ignored_nudges=ProfileRow.ignored_nudges + 1)
            .execution_options(synchronize_session=False)
        )
        async with self._sessions.begin() as session:
            await session.execute(statement)

    async def reset_ignored_nudges(self, user_id: int) -> None:
        statement = (
            update(ProfileRow)
            .where(ProfileRow.user_id == user_id)
            .values(ignored_nudges=0)
            .execution_options(synchronize_session=False)
        )
        async with self._sessions.begin() as session:
            await session.execute(statement)

    async def snooze(self, user_id: int, *, until: datetime) -> None:
        async def attempt() -> None:
            async with self._sessions.begin() as session:
                (await profile_row(session, user_id)).snoozed_until = to_column(until)

        await retry_once(attempt)

    async def erase(self, user_id: int) -> None:
        # In one transaction, children first: badges point at entries, entries and timers at tasks, and all at
        # the profile.
        async with self._sessions.begin() as session:
            for table in (AchievementRow, EntryRow, TimerRow, TaskRow, PomodoroSettingsRow, ProfileRow):
                await session.execute(
                    delete(table).where(table.user_id == user_id).execution_options(synchronize_session=False)
                )


async def profile_row(session: AsyncSession, user_id: int) -> ProfileRow:
    """The member's profile row, added to the session if they have none yet."""
    row = await session.get(ProfileRow, user_id)
    if row is None:
        row = ProfileRow(
            user_id=user_id,
            nudge_start_hour=DEFAULT_START_HOUR,
            nudge_end_hour=DEFAULT_END_HOUR,
            ignored_nudges=0,
        )
        session.add(row)
        await session.flush()
    return row


async def retry_once[T](attempt: Callable[[], Awaitable[T]]) -> T:
    """Run the attempt, and once more if it failed on a unique key.

    A member's first two requests at once (a log and a setting) may both try to
    create their profile; the second insert fails, and its retry finds the row.
    A failure that is not that race fails again.
    """
    try:
        return await attempt()
    except IntegrityError:
        return await attempt()


def _to_profile(row: ProfileRow) -> Profile:
    return Profile(
        user_id=row.user_id,
        timezone=row.timezone,
        nudges=NudgeSettings(
            interval_minutes=row.nudge_interval_minutes,
            start_hour=row.nudge_start_hour,
            end_hour=row.nudge_end_hour,
        ),
        nudge_channel_id=row.nudge_channel_id,
        last_nudged_at=from_column(row.last_nudged_at),
        snoozed_until=from_column(row.snoozed_until),
        ignored_nudges=row.ignored_nudges,
    )
