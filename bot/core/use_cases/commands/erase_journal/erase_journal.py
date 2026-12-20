"""A member erases their journal: every task, entry, badge and setting the bot keeps about them. It can't be undone."""

from bot.core.ports.driven.profile_repository import ProfileRepository
from bot.core.ports.driving.commands.settings import EraseJournalRequest, EraseJournalUseCase


class EraseJournal(EraseJournalUseCase):
    def __init__(self, *, profiles: ProfileRepository) -> None:
        self._profiles = profiles

    async def execute(self, request: EraseJournalRequest) -> None:
        await self._profiles.erase(request.user_id)
