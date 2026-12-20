"""A member logs a moment, a break or a drift in their running task (or a day's wrap-up, a weekly reflection).

The entry is stamped with the time and the member's own calendar day, earns
its XP at once, and unlocks any badge it reaches. A moment, a break or a drift
needs a running task: logs live inside the task they were logged during.
"""

from bot.core.domain.entry import clean_next_step, clean_text
from bot.core.domain.errors import NoTaskRunning
from bot.core.ports.driven.achievement_repository import AchievementRepository
from bot.core.ports.driven.chat_platform import ChatPlatform
from bot.core.ports.driven.clock import Clock
from bot.core.ports.driven.entry_repository import EntryRepository
from bot.core.ports.driven.profile_repository import ProfileRepository
from bot.core.ports.driven.task_repository import TaskRepository
from bot.core.ports.driving.commands.journaling import LogEntryRequest, LogEntryUseCase
from bot.core.use_cases.access import require_journal_channel, require_viewer
from bot.core.use_cases.recording import EntryRecorder


class LogEntry(LogEntryUseCase):
    def __init__(
        self,
        *,
        platform: ChatPlatform,
        entries: EntryRepository,
        profiles: ProfileRepository,
        achievements: AchievementRepository,
        tasks: TaskRepository,
        clock: Clock,
        journal_channel_ids: frozenset[int],
    ) -> None:
        self._platform = platform
        self._entries = entries
        self._tasks = tasks
        self._recorder = EntryRecorder(entries=entries, profiles=profiles, achievements=achievements, clock=clock)
        self._journal_channel_ids = journal_channel_ids

    async def execute(self, request: LogEntryRequest) -> int:
        if request.kind.in_task and not request.kind.logged_while_working:
            raise ValueError(f"A task's {request.kind} is logged by StartTask or EndTask, not LogEntry")
        channel = await require_journal_channel(self._platform, self._journal_channel_ids, request.channel_id)
        await require_viewer(self._platform, channel, request.user_id)
        text = clean_text(request.text, required=request.kind.needs_text)
        next_step = clean_next_step(request.next_step)

        task_id = None
        if request.kind.in_task:
            task = await self._tasks.running(request.user_id)
            if task is None:
                raise NoTaskRunning
            task_id = task.task_id
        draft = await self._recorder.draft(
            user_id=request.user_id,
            channel=channel,
            kind=request.kind,
            text=text,
            next_step=next_step,
            mood=request.mood,
            task_id=task_id,
        )
        entry_id = await self._entries.add(draft.entry)
        await self._recorder.saved(draft, entry_id)
        return entry_id
