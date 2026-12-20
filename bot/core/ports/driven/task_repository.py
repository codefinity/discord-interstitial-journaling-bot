"""Write side: port for members' tasks, the parents of the entries logged while they run.

Starting and ending a task each save the task's change and its entry together,
in one transaction, so a task never runs without its start entry, nor ends
without its end entry.
"""

from abc import ABC, abstractmethod

from bot.core.domain.entry import NewEntry
from bot.core.domain.task import NewTask, Task


class TaskRepository(ABC):
    @abstractmethod
    async def running(self, user_id: int) -> Task | None:
        """Return the member's running task, or None if they have none."""

    @abstractmethod
    async def start(self, task: NewTask, entry: NewEntry) -> int | None:
        """Save the task as the member's running task, with its start entry, and return the entry's ID.

        The entry's task_id is set to the new task's. Return None, and save
        nothing, if the member already has a task running.
        """

    @abstractmethod
    async def end(self, task_id: int, entry: NewEntry) -> int | None:
        """End the task at the entry's time, save its end entry, and return the entry's ID.

        Return None, and save nothing, if the task is not running.
        """

    @abstractmethod
    async def count_entries(self, task_id: int) -> int:
        """Return how many entries the task has, its start included."""

    @abstractmethod
    async def delete_task(self, task_id: int) -> bool:
        """Delete the task and its entries (badges they unlocked stay). Return False if it was already gone."""

    @abstractmethod
    async def reopen(self, task_id: int, *, end_entry_id: int) -> bool:
        """Delete the task's end entry and make it run again.

        Return False, and change nothing, if the end entry is gone or the
        member has another task running.
        """
