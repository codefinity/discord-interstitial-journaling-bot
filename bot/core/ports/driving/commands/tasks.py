"""Command ports for tasks: starting one, and ending it."""

from abc import ABC, abstractmethod
from dataclasses import dataclass

from bot.core.domain.entry import Mood


@dataclass(frozen=True)
class StartTaskRequest:
    user_id: int
    channel_id: int
    """The journal channel the member is in."""
    title: str
    """What the task is, in a line."""
    first_step: str | None = None
    """Its tiny first step."""
    mood: Mood | None = None
    ending_task_id: int | None = None
    """The running task the member chose to end by starting this one (the form said so), or None if none ran."""
    focus: bool = False
    """Start a pomodoro focus on the new task too."""


@dataclass(frozen=True)
class EndTaskRequest:
    user_id: int
    channel_id: int
    task_id: int | None = None
    """The task the member saw when they chose to end it, or None for whichever is running."""
    done: str | None = None
    """What got done."""
    next_step: str | None = None
    """What's next: the bot offers it as the next task's name."""
    mood: Mood | None = None


class StartTaskUseCase(ABC):
    @abstractmethod
    async def execute(self, request: StartTaskRequest) -> int:
        """Start a task for the member, log its start, award its XP and badges, and return the start entry's ID.

        If the task named by ending_task_id is running, it is ended first, at
        the same moment, with an end entry of its own (a switch). Ending a task
        stops its pomodoro timer; with focus, a focus starts on the new one.

        Raises NotAJournalChannel, CannotViewChannel unless the member can see
        the channel, InvalidTaskTitle, InvalidNextStep, and TaskAlreadyRunning
        if another task runs than the one named (it started after the form opened).
        """


class EndTaskUseCase(ABC):
    @abstractmethod
    async def execute(self, request: EndTaskRequest) -> int:
        """End the member's running task, log its end, award its XP and badges, and return the end entry's ID.

        It stops the task's pomodoro timer, if one runs.

        Raises NotAJournalChannel, CannotViewChannel, InvalidText (too long),
        InvalidNextStep, and NoTaskRunning if no task runs, or not the one named.
        """
