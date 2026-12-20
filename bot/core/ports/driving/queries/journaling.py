"""Query ports for logging: the receipt after an entry, the log form's prompt, one entry, and a day's timeline."""

from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta, timezone

from bot.core.domain.achievements import Achievement
from bot.core.domain.entry import EntryKind, Mood
from bot.core.domain.rewards import Bonus, Level
from bot.core.domain.streaks import Streak


@dataclass(frozen=True)
class EntryView:
    """An entry as its author sees it."""

    entry_id: int
    channel_id: int
    kind: EntryKind
    text: str | None
    next_step: str | None
    mood: Mood | None
    logged_at: datetime  # UTC
    local_day: date
    utc_offset_minutes: int
    xp: int
    bonuses: tuple[Bonus, ...]

    @property
    def local_logged_at(self) -> datetime:
        """When it was logged, on the member's clock at the time."""
        zone = UTC if not self.utc_offset_minutes else timezone(timedelta(minutes=self.utc_offset_minutes))
        return self.logged_at.astimezone(zone)


@dataclass(frozen=True)
class Progress:
    """Where a member stands: their XP and level, their streak, and today's entries."""

    total_xp: int
    level: Level
    streak: Streak
    entries_today: int


@dataclass(frozen=True)
class EntryReceipt:
    """What the member sees right after logging: the entry, the time since their last one, and what it earned."""

    entry: EntryView
    previous: EntryView | None
    """The member's entry just before it, or None if it is their first."""
    unlocked: tuple[Achievement, ...]
    """The badges this entry unlocked."""
    progress: Progress
    level_up: bool
    """This entry (with its badges) took the member to a new level."""
    first_ever: bool
    """This is the only entry in the member's journal."""
    timezone_set: bool
    """The member has set their timezone. Until they do, their days follow UTC."""


@dataclass(frozen=True)
class LogPrompt:
    """What the log form says before the member writes: it picks up where they left off."""

    last: EntryView | None
    """The member's latest entry, or None if they have none."""
    first_today: bool
    """They haven't logged anything today, in their calendar."""
    since_last: timedelta | None


@dataclass(frozen=True)
class DayView:
    """A member's entries of one day, oldest first: their timeline."""

    day: date
    today: date
    """Today in the member's calendar, so the view knows whether there is a next day."""
    entries: tuple[EntryView, ...]
    progress: Progress


@dataclass(frozen=True)
class GetEntryReceiptRequest:
    user_id: int
    entry_id: int


@dataclass(frozen=True)
class GetEntryRequest:
    user_id: int
    entry_id: int


@dataclass(frozen=True)
class GetLogPromptRequest:
    user_id: int


@dataclass(frozen=True)
class GetDayRequest:
    user_id: int
    day: date | None = None
    """The day to show, in the member's calendar, or today if None."""


class GetEntryReceiptUseCase(ABC):
    @abstractmethod
    async def execute(self, request: GetEntryReceiptRequest) -> EntryReceipt:
        """Return the receipt of one of the member's entries. Raises EntryNotFound if it isn't theirs."""


class GetEntryUseCase(ABC):
    @abstractmethod
    async def execute(self, request: GetEntryRequest) -> EntryView:
        """Return one of the member's entries, such as one they share. Raises EntryNotFound if it isn't theirs."""


class GetLogPromptUseCase(ABC):
    @abstractmethod
    async def execute(self, request: GetLogPromptRequest) -> LogPrompt:
        """Return what the member's log form should remind them of."""


class GetDayUseCase(ABC):
    @abstractmethod
    async def execute(self, request: GetDayRequest) -> DayView:
        """Return the member's timeline of one day. A day after today shows today."""
