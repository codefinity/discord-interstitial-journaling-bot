"""Write side: port for the badges members have unlocked."""

from abc import ABC, abstractmethod
from datetime import datetime

from bot.core.domain.achievements import Achievement


class AchievementRepository(ABC):
    @abstractmethod
    async def unlocked(self, user_id: int) -> set[Achievement]:
        """Return the badges the member has unlocked."""

    @abstractmethod
    async def unlock(
        self, *, user_id: int, achievement: Achievement, entry_id: int, xp: int, at: datetime
    ) -> bool:
        """Record that the entry unlocked the badge, worth this much XP.

        Return False, and change nothing, if the member already has it: for
        example, when two entries logged at once both reached it.
        """
