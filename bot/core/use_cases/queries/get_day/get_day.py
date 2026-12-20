"""A member's timeline of one day: every entry with its time and task, and the gaps between them."""

from bot.core.ports.driven.clock import Clock
from bot.core.ports.driven.journal_reader import JournalReader
from bot.core.ports.driving.queries.journaling import DayView, GetDayRequest, GetDayUseCase
from bot.core.use_cases.progress import member_timezone, progress_of, today_for


class GetDay(GetDayUseCase):
    def __init__(self, *, reader: JournalReader, clock: Clock) -> None:
        self._reader = reader
        self._clock = clock

    async def execute(self, request: GetDayRequest) -> DayView:
        today = today_for(await member_timezone(self._reader, request.user_id), self._clock)
        day = today if request.day is None else min(request.day, today)  # There is nothing after today.
        entries = await self._reader.entries_between(request.user_id, day, day)
        totals = await self._reader.totals(request.user_id, today=today)
        return DayView(
            day=day,
            today=today,
            entries=tuple(entries),
            progress=progress_of(totals, today),
            running_task=await self._reader.running_task(request.user_id),
        )
