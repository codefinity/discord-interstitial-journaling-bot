"""A member downloads their whole journal. It is theirs."""

from bot.core.ports.driven.journal_reader import JournalReader
from bot.core.ports.driving.queries.review import ExportJournalRequest, ExportJournalUseCase, JournalExport
from bot.core.use_cases.progress import member_timezone


class ExportJournal(ExportJournalUseCase):
    def __init__(self, *, reader: JournalReader) -> None:
        self._reader = reader

    async def execute(self, request: ExportJournalRequest) -> JournalExport:
        return JournalExport(
            timezone=await member_timezone(self._reader, request.user_id),
            entries=tuple(await self._reader.all_entries(request.user_id)),
            focuses=await self._reader.focus_counts(request.user_id),
        )
