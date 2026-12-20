"""Discord UI for writing and reading the journal: the log forms, one-tap entries, the receipt, and the day.

Interstitial journaling happens at every switch between tasks, dozens of times
a day, so every path here is as short as Discord allows:

- **Log a moment** (the channel card's button, or /log) opens a small form: what
  you just did, your next tiny step, and how you feel (a menu, one tap). Only
  the first is needed. The form picks up where you left off: "You planned:
  open the doc", "Your break lasted 18 min". /log with text logs at once.
- **Break** and **Drifted** are one tap: no form, no typing.
- **Wrap up** closes the day, with tomorrow's first step.
- Every entry answers with a **receipt** that only the member sees: the time
  since their last entry (time made visible), the XP and badges it earned, the
  streak, and buttons to undo it, share it, or see the day.
- **My day** shows the day as a timeline, with the gap between entries.

Discord shows a pop-up form only in reply to a click or a command, and can't
put a text box in a message, so the typing happens in the form. Every reply is
ephemeral: the journal is private unless the member shares an entry.

Every button is a DynamicItem whose custom ID carries what it acts on,
registered in setup_hook, so buttons keep working after a restart. The forms
are not: discord.py keeps one in memory, under a random custom ID, for
MODAL_TIMEOUT. Do not call stop() on these views after sending them.
"""

import re
from datetime import date, datetime, timedelta
from typing import Any, Self

import discord
from discord import app_commands

from bot.adapters.driving.discord.ui import theme
from bot.adapters.driving.discord.ui.messages import (
    Show,
    begin,
    client_of,
    guard,
    present,
    refuse,
    reply,
    report_failure,
)
from bot.adapters.driving.discord.ui.settings import Action as SettingsAction
from bot.adapters.driving.discord.ui.settings import SettingsButton
from bot.core.domain.achievements import ACHIEVEMENTS, Achievement
from bot.core.domain.entry import NEXT_STEP_MAX_LENGTH, TEXT_MAX_LENGTH, EntryKind, Mood
from bot.core.domain.errors import DomainError
from bot.core.domain.rewards import BONUS_XP, COMEBACK_DAYS, Bonus
from bot.core.ports.driving.commands.journaling import DeleteEntryRequest, LogEntryRequest
from bot.core.ports.driving.queries.journaling import (
    DayView,
    EntryReceipt,
    EntryView,
    GetDayRequest,
    GetEntryReceiptRequest,
    GetEntryRequest,
    GetLogPromptRequest,
    LogPrompt,
    Progress,
)

MODAL_TIMEOUT = 60 * 60  # seconds: how long a member has to send a form
PLACEHOLDER_MAX_LENGTH = 100  # Discord's limit for a text box's placeholder and a label's description
LONG_GAP = timedelta(minutes=90)  # a gap the day view marks with an hourglass
DESCRIPTION_BUDGET = 3800  # characters of an embed's description the day view fills (Discord allows 4096)
FIELD_VALUE_MAX_LENGTH = 1024  # Discord's limit for an embed field's value

BONUS_LABEL = {
    Bonus.NEXT_STEP: f"{theme.NEXT_EMOJI} next step",
    Bonus.FEELING: "\N{THOUGHT BALLOON} feeling",
    Bonus.FIRST_TODAY: "\N{SUN WITH FACE} first today",
    Bonus.COMEBACK: "\N{SUNRISE} welcome back",
}


# --- Buttons that log ----------------------------------------------------------------

LOG_BUTTONS: dict[EntryKind, tuple[str, str, discord.ButtonStyle]] = {  # label, emoji, style
    EntryKind.NOTE: ("Log a moment", "\N{MEMO}", discord.ButtonStyle.primary),
    EntryKind.BREAK: ("Break", "\N{HOT BEVERAGE}", discord.ButtonStyle.secondary),
    EntryKind.DRIFT: ("I drifted", "\N{CYCLONE}", discord.ButtonStyle.secondary),
    EntryKind.WRAP: ("Wrap up my day", "\N{CRESCENT MOON}", discord.ButtonStyle.secondary),
}


def log_custom_id(kind: EntryKind) -> str:
    return f"journal:log:{kind.value}"


class LogButton(discord.ui.DynamicItem[discord.ui.Button], template=r"journal:log:(?P<kind>note|break|drift|wrap)"):
    """Log a moment (opens the form), Break and I drifted (one tap), Wrap up my day (opens its form)."""

    def __init__(
        self, kind: EntryKind, *, label: str | None = None, style: discord.ButtonStyle | None = None
    ) -> None:
        default_label, emoji, default_style = LOG_BUTTONS[kind]
        super().__init__(
            discord.ui.Button(
                label=label or default_label,
                emoji=emoji,
                style=style or default_style,
                custom_id=log_custom_id(kind),
            )
        )
        self.kind = kind

    @classmethod
    async def from_custom_id(
        cls, interaction: discord.Interaction, item: discord.ui.Item[Any], match: re.Match[str], /
    ) -> Self:
        return cls(EntryKind(match["kind"]))

    async def callback(self, interaction: discord.Interaction) -> None:
        # discord.py only logs a DynamicItem's errors, so tell the member here.
        try:
            channel_id = await guard(interaction)
            if channel_id is None:
                return
            await start_entry(interaction, channel_id, self.kind)
        except Exception as error:
            await report_failure(interaction, error)


async def start_entry(
    interaction: discord.Interaction, channel_id: int, kind: EntryKind, *, done: discord.Message | None = None
) -> None:
    """Open the form for a note or a wrap-up, or log a break or a drift at once.

    done is a message to delete once the entry is logged, such as the nudge it answers.
    """
    match kind:
        case EntryKind.NOTE:
            prompt = await client_of(interaction).use_cases.get_log_prompt.execute(
                GetLogPromptRequest(interaction.user.id)
            )
            await interaction.response.send_modal(LogModal(channel_id, prompt, done=done))
        case EntryKind.WRAP:
            await interaction.response.send_modal(WrapModal(channel_id, done=done))
        case _:
            await begin(interaction, Show.NEW)
            await log_and_show(interaction, LogEntryRequest(interaction.user.id, channel_id, kind), done=done)


async def log_and_show(
    interaction: discord.Interaction, request: LogEntryRequest, *, done: discord.Message | None = None
) -> None:
    """Log the entry and show its receipt, after begin(interaction, Show.NEW)."""
    use_cases = client_of(interaction).use_cases
    try:
        entry_id = await use_cases.log_entry.execute(request)
        receipt = await use_cases.get_entry_receipt.execute(
            GetEntryReceiptRequest(user_id=interaction.user.id, entry_id=entry_id)
        )
    except DomainError as error:
        await refuse(interaction, error)
        return
    await interaction.followup.send(embed=receipt_embed(receipt), view=receipt_view(receipt), ephemeral=True)
    if done is not None:
        try:
            await done.delete()
        except discord.HTTPException:
            pass  # Already gone (it deletes itself after a while).


# --- The forms -------------------------------------------------------------------------


def mood_select() -> discord.ui.Select:
    return discord.ui.Select(
        placeholder="Pick one (optional)",
        min_values=0,
        max_values=1,
        required=False,
        options=[
            discord.SelectOption(label=theme.MOOD_LABEL[mood].capitalize(), value=str(int(mood)), emoji=theme.MOOD_EMOJI[mood])
            for mood in reversed(Mood)
        ],
    )


def chosen_mood(select: discord.ui.Select) -> Mood | None:
    return Mood(int(select.values[0])) if select.values else None


def _fit(text: str) -> str:
    return theme.snippet(text, PLACEHOLDER_MAX_LENGTH)


def form_wording(prompt: LogPrompt) -> tuple[str, str, str]:
    """The log form's title, and the first box's description and placeholder, picking up where they left off."""
    last = prompt.last
    if last is not None and last.kind is EntryKind.BREAK and prompt.since_last is not None and not prompt.first_today:
        title = "\N{HOT BEVERAGE} Welcome back from your break"
        description = f"Your break lasted {theme.duration(prompt.since_last)}. Where are you now?"
    elif last is not None and last.kind is EntryKind.DRIFT and not prompt.first_today:
        title = "\N{DIRECT HIT} Back on track"
        description = "No shame in a drift. What's the one thing to do now?"
    elif prompt.first_today:
        title = "\N{SUN WITH FACE} First check-in today"
        description = "How are you arriving? What's on your plate?"
    else:
        title = "\N{MEMO} Log a moment"
        description = "Close the loop: a sentence or two is plenty."
    if last is not None and last.next_step:
        placeholder = f"You planned: {last.next_step}"
    else:
        placeholder = "e.g. Sent the invoice. Still thinking about the pricing email."
    return title, _fit(description), _fit(placeholder)


class LogModal(discord.ui.Modal):
    """The log form: what they just did (needed), their next tiny step, and how they feel."""

    def __init__(self, channel_id: int, prompt: LogPrompt, *, done: discord.Message | None = None) -> None:
        title, description, placeholder = form_wording(prompt)
        super().__init__(title=title, timeout=MODAL_TIMEOUT)
        self.channel_id = channel_id
        self.done = done
        self.text_input = discord.ui.TextInput(
            style=discord.TextStyle.paragraph,
            placeholder=placeholder,
            min_length=1,
            max_length=TEXT_MAX_LENGTH,
        )
        self.next_input = discord.ui.TextInput(
            placeholder="e.g. Open the slides. Tiny steps win!",
            required=False,
            max_length=NEXT_STEP_MAX_LENGTH,
        )
        self.mood_input = mood_select()
        self.add_item(discord.ui.Label(text="What did you just do?", description=description, component=self.text_input))
        self.add_item(
            discord.ui.Label(
                text="What's next? Your tiny first step",
                description="So small it's almost silly: \"open the doc\".",
                component=self.next_input,
            )
        )
        self.add_item(discord.ui.Label(text="How do you feel?", component=self.mood_input))

    async def on_submit(self, interaction: discord.Interaction) -> None:
        try:
            await begin(interaction, Show.NEW)
            await log_and_show(
                interaction,
                LogEntryRequest(
                    user_id=interaction.user.id,
                    channel_id=self.channel_id,
                    kind=EntryKind.NOTE,
                    text=self.text_input.value,
                    next_step=self.next_input.value,
                    mood=chosen_mood(self.mood_input),
                ),
                done=self.done,
            )
        except Exception as error:
            await report_failure(interaction, error)


class WrapModal(discord.ui.Modal, title="\N{CRESCENT MOON} Wrap up your day"):
    """The closing note of the day, with tomorrow's first step: tomorrow's first form will remind them of it."""

    def __init__(self, channel_id: int, *, done: discord.Message | None = None) -> None:
        super().__init__(timeout=MODAL_TIMEOUT)
        self.channel_id = channel_id
        self.done = done
        self.text_input = discord.ui.TextInput(
            style=discord.TextStyle.paragraph,
            placeholder="e.g. Finished the draft! Meetings ate the afternoon. Proud of the intro.",
            min_length=1,
            max_length=TEXT_MAX_LENGTH,
        )
        self.next_input = discord.ui.TextInput(
            placeholder="e.g. Open the draft and reread the intro",
            required=False,
            max_length=NEXT_STEP_MAX_LENGTH,
        )
        self.mood_input = mood_select()
        self.add_item(
            discord.ui.Label(
                text="How did today go?",
                description="Wins count, even tiny ones. What do you want to remember?",
                component=self.text_input,
            )
        )
        self.add_item(
            discord.ui.Label(
                text="Tomorrow's very first step",
                description="Decide it now, and tomorrow starts itself.",
                component=self.next_input,
            )
        )
        self.add_item(discord.ui.Label(text="How do you feel?", component=self.mood_input))

    async def on_submit(self, interaction: discord.Interaction) -> None:
        try:
            await begin(interaction, Show.NEW)
            await log_and_show(
                interaction,
                LogEntryRequest(
                    user_id=interaction.user.id,
                    channel_id=self.channel_id,
                    kind=EntryKind.WRAP,
                    text=self.text_input.value,
                    next_step=self.next_input.value,
                    mood=chosen_mood(self.mood_input),
                ),
                done=self.done,
            )
        except Exception as error:
            await report_failure(interaction, error)


# --- The receipt -------------------------------------------------------------------------

HEADLINES = {
    EntryKind.NOTE: "\N{MEMO} Moment logged",
    EntryKind.BREAK: "\N{HOT BEVERAGE} Break started",
    EntryKind.DRIFT: "\N{CYCLONE} Drift noticed",
    EntryKind.WRAP: "\N{CRESCENT MOON} Day wrapped up",
    EntryKind.REFLECT: "\N{MIRROR} Reflection saved",
}
FIRST_EVER_GUIDE = (
    "At every switch between tasks, log a moment: **what you just did**, **how you feel**, and your "
    "**next tiny step**. Tap **Break** when you step away and **I drifted** when you notice you got "
    "distracted. Noticing *is* the skill. That's it! " + theme.PRIVATE_NOTE
)


def time_line(entry: EntryView, previous: EntryView | None) -> str:
    """What the receipt says about time: how long since the last entry, or how long the break lasted."""
    if previous is None:
        return "\N{WAVING HAND SIGN} Your very first entry. Welcome!"
    days_away = (entry.local_day - previous.local_day).days
    if days_away >= COMEBACK_DAYS:
        return (
            f"\N{SUNRISE} **Welcome back!** It's been {days_away} days, and one line is all it takes. "
            "No catching up needed."
        )
    if days_away >= 1:
        return "\N{SUN WITH FACE} First entry of the day. Good to see you!"
    gap = theme.duration(entry.logged_at - previous.logged_at)
    if previous.kind is EntryKind.BREAK and entry.kind is not EntryKind.BREAK:
        return f"\N{HOT BEVERAGE} Your break lasted **{gap}**. Welcome back!"
    if previous.kind is EntryKind.DRIFT and entry.kind is not EntryKind.DRIFT:
        return f"\N{CYCLONE} \N{RIGHTWARDS ARROW} {theme.NEXT_EMOJI} Back on track after **{gap}**."
    return f"{theme.TIME_EMOJI} **{gap}** since your last entry."


def xp_line(entry: EntryView) -> str:
    if not entry.bonuses:
        return f"+{entry.xp} XP"
    bonuses = " \N{MIDDLE DOT} ".join(f"{BONUS_LABEL[bonus]} +{BONUS_XP[bonus]}" for bonus in entry.bonuses)
    return f"+{entry.xp} XP ({bonuses})"


def streak_line(progress: Progress) -> str:
    streak = progress.streak
    if streak.current <= 1:
        line = f"{theme.STREAK_EMOJI} Day 1: a streak starts here"
    else:
        line = f"{theme.STREAK_EMOJI} **{streak.current}-day streak**"
    return f"{line} \N{MIDDLE DOT} {progress.entries_today} today"


def level_lines(progress: Progress) -> str:
    level = progress.level
    return (
        f"{level.emoji} **Level {level.number} \N{MIDDLE DOT} {level.title}**\n"
        f"{theme.bar(level.fraction)} {level.xp_into_level}/{level.xp_to_next} XP"
    )


def badge_lines(unlocked: tuple[Achievement, ...]) -> str:
    """The badges an entry unlocked, described; only named if many unlock at once (a field holds 1024 characters)."""
    described = "\n".join(
        f"{ACHIEVEMENTS[a].emoji} **{ACHIEVEMENTS[a].name}**: {ACHIEVEMENTS[a].description} (+{ACHIEVEMENTS[a].xp} XP)"
        for a in unlocked
    )
    if len(described) <= FIELD_VALUE_MAX_LENGTH:
        return described
    named = " \N{MIDDLE DOT} ".join(f"{ACHIEVEMENTS[a].emoji} **{ACHIEVEMENTS[a].name}**" for a in unlocked)
    return theme.snippet(named, FIELD_VALUE_MAX_LENGTH)


def receipt_embed(receipt: EntryReceipt) -> discord.Embed:
    """The entry, the time since the last one, and what it earned. Only its author sees it."""
    entry = receipt.entry
    lines = [f"{theme.ts(entry.logged_at)} \N{MIDDLE DOT} {time_line(entry, receipt.previous)}"]
    if entry.text:
        lines += ["", theme.quote(entry.text)]
    if entry.next_step:
        nudge = " That's your only job now." if entry.kind is EntryKind.NOTE else ""
        lines += ["", f"{theme.NEXT_EMOJI} **Next:** {entry.next_step}{nudge}"]
    if entry.mood is not None:
        lines.append(f"{theme.MOOD_EMOJI[entry.mood]} Feeling {theme.MOOD_LABEL[entry.mood]}")
    if entry.kind is EntryKind.BREAK:
        lines += ["", "Enjoy it. When you log again, I'll tell you how long it lasted."]
    elif entry.kind is EntryKind.DRIFT:
        lines += ["", "What's one tiny step back? Tap **I'm back on track** when you're ready."]

    colour = theme.GOLD if receipt.level_up or receipt.unlocked else theme.KIND_COLOUR[entry.kind]
    embed = discord.Embed(title=HEADLINES[entry.kind], description="\n".join(lines), colour=colour)
    if receipt.level_up:
        level = receipt.progress.level
        embed.add_field(
            name="\N{PARTY POPPER} LEVEL UP!",
            value=f"You're now **Level {level.number} \N{MIDDLE DOT} {level.title}** {level.emoji}",
            inline=False,
        )
    if receipt.unlocked:
        embed.add_field(name="\N{TROPHY} Badge unlocked!", value=badge_lines(receipt.unlocked), inline=False)
    embed.add_field(name=f"{theme.XP_EMOJI} {xp_line(entry)}", value=level_lines(receipt.progress), inline=True)
    embed.add_field(name="\N{CALENDAR} Today", value=streak_line(receipt.progress), inline=True)
    if receipt.first_ever:
        embed.add_field(name="\N{WAVING HAND SIGN} How this works", value=FIRST_EVER_GUIDE, inline=False)
    if not receipt.timezone_set:
        embed.add_field(
            name="\N{EARTH GLOBE EUROPE-AFRICA} Quick setup",
            value="Your days follow UTC for now. Tap **Set timezone** so your streak matches your midnight.",
            inline=False,
        )
    embed.set_footer(text=theme.pick(theme.ENCOURAGEMENTS[entry.kind]))
    return embed


def receipt_view(receipt: EntryReceipt) -> discord.ui.View:
    entry = receipt.entry
    view = discord.ui.View(timeout=None)
    if entry.kind is EntryKind.DRIFT:
        view.add_item(LogButton(EntryKind.NOTE, label="I'm back on track", style=discord.ButtonStyle.success))
    elif entry.kind is EntryKind.BREAK:
        view.add_item(LogButton(EntryKind.NOTE, label="I'm back", style=discord.ButtonStyle.success))
    view.add_item(DayButton(None, Show.NEW, label="My day"))
    if entry.text:
        view.add_item(ShareButton(entry.entry_id))
    view.add_item(UndoButton(entry.entry_id))
    if not receipt.timezone_set:
        view.add_item(SettingsButton(SettingsAction.TIMEZONE, Show.NEW, label="Set timezone"))
    return view


class UndoButton(discord.ui.DynamicItem[discord.ui.Button], template=r"journal:undo:(?P<entry_id>[0-9]+)"):
    """Deletes the entry of the receipt it is on: a mis-tap shouldn't stay in the journal."""

    def __init__(self, entry_id: int) -> None:
        super().__init__(
            discord.ui.Button(
                label="Undo",
                emoji="\N{LEFTWARDS ARROW WITH HOOK}",
                style=discord.ButtonStyle.secondary,
                custom_id=f"journal:undo:{entry_id}",
            )
        )
        self.entry_id = entry_id

    @classmethod
    async def from_custom_id(
        cls, interaction: discord.Interaction, item: discord.ui.Item[Any], match: re.Match[str], /
    ) -> Self:
        return cls(int(match["entry_id"]))

    async def callback(self, interaction: discord.Interaction) -> None:
        try:
            if await guard(interaction) is None:
                return
            await begin(interaction, Show.EDIT)
            try:
                await client_of(interaction).use_cases.delete_entry.execute(
                    DeleteEntryRequest(user_id=interaction.user.id, entry_id=self.entry_id)
                )
            except DomainError as error:
                await refuse(interaction, error)
                return
            await interaction.edit_original_response(
                content="\N{LEFTWARDS ARROW WITH HOOK} Undone: that entry is gone. No harm done.",
                embed=None,
                view=None,
            )
        except Exception as error:
            await report_failure(interaction, error)


class ShareButton(discord.ui.DynamicItem[discord.ui.Button], template=r"journal:share:(?P<entry_id>[0-9]+)"):
    """Posts the entry in the channel, for everyone: accountability and company (body doubling). Opt-in, per entry."""

    def __init__(self, entry_id: int) -> None:
        super().__init__(
            discord.ui.Button(
                label="Share",
                emoji="\N{CHEERING MEGAPHONE}",
                style=discord.ButtonStyle.secondary,
                custom_id=f"journal:share:{entry_id}",
            )
        )
        self.entry_id = entry_id

    @classmethod
    async def from_custom_id(
        cls, interaction: discord.Interaction, item: discord.ui.Item[Any], match: re.Match[str], /
    ) -> Self:
        return cls(int(match["entry_id"]))

    async def callback(self, interaction: discord.Interaction) -> None:
        try:
            if await guard(interaction) is None:
                return
            await share(interaction, self.entry_id)
        except Exception as error:
            await report_failure(interaction, error)


async def share(interaction: discord.Interaction, entry_id: int) -> None:
    await interaction.response.defer(ephemeral=True, thinking=True)
    try:
        entry = await client_of(interaction).use_cases.get_entry.execute(
            GetEntryRequest(user_id=interaction.user.id, entry_id=entry_id)
        )
    except DomainError as error:
        await refuse(interaction, error)
        return
    channel = interaction.channel
    if not isinstance(channel, (discord.TextChannel, discord.Thread)):
        await reply(interaction, "I can't post here.")
        return
    try:
        await channel.send(embed=shared_embed(entry, interaction.user))
    except discord.Forbidden:
        await reply(
            interaction,
            "I'm not allowed to post in this channel. An admin can give me Send Messages and Embed Links here.",
        )
        return
    if isinstance(channel, discord.TextChannel):
        client_of(interaction).channel_cards.message_arrived(channel)
    await reply(interaction, "\N{CHEERING MEGAPHONE} Shared! Working alongside others helps. \N{PURPLE HEART}")


def shared_embed(entry: EntryView, author: discord.abc.User) -> discord.Embed:
    """The entry as everyone in the channel sees it, once its author shares it."""
    lines = [entry.text or theme.KIND_LABEL[entry.kind]]
    if entry.next_step:
        lines += ["", f"{theme.NEXT_EMOJI} **Next:** {entry.next_step}"]
    if entry.mood is not None:
        lines.append(f"{theme.MOOD_EMOJI[entry.mood]} Feeling {theme.MOOD_LABEL[entry.mood]}")
    embed = discord.Embed(
        description="\n".join(lines), colour=theme.KIND_COLOUR[entry.kind], timestamp=entry.logged_at
    )
    embed.set_author(
        name=f"{author.display_name} {theme.KIND_EMOJI[entry.kind]}", icon_url=author.display_avatar.url
    )
    embed.set_footer(text="Shared from their interstitial journal")
    return embed


# --- My day ---------------------------------------------------------------------------


def day_custom_id(day: date | None, show: Show) -> str:
    return f"journal:day:{day.strftime('%Y%m%d') if day is not None else 'today'}:{show.value}"


class DayButton(
    discord.ui.DynamicItem[discord.ui.Button],
    template=r"journal:day:(?P<day>today|[0-9]{8}):(?P<show>new|edit)",
):
    """Shows the member's timeline of a day (today, or a date), in a new card or in place of this one."""

    def __init__(
        self,
        day: date | None,
        show: Show,
        *,
        label: str | None = None,
        emoji: str | None = "\N{OPEN BOOK}",
        disabled: bool = False,
    ) -> None:
        super().__init__(
            discord.ui.Button(
                label=label,
                emoji=emoji,
                style=discord.ButtonStyle.secondary,
                disabled=disabled,
                custom_id=day_custom_id(day, show),
            )
        )
        self.day = day
        self.show = show

    @classmethod
    async def from_custom_id(
        cls, interaction: discord.Interaction, item: discord.ui.Item[Any], match: re.Match[str], /
    ) -> Self:
        day = None if match["day"] == "today" else datetime.strptime(match["day"], "%Y%m%d").date()
        return cls(day, Show(match["show"]))

    async def callback(self, interaction: discord.Interaction) -> None:
        try:
            if await guard(interaction) is None:
                return
            await show_day(interaction, self.day, self.show)
        except Exception as error:
            await report_failure(interaction, error)


async def show_day(interaction: discord.Interaction, day: date | None, show: Show) -> None:
    await begin(interaction, show)
    view = await client_of(interaction).use_cases.get_day.execute(GetDayRequest(interaction.user.id, day))
    await present(interaction, show, embed=day_embed(view), view=day_view(view))


def timeline(entries: tuple[EntryView, ...]) -> list[str]:
    """One line per entry, with its time (in the viewer's clock), and the gap since the one before."""
    lines: list[str] = []
    for before, entry in zip((None, *entries), entries):
        if before is not None:
            gap = entry.logged_at - before.logged_at
            mark = " \N{HOURGLASS WITH FLOWING SAND}" if gap >= LONG_GAP else ""
            lines.append(f"\N{EM SPACE}\N{PRESENTATION FORM FOR VERTICAL TWO DOT LEADER} *{theme.duration(gap)}*{mark}")
        text = theme.snippet(entry.text, 140) if entry.text else f"*{theme.KIND_LABEL[entry.kind]}*"
        mood = f" {theme.MOOD_EMOJI[entry.mood]}" if entry.mood is not None else ""
        lines.append(f"{theme.ts(entry.logged_at)} {theme.KIND_EMOJI[entry.kind]} {text}{mood}")
        if entry.next_step:
            lines.append(f"\N{EM SPACE}\N{EM SPACE}\N{RIGHTWARDS ARROW WITH HOOK} {theme.NEXT_EMOJI} {theme.snippet(entry.next_step, 100)}")
    return lines


def fit_lines(lines: list[str], budget: int = DESCRIPTION_BUDGET) -> list[str]:
    """The newest lines that fit in the budget, with a note of how many earlier ones were left out."""
    kept: list[str] = []
    used = 0
    for line in reversed(lines):
        if used + len(line) + 1 > budget - 80:
            note = f"*\N{HORIZONTAL ELLIPSIS} {len(lines) - len(kept)} earlier lines. `/export` has everything.*"
            return [note, *reversed(kept)]
        kept.append(line)
        used += len(line) + 1
    return list(reversed(kept))


def day_embed(view: DayView) -> discord.Embed:
    is_today = view.day == view.today
    title = f"\N{OPEN BOOK} {theme.day_label(view.day, view.today)}"
    if view.entries:
        description = "\n".join(fit_lines(timeline(view.entries)))
    elif is_today:
        description = "A fresh page. \N{SPARKLES}\nTap **Log a moment** whenever you switch tasks: one line is plenty."
    else:
        description = "Nothing logged this day, and that's completely okay. \N{PURPLE HEART}"
    embed = discord.Embed(title=title, description=description, colour=theme.BRAND)
    if view.entries:
        entries = view.entries
        breaks = sum(1 for e in entries if e.kind is EntryKind.BREAK)
        drifts = sum(1 for e in entries if e.kind is EntryKind.DRIFT)
        moods = "".join(theme.MOOD_EMOJI[e.mood] for e in entries if e.mood is not None)
        glance = [
            f"\N{JIGSAW PUZZLE PIECE} {len(entries)} entries \N{MIDDLE DOT} \N{HOT BEVERAGE} {breaks} "
            f"\N{MIDDLE DOT} \N{CYCLONE} {drifts}",
            f"{theme.TIME_EMOJI} {theme.ts(entries[0].logged_at)} \N{RIGHTWARDS ARROW} {theme.ts(entries[-1].logged_at)} "
            f"({theme.duration(entries[-1].logged_at - entries[0].logged_at)})",
        ]
        if moods:
            glance.append(f"Mood: {moods}")
        embed.add_field(name="At a glance", value="\n".join(glance), inline=False)
    embed.set_footer(text=f"{theme.long_date(view.day)} \N{MIDDLE DOT} {footer_streak(view.progress)}")
    return embed


def footer_streak(progress: Progress) -> str:
    streak = progress.streak
    if streak.current == 0:
        return "One line starts a new streak"
    if streak.at_risk:
        return f"{streak.current}-day streak. You missed yesterday; log today to keep it!"
    return f"{streak.current}-day streak \N{FIRE}"


def day_view(view: DayView) -> discord.ui.View:
    items = discord.ui.View(timeout=None)
    one_day = timedelta(days=1)
    items.add_item(DayButton(view.day - one_day, Show.EDIT, emoji="\N{BLACK LEFT-POINTING TRIANGLE}"))
    items.add_item(
        DayButton(
            view.day + one_day,
            Show.EDIT,
            emoji="\N{BLACK RIGHT-POINTING TRIANGLE}",
            disabled=view.day >= view.today,
        )
    )
    items.add_item(LogButton(EntryKind.NOTE))
    if view.day == view.today:
        items.add_item(LogButton(EntryKind.WRAP))
    return items


# --- Slash commands ----------------------------------------------------------------------


@app_commands.command(name="log", description="Log a moment: what you just did, and your next tiny step. Private.")
@app_commands.describe(
    did="What you just did (leave empty to open the form)",
    next_step="Your next tiny step, such as: open the doc",
)
@app_commands.rename(next_step="next")
@app_commands.guild_only()
async def log_command(interaction: discord.Interaction, did: str | None = None, next_step: str | None = None) -> None:
    channel_id = await guard(interaction)
    if channel_id is None:
        return
    if not did:
        await start_entry(interaction, channel_id, EntryKind.NOTE)
        return
    await begin(interaction, Show.NEW)
    await log_and_show(
        interaction, LogEntryRequest(interaction.user.id, channel_id, EntryKind.NOTE, text=did, next_step=next_step)
    )


@app_commands.command(name="break", description="Taking a break? One tap, and I'll time it for you.")
@app_commands.describe(note="Optional: what kind of break")
@app_commands.guild_only()
async def break_command(interaction: discord.Interaction, note: str | None = None) -> None:
    await quick_command(interaction, EntryKind.BREAK, note)


@app_commands.command(name="drift", description="Noticed you got distracted? Log it: noticing is the skill.")
@app_commands.describe(note="Optional: what pulled you away")
@app_commands.guild_only()
async def drift_command(interaction: discord.Interaction, note: str | None = None) -> None:
    await quick_command(interaction, EntryKind.DRIFT, note)


async def quick_command(interaction: discord.Interaction, kind: EntryKind, note: str | None) -> None:
    channel_id = await guard(interaction)
    if channel_id is None:
        return
    await begin(interaction, Show.NEW)
    await log_and_show(interaction, LogEntryRequest(interaction.user.id, channel_id, kind, text=note))


@app_commands.command(name="wrap", description="Wrap up your day: how it went, and tomorrow's first step.")
@app_commands.guild_only()
async def wrap_command(interaction: discord.Interaction) -> None:
    channel_id = await guard(interaction)
    if channel_id is None:
        return
    await start_entry(interaction, channel_id, EntryKind.WRAP)


@app_commands.command(name="today", description="Your day as a timeline, with the time between entries.")
@app_commands.guild_only()
async def today_command(interaction: discord.Interaction) -> None:
    if await guard(interaction) is None:
        return
    await show_day(interaction, None, Show.NEW)
