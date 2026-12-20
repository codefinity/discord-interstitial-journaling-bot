"""A member takes back an entry (Undo): a mis-tap shouldn't stay in their journal.

A journal is personal, so members may delete their own entries at any time.
Badges the entry unlocked stay unlocked: a reward is never taken away.

A task's start and end are entries too, but undoing them changes the task:
undoing the start deletes the task, which is only allowed while nothing else
was logged in it (its logs need their parent); undoing the end makes the task
run again, which is only allowed while no other task runs (one at a time).
A start that switched tasks undoes the whole switch: the task it ended runs
again.
"""

from bot.core.domain.entry import Entry, EntryKind
from bot.core.domain.errors import CannotUndoTask, EntryNotFound
from bot.core.domain.task import is_switch
from bot.core.ports.driven.entry_repository import EntryRepository
from bot.core.ports.driven.task_repository import TaskRepository
from bot.core.ports.driving.commands.journaling import DeleteEntryRequest, DeleteEntryUseCase


class DeleteEntry(DeleteEntryUseCase):
    def __init__(self, *, entries: EntryRepository, tasks: TaskRepository) -> None:
        self._entries = entries
        self._tasks = tasks

    async def execute(self, request: DeleteEntryRequest) -> None:
        entry = await self._entries.get(request.entry_id)
        # Someone else's entry is as good as missing: they need not know it exists.
        if entry is None or entry.user_id != request.user_id:
            raise EntryNotFound
        if entry.kind is EntryKind.START and entry.task_id is not None:
            if await self._tasks.count_entries(entry.task_id) > 1:
                raise CannotUndoTask
            deleted = await self._tasks.delete_task(entry.task_id)
            if deleted:
                await self._resume_switched_from(entry)
        elif entry.kind is EntryKind.END and entry.task_id is not None:
            if await self._tasks.running(request.user_id) is not None:
                raise CannotUndoTask
            deleted = await self._tasks.reopen(entry.task_id, end_entry_id=entry.entry_id)
        else:
            deleted = await self._entries.delete(request.entry_id)
        if not deleted:
            raise EntryNotFound  # Undone by another click in the meantime.

    async def _resume_switched_from(self, start: Entry) -> None:
        """If the undone start switched from a task, make that task run again, as before the switch."""
        ended = await self._entries.latest(start.user_id)
        if ended is not None and ended.task_id is not None and is_switch(ended, start):
            await self._tasks.reopen(ended.task_id, end_entry_id=ended.entry_id)
