"""The journal's front door: the card in each journal channel, /start, and /journal.

The card is the first screen: the method in a few lines and the buttons that
do it. /start opens a session with it, privately, saying where the member is:
the task they're on (on a break, or back from a drift, if that's the latest), with its
moments, breaks and drifts, and its pomodoro timer if one runs; or no task yet. /journal explains the method at length.
ADHD-friendly means few choices up front: the first row is the task (Start a
task, End task), the second what is logged while it runs (Log a moment, and
the one-tap Break and I drifted), and the rest is one row below.
"""

import discord
from discord import app_commands

from bot.adapters.driving.discord.ui import theme
from bot.adapters.driving.discord.ui.journal import DayButton, LogButton, on_row, task_counts
from bot.adapters.driving.discord.ui.messages import Show, client_of, command_ref, guard
from bot.adapters.driving.discord.ui.review import ProgressButton, WeekButton
from bot.adapters.driving.discord.ui.settings import Action as SettingsAction
from bot.adapters.driving.discord.ui.settings import SettingsButton
from bot.core.domain.entry import EntryKind
from bot.core.ports.driving.queries.journaling import GetLogPromptRequest, LogPrompt

CARD_TITLE = "\N{BRAIN} What are you working on?"
CARD_DESCRIPTION = (
    f"{theme.START_EMOJI} **Start a task**: name it, and its *tiny* first step.\n"
    "\N{MEMO} **Log a moment** as you go: what you did, how you feel, what's next.\n"
    f"{theme.END_EMOJI} **End task** when you're done, and I'll ask about the next one.\n\n"
    "\N{HOT BEVERAGE} Stepping away? Tap **Break**. \N{CYCLONE} Got distracted? Tap **I drifted**: "
    "noticing *is* the skill.\n" + theme.PRIVATE_NOTE
)


def card_embed() -> discord.Embed:
    """The card kept as the newest message of each journal channel (channel_card.py)."""
    embed = discord.Embed(title=CARD_TITLE, description=CARD_DESCRIPTION, colour=theme.BRAND)
    embed.set_footer(text="Interstitial journaling: short notes between tasks. Time gets visible, loops get closed.")
    return embed


def card_view() -> discord.ui.View:
    """Start a task, End task; then Log a moment, Break, I drifted; then My day, Progress, Settings."""
    view = discord.ui.View(timeout=None)
    view.add_item(on_row(LogButton(EntryKind.START), 0))
    view.add_item(on_row(LogButton(EntryKind.END), 0))
    view.add_item(on_row(LogButton(EntryKind.NOTE), 1))
    view.add_item(on_row(LogButton(EntryKind.BREAK), 1))
    view.add_item(on_row(LogButton(EntryKind.DRIFT), 1))
    view.add_item(on_row(DayButton(None, Show.NEW, label="My day"), 2))
    view.add_item(on_row(ProgressButton(Show.NEW), 2))
    view.add_item(on_row(SettingsButton(SettingsAction.OPEN, Show.NEW), 2))
    return view


def session_lines(prompt: LogPrompt) -> str:
    """Where the member is, at the top of /start.

    The task they're on and for how long; whether they're on a break or
    drifted, if that's the latest they logged in it; and its moments, breaks
    and drifts so far. Or, with no task, that it's time to start one.
    """
    task = prompt.task
    if task is None:
        return "\N{SUNRISE} **Ready when you are.** Tap **Start a task** and tell me what you're working on."
    spent = f" \N{MIDDLE DOT} {theme.duration(prompt.on_task_for)} in" if prompt.on_task_for is not None else ""
    lines = [f"{theme.START_EMOJI} **You're on {theme.snippet(task.title, 200)}**{spent}."]
    last = prompt.last
    latest = last.kind if last is not None and last.task_id == task.task_id else None
    since = theme.duration(prompt.since_last) if prompt.since_last is not None else None
    if latest is EntryKind.BREAK:
        so_far = f" \N{MIDDLE DOT} {since} so far" if since else ""
        lines.append(
            f"{theme.KIND_EMOJI[EntryKind.BREAK]} **On a break**{so_far}. Tap **Log a moment** when you're back."
        )
    elif latest is EntryKind.DRIFT:
        ago = f" {since} ago" if since else ""
        lines.append(
            f"{theme.KIND_EMOJI[EntryKind.DRIFT]} **You caught a drift**{ago}, and you're back on track. "
            "Log as you go, or **End task** when you're done."
        )
    else:
        lines.append("Log as you go, **End task** when you're done, or **Start a task** to switch.")
    if prompt.timer is not None:
        lines.append(f"{theme.timer_line(prompt.timer)}. Type `/focus` to see it.")
    lines.append(f"So far: {task_counts(task, zeros=True)}")
    return "\n".join(lines)


def session_embed(prompt: LogPrompt) -> discord.Embed:
    """/start: the first screen, for the member alone, opening with where they are."""
    embed = card_embed()
    embed.description = f"{session_lines(prompt)}\n\n{CARD_DESCRIPTION}"
    return embed


@app_commands.command(name="start", description="Start your session: the journal's first screen, with your task.")
@app_commands.guild_only()
async def start_command(interaction: discord.Interaction) -> None:
    if await guard(interaction) is None:
        return
    prompt = await client_of(interaction).use_cases.get_log_prompt.execute(GetLogPromptRequest(interaction.user.id))
    await interaction.response.send_message(embed=session_embed(prompt), view=card_view(), ephemeral=True)


def home_embed(interaction: discord.Interaction) -> discord.Embed:
    """/journal: the method explained, for a member who wants the why and every command."""
    embed = discord.Embed(
        title="\N{BRAIN} Your interstitial journal",
        description=(
            "**Write a few lines every time you switch tasks.** That's the whole method "
            "(Tony Stubblebine's *interstitial journaling*), one task at a time:\n\n"
            f"{theme.START_EMOJI} **Start a task**: name it, and its tiny first step. So small it's almost "
            "silly: *open the doc*. Starting is the hard part; this makes it easy.\n"
            "\N{MEMO} **Log moments as you go**: what you just did, how you feel, what's next. Closing the "
            "loop lets your brain drop it.\n"
            f"{theme.END_EMOJI} **End the task**: what got done, and what's next. I'll offer to start it.\n\n"
            "Every entry is timestamped and kept with its task, so you'll see where the time goes. "
            "No more mystery afternoons."
        ),
        colour=theme.BRAND,
    )
    ref = lambda name: command_ref(interaction, name)  # noqa: E731
    embed.add_field(
        name="\N{HIGH VOLTAGE SIGN} Quick",
        value=(
            f"{ref('start')}: start your session: the first screen, with every button\n"
            f"{ref('end')}: end your task, and say what's next\n"
            f"{ref('log')}: log a moment (add text to skip the form)\n"
            f"{ref('break')}: one tap, I'll time it\n"
            f"{ref('drift')}: caught yourself drifting? Log it, guilt-free\n"
            f"{ref('focus')}: a visual pomodoro timer for your task\n"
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
            f"{ref('settings')}: timezone, gentle nudges, pomodoro timer, export, erase"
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
    view.add_item(on_row(WeekButton(Show.NEW), 2))
    return view


@app_commands.command(name="journal", description="How interstitial journaling works, and every button in one place.")
@app_commands.guild_only()
async def journal_command(interaction: discord.Interaction) -> None:
    if await guard(interaction) is None:
        return
    await interaction.response.send_message(embed=home_embed(interaction), view=home_view(), ephemeral=True)
