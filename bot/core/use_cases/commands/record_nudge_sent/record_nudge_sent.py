"""The nudger posted a nudge: the next waits a whole interval, and longer while nudges go unanswered."""

from bot.core.ports.driven.clock import Clock
from bot.core.ports.driven.profile_repository import ProfileRepository
from bot.core.ports.driving.commands.settings import RecordNudgeSentRequest, RecordNudgeSentUseCase


class RecordNudgeSent(RecordNudgeSentUseCase):
    def __init__(self, *, profiles: ProfileRepository, clock: Clock) -> None:
        self._profiles = profiles
        self._clock = clock

    async def execute(self, request: RecordNudgeSentRequest) -> None:
        await self._profiles.record_nudge(request.user_id, at=self._clock.now())
