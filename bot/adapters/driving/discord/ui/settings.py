"""Discord UI for a member's settings: timezone, gentle nudges, exporting and erasing their journal.

/settings (or the cards' gear button) shows a private card with the member's
timezone, the time it gives (so they can check it), and their nudges. Its
buttons open small forms: the timezone is typed ("Kolkata", "PST", "UTC+2"),
the nudges are picked from menus inside the form. Every button is a
DynamicItem whose custom ID says what it does and whether it redraws the card
it is on (edit) or answers with a new one (new).
"""

import io
import re
from datetime import date, datetime
from enum import StrEnum
from typing import Any, Self

import discord
from discord import app_commands

from bot.adapters.driving.discord.ui import theme
from bot.adapters.driving.discord.ui.messages import (
    Show,
    begin,
    client_of,
    guard,
    journal_channel_of,
    outside_message,
    present,
    refuse,
    reply,
    report_failure,
)
from bot.core.domain.entry import EntryKind
from bot.core.domain.errors import DomainError
from bot.core.domain.nudges import NUDGE_INTERVALS
from bot.core.domain.timezones import TIMEZONE_MAX_LENGTH
from bot.core.ports.driving.commands.settings import (
    EraseJournalRequest,
    SetNudgesRequest,
    SetTimezoneRequest,
    SnoozeNudgesRequest,
)
from bot.core.ports.driving.queries.journaling import EntryView
from bot.core.ports.driving.queries.review import ExportJournalRequest, JournalExport
from bot.core.ports.driving.queries.settings import GetSettingsRequest, SettingsView

MODAL_TIMEOUT = 15 * 60  # seconds a member has to send a settings form
SNOOZE_MINUTES = 120  # the card's Pause button
SETTINGS_TITLE = "\N{GEAR} Your settings"


class Action(StrEnum):
    OPEN = "open"
    TIMEZONE = "timezone"
    NUDGES = "nudges"
    SNOOZE = "snooze"
    EXPORT = "export"
    ERASE = "erase"
    ERASE_CONFIRM = "erase_confirm"
    KEEP = "keep"


BUTTONS: dict[Action, tuple[str, str, discord.ButtonStyle]] = {  # label, emoji, style
    Action.OPEN: ("Settings", "\N{GEAR}", discord.ButtonStyle.secondary),
    Action.TIMEZONE: ("Timezone", "\N{EARTH GLOBE EUROPE-AFRICA}", discord.ButtonStyle.primary),
    Action.NUDGES: ("Nudges", "\N{ALARM CLOCK}", discord.ButtonStyle.primary),
    Action.SNOOZE: ("Pause 2h", "\N{SLEEPING SYMBOL}", discord.ButtonStyle.secondary),
    Action.EXPORT: ("Export", "\N{OUTBOX TRAY}", discord.ButtonStyle.secondary),
    Action.ERASE: ("Erase...", "\N{WASTEBASKET}", discord.ButtonStyle.secondary),
    Action.ERASE_CONFIRM: ("Yes, erase everything", "\N{WASTEBASKET}", discord.ButtonStyle.danger),
    Action.KEEP: ("Keep my journal", "\N{PURPLE HEART}", discord.ButtonStyle.success),
}


class SettingsButton(
    discord.ui.DynamicItem[discord.ui.Button],
    template=r"journal:settings:(?P<action>[a-z_]+):(?P<show>new|edit)",
):
    """A button of the settings card, or one that opens it (or the timezone form) from elsewhere."""

    def __init__(self, action: Action, show: Show = Show.EDIT, *, label: str | None = None) -> None:
        default_label, emoji, style = BUTTONS[action]
        super().__init__(
            discord.ui.Button(
                label=label or default_label,
                emoji=emoji,
                style=style,
                custom_id=f"journal:settings:{action.value}:{show.value}",
            )
        )
        self.action = action
        self.show = show

    @classmethod
    async def from_custom_id(
        cls, interaction: discord.Interaction, item: discord.ui.Item[Any], match: re.Match[str], /
    ) -> Self:
        return cls(Action(match["action"]), Show(match["show"]))

    async def callback(self, interaction: discord.Interaction) -> None:
        # discord.py only logs a DynamicItem's errors, so tell the member here.
        try:
            if await guard(interaction) is None:
                return
            await handle(interaction, self.action, self.show)
        except Exception as error:
            await report_failure(interaction, error)


async def handle(interaction: discord.Interaction, action: Action, show: Show) -> None:
    use_cases = client_of(interaction).use_cases
    user_id = interaction.user.id
    match action:
        case Action.TIMEZONE:
            settings = await use_cases.get_settings.execute(GetSettingsRequest(user_id))
            await interaction.response.send_modal(TimezoneModal(show, settings.timezone))
        case Action.NUDGES:
            settings = await use_cases.get_settings.execute(GetSettingsRequest(user_id))
            await interaction.response.send_modal(NudgeModal(show, settings))
        case Action.EXPORT:
            await send_export(interaction)
        case Action.ERASE:
            await interaction.response.edit_message(embed=erase_embed(), view=erase_view())
        case Action.ERASE_CONFIRM:
            await begin(interaction, Show.EDIT)
            await use_cases.erase_journal.execute(EraseJournalRequest(user_id))
            await interaction.edit_original_response(embed=erased_embed(), view=None)
        case Action.SNOOZE:
            await begin(interaction, show)
            try:
                await use_cases.snooze_nudges.execute(SnoozeNudgesRequest(user_id, SNOOZE_MINUTES))
            except DomainError as error:
                await refuse(interaction, error)
                return
            await show_settings(interaction, show, begun=True)
        case Action.OPEN | Action.KEEP:
            await show_settings(interaction, show)


async def show_settings(interaction: discord.Interaction, show: Show, *, begun: bool = False) -> None:
    if not begun:
        await begin(interaction, show)
    settings = await client_of(interaction).use_cases.get_settings.execute(GetSettingsRequest(interaction.user.id))
    await present(interaction, show, embed=settings_embed(settings), view=settings_view(settings))


@app_commands.command(name="settings", description="Your timezone, gentle nudges, export and privacy.")
@app_commands.guild_only()
async def settings_command(interaction: discord.Interaction) -> None:
    if await guard(interaction) is None:
        return
    await show_settings(interaction, Show.NEW)


@app_commands.command(name="export", description="Download your whole journal as a Markdown file. Only you get it.")
@app_commands.guild_only()
async def export_command(interaction: discord.Interaction) -> None:
    if await guard(interaction) is None:
        return
    await send_export(interaction)


# --- The settings card ------------------------------------------------------------


def settings_embed(settings: SettingsView) -> discord.Embed:
    if settings.timezone is None:
        timezone = (
            "**Not set** (using UTC). Your days, and so your streak, roll over at UTC midnight. "
            "Tap **Timezone** to fix that."
        )
    else:
        timezone = (
            f"**{settings.timezone}**: your clock says **{theme.clock_label(settings.local_now)}** "
            f"({settings.local_now:%a}). Not right? Tap **Timezone**."
        )
    nudges = settings.nudges
    if nudges.interval_minutes is None:
        nudge_text = (
            "**Off.** Want a gentle tap every so often, during the hours you choose? Tap **Nudges**. "
            "They back off if you're busy."
        )
    else:
        where = f" in <#{settings.nudge_channel_id}>" if settings.nudge_channel_id else ""
        hours = (
            "all day"
            if nudges.start_hour == nudges.end_hour
            else f"{theme.hour_label(nudges.start_hour)} to {theme.hour_label(nudges.end_hour)}"
        )
        nudge_text = f"**Every {nudges.interval_minutes} min**, {hours}{where}."
        if settings.snoozed_until is not None:
            nudge_text += f"\n\N{SLEEPING SYMBOL} Paused until {theme.ts(settings.snoozed_until)}."
    embed = discord.Embed(title=SETTINGS_TITLE, colour=theme.BRAND)
    embed.add_field(name="\N{EARTH GLOBE EUROPE-AFRICA} Timezone", value=timezone, inline=False)
    embed.add_field(name="\N{ALARM CLOCK} Gentle nudges", value=nudge_text, inline=False)
    embed.add_field(
        name="\N{LOCK} Privacy",
        value=(
            "Your journal is private: only you see your entries, unless you tap \N{CHEERING MEGAPHONE} "
            "**Share** on one. **Export** downloads everything; **Erase** deletes everything."
        ),
        inline=False,
    )
    return embed


def settings_view(settings: SettingsView) -> discord.ui.View:
    view = discord.ui.View(timeout=None)
    view.add_item(SettingsButton(Action.TIMEZONE))
    view.add_item(SettingsButton(Action.NUDGES))
    if settings.nudges.enabled and settings.snoozed_until is None:
        view.add_item(SettingsButton(Action.SNOOZE))
    view.add_item(SettingsButton(Action.EXPORT, Show.NEW))
    view.add_item(SettingsButton(Action.ERASE))
    return view


def erase_embed() -> discord.Embed:
    return discord.Embed(
        title="\N{WARNING SIGN} Erase your whole journal?",
        description=(
            "This deletes **every entry, badge and setting** I keep about you, in every journal channel. "
            "It can't be undone.\n\nTip: tap **Export** first to keep a copy."
        ),
        colour=theme.DANGER,
    )


def erase_view() -> discord.ui.View:
    view = discord.ui.View(timeout=None)
    view.add_item(SettingsButton(Action.KEEP))
    view.add_item(SettingsButton(Action.EXPORT, Show.NEW))
    view.add_item(SettingsButton(Action.ERASE_CONFIRM))
    return view


def erased_embed() -> discord.Embed:
    return discord.Embed(
        title="\N{WASTEBASKET} Your journal is erased",
        description=(
            "Everything is gone. If you ever want a fresh start, tap \N{MEMO} **Log a moment**. "
            "I'll be here. \N{PURPLE HEART}"
        ),
        colour=theme.BRAND,
    )


# --- The forms ---------------------------------------------------------------------


class TimezoneModal(discord.ui.Modal, title="Your timezone"):
    def __init__(self, show: Show, current: str | None) -> None:
        super().__init__(timeout=MODAL_TIMEOUT)
        self.show = show
        self.timezone_input = discord.ui.TextInput(
            default=current,
            placeholder="Kolkata, New York, London, PST, UTC+5:30...",
            min_length=1,
            max_length=TIMEZONE_MAX_LENGTH,
        )
        self.add_item(
            discord.ui.Label(
                text="Your city or timezone",
                description="So your day (and your streak) starts at your midnight.",
                component=self.timezone_input,
            )
        )

    async def on_submit(self, interaction: discord.Interaction) -> None:
        try:
            await begin(interaction, self.show)
            try:
                await client_of(interaction).use_cases.set_timezone.execute(
                    SetTimezoneRequest(interaction.user.id, self.timezone_input.value)
                )
            except DomainError as error:
                await refuse(interaction, error)
                return
            await show_settings(interaction, self.show, begun=True)
        except Exception as error:
            await report_failure(interaction, error)


OFF = "off"


class NudgeModal(discord.ui.Modal, title="Gentle nudges"):
    """How often, and between which hours (on the member's clock), the bot may nudge them to log."""

    def __init__(self, show: Show, settings: SettingsView) -> None:
        super().__init__(timeout=MODAL_TIMEOUT)
        self.show = show
        nudges = settings.nudges
        self.current = nudges
        self.interval = discord.ui.Select(
            options=[
                discord.SelectOption(
                    label="Off", value=OFF, emoji="\N{BELL WITH CANCELLATION STROKE}", default=not nudges.enabled
                )
            ]
            + [
                discord.SelectOption(
                    label=f"Every {minutes} min",
                    value=str(minutes),
                    emoji="\N{BELL}",
                    default=nudges.interval_minutes == minutes,
                )
                for minutes in NUDGE_INTERVALS
            ],
        )
        self.start = _hour_select(nudges.start_hour)
        self.end = _hour_select(nudges.end_hour)
        self.add_item(
            discord.ui.Label(
                text="Nudge me",
                description="A tap in the channel when you haven't logged for a while.",
                component=self.interval,
            )
        )
        self.add_item(discord.ui.Label(text="From", description="On your own clock.", component=self.start))
        self.add_item(discord.ui.Label(text="Until", description="Quiet after this hour.", component=self.end))

    async def on_submit(self, interaction: discord.Interaction) -> None:
        try:
            channel_id = journal_channel_of(interaction)
            if channel_id is None:
                await reply(interaction, outside_message(client_of(interaction).journal_channel_ids))
                return
            await begin(interaction, self.show)
            # A menu left as it was still sends its choice; the fallbacks are for safety.
            current = self.current
            interval = self.interval.values[0] if self.interval.values else str(current.interval_minutes or OFF)
            try:
                await client_of(interaction).use_cases.set_nudges.execute(
                    SetNudgesRequest(
                        user_id=interaction.user.id,
                        channel_id=channel_id,
                        interval_minutes=None if interval == OFF else int(interval),
                        start_hour=int(self.start.values[0]) if self.start.values else current.start_hour,
                        end_hour=int(self.end.values[0]) if self.end.values else current.end_hour,
                    )
                )
            except DomainError as error:
                await refuse(interaction, error)
                return
            await show_settings(interaction, self.show, begun=True)
        except Exception as error:
            await report_failure(interaction, error)


def _hour_select(selected: int) -> discord.ui.Select:
    return discord.ui.Select(
        options=[
            discord.SelectOption(label=theme.hour_label(hour), value=str(hour), default=hour == selected)
            for hour in range(24)
        ],
    )


# --- Export --------------------------------------------------------------------------


async def send_export(interaction: discord.Interaction) -> None:
    await begin(interaction, Show.NEW)
    export = await client_of(interaction).use_cases.export_journal.execute(
        ExportJournalRequest(interaction.user.id)
    )
    if not export.entries:
        await interaction.followup.send(
            "Your journal is empty, so there's nothing to export yet. Tap \N{MEMO} **Log a moment** to start!",
            ephemeral=True,
        )
        return
    today = discord.utils.utcnow().date()
    file = discord.File(io.BytesIO(export_markdown(export, today).encode("utf-8")), filename=f"journal-{today}.md")
    await interaction.followup.send(
        f"\N{OUTBOX TRAY} Here's your whole journal: {len(export.entries)} entries. It's yours to keep.",
        file=file,
        ephemeral=True,
    )


def export_markdown(export: JournalExport, today: date) -> str:
    """The journal as Markdown: one section per day, one bullet per entry, at the member's clock time.

    A task's start is a bullet with its name; what was logged in it, and its
    end, are nested below. A task carried over from an earlier day gets its
    name again as a bullet.
    """
    lines = [
        "# My interstitial journal",
        "",
        f"Exported {today.isoformat()}. Timezone: {export.timezone or 'UTC (not set)'}.",
    ]
    current_day = None
    shown_task: int | None = None  # the task whose name is the bullet above
    started: dict[int, datetime] = {}
    for entry in export.entries:
        if entry.local_day != current_day:
            current_day = entry.local_day
            shown_task = None
            lines += ["", f"## {theme.long_date(current_day)}, {current_day.year}", ""]
        if entry.kind is EntryKind.START and entry.task_id is not None:
            started[entry.task_id] = entry.logged_at
        elif entry.task_id is not None and entry.task_id != shown_task:
            lines.append(f"- {theme.START_EMOJI} **{entry.task_title}** (started earlier)")
        nested = entry.task_id is not None and entry.kind is not EntryKind.START
        shown_task = entry.task_id if entry.kind is not EntryKind.END else None

        indent = "  " if nested else ""
        when = entry.local_logged_at
        first, *rest = export_label(entry, started).splitlines() or [""]
        lines.append(f"{indent}- **{when:%H:%M}** {theme.KIND_EMOJI[entry.kind]} {first}")
        lines += [f"{indent}  {line}" for line in rest]
        if entry.next_step:
            label = "First step" if entry.kind is EntryKind.START else "Next"
            lines.append(f"{indent}  - {theme.NEXT_EMOJI} {label}: {entry.next_step}")
        if entry.mood is not None:
            lines.append(f"{indent}  - {theme.MOOD_EMOJI[entry.mood]} Feeling {theme.MOOD_LABEL[entry.mood]}")
    return "\n".join(lines) + "\n"


def export_label(entry: EntryView, started: dict[int, datetime]) -> str:
    if entry.kind is EntryKind.START and entry.task_title:
        return f"Started: **{entry.task_title}**"
    if entry.kind is EntryKind.END:
        start = started.get(entry.task_id) if entry.task_id is not None else None
        took = f" ({theme.duration(entry.logged_at - start)})" if start is not None else ""
        return f"Done{took}" + (f": {entry.text}" if entry.text else "")
    return entry.text or theme.KIND_LABEL[entry.kind]
