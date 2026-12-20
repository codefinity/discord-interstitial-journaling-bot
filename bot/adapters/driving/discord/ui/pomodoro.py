"""Discord UI for the pomodoro timer: the visual timer card, its buttons, /focus, and the ticker that rings it.

The timer is a choice. Members turn it on in their settings (ui/settings.py),
which ticks "Focus with a pomodoro timer" on the start form; /focus starts one
any time a task runs (with none, it opens the start form, ticked).

- **The timer card** is private. It shows the phase ("Focus 2 of 4"), the
  task, a progress bar, the time left, and the round in tomatoes (🍅🌱⚪⚪).
  Discord counts the end time down by itself; the bar is redrawn every
  TICK_SECONDS while Discord lets the bot edit the card (15 minutes after the
  click that showed it), and its Refresh button redraws it any time.
- **The ticker** asks every TICK_SECONDS which timers have run out (the core
  closes them: a focus starts its break), and rings each one in the channel
  it was started in, mentioning the member: Log a moment when a focus ends
  (the log form asks what it got done, for a bonus), Start the next focus when
  a break ends. The next focus never starts on its own. Like a nudge, a ring
  says nothing about the journal (not even the task's name), only its member
  may use its buttons, and it deletes itself once answered, or after
  RING_LIFETIME.

The card's buttons and the rings' are DynamicItems, registered in setup_hook,
so they keep working after a restart.
"""

import asyncio
import logging
import re
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import timedelta
from enum import StrEnum
from typing import TYPE_CHECKING, Any, Self

import discord
from discord import app_commands

from bot.adapters.driving.discord.ui import theme
from bot.adapters.driving.discord.ui.journal import (
    LogButton,
    StartTaskModal,
    on_row,
    refuse_with_way_out,
    start_entry,
)
from bot.adapters.driving.discord.ui.messages import Show, begin, client_of, guard, reply, report_failure
from bot.core.domain.entry import EntryKind
from bot.core.domain.errors import DomainError
from bot.core.domain.pomodoro import FOCUSES_PER_ROUND, Phase
from bot.core.ports.driving.commands.pomodoro import FinishTimerRequest, StartFocusRequest, StopTimerRequest
from bot.core.ports.driving.queries.journaling import GetLogPromptRequest, TimerView
from bot.core.ports.driving.queries.pomodoro import DueTimer, GetTimerRequest, ListDueTimersRequest, TimerStatus

if TYPE_CHECKING:
    from bot.adapters.driving.discord.client import JournalClient

log = logging.getLogger(__name__)

TICK_SECONDS = 30
RING_LIFETIME = 30 * 60  # seconds before an unanswered ring deletes itself
CARD_EDIT_SECONDS = 14 * 60  # Discord lets the bot edit a private card for 15 minutes after the click


# --- The timer card ------------------------------------------------------------------


def timer_embed(status: TimerStatus) -> discord.Embed:
    """The visual timer: a running focus or break, or what happened last and what comes next."""
    timer, task = status.timer, status.task
    if timer is not None and timer.live:
        return _live_embed(timer, status)
    settings = status.settings
    plan = f"{settings.focus_minutes} min of focus, then a {settings.short_break_minutes}-min break."
    if task is None:
        return discord.Embed(
            title=f"{theme.TOMATO_EMOJI} Pomodoro timer",
            description=(
                f"A timer runs inside a task: start one, then work in short sprints. {plan} I'll ping you "
                "when each one ends."
            ),
            colour=theme.BRAND,
        )
    title, opening = _after(timer, status)
    lines = [
        f"**{theme.snippet(task.title, 200)}**",
        "",
        opening,
        "",
        f"Round: {theme.tomatoes(status.next_round - 1)} \N{MIDDLE DOT} up next: focus {status.next_round} of "
        f"{FOCUSES_PER_ROUND}. {plan}",
    ]
    embed = discord.Embed(title=title, description="\n".join(lines), colour=theme.TIMER_COLOUR[Phase.FOCUS])
    embed.set_footer(text="The next focus starts when you tap. No rush.")
    return embed


def _live_embed(timer: TimerView, status: TimerStatus) -> discord.Embed:
    task_title = status.task.title if status.task is not None else None
    elapsed = max(status.now - timer.started_at, timedelta(0))
    fraction = min(1.0, elapsed / timer.length) if timer.length else 1.0
    left = max(timer.ends_at - status.now, timedelta(0))
    length_min = round(timer.length.total_seconds() / 60)
    done_min = min(length_min, int(elapsed.total_seconds() // 60))
    lines = [f"**{theme.snippet(task_title, 200)}**", ""] if task_title else []
    lines += [
        f"`{theme.bar(fraction)}` **{done_min} of {length_min} min**",
        f"\N{HOURGLASS WITH FLOWING SAND} **{theme.duration(left) if left.total_seconds() >= 30 else 'Time!'}** left "
        f"\N{MIDDLE DOT} ends {theme.ts(timer.ends_at)} ({theme.ts(timer.ends_at, 'R')})",
        "",
    ]
    if timer.phase is Phase.FOCUS:
        lines.append(f"Round: {theme.tomatoes(timer.round - 1, growing=True)}")
        tips = theme.FOCUS_TIPS
    else:
        earned = "a long break" if timer.phase is Phase.LONG_BREAK else "a break"
        lines.append(f"Round: {theme.tomatoes(timer.round)} \N{MIDDLE DOT} you've earned {earned}.")
        tips = theme.BREAK_TIPS
    title = f"{theme.PHASE_EMOJI[timer.phase]} {theme.phase_name(timer.phase, timer.round)}"
    embed = discord.Embed(title=title, description="\n".join(lines), colour=theme.TIMER_COLOUR[timer.phase])
    embed.set_footer(text=tips[timer.timer_id % len(tips)])  # one tip per timer: redraws don't shuffle it
    return embed


def _after(timer: TimerView | None, status: TimerStatus) -> tuple[str, str]:
    """The card's title and first words when no timer runs: what happened last in the task."""
    if timer is None:
        return f"{theme.TOMATO_EMOJI} Ready to focus?", "Pick the tiniest next step, then tap **Start focus**."
    if timer.phase is not Phase.FOCUS:
        if timer.completed:
            return "\N{HOT BEVERAGE} Break's over", "Welcome back! Ready when you are."
        return "\N{HOT BEVERAGE} Break ended early", "Back already? Great. Ready when you are."
    if timer.completed:
        return (
            f"{theme.TOMATO_EMOJI} Focus {timer.round} done!",
            "Nice work. **Log a moment**: what did it get done? Then start the next one when you're ready.",
        )
    ran = theme.duration((timer.closed_at or timer.started_at) - timer.started_at)
    return (
        f"{theme.TOMATO_EMOJI} Focus stopped",
        f"It ran {ran}, and every minute of focus counts. Ready for another go?",
    )


def timer_view(status: TimerStatus) -> discord.ui.View:
    """Refresh and stop a running timer, or start the next focus; then what to log."""
    view = discord.ui.View(timeout=None)
    timer = status.timer
    if status.task is None:
        view.add_item(LogButton(EntryKind.START))
        return view
    if timer is not None and timer.live:
        first = [TimerButton(TimerAction.SHOW, Show.EDIT)]
        if timer.phase is not Phase.FOCUS:
            first.append(TimerButton(TimerAction.FOCUS, Show.EDIT, label=f"Skip break: focus {status.next_round}"))
        first.append(TimerButton(TimerAction.STOP, Show.EDIT))
        logs = [LogButton(EntryKind.NOTE)]
        if timer.phase is Phase.FOCUS:
            logs.append(LogButton(EntryKind.DRIFT))
        logs.append(LogButton(EntryKind.END))
    else:
        first = [TimerButton(TimerAction.FOCUS, Show.EDIT, label=f"Start focus {status.next_round}")]
        logs = [LogButton(EntryKind.NOTE), LogButton(EntryKind.END)]
    for item in first:
        view.add_item(on_row(item, 0))
    for item in logs:
        view.add_item(on_row(item, 1))
    return view


class TimerAction(StrEnum):
    SHOW = "show"  # the card, or redraw it (Refresh)
    FOCUS = "focus"  # start a focus (or skip the rest of a break), then the card
    STOP = "stop"  # stop the timer, then the card


TIMER_BUTTONS: dict[TimerAction, tuple[str, str, discord.ButtonStyle]] = {  # label, emoji, style
    TimerAction.SHOW: ("Refresh", "\N{ANTICLOCKWISE DOWNWARDS AND UPWARDS OPEN CIRCLE ARROWS}", discord.ButtonStyle.secondary),
    TimerAction.FOCUS: ("Start focus", theme.TOMATO_EMOJI, discord.ButtonStyle.success),
    TimerAction.STOP: ("Stop timer", "\N{OCTAGONAL SIGN}", discord.ButtonStyle.secondary),
}


class TimerButton(
    discord.ui.DynamicItem[discord.ui.Button],
    template=r"journal:timer:(?P<action>show|focus|stop):(?P<show>new|edit)",
):
    """Shows the timer card (in a new message, or redrawing this one), starts a focus, or stops the timer."""

    def __init__(self, action: TimerAction, show: Show, *, label: str | None = None) -> None:
        default_label, emoji, style = TIMER_BUTTONS[action]
        super().__init__(
            discord.ui.Button(
                label=label or default_label,
                emoji=emoji,
                style=style,
                custom_id=f"journal:timer:{action.value}:{show.value}",
            )
        )
        self.action = action
        self.show = show

    @classmethod
    async def from_custom_id(
        cls, interaction: discord.Interaction, item: discord.ui.Item[Any], match: re.Match[str], /
    ) -> Self:
        return cls(TimerAction(match["action"]), Show(match["show"]))

    async def callback(self, interaction: discord.Interaction) -> None:
        # discord.py only logs a DynamicItem's errors, so tell the member here.
        try:
            channel_id = await guard(interaction)
            if channel_id is None:
                return
            await begin(interaction, self.show)
            use_cases = client_of(interaction).use_cases
            try:
                match self.action:
                    case TimerAction.FOCUS:
                        await use_cases.start_focus.execute(StartFocusRequest(interaction.user.id, channel_id))
                    case TimerAction.STOP:
                        await use_cases.stop_timer.execute(StopTimerRequest(interaction.user.id))
            except DomainError as error:
                await refuse_with_way_out(interaction, error)
                return
            await show_timer(interaction, self.show)
        except Exception as error:
            await report_failure(interaction, error)


async def show_timer(interaction: discord.Interaction, show: Show) -> None:
    """Show the member's timer card, after begin(interaction, show), and keep it ticking while Discord allows."""
    client = client_of(interaction)
    status = await client.use_cases.get_timer.execute(GetTimerRequest(interaction.user.id))
    embed, view = timer_embed(status), timer_view(status)
    if show is Show.NEW:
        message = await interaction.followup.send(embed=embed, view=view, ephemeral=True, wait=True)
        edit = message.edit
    else:
        await interaction.edit_original_response(embed=embed, view=view)
        edit = interaction.edit_original_response
    if status.timer is not None and status.timer.live:
        client.timer_cards.watch(interaction.user.id, edit, embed)
    else:
        client.timer_cards.forget(interaction.user.id)


@dataclass
class _Card:
    edit: Callable[..., Awaitable[Any]]
    shown_at: float
    drawn: tuple[str | None, str | None]  # what it shows now: title, description


class TimerCards:
    """The timer cards members are looking at, so the ticker can redraw them as their timers run.

    Discord lets the bot edit a private card only for 15 minutes after the click
    that showed it; after that, the card's Refresh button redraws it (and
    starts another 15 minutes). One card per member: the latest.
    """

    def __init__(self, now: Callable[[], float] = time.monotonic) -> None:
        self._now = now
        self._cards: dict[int, _Card] = {}

    def watch(self, user_id: int, edit: Callable[..., Awaitable[Any]], embed: discord.Embed) -> None:
        self._cards[user_id] = _Card(edit, self._now(), (embed.title, embed.description))

    def forget(self, user_id: int) -> None:
        self._cards.pop(user_id, None)

    @property
    def watched(self) -> set[int]:
        return set(self._cards)

    async def redraw(self, get_status: Callable[[int], Awaitable[TimerStatus]], *, only: int | None = None) -> None:
        """Redraw the cards whose picture changed (every card, or only that member's)."""
        for user_id, card in list(self._cards.items()):
            if only is not None and user_id != only:
                continue
            if self._now() - card.shown_at > CARD_EDIT_SECONDS:
                self.forget(user_id)  # Discord would refuse the edit.
                continue
            status = await get_status(user_id)
            embed = timer_embed(status)
            live = status.timer is not None and status.timer.live
            if (embed.title, embed.description) != card.drawn:
                try:
                    await card.edit(embed=embed, view=timer_view(status))
                except discord.HTTPException:
                    self.forget(user_id)  # Dismissed, or the token ran out.
                    continue
                card.drawn = (embed.title, embed.description)
            if not live:
                self.forget(user_id)


@app_commands.command(name="focus", description="A visual pomodoro timer for your task: focus, then a break.")
@app_commands.guild_only()
async def focus_command(interaction: discord.Interaction) -> None:
    channel_id = await guard(interaction)
    if channel_id is None:
        return
    use_cases = client_of(interaction).use_cases
    prompt = await use_cases.get_log_prompt.execute(GetLogPromptRequest(interaction.user.id))
    if prompt.task is None:  # A timer runs in a task: first, what are they working on? (a form comes first)
        await interaction.response.send_modal(StartTaskModal(channel_id, prompt, focus=True))
        return
    await begin(interaction, Show.NEW)
    if prompt.timer is None:
        try:
            await use_cases.start_focus.execute(StartFocusRequest(interaction.user.id, channel_id))
        except DomainError as error:
            await refuse_with_way_out(interaction, error)
            return
    await show_timer(interaction, Show.NEW)


# --- The ticker and its rings ---------------------------------------------------------


class Ticker:
    """Closes the timers that ran out, rings their members, and redraws the timer cards, every TICK_SECONDS."""

    def __init__(self, client: "JournalClient") -> None:
        self._client = client
        self._task: asyncio.Task[None] | None = None

    def start(self) -> None:
        if self._task is None:
            self._task = asyncio.create_task(self._run(), name="journal-pomodoro-ticker")

    def close(self) -> None:
        if self._task is not None:
            self._task.cancel()
            self._task = None

    async def _run(self) -> None:
        await self._client.wait_until_ready()
        while not self._client.is_closed():
            try:
                await self.tick()
            except Exception:  # A task's errors are otherwise lost, and the loop must go on.
                log.exception("Could not run the pomodoro ticker")
            await asyncio.sleep(TICK_SECONDS)

    async def tick(self) -> None:
        use_cases = self._client.use_cases
        for due in await use_cases.list_due_timers.execute(ListDueTimersRequest()):
            await use_cases.finish_timer.execute(FinishTimerRequest(due.user_id, due.timer_id))
            if not due.late and due.channel_id is not None:
                await self._ring(due)
        await self._client.timer_cards.redraw(self._status)

    async def _status(self, user_id: int) -> TimerStatus:
        return await self._client.use_cases.get_timer.execute(GetTimerRequest(user_id))

    async def _ring(self, due: DueTimer) -> None:
        channel = self._client.get_channel(due.channel_id) if due.channel_id is not None else None
        if not isinstance(channel, discord.TextChannel):
            return
        status = await self._status(due.user_id)
        try:
            await channel.send(
                ring_text(due, status),
                view=ring_view(due, status),
                allowed_mentions=discord.AllowedMentions(
                    everyone=False, roles=False, users=[discord.Object(due.user_id)]
                ),
                delete_after=RING_LIFETIME,
            )
            self._client.channel_cards.message_arrived(channel)
        except discord.HTTPException:
            log.warning("Could not ring member %s in channel %s", due.user_id, due.channel_id, exc_info=True)


def ring_text(due: DueTimer, status: TimerStatus) -> str:
    """What a ring says: never the task's name, which is private."""
    mention = f"<@{due.user_id}>"
    if due.phase is Phase.FOCUS:
        timer = status.timer
        if timer is not None and timer.live and timer.phase is not Phase.FOCUS:
            rest = "a long break" if timer.phase is Phase.LONG_BREAK else "a break"
            after = f" {theme.PHASE_EMOJI[timer.phase]} You've earned {rest}, until {theme.ts(timer.ends_at)}."
        else:
            after = ""
        return (
            f"{mention} {theme.TOMATO_EMOJI} **Focus {due.round} done!**{after} What did it get done? "
            "One line keeps the thread."
        )
    return f"{mention} \N{HOT BEVERAGE} **Break's over!** Ready for focus {status.next_round}? The timer waits for your tap."


def ring_view(due: DueTimer, status: TimerStatus) -> discord.ui.View:
    view = discord.ui.View(timeout=None)
    if due.phase is not Phase.FOCUS and status.task is not None:
        view.add_item(RingButton(due.user_id, "focus", label=f"Start focus {status.next_round}"))
    view.add_item(RingButton(due.user_id, "log"))
    if status.task is not None:
        view.add_item(RingButton(due.user_id, "end"))
    return view


RING_BUTTONS = {  # action: (label, emoji, style)
    "focus": ("Start focus", theme.TOMATO_EMOJI, discord.ButtonStyle.success),
    "log": ("Log a moment", "\N{MEMO}", discord.ButtonStyle.primary),
    "end": ("End task", theme.END_EMOJI, discord.ButtonStyle.secondary),
}


class RingButton(
    discord.ui.DynamicItem[discord.ui.Button],
    template=r"journal:pomodoro:(?P<user_id>[0-9]+):(?P<action>focus|log|end)",
):
    """A button on a timer's ring. Only the member it rings may use it; it then deletes the ring."""

    def __init__(self, user_id: int, action: str, *, label: str | None = None) -> None:
        default_label, emoji, style = RING_BUTTONS[action]
        super().__init__(
            discord.ui.Button(
                label=label or default_label,
                emoji=emoji,
                style=style,
                custom_id=f"journal:pomodoro:{user_id}:{action}",
            )
        )
        self.user_id = user_id
        self.action = action

    @classmethod
    async def from_custom_id(
        cls, interaction: discord.Interaction, item: discord.ui.Item[Any], match: re.Match[str], /
    ) -> Self:
        return cls(int(match["user_id"]), match["action"])

    async def callback(self, interaction: discord.Interaction) -> None:
        try:
            if interaction.user.id != self.user_id:
                await reply(
                    interaction,
                    "This timer is someone else's \N{SLIGHTLY SMILING FACE} Type /focus to start your own.",
                )
                return
            channel_id = await guard(interaction)
            if channel_id is None:
                return
            match self.action:
                case "log":
                    await start_entry(interaction, channel_id, EntryKind.NOTE, done=interaction.message)
                case "end":
                    await start_entry(interaction, channel_id, EntryKind.END, done=interaction.message)
                case "focus":
                    await self._focus(interaction, channel_id)
        except Exception as error:
            await report_failure(interaction, error)

    async def _focus(self, interaction: discord.Interaction, channel_id: int) -> None:
        await begin(interaction, Show.NEW)
        try:
            await client_of(interaction).use_cases.start_focus.execute(
                StartFocusRequest(interaction.user.id, channel_id)
            )
        except DomainError as error:
            await refuse_with_way_out(interaction, error)
            return
        await show_timer(interaction, Show.NEW)
        if interaction.message is not None:
            try:
                await interaction.message.delete()
            except discord.HTTPException:
                pass  # Already gone (it deletes itself after a while).
