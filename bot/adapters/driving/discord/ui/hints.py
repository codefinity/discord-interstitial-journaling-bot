"""The privacy hint: a short reply to a member who writes in a journal channel.

A member who types in the channel may mean to journal, but what they type is
public. So the bot replies, once a day per member and channel, that their
journal can be private: tap Log a moment, or use /log. Its reply is public
(a bot can't answer a message privately), doesn't ping, and deletes itself
after HINT_LIFETIME. Only ordinary messages and replies get it: not bots,
webhooks, or Discord's own notices. The bot never reads the message's text
(that would need the privileged Message Content intent).

Remembered in memory only, so after a restart a member may get it again.
"""

import logging
import time

import discord

from bot.adapters.driving.discord.ui import theme
from bot.adapters.driving.discord.ui.channel_card import missing_permissions

log = logging.getLogger(__name__)

HINT_INTERVAL = 24 * 60 * 60  # seconds before the same member gets the hint again in the same channel
HINT_LIFETIME = 120  # seconds before the hint deletes itself
HINTED_MESSAGES = (discord.MessageType.default, discord.MessageType.reply)


class LogHints:
    def __init__(self, *, interval: float = HINT_INTERVAL) -> None:
        self.interval = interval
        self.log_command = "`/log`"  # the client sets the clickable mention once the command is synced
        self._last_hint: dict[tuple[int, int], float] = {}  # (channel ID, member ID) -> when

    def due(self, channel_id: int, member_id: int, now: float | None = None) -> bool:
        now = time.monotonic() if now is None else now
        last = self._last_hint.get((channel_id, member_id))
        return last is None or now - last >= self.interval

    async def offer(self, message: discord.Message) -> None:
        """Reply to the message with the hint, if its author is due one."""
        channel = message.channel
        if (
            message.author.bot
            or message.webhook_id is not None
            or message.type not in HINTED_MESSAGES
            or not isinstance(channel, discord.TextChannel)
        ):
            return
        if not self.due(channel.id, message.author.id) or missing_permissions(channel):
            return
        self._last_hint[(channel.id, message.author.id)] = time.monotonic()
        try:
            await message.reply(
                embed=hint_embed(message.author.id, self.log_command),
                mention_author=False,
                delete_after=HINT_LIFETIME,
            )
        except discord.HTTPException:
            log.warning("Could not send the journal hint in channel %s", channel.id, exc_info=True)


def hint_embed(member_id: int, log_command: str) -> discord.Embed:
    return discord.Embed(
        description=(
            f"<@{member_id}>, psst: messages here are public. To keep it in your **private** journal, tap "
            f"\N{MEMO} **Log a moment** on the card below, or use {log_command}. {theme.PRIVATE_NOTE}"
        ),
        colour=theme.BRAND,
    )
