"""A member's settings: their timezone (with the time it gives, to check it), their nudges, and the pomodoro timer."""

from bot.core.domain.nudges import NUDGES_OFF
from bot.core.domain.timezones import local_time
from bot.core.ports.driven.clock import Clock
from bot.core.ports.driven.journal_reader import JournalReader
from bot.core.ports.driving.queries.settings import GetSettingsRequest, GetSettingsUseCase, SettingsView


class GetSettings(GetSettingsUseCase):
    def __init__(self, *, reader: JournalReader, clock: Clock) -> None:
        self._reader = reader
        self._clock = clock

    async def execute(self, request: GetSettingsRequest) -> SettingsView:
        profile = await self._reader.profile(request.user_id)
        pomodoro = await self._reader.pomodoro_settings(request.user_id)
        now = self._clock.now()
        if profile is None:
            return SettingsView(
                timezone=None,
                local_now=local_time(now, None),
                nudges=NUDGES_OFF,
                nudge_channel_id=None,
                snoozed_until=None,
                pomodoro=pomodoro,
            )
        snoozed = profile.snoozed_until is not None and profile.snoozed_until > now
        return SettingsView(
            timezone=profile.timezone,
            local_now=local_time(now, profile.timezone),
            nudges=profile.nudges,
            nudge_channel_id=profile.nudge_channel_id,
            snoozed_until=profile.snoozed_until if snoozed else None,
            pomodoro=pomodoro,
        )
