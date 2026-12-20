"""What the forms remind the member of: where they left off, and the task they are on.

"Last time your next step was: open the doc" closes the loop the last entry
opened, and "back from your break" tells them how long it lasted. Working
memory doesn't have to hold either. The running task (or none) decides which
form a log button opens: with no task running, the bot asks for one first. The
start form offers the member's recent tasks, to pick one instead of typing it.
"""

from bot.core.domain.task import RECENT_TASKS
from bot.core.domain.timezones import local_time
from bot.core.ports.driven.clock import Clock
from bot.core.ports.driven.journal_reader import JournalReader
from bot.core.ports.driving.queries.journaling import GetLogPromptRequest, GetLogPromptUseCase, LogPrompt
from bot.core.use_cases.progress import member_timezone


class GetLogPrompt(GetLogPromptUseCase):
    def __init__(self, *, reader: JournalReader, clock: Clock) -> None:
        self._reader = reader
        self._clock = clock

    async def execute(self, request: GetLogPromptRequest) -> LogPrompt:
        last = await self._reader.latest_entry(request.user_id)
        task = await self._reader.running_task(request.user_id)
        now = self._clock.now()
        on_task_for = now - task.started_at if task is not None else None
        recent = tuple(await self._reader.recent_task_titles(request.user_id, limit=RECENT_TASKS))
        if last is None:
            return LogPrompt(
                last=None, first_today=True, since_last=None, task=task, on_task_for=on_task_for, recent_tasks=recent
            )
        today = local_time(now, await member_timezone(self._reader, request.user_id)).date()
        return LogPrompt(
            last=last,
            first_today=last.local_day != today,
            since_last=now - last.logged_at,
            task=task,
            on_task_for=on_task_for,
            recent_tasks=recent,
        )
