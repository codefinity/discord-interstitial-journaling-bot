"""Discord UI for looking back: progress and badges (/progress), the weekly review (/week), and reflecting.

The progress card shows the next badges as "3 more to go", because a goal that
is almost reached pulls harder than one far away, and keeps most badges a
mystery until unlocked. The week card turns the timestamps into patterns (when
they log most, how long they go between entries, how often they drift) and
invites a two-minute reflection: plus (what went well), minus (what didn't),
next (what to try).
"""

import re
from datetime import timedelta
from typing import Any, Self

import discord
from discord import app_commands

from bot.adapters.driving.discord.ui import theme
from bot.adapters.driving.discord.ui.journal import DayButton, log_and_show
from bot.adapters.driving.discord.ui.messages import Show, begin, client_of, guard, present, report_failure
from bot.core.domain.achievements import ACHIEVEMENTS
from bot.core.domain.entry import NEXT_STEP_MAX_LENGTH, EntryKind
from bot.core.ports.driving.commands.journaling import LogEntryRequest
from bot.core.ports.driving.queries.journaling import Progress
from bot.core.ports.driving.queries.review import GetProgressRequest, GetWeekRequest, ProgressCard, WeekView

MODAL_TIMEOUT = 60 * 60
REFLECTION_PART_MAX_LENGTH = 450  # two parts and their markers fit in an entry's 1000 characters
LONG_GAP_MINUTES = 120  # a typical gap this long earns a gentle tip


class ProgressButton(discord.ui.DynamicItem[discord.ui.Button], template=r"journal:progress:(?P<show>new|edit)"):
    def __init__(self, show: Show = Show.NEW) -> None:
        super().__init__(
            discord.ui.Button(
                label="Progress",
                emoji="\N{TROPHY}",
                style=discord.ButtonStyle.secondary,
                custom_id=f"journal:progress:{show.value}",
            )
        )
        self.show = show

    @classmethod
    async def from_custom_id(
        cls, interaction: discord.Interaction, item: discord.ui.Item[Any], match: re.Match[str], /
    ) -> Self:
        return cls(Show(match["show"]))

    async def callback(self, interaction: discord.Interaction) -> None:
        try:
            if await guard(interaction) is None:
                return
            await show_progress(interaction, self.show)
        except Exception as error:
            await report_failure(interaction, error)


class WeekButton(discord.ui.DynamicItem[discord.ui.Button], template=r"journal:week:(?P<show>new|edit)"):
    def __init__(self, show: Show = Show.NEW) -> None:
        super().__init__(
            discord.ui.Button(
                label="My week",
                emoji="\N{BAR CHART}",
                style=discord.ButtonStyle.secondary,
                custom_id=f"journal:week:{show.value}",
            )
        )
        self.show = show

    @classmethod
    async def from_custom_id(
        cls, interaction: discord.Interaction, item: discord.ui.Item[Any], match: re.Match[str], /
    ) -> Self:
        return cls(Show(match["show"]))

    async def callback(self, interaction: discord.Interaction) -> None:
        try:
            if await guard(interaction) is None:
                return
            await show_week(interaction, self.show)
        except Exception as error:
            await report_failure(interaction, error)


class ReflectButton(discord.ui.DynamicItem[discord.ui.Button], template=r"journal:reflect"):
    """Opens the weekly reflection form: plus, minus, next."""

    def __init__(self) -> None:
        super().__init__(
            discord.ui.Button(
                label="Reflect (2 min)",
                emoji="\N{MIRROR}",
                style=discord.ButtonStyle.primary,
                custom_id="journal:reflect",
            )
        )

    @classmethod
    async def from_custom_id(
        cls, interaction: discord.Interaction, item: discord.ui.Item[Any], match: re.Match[str], /
    ) -> Self:
        return cls()

    async def callback(self, interaction: discord.Interaction) -> None:
        try:
            channel_id = await guard(interaction)
            if channel_id is None:
                return
            await interaction.response.send_modal(ReflectModal(channel_id))
        except Exception as error:
            await report_failure(interaction, error)


async def show_progress(interaction: discord.Interaction, show: Show) -> None:
    await begin(interaction, show)
    card = await client_of(interaction).use_cases.get_progress.execute(GetProgressRequest(interaction.user.id))
    await present(interaction, show, embed=progress_embed(card), view=progress_view())


async def show_week(interaction: discord.Interaction, show: Show) -> None:
    await begin(interaction, show)
    week = await client_of(interaction).use_cases.get_week.execute(GetWeekRequest(interaction.user.id))
    await present(interaction, show, embed=week_embed(week), view=week_view())


@app_commands.command(name="progress", description="Your level, streak and badges, and what's next to unlock.")
@app_commands.guild_only()
async def progress_command(interaction: discord.Interaction) -> None:
    if await guard(interaction) is None:
        return
    await show_progress(interaction, Show.NEW)


@app_commands.command(name="week", description="Your last 7 days: patterns, drifts, and a 2-minute reflection.")
@app_commands.guild_only()
async def week_command(interaction: discord.Interaction) -> None:
    if await guard(interaction) is None:
        return
    await show_week(interaction, Show.NEW)


# --- Progress -------------------------------------------------------------------------


def streak_text(progress: Progress, has_entries: bool) -> str:
    streak = progress.streak
    if streak.current == 0:
        if streak.best:
            return (
                f"\N{SEEDLING} **Fresh start!** Your best streak was **{streak.best} days**. "
                "One line today starts a new one."
            )
        return "\N{SEEDLING} Your streak starts with one line." if not has_entries else "\N{SEEDLING} Log today to start a streak."
    line = f"{theme.STREAK_EMOJI} **{streak.current}-day streak** \N{MIDDLE DOT} best {max(streak.best, streak.current)}"
    if streak.logged_today:
        return line + " \N{MIDDLE DOT} \N{WHITE HEAVY CHECK MARK} today's done"
    if streak.at_risk:
        return line + "\n\N{ICE CUBE} You missed yesterday, and that's fine! Log today and the streak lives on."
    return line + f"\n\N{SPARKLES} Log today to make it {streak.current + 1}."


def progress_embed(card: ProgressCard) -> discord.Embed:
    level = card.progress.level
    to_go = level.xp_to_next - level.xp_into_level
    description = "\n".join(
        [
            f"{level.emoji} **Level {level.number} \N{MIDDLE DOT} {level.title}**",
            f"{theme.bar(level.fraction, 12)} `{level.xp_into_level}/{level.xp_to_next} XP`",
            f"{to_go} XP to Level {level.number + 1} \N{MIDDLE DOT} {card.progress.total_xp} XP in all",
            "",
            streak_text(card.progress, card.entries > 0),
        ]
    )
    embed = discord.Embed(title="\N{TROPHY} Your journey", description=description, colour=theme.GOLD)
    embed.add_field(
        name="\N{BAR CHART} All time",
        value=(
            f"\N{JIGSAW PUZZLE PIECE} {card.entries} entries\n"
            f"{theme.DONE_EMOJI} {theme.plural(card.tasks_done, 'task')} done\n"
            + (f"{theme.TOMATO_EMOJI} {theme.plural(card.focuses, 'focus', 'focuses')}\n" if card.focuses else "")
            + f"{theme.NEXT_EMOJI} {card.next_steps} next steps\n"
            f"\N{CYCLONE} {card.drifts} drifts caught\n"
            f"\N{CALENDAR} {card.active_days} active days"
        ),
        inline=True,
    )
    if card.goals:
        embed.add_field(
            name="\N{DIRECT HIT} Almost there",
            value="\n".join(
                f"{ACHIEVEMENTS[goal.achievement].emoji} **{ACHIEVEMENTS[goal.achievement].name}**: "
                f"{goal.remaining} more ({goal.progress}/{goal.target})"
                for goal in card.goals
            ),
            inline=True,
        )
    unlocked = [ACHIEVEMENTS[badge.achievement] for badge in card.unlocked]
    hidden = len(ACHIEVEMENTS) - len(unlocked)
    badges = " \N{MIDDLE DOT} ".join(f"{info.emoji} {info.name}" for info in unlocked) or "None yet: your first entry unlocks one!"
    if hidden:
        badges += f"\n\N{LOCK} {hidden} more to discover"
    embed.add_field(name=f"\N{SPORTS MEDAL} Badges ({len(unlocked)}/{len(ACHIEVEMENTS)})", value=badges, inline=False)
    if card.first_day is not None:
        embed.set_footer(text=f"Journaling since {theme.long_date(card.first_day)}, {card.first_day.year}")
    return embed


def progress_view() -> discord.ui.View:
    view = discord.ui.View(timeout=None)
    view.add_item(WeekButton(Show.EDIT))
    view.add_item(DayButton(None, Show.NEW, label="My day"))
    return view


# --- The week ----------------------------------------------------------------------------


def mood_emoji(average: float | None) -> str:
    if average is None:
        return ""
    return theme.MOOD_EMOJI[min(theme.MOOD_EMOJI, key=lambda mood: abs(int(mood) - average))]


def week_embed(week: WeekView) -> discord.Embed:
    widest = max((day.entries for day in week.days), default=0)
    rows = []
    for day in week.days:
        filled = round(day.entries / widest * 10) if widest else 0
        bars = "\N{BLACK PARALLELOGRAM}" * filled if day.entries else "\N{MIDDLE DOT}"
        rows.append(f"`{day.day:%a}` {bars} **{day.entries}** {mood_emoji(day.average_mood)}".rstrip())
    embed = discord.Embed(title="\N{BAR CHART} Your week", description="\n".join(rows), colour=theme.BRAND)

    if week.entries == 0:
        patterns = ["No entries in the last 7 days. Every week is a fresh start. \N{SPARKLES}"]
    else:
        patterns = [f"\N{JIGSAW PUZZLE PIECE} **{week.entries}** entries in 7 days"]
        if week.tasks_done:
            patterns.append(f"{theme.DONE_EMOJI} **{theme.plural(week.tasks_done, 'task')}** done")
        if week.busiest_hour is not None:
            patterns.append(f"\N{ALARM CLOCK} You log most around **{theme.hour_label(week.busiest_hour)}**")
        if week.typical_gap_minutes is not None:
            gap = f"{theme.TIME_EMOJI} Typical gap between entries: **{theme.duration(timedelta(minutes=week.typical_gap_minutes))}**"
            if week.typical_gap_minutes >= LONG_GAP_MINUTES:
                gap += ". Long stretches! A gentle nudge (\N{GEAR} Settings) can help you catch switches."
            patterns.append(gap)
        if week.drifts:
            patterns.append(f"\N{CYCLONE} **{week.drifts}** drifts caught. Noticing is the skill \N{FLEXED BICEPS}")
        if week.next_steps:
            patterns.append(f"{theme.NEXT_EMOJI} **{week.next_steps}** next steps planned")
        if week.breaks:
            patterns.append(f"\N{HOT BEVERAGE} **{week.breaks}** breaks taken")
        elif week.entries >= 10:
            patterns.append("\N{HOT BEVERAGE} No breaks logged. Rest is part of the work!")
    embed.add_field(name="\N{LEFT-POINTING MAGNIFYING GLASS} Patterns", value="\n".join(patterns), inline=False)
    embed.add_field(
        name="\N{MIRROR} Reflect",
        value="Two minutes: \N{HEAVY PLUS SIGN} what went well, \N{HEAVY MINUS SIGN} what didn't, "
        "\N{BLACK RIGHTWARDS ARROW} one thing to try next week.",
        inline=False,
    )
    streak = week.progress.streak
    embed.set_footer(text=f"{streak.current}-day streak \N{MIDDLE DOT} Level {week.progress.level.number}")
    return embed


def week_view() -> discord.ui.View:
    view = discord.ui.View(timeout=None)
    view.add_item(ReflectButton())
    view.add_item(ProgressButton(Show.EDIT))
    return view


# --- Reflecting ----------------------------------------------------------------------------

PLUS = "\N{HEAVY PLUS SIGN}"
MINUS = "\N{HEAVY MINUS SIGN}"


class ReflectModal(discord.ui.Modal, title="\N{MIRROR} Weekly reflection"):
    """Plus, minus, next: a light weekly review, saved as an entry in the journal."""

    def __init__(self, channel_id: int) -> None:
        super().__init__(timeout=MODAL_TIMEOUT)
        self.channel_id = channel_id
        self.plus_input = discord.ui.TextInput(
            style=discord.TextStyle.paragraph,
            placeholder="e.g. Logged most days! Mornings were focused.",
            min_length=1,
            max_length=REFLECTION_PART_MAX_LENGTH,
        )
        self.minus_input = discord.ui.TextInput(
            style=discord.TextStyle.paragraph,
            placeholder="e.g. Afternoons drifted into scrolling.",
            required=False,
            max_length=REFLECTION_PART_MAX_LENGTH,
        )
        self.next_input = discord.ui.TextInput(
            placeholder="e.g. A 5-minute walk after lunch",
            required=False,
            max_length=NEXT_STEP_MAX_LENGTH,
        )
        self.add_item(discord.ui.Label(text=f"{PLUS} What went well?", component=self.plus_input))
        self.add_item(
            discord.ui.Label(text=f"{MINUS} What didn't?", description="Observations, not judgments.", component=self.minus_input)
        )
        self.add_item(
            discord.ui.Label(text="\N{BLACK RIGHTWARDS ARROW} One thing to try next", component=self.next_input)
        )

    async def on_submit(self, interaction: discord.Interaction) -> None:
        try:
            await begin(interaction, Show.NEW)
            await log_and_show(
                interaction,
                LogEntryRequest(
                    user_id=interaction.user.id,
                    channel_id=self.channel_id,
                    kind=EntryKind.REFLECT,
                    text=reflection_text(self.plus_input.value, self.minus_input.value),
                    next_step=self.next_input.value,
                ),
            )
        except Exception as error:
            await report_failure(interaction, error)


def reflection_text(plus: str, minus: str) -> str:
    lines = [f"{PLUS} {plus.strip()}"] if plus.strip() else []
    if minus.strip():
        lines.append(f"{MINUS} {minus.strip()}")
    return "\n".join(lines)
