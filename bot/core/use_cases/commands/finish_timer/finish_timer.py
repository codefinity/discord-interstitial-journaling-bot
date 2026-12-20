"""The ticker closes a timer whose time is up: a focus that ran out starts its break; a break, nothing.

The break starts the moment the focus ended, so the bot noticing a little late
doesn't stretch it. The next focus waits for the member: a tap, never a
surprise. A timer noticed long after it ran out (the bot was away) closes
with nothing after it.
"""

from bot.core.domain.pomodoro import Phase, break_after, is_late
from bot.core.ports.driven.clock import Clock
from bot.core.ports.driven.pomodoro_repository import PomodoroRepository
from bot.core.ports.driven.task_repository import TaskRepository
from bot.core.ports.driving.commands.pomodoro import FinishTimerRequest, FinishTimerUseCase


class FinishTimer(FinishTimerUseCase):
    def __init__(self, *, tasks: TaskRepository, pomodoros: PomodoroRepository, clock: Clock) -> None:
        self._tasks = tasks
        self._pomodoros = pomodoros
        self._clock = clock

    async def execute(self, request: FinishTimerRequest) -> int | None:
        now = self._clock.now()
        timer = await self._pomodoros.live_timer(request.user_id)
        if timer is None or timer.timer_id != request.timer_id or now < timer.ends_at:
            return None
        if not await self._pomodoros.close_timer(timer.timer_id, at=timer.ends_at):
            return None  # Stopped by the member in the meantime.
        if timer.phase is not Phase.FOCUS or is_late(timer.ends_at, now):
            return None
        task = await self._tasks.running(request.user_id)
        if task is None or task.task_id != timer.task_id:
            return None
        settings = await self._pomodoros.get_pomodoro(request.user_id)
        return await self._pomodoros.start_timer(break_after(timer, settings))
