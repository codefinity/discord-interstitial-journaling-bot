"""What the forms remind the member of: where they left off, and the task they are on.

"Last time your next step was: open the doc" closes the loop the last entry
opened, and "back from your break" tells them how long it lasted. Working
memory doesn't have to hold either. The running task (or none) decides which
form a log button opens: with no task running, the bot asks for one first. The
start form offers the member's recent tasks, to pick one instead of typing it,
and the pomodoro timer if they turned it on. After a focus, the log form asks
what it got done.
"""

from datetime import datetime

from bot.core.domain.pomodoro import Phase
from bot.core.domain.task import RECENT_TASKS
from bot.core.domain.timezones import local_time
from bot.core.ports.driven.clock import Clock
from bot.core.ports.driven.journal_reader import JournalReader
from bot.core.ports.driving.queries.journaling import (
    EntryView,
    GetLogPromptRequest,
    GetLogPromptUseCase,
    LogPrompt,
    TimerView,
)
from bot.core.use_cases.progress import member_timezone


class GetLogPrompt(GetLogPromptUseCase):
    def __init__(self, *, reader: JournalReader, clock: Clock) -> None:
        self._reader = reader
        self._clock = clock

    async def execute(self, request: GetLogPromptRequest) -> LogPrompt:
        user_id = request.user_id
        last = await self._reader.latest_entry(user_id)
        task = await self._reader.running_task(user_id)
        now = self._clock.now()
        latest_timer = await self._reader.latest_timer(user_id)
        shared = dict(
            last=last,
            task=task,
            on_task_for=now - task.started_at if task is not None else None,
            recent_tasks=tuple(await self._reader.recent_task_titles(user_id, limit=RECENT_TASKS)),
            pomodoro=await self._reader.pomodoro_settings(user_id),
            timer=latest_timer if latest_timer is not None and latest_timer.live else None,
            focus_done=_unlogged(await self._reader.latest_timer(user_id, phase=Phase.FOCUS), last, now),
        )
        if last is None:
            return LogPrompt(first_today=True, since_last=None, **shared)
        today = local_time(now, await member_timezone(self._reader, user_id)).date()
        return LogPrompt(first_today=last.local_day != today, since_last=now - last.logged_at, **shared)


def _unlogged(focus: TimerView | None, last: EntryView | None, now: datetime) -> TimerView | None:
    """The focus, if it ran its full length (or its time is up) after the member's last entry; else None."""
    if focus is None or not (focus.completed or (focus.live and focus.ends_at <= now)):
        return None
    return focus if last is None or focus.ends_at > last.logged_at else None
