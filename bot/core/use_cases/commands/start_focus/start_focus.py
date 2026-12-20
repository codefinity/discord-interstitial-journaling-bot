"""A member starts a pomodoro focus on their running task (or skips the rest of a break to start the next one).

The focus's end is announced in the channel it was started in, so the member
must be able to see it.
"""

from bot.core.domain.errors import NoTaskRunning
from bot.core.ports.driven.chat_platform import ChatPlatform
from bot.core.ports.driven.clock import Clock
from bot.core.ports.driven.pomodoro_repository import PomodoroRepository
from bot.core.ports.driven.task_repository import TaskRepository
from bot.core.ports.driving.commands.pomodoro import StartFocusRequest, StartFocusUseCase
from bot.core.use_cases.access import require_journal_channel, require_viewer
from bot.core.use_cases.timers import TimerKeeper


class StartFocus(StartFocusUseCase):
    def __init__(
        self,
        *,
        platform: ChatPlatform,
        tasks: TaskRepository,
        pomodoros: PomodoroRepository,
        clock: Clock,
        journal_channel_ids: frozenset[int],
    ) -> None:
        self._platform = platform
        self._tasks = tasks
        self._timers = TimerKeeper(pomodoros=pomodoros)
        self._clock = clock
        self._journal_channel_ids = journal_channel_ids

    async def execute(self, request: StartFocusRequest) -> int:
        channel = await require_journal_channel(self._platform, self._journal_channel_ids, request.channel_id)
        await require_viewer(self._platform, channel, request.user_id)
        task = await self._tasks.running(request.user_id)
        if task is None:
            raise NoTaskRunning
        return await self._timers.start_focus(
            user_id=request.user_id, task_id=task.task_id, channel=channel, at=self._clock.now()
        )
