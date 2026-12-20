"""Query ports for the pomodoro timer: what the timer card shows, and the timers that have run out."""

from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime

from bot.core.domain.pomodoro import Phase, PomodoroSettings
from bot.core.ports.driving.queries.journaling import TaskView, TimerView


@dataclass(frozen=True)
class TimerStatus:
    """What the timer card shows: the timer running, or the last one of the task, and what comes next."""

    now: datetime  # UTC: the card draws how far the timer has run
    settings: PomodoroSettings
    task: TaskView | None
    """The member's running task, or None: a timer runs inside a task."""
    timer: TimerView | None
    """The member's running timer; else their last one in the running task; else None."""
    next_round: int
    """The number, within its round, of the task's next focus."""


@dataclass(frozen=True)
class DueTimer:
    """A timer that has run out, to close, and to announce to its member unless it is late or can't be."""

    user_id: int
    timer_id: int
    phase: Phase
    round: int
    channel_id: int | None
    """The journal channel to announce it in, or None if the member can no longer see it (or it isn't one)."""
    late: bool
    """It ran out long ago (the bot was away): close it quietly."""


@dataclass(frozen=True)
class GetTimerRequest:
    user_id: int


@dataclass(frozen=True)
class ListDueTimersRequest:
    pass


class GetTimerUseCase(ABC):
    @abstractmethod
    async def execute(self, request: GetTimerRequest) -> TimerStatus:
        """Return what the member's timer card shows."""


class ListDueTimersUseCase(ABC):
    @abstractmethod
    async def execute(self, request: ListDueTimersRequest) -> list[DueTimer]:
        """Return every running timer whose time is up, the first to run out first."""
