"""Answers the core's questions about Discord with discord.py (driven adapter for the ChatPlatform port).

It is kept apart from the event handlers in adapters/driving/discord/, even
though both use discord.py.
"""

import discord

from bot.core.ports.driven.chat_platform import ChannelInfo, ChatPlatform


class DiscordChatPlatform(ChatPlatform):
    def __init__(self, client: discord.Client) -> None:
        self._client = client

    async def get_text_channel(self, channel_id: int) -> ChannelInfo | None:
        channel = self._client.get_channel(channel_id)
        # Announcement channels are TextChannels too. Threads, forums and
        # voice channels are not journal channels.
        if not isinstance(channel, discord.TextChannel):
            return None
        return ChannelInfo(channel_id=channel.id, guild_id=channel.guild.id, name=channel.name)

    async def can_view_channel(self, *, guild_id: int, channel_id: int, user_id: int) -> bool:
        guild = self._client.get_guild(guild_id)
        if guild is None:
            return False
        member = await _get_member(guild, user_id)
        if member is None:
            return False
        channel = guild.get_channel(channel_id)
        return isinstance(channel, discord.TextChannel) and channel.permissions_for(member).view_channel


async def _get_member(guild: discord.Guild, user_id: int) -> discord.Member | None:
    """Return the member from the cache, or ask Discord. None if they are not in the server."""
    # With the Server Members intent, the cache holds every member once the
    # bot is ready. Asking Discord covers the moments before that.
    member = guild.get_member(user_id)
    if member is not None:
        return member
    try:
        return await guild.fetch_member(user_id)
    except discord.NotFound:
        return None
