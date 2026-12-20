"""Checks shared by the use cases: which channels the bot works in, and who may use them.

Every check asks Discord through ChatPlatform when it runs, because Discord
owns servers, channels and permissions. The checks live here, in the core,
and not in the driving adapter: a button alone proves nothing.
"""

from bot.core.domain.errors import CannotViewChannel, NotAJournalChannel
from bot.core.ports.driven.chat_platform import ChannelInfo, ChatPlatform


async def require_journal_channel(
    platform: ChatPlatform, journal_channel_ids: frozenset[int], channel_id: int
) -> ChannelInfo:
    """Return the channel if it is a journal channel the bot can see, or raise NotAJournalChannel."""
    if channel_id not in journal_channel_ids:
        raise NotAJournalChannel
    channel = await platform.get_text_channel(channel_id)
    if channel is None:
        raise NotAJournalChannel
    return channel


async def require_viewer(platform: ChatPlatform, channel: ChannelInfo, user_id: int) -> None:
    """Raise CannotViewChannel unless the user is in the channel's server and can see it."""
    if not await platform.can_view_channel(
        guild_id=channel.guild_id, channel_id=channel.channel_id, user_id=user_id
    ):
        raise CannotViewChannel
