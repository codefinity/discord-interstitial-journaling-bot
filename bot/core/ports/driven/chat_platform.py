"""Port for what the core needs to know from Discord: its channels, and who can see them.

Discord owns channels, servers, members and permissions, so the core asks for
them each time instead of keeping a copy (see docs/Architecture.md).
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass


@dataclass(frozen=True)
class ChannelInfo:
    """A text channel the bot can see."""

    channel_id: int
    guild_id: int
    name: str


class ChatPlatform(ABC):
    @abstractmethod
    async def get_text_channel(self, channel_id: int) -> ChannelInfo | None:
        """Return the text channel, or None if it is not a text channel the bot can see."""

    @abstractmethod
    async def can_view_channel(self, *, guild_id: int, channel_id: int, user_id: int) -> bool:
        """Whether the user is in the server and can see the channel. False if either is gone."""
