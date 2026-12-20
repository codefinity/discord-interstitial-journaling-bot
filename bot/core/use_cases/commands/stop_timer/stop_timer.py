"""A member stops their pomodoro timer: a focus or a break, whichever runs."""

from bot.core.ports.driven.clock import Clock
from bot.core.ports.driven.pomodoro_repository import PomodoroRepository
from bot.core.ports.driving.commands.pomodoro import StopTimerRequest, StopTimerUseCase
from bot.core.use_cases.timers import TimerKeeper


class StopTimer(StopTimerUseCase):
    def __init__(self, *, pomodoros: PomodoroRepository, clock: Clock) -> None:
        self._timers = TimerKeeper(pomodoros=pomodoros)
        self._clock = clock

    async def execute(self, request: StopTimerRequest) -> None:
        await self._timers.stop(request.user_id, at=self._clock.now())
