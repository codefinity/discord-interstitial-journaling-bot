"""Read side: port for what the queries read.

The implementation reads the tables the write side keeps, with plain SQL, and
returns read models and plain records straight from the rows: no domain
entities, and nothing is ever changed (see docs/Architecture.md, Commands and
Queries). The records defined here are what the queries compute their read
models from.
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import date, datetime

from bot.core.domain.achievements import Achievement
from bot.core.domain.nudges import NudgeSettings
from bot.core.domain.pomodoro import Phase, PomodoroSettings
from bot.core.ports.driving.queries.journaling import EntryView, TaskView, TimerView


@dataclass(frozen=True)
class JournalTotals:
    entries: int
    xp: int
    """XP from entries and from badges."""
    next_steps: int
    drifts: int
    breaks: int
    active_days: tuple[date, ...]
    """Every day the member logged something on, oldest first."""
    entries_today: int
    """Entries on the day asked about: today, in the member's calendar."""
    tasks_done: int
    """Tasks ended."""
    focuses: int = 0
    """Pomodoro focuses that ran their full length."""


@dataclass(frozen=True)
class AchievementRecord:
    achievement: Achievement
    unlocked_at: datetime  # UTC
    entry_id: int | None
    """The entry that unlocked it, or None if that entry was deleted since."""
    xp: int


@dataclass(frozen=True)
class ProfileRecord:
    timezone: str | None
    nudges: NudgeSettings
    nudge_channel_id: int | None
    last_nudged_at: datetime | None  # UTC
    snoozed_until: datetime | None  # UTC
    ignored_nudges: int


@dataclass(frozen=True)
class NudgeCandidate:
    """A member with nudges on, and when they last logged."""

    user_id: int
    profile: ProfileRecord
    last_entry_at: datetime | None  # UTC
    timer_running: bool = False
    """A pomodoro timer runs: the member is heads-down (or resting), so no nudge."""


@dataclass(frozen=True)
class LiveTimerRecord:
    """A pomodoro timer that runs, and whose it is."""

    user_id: int
    timer: TimerView


class JournalReader(ABC):
    @abstractmethod
    async def entry(self, *, user_id: int, entry_id: int) -> EntryView | None:
        """Return the entry if it is in the member's journal, else None."""

    @abstractmethod
    async def entry_before(self, *, user_id: int, entry_id: int) -> EntryView | None:
        """Return the member's entry just before this one, or None if there is none."""

    @abstractmethod
    async def latest_entry(self, user_id: int) -> EntryView | None:
        """Return the member's most recent entry, or None if they have none."""

    @abstractmethod
    async def entries_between(self, user_id: int, first_day: date, last_day: date) -> list[EntryView]:
        """Return the member's entries from the first day to the last (both included), oldest first."""

    @abstractmethod
    async def all_entries(self, user_id: int) -> list[EntryView]:
        """Return every entry in the member's journal, oldest first."""

    @abstractmethod
    async def running_task(self, user_id: int) -> TaskView | None:
        """Return the member's running task, or None if they have none."""

    @abstractmethod
    async def task(self, *, user_id: int, task_id: int) -> TaskView | None:
        """Return the task if it is the member's, else None."""

    @abstractmethod
    async def recent_task_titles(self, user_id: int, *, limit: int) -> list[str]:
        """Return the names of the member's latest tasks, each name once, the most recently started first."""

    @abstractmethod
    async def achievements(self, user_id: int) -> list[AchievementRecord]:
        """Return the member's badges, in the order they were unlocked."""

    @abstractmethod
    async def totals(self, user_id: int, *, today: date) -> JournalTotals:
        """Return the member's totals, with their entries of today. A member with no journal gets zeros."""

    @abstractmethod
    async def profile(self, user_id: int) -> ProfileRecord | None:
        """Return the member's settings, or None if they have no profile yet."""

    @abstractmethod
    async def nudge_candidates(self) -> list[NudgeCandidate]:
        """Return every member with nudges on."""

    @abstractmethod
    async def pomodoro_settings(self, user_id: int) -> PomodoroSettings:
        """Return the member's pomodoro settings, or the defaults (off) if they have saved none."""

    @abstractmethod
    async def latest_timer(self, user_id: int, *, phase: Phase | None = None) -> TimerView | None:
        """Return the member's most recent timer (of this phase, if given), running or not, or None."""

    @abstractmethod
    async def live_timers(self) -> list[LiveTimerRecord]:
        """Return every running timer, the first to run out first."""

    @abstractmethod
    async def focus_counts(self, user_id: int) -> dict[int, int]:
        """Return, for each of the member's tasks with any, how many focuses ran their full length."""
