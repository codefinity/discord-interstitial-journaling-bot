"""A member snoozes their nudges: deep in focus, or just not now."""

from datetime import timedelta

from bot.core.domain.nudges import check_snooze
from bot.core.ports.driven.clock import Clock
from bot.core.ports.driven.profile_repository import ProfileRepository
from bot.core.ports.driving.commands.settings import SnoozeNudgesRequest, SnoozeNudgesUseCase


class SnoozeNudges(SnoozeNudgesUseCase):
    def __init__(self, *, profiles: ProfileRepository, clock: Clock) -> None:
        self._profiles = profiles
        self._clock = clock

    async def execute(self, request: SnoozeNudgesRequest) -> None:
        minutes = check_snooze(request.minutes)
        await self._profiles.snooze(request.user_id, until=self._clock.now() + timedelta(minutes=minutes))
