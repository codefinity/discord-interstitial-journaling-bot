"""Gentle nudges: a short message in the journal channel that reminds a member to log.

Members turn them on in their settings (ui/settings.py), with an interval and
the hours of their day. Every NUDGE_CHECK_SECONDS the Nudger asks the core
which nudges are due (ListDueNudges: in their hours, an interval after their
last entry or nudge, longer while nudges go unanswered) and posts each one.

The bot works only in the journal channels, so a nudge is posted in the
channel where the member turned nudges on, mentioning them so that Discord
notifies them. It says nothing about their journal. It has three buttons:
Log a moment, Break, and Snooze 1h, which only that member may use, and it
deletes itself once answered, or after NUDGE_LIFETIME.
"""

import asyncio
import logging
import re
from typing import TYPE_CHECKING, Any, Self

import discord

from bot.adapters.driving.discord.ui import theme
from bot.adapters.driving.discord.ui.journal import start_entry
from bot.adapters.driving.discord.ui.messages import begin, client_of, guard, refuse, reply, report_failure
from bot.adapters.driving.discord.ui.messages import Show
from bot.core.domain.entry import EntryKind
from bot.core.domain.errors import DomainError
from bot.core.ports.driving.commands.settings import RecordNudgeSentRequest, SnoozeNudgesRequest
from bot.core.ports.driving.queries.settings import DueNudge, ListDueNudgesRequest

if TYPE_CHECKING:
    from bot.adapters.driving.discord.client import JournalClient

log = logging.getLogger(__name__)

NUDGE_CHECK_SECONDS = 60
NUDGE_LIFETIME = 20 * 60  # seconds before an unanswered nudge deletes itself
SNOOZE_MINUTES = 60

NUDGE_LINES = (
    "{mention} \N{ALARM CLOCK} quick check-in! What did you just finish?",
    "{mention} \N{HAND WITH INDEX FINGER AND THUMB CROSSED} gentle tap: 20 seconds to jot where you're at?",
    "{mention} \N{HOURGLASS WITH FLOWING SAND} time check! Where did the last stretch go?",
    "{mention} \N{COMPASS} pause and point: what's your next tiny step?",
    "{mention} \N{SPARKLES} a tiny breadcrumb for future you? One line is plenty.",
)


class Nudger:
    """Posts the nudges that are due, every NUDGE_CHECK_SECONDS, from when the bot is ready until it closes."""

    def __init__(self, client: "JournalClient") -> None:
        self._client = client
        self._task: asyncio.Task[None] | None = None

    def start(self) -> None:
        if self._task is None:
            self._task = asyncio.create_task(self._run(), name="journal-nudger")

    def close(self) -> None:
        if self._task is not None:
            self._task.cancel()
            self._task = None

    async def _run(self) -> None:
        await self._client.wait_until_ready()
        while not self._client.is_closed():
            try:
                await self.send_due()
            except Exception:  # A task's errors are otherwise lost, and the loop must go on.
                log.exception("Could not send the due nudges")
            await asyncio.sleep(NUDGE_CHECK_SECONDS)

    async def send_due(self) -> None:
        for nudge in await self._client.use_cases.list_due_nudges.execute(ListDueNudgesRequest()):
            await self._send(nudge)

    async def _send(self, nudge: DueNudge) -> None:
        channel = self._client.get_channel(nudge.channel_id)
        if isinstance(channel, discord.TextChannel):
            try:
                await channel.send(
                    nudge_text(nudge.user_id),
                    view=nudge_view(nudge.user_id),
                    allowed_mentions=discord.AllowedMentions(
                        everyone=False, roles=False, users=[discord.Object(nudge.user_id)]
                    ),
                    delete_after=NUDGE_LIFETIME,
                )
                self._client.channel_cards.message_arrived(channel)
            except discord.HTTPException:
                log.warning("Could not nudge member %s in channel %s", nudge.user_id, nudge.channel_id, exc_info=True)
        # Recorded even if posting failed, so that a missing permission doesn't
        # bring a retry every minute: the wait grows like for an unanswered nudge.
        await self._client.use_cases.record_nudge_sent.execute(RecordNudgeSentRequest(nudge.user_id))


def nudge_text(user_id: int) -> str:
    return theme.pick(NUDGE_LINES).format(mention=f"<@{user_id}>")


def nudge_view(user_id: int) -> discord.ui.View:
    view = discord.ui.View(timeout=None)
    view.add_item(NudgeButton(user_id, "log"))
    view.add_item(NudgeButton(user_id, "break"))
    view.add_item(NudgeButton(user_id, "snooze"))
    return view


NUDGE_BUTTONS = {  # action: (label, emoji, style)
    "log": ("Log a moment", "\N{MEMO}", discord.ButtonStyle.primary),
    "break": ("On a break", "\N{HOT BEVERAGE}", discord.ButtonStyle.secondary),
    "snooze": (f"Snooze {SNOOZE_MINUTES // 60}h", "\N{SLEEPING SYMBOL}", discord.ButtonStyle.secondary),
}


class NudgeButton(
    discord.ui.DynamicItem[discord.ui.Button],
    template=r"journal:nudge:(?P<user_id>[0-9]+):(?P<action>log|break|snooze)",
):
    """A button on a nudge. Only the member it nudges may use it; it then deletes the nudge."""

    def __init__(self, user_id: int, action: str) -> None:
        label, emoji, style = NUDGE_BUTTONS[action]
        super().__init__(
            discord.ui.Button(
                label=label, emoji=emoji, style=style, custom_id=f"journal:nudge:{user_id}:{action}"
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
                    "This nudge is for someone else \N{SLIGHTLY SMILING FACE} Tap **Log a moment** on the "
                    "journal card to log your own.",
                )
                return
            channel_id = await guard(interaction)
            if channel_id is None:
                return
            match self.action:
                case "log":
                    await start_entry(interaction, channel_id, EntryKind.NOTE, done=interaction.message)
                case "break":
                    await start_entry(interaction, channel_id, EntryKind.BREAK, done=interaction.message)
                case "snooze":
                    await snooze(interaction)
        except Exception as error:
            await report_failure(interaction, error)


async def snooze(interaction: discord.Interaction) -> None:
    await begin(interaction, Show.NEW)
    try:
        await client_of(interaction).use_cases.snooze_nudges.execute(
            SnoozeNudgesRequest(interaction.user.id, SNOOZE_MINUTES)
        )
    except DomainError as error:
        await refuse(interaction, error)
        return
    await interaction.followup.send(
        f"\N{SLEEPING SYMBOL} No nudges for {SNOOZE_MINUTES // 60} hour. Go get 'em!", ephemeral=True
    )
    if interaction.message is not None:
        try:
            await interaction.message.delete()
        except discord.HTTPException:
            pass
