"""The card with the journal's buttons, kept as the newest message of each journal channel.

Discord tells a bot nothing when a member opens a text channel, and a bot can
show a message to one member alone only in reply to that member's own
interaction. So the bot keeps a card in each journal channel, below every other
message, where members see it as soon as they open the channel: one tap away
from logging, at any moment. The card is the same for everyone; what a member
logs, and the replies, are for them alone.

When the bot connects, it checks each journal channel: it keeps its card if it
is the newest message, and otherwise posts a new card and deletes the old one.
When a message arrives in a journal channel (a member's, a shared entry, a
nudge), it does the same once the channel has been quiet for REPOST_DELAY
seconds, so that it doesn't interrupt. It finds its card again after a restart
by the Log button's custom ID, among the channel's last CARD_SEARCH_LIMIT
messages, so nothing is stored.

This needs Send Messages, Embed Links and Read Message History in the journal
channels. Without them the bot logs which are missing, once per channel, and
members can still use the slash commands. A bot may delete its own messages
without Manage Messages.
"""

import asyncio
import logging

import discord

from bot.adapters.driving.discord.ui.home import CARD_DESCRIPTION, CARD_TITLE, card_embed, card_view
from bot.adapters.driving.discord.ui.journal import log_custom_id
from bot.core.domain.entry import EntryKind

log = logging.getLogger(__name__)

REPOST_DELAY = 10.0  # seconds without a new message before the card moves below them
CARD_SEARCH_LIMIT = 50  # how many of the channel's newest messages to look through for the card

# Besides View Channels, which the bot needs to work in the channel at all.
NEEDED_PERMISSIONS = {
    "send_messages": "Send Messages",
    "embed_links": "Embed Links",
    "read_message_history": "Read Message History",
}


def missing_permissions(channel: discord.TextChannel, needed: dict[str, str] = NEEDED_PERMISSIONS) -> list[str]:
    """The permissions the bot lacks in the channel to post there (the card, hints, nudges, shared entries)."""
    granted = channel.permissions_for(channel.guild.me)
    return [name for flag, name in needed.items() if not getattr(granted, flag)]


def is_card(message: discord.Message, *, bot_id: int) -> bool:
    """Whether the message is the bot's card: the bot's own message with the Log a moment button."""
    if message.author.id != bot_id:
        return False
    custom_id = log_custom_id(EntryKind.NOTE)
    return any(
        getattr(child, "custom_id", None) == custom_id
        for row in message.components
        for child in getattr(row, "children", ())
    )


def shows_current_text(message: discord.Message) -> bool:
    return any(embed.title == CARD_TITLE and embed.description == CARD_DESCRIPTION for embed in message.embeds)


class ChannelCards:
    """Keeps the card the newest message of each journal channel."""

    def __init__(self, *, delay: float = REPOST_DELAY) -> None:
        self.delay = delay
        self._locks: dict[int, asyncio.Lock] = {}
        self._last_message_at: dict[int, float] = {}
        self._messages_seen: dict[int, int] = {}
        self._movers: dict[int, asyncio.Task[None]] = {}
        self._warned: set[int] = set()

    async def refresh(self, channel: discord.TextChannel) -> None:
        """Make the card the newest message of the channel. Logs Discord's refusals instead of raising them."""
        missing = missing_permissions(channel)
        if missing:
            if channel.id not in self._warned:
                self._warned.add(channel.id)
                log.warning(
                    "Can't keep the journal card in channel %r (%s): give the bot %s there. "
                    "Members can still use the slash commands.",
                    channel.name,
                    channel.id,
                    ", ".join(missing),
                )
            return
        self._warned.discard(channel.id)
        async with self._locks.setdefault(channel.id, asyncio.Lock()):
            try:
                await self._keep_card_newest(channel)
            except discord.HTTPException:
                log.warning(
                    "Could not update the journal card in channel %r (%s)", channel.name, channel.id, exc_info=True
                )

    async def _keep_card_newest(self, channel: discord.TextChannel) -> None:
        bot_id = channel.guild.me.id
        newest: discord.Message | None = None
        cards: list[discord.Message] = []  # newest first
        async for message in channel.history(limit=CARD_SEARCH_LIMIT):
            if newest is None:
                newest = message
            if is_card(message, bot_id=bot_id):
                cards.append(message)

        if cards and newest is not None and cards[0].id == newest.id:
            card, old = cards[0], cards[1:]
            if not shows_current_text(card):  # The text has changed since it was posted.
                await card.edit(embed=card_embed(), view=card_view())
        else:
            await channel.send(embed=card_embed(), view=card_view())
            old = cards
        for message in old:
            try:
                await message.delete()
            except discord.NotFound:
                pass  # Someone deleted it already.

    def message_arrived(self, channel: discord.TextChannel) -> None:
        """A message was posted in the channel: move the card below once the channel has been quiet for a while."""
        self._last_message_at[channel.id] = asyncio.get_running_loop().time()
        self._messages_seen[channel.id] = self._messages_seen.get(channel.id, 0) + 1
        mover = self._movers.get(channel.id)
        if mover is None or mover.done():
            self._movers[channel.id] = asyncio.create_task(
                self._move_when_quiet(channel), name=f"journal-card-{channel.id}"
            )

    async def _move_when_quiet(self, channel: discord.TextChannel) -> None:
        loop = asyncio.get_running_loop()
        while True:
            wait = self._last_message_at[channel.id] + self.delay - loop.time()
            if wait > 0:
                await asyncio.sleep(wait)
                continue
            seen = self._messages_seen[channel.id]
            try:
                await self.refresh(channel)
            except Exception:  # A task's errors are otherwise lost.
                log.exception("Could not move the journal card in channel %s", channel.id)
                return
            if self._messages_seen[channel.id] == seen:
                return  # No message arrived while the card was moving, so it is the newest.

    def close(self) -> None:
        """Stop waiting to move cards, when the bot shuts down."""
        for mover in self._movers.values():
            mover.cancel()
        self._movers.clear()
