"""The journal's front door: /journal, and the card in each journal channel.

Both show the method in three lines and the buttons that do it. ADHD-friendly
means few choices up front: the biggest button is the one used most (Log a
moment), the one-tap entries sit beside it, and the rest is one row below.
"""

import discord
from discord import app_commands

from bot.adapters.driving.discord.ui import theme
from bot.adapters.driving.discord.ui.journal import DayButton, LogButton
from bot.adapters.driving.discord.ui.messages import Show, command_ref, guard
from bot.adapters.driving.discord.ui.review import ProgressButton, WeekButton
from bot.adapters.driving.discord.ui.settings import Action as SettingsAction
from bot.adapters.driving.discord.ui.settings import SettingsButton
from bot.core.domain.entry import EntryKind

CARD_TITLE = "\N{BRAIN} Between tasks? Take 30 seconds."
CARD_DESCRIPTION = (
    "**1.** What did you just do?\n"
    "**2.** How do you feel?\n"
    "**3.** What's your next *tiny* step?\n\n"
    "\N{HOT BEVERAGE} Stepping away? Tap **Break**. \N{CYCLONE} Got distracted? Tap **I drifted**: "
    "noticing *is* the skill.\n" + theme.PRIVATE_NOTE
)


def card_embed() -> discord.Embed:
    """The card kept as the newest message of each journal channel (channel_card.py)."""
    embed = discord.Embed(title=CARD_TITLE, description=CARD_DESCRIPTION, colour=theme.BRAND)
    embed.set_footer(text="Interstitial journaling: short notes between tasks. Time gets visible, loops get closed.")
    return embed


def card_view() -> discord.ui.View:
    """Log a moment, Break, I drifted; then My day, Progress, Settings."""
    view = discord.ui.View(timeout=None)
    view.add_item(LogButton(EntryKind.NOTE))
    view.add_item(LogButton(EntryKind.BREAK))
    view.add_item(LogButton(EntryKind.DRIFT))
    view.add_item(_on_row(DayButton(None, Show.NEW, label="My day"), 1))
    view.add_item(_on_row(ProgressButton(Show.NEW), 1))
    view.add_item(_on_row(SettingsButton(SettingsAction.OPEN, Show.NEW), 1))
    return view


def _on_row(item: discord.ui.Item, row: int) -> discord.ui.Item:
    item.row = row
    return item


def home_embed(interaction: discord.Interaction) -> discord.Embed:
    """/journal: the method explained, for a member who wants the why and every command."""
    embed = discord.Embed(
        title="\N{BRAIN} Your interstitial journal",
        description=(
            "**Write a few lines every time you switch tasks.** That's the whole method "
            "(Tony Stubblebine's *interstitial journaling*):\n\n"
            "**1. What did you just do?** Closing the loop lets your brain drop the last task.\n"
            "**2. How do you feel?** One tap. Patterns show up in your week.\n"
            "**3. What's your next tiny step?** So small it's almost silly: *open the doc*. "
            "Starting is the hard part; this makes it easy.\n\n"
            "Every entry is timestamped, so you'll see where the time goes. No more mystery afternoons."
        ),
        colour=theme.BRAND,
    )
    ref = lambda name: command_ref(interaction, name)  # noqa: E731
    embed.add_field(
        name="\N{HIGH VOLTAGE SIGN} Quick",
        value=(
            f"{ref('log')}: log a moment (add text to skip the form)\n"
            f"{ref('break')}: one tap, I'll time it\n"
            f"{ref('drift')}: caught yourself drifting? Log it, guilt-free\n"
            f"{ref('wrap')}: close your day, plan tomorrow's first step"
        ),
        inline=False,
    )
    embed.add_field(
        name="\N{LEFT-POINTING MAGNIFYING GLASS} Look back",
        value=(
            f"{ref('today')}: your day as a timeline\n"
            f"{ref('week')}: patterns, and a 2-minute reflection\n"
            f"{ref('progress')}: level, streak, badges\n"
            f"{ref('settings')}: timezone, gentle nudges, export, erase"
        ),
        inline=False,
    )
    embed.add_field(
        name="\N{PURPLE HEART} Made for ADHD brains",
        value=(
            "Streaks forgive a missed day. Coming back earns a bonus. Drifts are wins. "
            "Nudges are opt-in and back off. " + theme.PRIVATE_NOTE
        ),
        inline=False,
    )
    return embed


def home_view() -> discord.ui.View:
    view = card_view()
    view.add_item(_on_row(WeekButton(Show.NEW), 1))
    return view


@app_commands.command(name="journal", description="How interstitial journaling works, and every button in one place.")
@app_commands.guild_only()
async def journal_command(interaction: discord.Interaction) -> None:
    if await guard(interaction) is None:
        return
    await interaction.response.send_message(embed=home_embed(interaction), view=home_view(), ephemeral=True)
