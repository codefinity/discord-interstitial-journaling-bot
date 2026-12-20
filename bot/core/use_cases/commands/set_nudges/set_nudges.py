"""A member turns gentle nudges on in a journal channel, changes them, or turns them off."""

from bot.core.domain.nudges import NudgeSettings, check_nudge_settings
from bot.core.ports.driven.chat_platform import ChatPlatform
from bot.core.ports.driven.clock import Clock
from bot.core.ports.driven.profile_repository import ProfileRepository
from bot.core.ports.driving.commands.settings import SetNudgesRequest, SetNudgesUseCase
from bot.core.use_cases.access import require_journal_channel, require_viewer


class SetNudges(SetNudgesUseCase):
    def __init__(
        self,
        *,
        platform: ChatPlatform,
        profiles: ProfileRepository,
        clock: Clock,
        journal_channel_ids: frozenset[int],
    ) -> None:
        self._platform = platform
        self._profiles = profiles
        self._clock = clock
        self._journal_channel_ids = journal_channel_ids

    async def execute(self, request: SetNudgesRequest) -> None:
        settings = check_nudge_settings(
            NudgeSettings(
                interval_minutes=request.interval_minutes,
                start_hour=request.start_hour,
                end_hour=request.end_hour,
            )
        )
        channel_id = None
        if settings.enabled:
            # Nudges mention the member in the channel, so it must be one they can see.
            channel = await require_journal_channel(
                self._platform, self._journal_channel_ids, request.channel_id
            )
            await require_viewer(self._platform, channel, request.user_id)
            channel_id = channel.channel_id
        await self._profiles.save_nudges(
            request.user_id, settings, channel_id=channel_id, now=self._clock.now()
        )
