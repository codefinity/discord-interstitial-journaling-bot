"""A member takes back an entry (Undo): a mis-tap shouldn't stay in their journal.

A journal is personal, so members may delete their own entries at any time.
Badges the entry unlocked stay unlocked: a reward is never taken away.
"""

from bot.core.domain.errors import EntryNotFound
from bot.core.ports.driven.entry_repository import EntryRepository
from bot.core.ports.driving.commands.journaling import DeleteEntryRequest, DeleteEntryUseCase


class DeleteEntry(DeleteEntryUseCase):
    def __init__(self, *, entries: EntryRepository) -> None:
        self._entries = entries

    async def execute(self, request: DeleteEntryRequest) -> None:
        entry = await self._entries.get(request.entry_id)
        # Someone else's entry is as good as missing: they need not know it exists.
        if entry is None or entry.user_id != request.user_id:
            raise EntryNotFound
        if not await self._entries.delete(request.entry_id):
            raise EntryNotFound  # Undone by another click in the meantime.
