"""What the commands that start or stop pomodoro timers share (StartTask, EndTask, LogEntry, StartFocus, StopTimer).

A member has one timer at most, in a task. Starting a focus ends a break that
runs (the member skips it); ending or switching the task, or taking a break,
stops the timer. Only commands use this module: it uses the write side.
"""

from datetime import datetime

from bot.core.domain.pomodoro import Phase, closing_time, focus_timer
from bot.core.ports.driven.chat_platform import ChannelInfo
from bot.core.ports.driven.pomodoro_repository import PomodoroRepository


class TimerKeeper:
    def __init__(self, *, pomodoros: PomodoroRepository) -> None:
        self._pomodoros = pomodoros

    async def start_focus(self, *, user_id: int, task_id: int, channel: ChannelInfo, at: datetime) -> int:
        """Start a focus on the task now and return its ID, or return the ID of the task's focus that still runs."""
        live = await self._pomodoros.live_timer(user_id)
        if live is not None:
            if live.phase is Phase.FOCUS and live.task_id == task_id and at < live.ends_at:
                return live.timer_id
            await self._pomodoros.close_timer(live.timer_id, at=closing_time(live, at))
        settings = await self._pomodoros.get_pomodoro(user_id)
        timer = focus_timer(
            settings,
            user_id=user_id,
            task_id=task_id,
            guild_id=channel.guild_id,
            channel_id=channel.channel_id,
            completed_focuses=await self._pomodoros.completed_focuses(task_id),
            at=at,
        )
        timer_id = await self._pomodoros.start_timer(timer)
        if timer_id is None:  # Another click started one since: that one runs.
            live = await self._pomodoros.live_timer(user_id)
            if live is None:
                raise RuntimeError(f"Could not start a focus for member {user_id}")
            return live.timer_id
        return timer_id

    async def stop(self, user_id: int, *, at: datetime, focus_only: bool = False) -> None:
        """Stop the member's running timer at this time (only a focus, if focus_only)."""
        live = await self._pomodoros.live_timer(user_id)
        if live is None or (focus_only and live.phase is not Phase.FOCUS):
            return
        await self._pomodoros.close_timer(live.timer_id, at=closing_time(live, at))

    async def focus_done_since(self, user_id: int, *, since: datetime | None, now: datetime) -> bool:
        """Whether a focus ran its full length after since (the member's previous entry; None for none).

        A focus whose time is up counts even before the bot has closed it.
        """
        ended = await self._pomodoros.last_focus_completed_at(user_id)
        live = await self._pomodoros.live_timer(user_id)
        if live is not None and live.phase is Phase.FOCUS and live.ends_at <= now:
            ended = live.ends_at
        return ended is not None and ended <= now and (since is None or ended > since)
