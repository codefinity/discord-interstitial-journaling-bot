"""Command ports for the pomodoro timer: its settings, starting a focus, stopping a timer, and a timer running out."""

from abc import ABC, abstractmethod
from dataclasses import dataclass


@dataclass(frozen=True)
class SetPomodoroRequest:
    user_id: int
    enabled: bool
    """Offer the timer, ticked, whenever the member starts a task."""
    focus_minutes: int
    short_break_minutes: int
    long_break_minutes: int


@dataclass(frozen=True)
class StartFocusRequest:
    user_id: int
    channel_id: int
    """The journal channel the member is in: the focus's end is announced there."""


@dataclass(frozen=True)
class StopTimerRequest:
    user_id: int


@dataclass(frozen=True)
class FinishTimerRequest:
    user_id: int
    timer_id: int


class SetPomodoroUseCase(ABC):
    @abstractmethod
    async def execute(self, request: SetPomodoroRequest) -> None:
        """Save the member's pomodoro settings. Raises InvalidPomodoroSettings for a length not offered."""


class StartFocusUseCase(ABC):
    @abstractmethod
    async def execute(self, request: StartFocusRequest) -> int:
        """Start a focus on the member's running task, and return the timer's ID.

        A break that runs ends now (the member skips it). If a focus of the task
        runs already, return its ID and start nothing.

        Raises NotAJournalChannel, CannotViewChannel, and NoTaskRunning.
        """


class StopTimerUseCase(ABC):
    @abstractmethod
    async def execute(self, request: StopTimerRequest) -> None:
        """Stop the member's running timer, if one runs."""


class FinishTimerUseCase(ABC):
    @abstractmethod
    async def execute(self, request: FinishTimerRequest) -> int | None:
        """Close the timer, if it still runs and its time is up, and return the ID of the timer that follows.

        A focus that ran out is followed by its break, unless the task has
        ended or the bot noticed too late; a break by nothing (the next focus
        waits for the member). Return None when nothing follows.
        """
