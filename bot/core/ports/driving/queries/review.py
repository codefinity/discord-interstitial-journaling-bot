"""Query ports for looking back: progress and badges, the weekly review, and the export."""

from abc import ABC, abstractmethod
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import date, datetime

from bot.core.domain.achievements import Achievement, Goal
from bot.core.ports.driving.queries.journaling import EntryView, Progress


@dataclass(frozen=True)
class UnlockedAchievement:
    achievement: Achievement
    unlocked_at: datetime  # UTC


@dataclass(frozen=True)
class ProgressCard:
    """A member's whole journey: level, streak, badges, what's next to unlock, and totals."""

    progress: Progress
    unlocked: tuple[UnlockedAchievement, ...]
    """Oldest first."""
    goals: tuple[Goal, ...]
    """The badges they are closest to, nearest first."""
    entries: int
    next_steps: int
    drifts: int
    active_days: int
    first_day: date | None
    """The day of their first entry, or None if they have none."""
    tasks_done: int = 0
    focuses: int = 0
    """Pomodoro focuses that ran their full length."""


@dataclass(frozen=True)
class DaySummary:
    day: date
    entries: int
    drifts: int
    breaks: int
    average_mood: float | None
    """The mean of the moods noted that day, or None if none was."""


@dataclass(frozen=True)
class WeekView:
    """The last seven days of a member's journal, for spotting patterns (the weekly review)."""

    days: tuple[DaySummary, ...]
    """Seven days, oldest first, ending today."""
    entries: int
    next_steps: int
    drifts: int
    breaks: int
    busiest_hour: int | None
    """The hour of the day, on the member's clock, when they logged most, or None without entries."""
    typical_gap_minutes: int | None
    """The median time between two entries of the same day, or None without two such entries."""
    progress: Progress
    tasks_done: int = 0


@dataclass(frozen=True)
class JournalExport:
    timezone: str | None
    entries: tuple[EntryView, ...]
    """Every entry, oldest first."""
    focuses: Mapping[int, int] = field(default_factory=dict)
    """For each task with any, how many pomodoro focuses ran their full length."""


@dataclass(frozen=True)
class GetProgressRequest:
    user_id: int


@dataclass(frozen=True)
class GetWeekRequest:
    user_id: int


@dataclass(frozen=True)
class ExportJournalRequest:
    user_id: int


class GetProgressUseCase(ABC):
    @abstractmethod
    async def execute(self, request: GetProgressRequest) -> ProgressCard:
        """Return the member's progress card."""


class GetWeekUseCase(ABC):
    @abstractmethod
    async def execute(self, request: GetWeekRequest) -> WeekView:
        """Return the member's last seven days, ending today in their calendar."""


class ExportJournalUseCase(ABC):
    @abstractmethod
    async def execute(self, request: ExportJournalRequest) -> JournalExport:
        """Return the member's whole journal, to download."""
