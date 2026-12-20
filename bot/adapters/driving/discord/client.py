"""The Discord client: receives events and interactions from Discord and hands them to the core (driving adapter)."""

import logging
from collections.abc import Sequence
from typing import Any

import discord
from discord import app_commands

from bot.adapters.driving.discord.ui.channel_card import ChannelCards
from bot.adapters.driving.discord.ui.hints import LogHints
from bot.adapters.driving.discord.ui.home import journal_command, start_command
from bot.adapters.driving.discord.ui.journal import (
    DayButton,
    LogButton,
    NotNowButton,
    ShareButton,
    UndoButton,
    break_command,
    drift_command,
    end_command,
    log_command,
    today_command,
    wrap_command,
)
from bot.adapters.driving.discord.ui.messages import report_failure
from bot.adapters.driving.discord.ui.nudges import NudgeButton, Nudger
from bot.adapters.driving.discord.ui.pomodoro import RingButton, Ticker, TimerButton, TimerCards, focus_command
from bot.adapters.driving.discord.ui.review import (
    ProgressButton,
    ReflectButton,
    WeekButton,
    progress_command,
    week_command,
)
from bot.adapters.driving.discord.ui.settings import SettingsButton, export_command, settings_command
from bot.adapters.driving.discord.use_cases import DiscordUseCases

log = logging.getLogger(__name__)

COMMANDS = (
    journal_command,
    start_command,
    end_command,
    log_command,
    break_command,
    drift_command,
    wrap_command,
    focus_command,
    today_command,
    week_command,
    progress_command,
    settings_command,
    export_command,
)
DYNAMIC_ITEMS = (
    LogButton,
    NotNowButton,
    UndoButton,
    ShareButton,
    DayButton,
    ProgressButton,
    WeekButton,
    ReflectButton,
    SettingsButton,
    NudgeButton,
    TimerButton,
    RingButton,
)


class JournalClient(discord.Client):
    def __init__(self, *, journal_channel_ids: frozenset[int]) -> None:
        intents = discord.Intents.none()
        intents.guilds = True  # servers and their channels
        # That a message was posted in a journal channel, so that the card
        # moves below it and its author gets the privacy hint. Not its text:
        # that is the privileged Message Content, which the bot doesn't need.
        intents.guild_messages = True
        # Privileged (turned on in the Developer Portal): every member's roles,
        # to check quickly that they can see a journal channel.
        intents.members = True
        super().__init__(intents=intents)
        self.journal_channel_ids = journal_channel_ids
        self.tree = app_commands.CommandTree(self)
        for command in COMMANDS:
            self.tree.add_command(command)
        self.tree.error(self._on_app_command_error)
        self.channel_cards = ChannelCards()
        self.log_hints = LogHints()
        self.nudger = Nudger(self)
        self.timer_cards = TimerCards()  # the timer cards members are looking at, redrawn as they run
        self.ticker = Ticker(self)
        # Each command's clickable mention (</log:123>), once synced (messages.command_ref).
        self.command_mentions: dict[str, str] = {}
        self._use_cases: DiscordUseCases | None = None

    # The use cases need a ChatPlatform, which needs this client, so main.py
    # sets them after creating the client instead of passing them in.
    @property
    def use_cases(self) -> DiscordUseCases:
        if self._use_cases is None:
            raise RuntimeError("main.py must set use_cases before the bot starts")
        return self._use_cases

    @use_cases.setter
    def use_cases(self, use_cases: DiscordUseCases) -> None:
        self._use_cases = use_cases

    async def setup_hook(self) -> None:
        # Handle clicks on every button, including those on messages sent
        # before a restart.
        self.add_dynamic_items(*DYNAMIC_ITEMS)
        # Register the slash commands with Discord. It replaces the bot's
        # global commands with the ones in the tree, so it is safe to run on
        # every start.
        synced = await self.tree.sync()
        self.command_mentions = {command.name: command.mention for command in synced}
        self.log_hints.log_command = self.command_mentions.get("log", "`/log`")
        self.nudger.start()
        self.ticker.start()

    async def on_ready(self) -> None:
        # Also called after Discord drops the connection and the bot reconnects.
        for channel_id in sorted(self.journal_channel_ids):
            channel = self.get_channel(channel_id)
            if isinstance(channel, discord.TextChannel):
                log.info("Serving journal channel %r in %r", channel.name, channel.guild.name)
                await self.channel_cards.refresh(channel)
            else:
                log.error("%s", unusable_channel(channel_id, channel, self.guilds))

    async def on_message(self, message: discord.Message) -> None:
        # The bot's own messages move the card where they are posted (nudges,
        # shared entries); anyone else's push it up, so it moves below once
        # the channel is quiet.
        if self.user is not None and message.author.id == self.user.id:
            return
        channel = message.channel
        if isinstance(channel, discord.TextChannel) and channel.id in self.journal_channel_ids:
            self.channel_cards.message_arrived(channel)
            await self.log_hints.offer(message)

    async def close(self) -> None:
        self.channel_cards.close()
        self.nudger.close()
        self.ticker.close()
        await super().close()

    async def _on_app_command_error(
        self, interaction: discord.Interaction, error: app_commands.AppCommandError
    ) -> None:
        original = error.original if isinstance(error, app_commands.CommandInvokeError) else error
        await report_failure(interaction, original)


def unusable_channel(channel_id: int, channel: Any, guilds: Sequence[Any]) -> str:
    """Why an ID in JOURNAL_CHANNEL_IDS isn't a text channel the bot can use, and what to do about it.

    channel is what the client's cache holds under that ID (None if nothing),
    and guilds the servers the bot is in.
    """
    prefix = f"Journal channel {channel_id} in JOURNAL_CHANNEL_IDS"
    if channel is not None:
        where = f" in '{channel.guild.name}'" if getattr(channel, "guild", None) is not None else ""
        return (
            f"{prefix} is not a text channel: it is the {channel.type} channel '{channel.name}'{where}. "
            "Use the ID of a text channel."
        )
    server = next((guild for guild in guilds if guild.id == channel_id), None)
    if server is not None:
        return (
            f"{prefix} is the ID of the server '{server.name}', not of a channel. "
            "Right-click the channel itself and choose Copy Channel ID."
        )
    if not guilds:
        return (
            f"{prefix} can't be found: the bot is in no server. Invite it with the link in docs/Configure.md "
            "(step 2), using the Application ID of the bot whose token is in DISCORD_TOKEN."
        )
    servers = ", ".join(sorted(f"'{guild.name}'" for guild in guilds))
    return (
        f"{prefix} is not a channel the bot can see. Check the ID (right-click the channel, Copy Channel ID), "
        f"and that the bot is in that channel's server. The bot is in: {servers}."
    )
