"""A member's journey: level, streak, badges unlocked, and the badges they are closest to."""

from bot.core.domain.achievements import Metrics, next_goals
from bot.core.ports.driven.clock import Clock
from bot.core.ports.driven.journal_reader import JournalReader
from bot.core.ports.driving.queries.review import (
    GetProgressRequest,
    GetProgressUseCase,
    ProgressCard,
    UnlockedAchievement,
)
from bot.core.use_cases.progress import member_timezone, progress_of, today_for


class GetProgress(GetProgressUseCase):
    def __init__(self, *, reader: JournalReader, clock: Clock) -> None:
        self._reader = reader
        self._clock = clock

    async def execute(self, request: GetProgressRequest) -> ProgressCard:
        today = today_for(await member_timezone(self._reader, request.user_id), self._clock)
        totals = await self._reader.totals(request.user_id, today=today)
        records = await self._reader.achievements(request.user_id)
        progress = progress_of(totals, today)
        metrics = Metrics(
            entries=totals.entries,
            next_steps=totals.next_steps,
            drifts=totals.drifts,
            streak=progress.streak.current,
            entries_today=totals.entries_today,
        )
        return ProgressCard(
            progress=progress,
            unlocked=tuple(UnlockedAchievement(record.achievement, record.unlocked_at) for record in records),
            goals=tuple(next_goals(metrics, {record.achievement for record in records})),
            entries=totals.entries,
            next_steps=totals.next_steps,
            drifts=totals.drifts,
            active_days=len(totals.active_days),
            first_day=totals.active_days[0] if totals.active_days else None,
            tasks_done=totals.tasks_done,
            focuses=totals.focuses,
        )
