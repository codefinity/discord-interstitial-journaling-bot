"""A member turns the pomodoro timer on or off, and picks its focus and break lengths."""

from bot.core.domain.pomodoro import PomodoroSettings, check_pomodoro_settings
from bot.core.ports.driven.pomodoro_repository import PomodoroRepository
from bot.core.ports.driving.commands.pomodoro import SetPomodoroRequest, SetPomodoroUseCase


class SetPomodoro(SetPomodoroUseCase):
    def __init__(self, *, pomodoros: PomodoroRepository) -> None:
        self._pomodoros = pomodoros

    async def execute(self, request: SetPomodoroRequest) -> None:
        settings = check_pomodoro_settings(
            PomodoroSettings(
                enabled=request.enabled,
                focus_minutes=request.focus_minutes,
                short_break_minutes=request.short_break_minutes,
                long_break_minutes=request.long_break_minutes,
            )
        )
        await self._pomodoros.save_pomodoro(request.user_id, settings)
