"""What the timer card shows: the focus or break that runs, how far it has gone, and what comes next."""

from bot.core.domain.pomodoro import focus_round
from bot.core.ports.driven.clock import Clock
from bot.core.ports.driven.journal_reader import JournalReader
from bot.core.ports.driving.queries.pomodoro import GetTimerRequest, GetTimerUseCase, TimerStatus


class GetTimer(GetTimerUseCase):
    def __init__(self, *, reader: JournalReader, clock: Clock) -> None:
        self._reader = reader
        self._clock = clock

    async def execute(self, request: GetTimerRequest) -> TimerStatus:
        task = await self._reader.running_task(request.user_id)
        latest = await self._reader.latest_timer(request.user_id)
        # A timer that ended still tells the card what happened last, but only in the task it belonged to.
        if latest is not None and not latest.live and (task is None or latest.task_id != task.task_id):
            latest = None
        return TimerStatus(
            now=self._clock.now(),
            settings=await self._reader.pomodoro_settings(request.user_id),
            task=task,
            timer=latest,
            next_round=focus_round(task.focuses if task is not None else 0),
        )
