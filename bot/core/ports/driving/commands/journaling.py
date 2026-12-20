"""Command ports for writing the journal: logging an entry, and taking one back."""

from abc import ABC, abstractmethod
from dataclasses import dataclass

from bot.core.domain.entry import EntryKind, Mood


@dataclass(frozen=True)
class LogEntryRequest:
    user_id: int
    channel_id: int
    """The journal channel the member logged in."""
    kind: EntryKind
    text: str | None = None
    next_step: str | None = None
    mood: Mood | None = None


@dataclass(frozen=True)
class DeleteEntryRequest:
    user_id: int
    entry_id: int


class LogEntryUseCase(ABC):
    @abstractmethod
    async def execute(self, request: LogEntryRequest) -> int:
        """Save the entry in the member's journal, award its XP and badges, and return its ID.

        A moment, a break or a drift goes in the member's running task; a
        wrap-up or a reflection in no task. Tasks start and end with StartTask
        and EndTask, not here (ValueError). A break stops a pomodoro focus that
        runs (not a pomodoro break).

        Raises NotAJournalChannel, CannotViewChannel unless the member can see
        the channel, InvalidText (missing for a note, wrap or reflection, or too
        long), InvalidNextStep, and NoTaskRunning for a moment, a break or a
        drift while no task runs.
        """


class DeleteEntryUseCase(ABC):
    @abstractmethod
    async def execute(self, request: DeleteEntryRequest) -> None:
        """Delete one of the member's entries (Undo). Raises EntryNotFound unless it is theirs.

        Undoing a task's start deletes the task, if nothing else was logged in
        it yet (and if the start switched from a task, that task runs again);
        undoing its end makes it run again, if no other task runs. Otherwise it
        raises CannotUndoTask.
        """
