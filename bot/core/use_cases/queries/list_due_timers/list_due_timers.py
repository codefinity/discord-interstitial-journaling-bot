"""The ticker asks, every few seconds, which timers have run out.

Each is announced in the channel its timer was started in, with a mention, so
only while that is still a journal channel the member can see.
"""

from bot.core.domain.pomodoro import is_late
from bot.core.ports.driven.chat_platform import ChatPlatform
from bot.core.ports.driven.clock import Clock
from bot.core.ports.driven.journal_reader import JournalReader
from bot.core.ports.driving.queries.pomodoro import DueTimer, ListDueTimersRequest, ListDueTimersUseCase


class ListDueTimers(ListDueTimersUseCase):
    def __init__(
        self,
        *,
        platform: ChatPlatform,
        reader: JournalReader,
        clock: Clock,
        journal_channel_ids: frozenset[int],
    ) -> None:
        self._platform = platform
        self._reader = reader
        self._clock = clock
        self._journal_channel_ids = journal_channel_ids

    async def execute(self, request: ListDueTimersRequest) -> list[DueTimer]:
        now = self._clock.now()
        due = []
        for record in await self._reader.live_timers():
            timer = record.timer
            if timer.ends_at > now:
                continue
            due.append(
                DueTimer(
                    user_id=record.user_id,
                    timer_id=timer.timer_id,
                    phase=timer.phase,
                    round=timer.round,
                    channel_id=await self._channel_for(timer.channel_id, record.user_id),
                    late=is_late(timer.ends_at, now),
                )
            )
        return due

    async def _channel_for(self, channel_id: int, user_id: int) -> int | None:
        if channel_id not in self._journal_channel_ids:
            return None  # Taken out of JOURNAL_CHANNEL_IDS since.
        channel = await self._platform.get_text_channel(channel_id)
        if channel is None or not await self._platform.can_view_channel(
            guild_id=channel.guild_id, channel_id=channel.channel_id, user_id=user_id
        ):
            return None
        return channel.channel_id
