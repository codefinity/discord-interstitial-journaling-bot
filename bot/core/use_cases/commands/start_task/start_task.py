"""A member starts a task: they name what they are about to work on, and its tiny first step.

The task becomes the parent of every moment, break and drift they log until
they end it. A member works on one task at a time, so starting one while
another runs is a switch: the running task ends, with an end entry logged at
the same moment as the new start (domain.task.is_switch), and its pomodoro
timer stops. With focus, a pomodoro focus starts on the new task.
"""

from datetime import datetime

from bot.core.domain.entry import EntryKind, clean_next_step
from bot.core.domain.errors import TaskAlreadyRunning
from bot.core.domain.task import NewTask, Task, clean_title
from bot.core.ports.driven.chat_platform import ChannelInfo
from bot.core.ports.driven.achievement_repository import AchievementRepository
from bot.core.ports.driven.chat_platform import ChatPlatform
from bot.core.ports.driven.clock import Clock
from bot.core.ports.driven.entry_repository import EntryRepository
from bot.core.ports.driven.pomodoro_repository import PomodoroRepository
from bot.core.ports.driven.profile_repository import ProfileRepository
from bot.core.ports.driven.task_repository import TaskRepository
from bot.core.ports.driving.commands.tasks import StartTaskRequest, StartTaskUseCase
from bot.core.use_cases.access import require_journal_channel, require_viewer
from bot.core.use_cases.recording import EntryRecorder
from bot.core.use_cases.timers import TimerKeeper


class StartTask(StartTaskUseCase):
    def __init__(
        self,
        *,
        platform: ChatPlatform,
        entries: EntryRepository,
        profiles: ProfileRepository,
        achievements: AchievementRepository,
        tasks: TaskRepository,
        pomodoros: PomodoroRepository,
        clock: Clock,
        journal_channel_ids: frozenset[int],
    ) -> None:
        self._platform = platform
        self._tasks = tasks
        self._recorder = EntryRecorder(
            entries=entries, profiles=profiles, achievements=achievements, pomodoros=pomodoros, clock=clock
        )
        self._timers = TimerKeeper(pomodoros=pomodoros)
        self._journal_channel_ids = journal_channel_ids

    async def execute(self, request: StartTaskRequest) -> int:
        channel = await require_journal_channel(self._platform, self._journal_channel_ids, request.channel_id)
        await require_viewer(self._platform, channel, request.user_id)
        title = clean_title(request.title)
        first_step = clean_next_step(request.first_step)
        running = await self._tasks.running(request.user_id)
        # A form names the task it ends: it must not end one started after it opened.
        if running is not None and running.task_id != request.ending_task_id:
            raise TaskAlreadyRunning(running.title)
        ended_at = await self._end(running, request.user_id, channel) if running is not None else None

        draft = await self._recorder.draft(
            user_id=request.user_id,
            channel=channel,
            kind=EntryKind.START,
            text=None,
            next_step=first_step,
            mood=request.mood,
            task_id=None,  # The repository sets it to the new task's.
            at=ended_at,
        )
        task = NewTask(
            user_id=request.user_id,
            guild_id=channel.guild_id,
            channel_id=channel.channel_id,
            title=title,
            started_at=draft.entry.logged_at,
        )
        entry_id = await self._tasks.start(task, draft.entry)
        if entry_id is None:  # Another start won the race since the check.
            await self._refuse_if_running(request.user_id)
            raise TaskAlreadyRunning(title)
        await self._recorder.saved(draft, entry_id)
        if request.focus:
            started = await self._tasks.running(request.user_id)
            if started is not None:
                await self._timers.start_focus(
                    user_id=request.user_id, task_id=started.task_id, channel=channel, at=draft.entry.logged_at
                )
        return entry_id

    async def _end(self, task: Task, user_id: int, channel: ChannelInfo) -> datetime | None:
        """End the running task for a switch, and return the moment it ended (None if another click ended it)."""
        draft = await self._recorder.draft(
            user_id=user_id,
            channel=channel,
            kind=EntryKind.END,
            text=None,
            next_step=None,
            mood=None,
            task_id=task.task_id,
            task_started_at=task.started_at,
        )
        entry_id = await self._tasks.end(task.task_id, draft.entry)
        if entry_id is None:
            return None
        await self._timers.stop(user_id, at=draft.entry.logged_at)
        await self._recorder.saved(draft, entry_id)
        return draft.entry.logged_at

    async def _refuse_if_running(self, user_id: int) -> None:
        running = await self._tasks.running(user_id)
        if running is not None:
            raise TaskAlreadyRunning(running.title)
