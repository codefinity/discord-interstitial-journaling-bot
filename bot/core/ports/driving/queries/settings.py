"""Query ports for a member's settings (timezone, nudges, pomodoro timer), and for the nudges that are due."""

from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime

from bot.core.domain.nudges import NudgeSettings
from bot.core.domain.pomodoro import POMODORO_DEFAULTS, PomodoroSettings


@dataclass(frozen=True)
class SettingsView:
    timezone: str | None
    """The member's timezone, or None if they haven't set one (UTC is used)."""
    local_now: datetime
    """The time now on the member's clock, so they can check their timezone is right."""
    nudges: NudgeSettings
    nudge_channel_id: int | None
    snoozed_until: datetime | None
    """UTC, if a snooze is still running."""
    pomodoro: PomodoroSettings = POMODORO_DEFAULTS


@dataclass(frozen=True)
class DueNudge:
    """A member to nudge now, and the journal channel to do it in."""

    user_id: int
    channel_id: int


@dataclass(frozen=True)
class GetSettingsRequest:
    user_id: int


@dataclass(frozen=True)
class ListDueNudgesRequest:
    pass


class GetSettingsUseCase(ABC):
    @abstractmethod
    async def execute(self, request: GetSettingsRequest) -> SettingsView:
        """Return the member's settings."""


class ListDueNudgesUseCase(ABC):
    @abstractmethod
    async def execute(self, request: ListDueNudgesRequest) -> list[DueNudge]:
        """Return the members to nudge now: in their hours, an interval after their last entry or nudge.

        Members who can no longer see their nudge channel, or whose channel is
        no longer a journal channel, are left out, and so are members whose
        pomodoro timer runs.
        """
