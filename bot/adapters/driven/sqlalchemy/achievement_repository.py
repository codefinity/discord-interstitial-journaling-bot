"""Records unlocked badges with the SQLAlchemy ORM (write side; driven adapter for the AchievementRepository port)."""

from datetime import datetime

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from bot.adapters.driven.sqlalchemy.database import to_column
from bot.adapters.driven.sqlalchemy.models import AchievementRow
from bot.core.domain.achievements import Achievement
from bot.core.ports.driven.achievement_repository import AchievementRepository

_KNOWN = {achievement.value for achievement in Achievement}


class SqlAlchemyAchievementRepository(AchievementRepository):
    def __init__(self, sessions: async_sessionmaker[AsyncSession]) -> None:
        self._sessions = sessions

    async def unlocked(self, user_id: int) -> set[Achievement]:
        statement = select(AchievementRow.code).where(AchievementRow.user_id == user_id)
        async with self._sessions() as session:
            codes = (await session.scalars(statement)).all()
        return {Achievement(code) for code in codes if code in _KNOWN}

    async def unlock(
        self, *, user_id: int, achievement: Achievement, entry_id: int, xp: int, at: datetime
    ) -> bool:
        try:
            async with self._sessions.begin() as session:
                key = {"user_id": user_id, "code": achievement.value}
                if await session.get(AchievementRow, key) is not None:
                    return False
                session.add(
                    AchievementRow(
                        user_id=user_id,
                        code=achievement.value,
                        entry_id=entry_id,
                        xp=xp,
                        unlocked_at=to_column(at),
                    )
                )
        except IntegrityError:
            # Another entry unlocked it between the check and the insert: the
            # primary key (user_id, code) allows one row.
            return False
        return True
