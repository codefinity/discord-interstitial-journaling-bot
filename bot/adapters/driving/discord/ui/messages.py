"""Replies and error handling shared by the Discord UI, and the check that keeps the bot in its channels."""

import logging
from enum import StrEnum
from typing import TYPE_CHECKING, Any, cast

import discord

from bot.core.domain.entry import NEXT_STEP_MAX_LENGTH, TEXT_MAX_LENGTH
from bot.core.domain.errors import (
    CannotUndoTask,
    CannotViewChannel,
    DomainError,
    EntryNotFound,
    InvalidNextStep,
    InvalidNudgeSettings,
    InvalidPomodoroSettings,
    InvalidTaskTitle,
    InvalidText,
    NoTaskRunning,
    NotAJournalChannel,
    TaskAlreadyRunning,
    UnknownTimezone,
)
from bot.core.domain.task import TITLE_MAX_LENGTH

if TYPE_CHECKING:
    from bot.adapters.driving.discord.client import JournalClient

log = logging.getLogger(__name__)


def client_of(interaction: discord.Interaction) -> "JournalClient":
    return cast("JournalClient", interaction.client)


def explain(error: DomainError) -> str:
    """Tell the member, in plain and kind words, why the bot refused."""
    match error:
        case NotAJournalChannel():
            return "I only work in the journal channels. Head over there and tap \N{MEMO} **Log a moment**!"
        case CannotViewChannel():
            return "You can't see that journal channel any more, so I can't log there."
        case InvalidText():
            return f"Your note needs a few words (up to {TEXT_MAX_LENGTH} characters). Short is perfect!"
        case InvalidNextStep():
            return (
                f"Keep the next step tiny: {NEXT_STEP_MAX_LENGTH} characters at most. "
                "Smaller is better anyway! \N{FOOTPRINTS}"
            )
        case EntryNotFound():
            return "I couldn't find that entry. Maybe it was already undone."
        case UnknownTimezone(text=text):
            return (
                f"I don't recognise \N{LEFT DOUBLE QUOTATION MARK}{text}\N{RIGHT DOUBLE QUOTATION MARK} "
                "as a timezone. Try a big city near you (like `Berlin` or `Kolkata`), an abbreviation "
                "(`PST`), or an offset (`UTC+5:30`)."
            )
        case InvalidNudgeSettings():
            return "Those nudge settings aren't ones I offer. Please pick them from the menus."
        case InvalidPomodoroSettings():
            return "Those focus and break lengths aren't ones I offer. Please pick them in the form."
        case InvalidTaskTitle():
            return (
                f"Give your task a name, in one line (up to {TITLE_MAX_LENGTH} characters), or pick a recent "
                "one. Short is perfect!"
            )
        case NoTaskRunning():
            return (
                "No task is running (or that one has ended already). Moments, breaks and drifts live inside "
                "a task: tap **Start a task** to begin one."
            )
        case TaskAlreadyRunning(title=title):
            return (
                f"You're on **{title}** now: it started after that form opened, so I left it running. "
                "Tap **Start a task** to switch from it, or **End task** to finish it."
            )
        case CannotUndoTask():
            return (
                "I kept that one: its task has moved on (something was logged in it, or another task has "
                "started since). Undo those first if you need to."
            )
        case _:
            return "I couldn't do that."


def journal_channel_of(interaction: discord.Interaction) -> int | None:
    """The journal channel the interaction happened in (a thread counts as its channel), or None."""
    channel = interaction.channel
    if isinstance(channel, discord.Thread) and channel.parent_id is not None:
        channel_id = channel.parent_id
    else:
        channel_id = interaction.channel_id
    return channel_id if channel_id in client_of(interaction).journal_channel_ids else None


def outside_message(journal_channel_ids: frozenset[int]) -> str:
    channels = ", ".join(f"<#{channel_id}>" for channel_id in sorted(journal_channel_ids))
    return f"I only work in the journal channels: {channels}. See you there! \N{MEMO}"


async def guard(interaction: discord.Interaction) -> int | None:
    """Return the journal channel the interaction is in, or tell the member where the bot works and return None.

    Every command and button calls this first, so the bot works only in the
    channels listed in JOURNAL_CHANNEL_IDS. The commands that write check the
    channel again in the core, with the member's access.
    """
    channel_id = journal_channel_of(interaction)
    if channel_id is None:
        await reply(interaction, outside_message(client_of(interaction).journal_channel_ids))
    return channel_id


class Show(StrEnum):
    """Where a button or form shows its card: in a new private message, or in place of the card clicked."""

    NEW = "new"
    EDIT = "edit"


async def begin(interaction: discord.Interaction, show: Show) -> None:
    """Acknowledge the click or form within Discord's 3 seconds, before reading or writing anything.

    NEW shows "thinking..." in a new private message; EDIT keeps the card as it is until present().
    """
    if show is Show.NEW:
        await interaction.response.defer(ephemeral=True, thinking=True)
    else:
        await interaction.response.defer()


async def present(interaction: discord.Interaction, show: Show, **message: Any) -> None:
    """Show the card (embed, view, file...) begun with begin()."""
    if show is Show.NEW:
        await interaction.followup.send(ephemeral=True, **{k: v for k, v in message.items() if v is not None})
    else:
        await interaction.edit_original_response(**message)


async def reply(interaction: discord.Interaction, message: str) -> None:
    """Send a reply only the member can see, whether or not the interaction was answered yet."""
    if interaction.response.is_done():
        await interaction.followup.send(message, ephemeral=True)
    else:
        await interaction.response.send_message(message, ephemeral=True)


async def refuse(interaction: discord.Interaction, error: DomainError) -> None:
    await reply(interaction, explain(error))


async def report_failure(interaction: discord.Interaction, error: Exception) -> None:
    """Log an unexpected error and tell the member something went wrong."""
    log.error("Handling an interaction failed", exc_info=error)
    try:
        await reply(interaction, "Something went wrong on my side. Please try again. \N{PERSON WITH FOLDED HANDS}")
    except discord.HTTPException:
        log.warning("Could not tell the member that something went wrong", exc_info=True)


def command_ref(interaction_or_client: "discord.Interaction | JournalClient", name: str) -> str:
    """A command as members can click it (</log:123>), or as plain text (`/log`) until the bot has synced."""
    client = (
        client_of(interaction_or_client)
        if isinstance(interaction_or_client, discord.Interaction)
        else interaction_or_client
    )
    return getattr(client, "command_mentions", {}).get(name, f"`/{name}`")
