"""Command ports for a member's settings: timezone, nudges, and erasing their journal."""

from abc import ABC, abstractmethod
from dataclasses import dataclass


@dataclass(frozen=True)
class SetTimezoneRequest:
    user_id: int
    timezone: str
    """What the member typed: a city, an abbreviation, an IANA name or an offset."""


@dataclass(frozen=True)
class SetNudgesRequest:
    user_id: int
    channel_id: int
    """The journal channel the member is in: nudges are posted there."""
    interval_minutes: int | None
    """None turns nudges off."""
    start_hour: int
    end_hour: int


@dataclass(frozen=True)
class SnoozeNudgesRequest:
    user_id: int
    minutes: int


@dataclass(frozen=True)
class RecordNudgeSentRequest:
    user_id: int


@dataclass(frozen=True)
class EraseJournalRequest:
    user_id: int


class SetTimezoneUseCase(ABC):
    @abstractmethod
    async def execute(self, request: SetTimezoneRequest) -> None:
        """Save the member's timezone. Raises UnknownTimezone if the text names none."""


class SetNudgesUseCase(ABC):
    @abstractmethod
    async def execute(self, request: SetNudgesRequest) -> None:
        """Turn the member's nudges on in the channel, change them, or turn them off.

        Raises InvalidNudgeSettings, and, to turn them on, NotAJournalChannel
        and CannotViewChannel.
        """


class SnoozeNudgesUseCase(ABC):
    @abstractmethod
    async def execute(self, request: SnoozeNudgesRequest) -> None:
        """Hold the member's nudges for a while. Raises InvalidNudgeSettings for a length not offered."""


class RecordNudgeSentUseCase(ABC):
    @abstractmethod
    async def execute(self, request: RecordNudgeSentRequest) -> None:
        """Record that the member was just nudged."""


class EraseJournalUseCase(ABC):
    @abstractmethod
    async def execute(self, request: EraseJournalRequest) -> None:
        """Delete everything the bot keeps about the member: tasks, entries, badges, settings."""
