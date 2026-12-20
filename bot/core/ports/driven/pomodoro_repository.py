"""Write side: port for members' pomodoro settings and timers.

A member has at most one live timer (a focus or a break), and it belongs to a
task: deleting the task (undoing its start) deletes its timers.
"""

from abc import ABC, abstractmethod
from datetime import datetime

from bot.core.domain.pomodoro import NewTimer, PomodoroSettings, Timer


class PomodoroRepository(ABC):
    @abstractmethod
    async def get_pomodoro(self, user_id: int) -> PomodoroSettings:
        """Return the member's pomodoro settings, or the defaults (off) if they have saved none."""

    @abstractmethod
    async def save_pomodoro(self, user_id: int, settings: PomodoroSettings) -> None:
        """Save the member's pomodoro settings, creating their profile if needed."""

    @abstractmethod
    async def live_timer(self, user_id: int) -> Timer | None:
        """Return the member's running timer, or None if none runs."""

    @abstractmethod
    async def start_timer(self, timer: NewTimer) -> int | None:
        """Save the timer as the member's running one and return its ID.

        Return None, and save nothing, if the member already has a timer running.
        """

    @abstractmethod
    async def close_timer(self, timer_id: int, *, at: datetime) -> bool:
        """Close the timer at this time (its end, if it ran out). Return False if it was closed already."""

    @abstractmethod
    async def completed_focuses(self, task_id: int) -> int:
        """Return how many focuses of the task ran their full length."""

    @abstractmethod
    async def last_focus_completed_at(self, user_id: int) -> datetime | None:
        """Return when the member's latest completed focus ended, or None if they have completed none."""
