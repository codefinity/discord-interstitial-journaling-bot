"""The nudger asks, every minute, which members to nudge now.

A member whose pomodoro timer runs isn't nudged: they are focusing (or
resting), and the timer announces its own end.
"""

from bot.core.domain.nudges import nudge_due
from bot.core.domain.timezones import local_time
from bot.core.ports.driven.chat_platform import ChatPlatform
from bot.core.ports.driven.clock import Clock
from bot.core.ports.driven.journal_reader import JournalReader
from bot.core.ports.driving.queries.settings import DueNudge, ListDueNudgesRequest, ListDueNudgesUseCase


class ListDueNudges(ListDueNudgesUseCase):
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

    async def execute(self, request: ListDueNudgesRequest) -> list[DueNudge]:
        now = self._clock.now()
        due = []
        for candidate in await self._reader.nudge_candidates():
            if candidate.timer_running:
                continue
            profile = candidate.profile
            channel_id = profile.nudge_channel_id
            if channel_id is None or channel_id not in self._journal_channel_ids:
                continue  # The channel was taken out of JOURNAL_CHANNEL_IDS since.
            if not nudge_due(
                profile.nudges,
                now=now,
                local_hour=local_time(now, profile.timezone).hour,
                last_entry_at=candidate.last_entry_at,
                last_nudged_at=profile.last_nudged_at,
                snoozed_until=profile.snoozed_until,
                ignored=profile.ignored_nudges,
            ):
                continue
            # A nudge mentions the member in the channel: only where they can still see it.
            channel = await self._platform.get_text_channel(channel_id)
            if channel is None or not await self._platform.can_view_channel(
                guild_id=channel.guild_id, channel_id=channel.channel_id, user_id=candidate.user_id
            ):
                continue
            due.append(DueNudge(user_id=candidate.user_id, channel_id=channel.channel_id))
        return due
