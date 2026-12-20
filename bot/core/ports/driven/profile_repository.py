"""Write side: port for members' profiles (timezone, nudges), and for erasing a member's journal."""

from abc import ABC, abstractmethod
from datetime import datetime

from bot.core.domain.nudges import NudgeSettings
from bot.core.domain.profile import Profile


class ProfileRepository(ABC):
    @abstractmethod
    async def get_or_create(self, user_id: int) -> Profile:
        """Return the member's profile, creating an empty one (UTC, no nudges) if they have none."""

    @abstractmethod
    async def save_timezone(self, user_id: int, timezone: str) -> None:
        """Save the member's timezone, creating their profile if needed."""

    @abstractmethod
    async def save_nudges(
        self, user_id: int, settings: NudgeSettings, *, channel_id: int | None, now: datetime
    ) -> None:
        """Save the member's nudge settings and the channel nudges go to, creating their profile if needed.

        Records now as the last nudge, so the first one comes a whole interval
        later, and forgets any snooze and ignored nudges.
        """

    @abstractmethod
    async def record_nudge(self, user_id: int, *, at: datetime) -> None:
        """Record that the member was nudged at this time, and count it as ignored until they log."""

    @abstractmethod
    async def reset_ignored_nudges(self, user_id: int) -> None:
        """The member logged: their nudges go back to the interval they chose."""

    @abstractmethod
    async def snooze(self, user_id: int, *, until: datetime) -> None:
        """Send the member no nudge before this time."""

    @abstractmethod
    async def erase(self, user_id: int) -> None:
        """Delete the member's profile and everything else the bot keeps about them.

        That is their tasks, entries, badges, pomodoro timers and pomodoro settings.
        """
