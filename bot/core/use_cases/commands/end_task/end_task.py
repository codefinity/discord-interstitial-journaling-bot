"""A member ends their task: what got done, how they feel, and what's next.

This is the switch interstitial journaling is about. Every part is optional,
so ending takes one tap if that is all there is room for; what's next becomes
the name the bot offers for the next task. Ending a task stops its pomodoro
timer.
"""

from bot.core.domain.entry import EntryKind, clean_next_step, clean_text
from bot.core.domain.errors import NoTaskRunning
from bot.core.ports.driven.achievement_repository import AchievementRepository
from bot.core.ports.driven.chat_platform import ChatPlatform
from bot.core.ports.driven.clock import Clock
from bot.core.ports.driven.entry_repository import EntryRepository
from bot.core.ports.driven.pomodoro_repository import PomodoroRepository
from bot.core.ports.driven.profile_repository import ProfileRepository
from bot.core.ports.driven.task_repository import TaskRepository
from bot.core.ports.driving.commands.tasks import EndTaskRequest, EndTaskUseCase
from bot.core.use_cases.access import require_journal_channel, require_viewer
from bot.core.use_cases.recording import EntryRecorder
from bot.core.use_cases.timers import TimerKeeper


class EndTask(EndTaskUseCase):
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

    async def execute(self, request: EndTaskRequest) -> int:
        channel = await require_journal_channel(self._platform, self._journal_channel_ids, request.channel_id)
        await require_viewer(self._platform, channel, request.user_id)
        done = clean_text(request.done, required=False)
        next_step = clean_next_step(request.next_step)

        task = await self._tasks.running(request.user_id)
        # An old form must not end the task that replaced the one it showed.
        if task is None or (request.task_id is not None and task.task_id != request.task_id):
            raise NoTaskRunning
        draft = await self._recorder.draft(
            user_id=request.user_id,
            channel=channel,
            kind=EntryKind.END,
            text=done,
            next_step=next_step,
            mood=request.mood,
            task_id=task.task_id,
            task_started_at=task.started_at,
        )
        entry_id = await self._tasks.end(task.task_id, draft.entry)
        if entry_id is None:  # Ended by another click since.
            raise NoTaskRunning
        await self._timers.stop(request.user_id, at=draft.entry.logged_at)
        await self._recorder.saved(draft, entry_id)
        return entry_id
