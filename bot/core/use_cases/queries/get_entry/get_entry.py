"""One of a member's own entries, such as the one they choose to share in the channel."""

from bot.core.domain.errors import EntryNotFound
from bot.core.ports.driven.journal_reader import JournalReader
from bot.core.ports.driving.queries.journaling import EntryView, GetEntryRequest, GetEntryUseCase


class GetEntry(GetEntryUseCase):
    def __init__(self, *, reader: JournalReader) -> None:
        self._reader = reader

    async def execute(self, request: GetEntryRequest) -> EntryView:
        entry = await self._reader.entry(user_id=request.user_id, entry_id=request.entry_id)
        if entry is None:
            raise EntryNotFound  # Or someone else's, which they need not know apart.
        return entry
