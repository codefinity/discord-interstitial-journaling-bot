"""A member tells the bot their timezone, so their days (and streaks) start at their midnight.

Entries keep the day they were logged on: changing the timezone later doesn't
move them.
"""

from bot.core.domain.timezones import resolve_timezone
from bot.core.ports.driven.profile_repository import ProfileRepository
from bot.core.ports.driving.commands.settings import SetTimezoneRequest, SetTimezoneUseCase


class SetTimezone(SetTimezoneUseCase):
    def __init__(self, *, profiles: ProfileRepository) -> None:
        self._profiles = profiles

    async def execute(self, request: SetTimezoneRequest) -> None:
        timezone = resolve_timezone(request.timezone)  # UnknownTimezone
        await self._profiles.save_timezone(request.user_id, timezone)
