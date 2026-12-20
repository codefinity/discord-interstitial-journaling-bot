"""Discord UI for writing and reading the journal: tasks, the log forms, one-tap entries, the receipt, and the day.

Interstitial journaling happens at every switch between tasks, dozens of times
a day, so every path here is as short as Discord allows:

- **Start a task** asks what the task is, its tiny first step, and
  how you feel. Its name is filled in with what you said was next. A task
  runs until you end it, and one runs at a time: starting a task during
  another switches to it, ending the running one (the form says so).
- **Log a moment** (the channel card's button, or /log) opens a small form: what
  you just did, your next tiny step, and how you feel (a menu, one tap). Only
  the first is needed. The form picks up where you left off: "You planned:
  open the doc", "Your break lasted 18 min". /log with text logs at once.
- **Break** is one tap: no form, no typing. **I drifted** opens a short form,
  "I'm back on track": what pulled you away (picked from common distractions,
  in your own words, or both) and your tiny step back (all optional), and how
  you feel. Sending it logs the drift: noticing is the skill,
  and noticing is coming back.
- Moments, breaks and drifts live inside the running task. With none running,
  Log a moment and I drifted ask for the task first (the start form), and a
  Break is the member's own: there's nothing to log between tasks.
- **End task** (or /end) asks what got done, what's next and how you feel (all
  optional), then asks whether to start another task.
- **Wrap up** closes the day, with tomorrow's first step.
- Every entry answers with a **receipt** that only the member sees: the time
  since their last entry (time made visible), its task, the XP and badges it
  earned, the streak, and buttons to undo it, share it, or see the day.
- **My day** shows the day as a timeline, grouped by task, with the gap between entries.

Discord shows a pop-up form only in reply to a click or a command, and can't
put a text box in a message, so the typing happens in the form. Every reply is
ephemeral: the journal is private unless the member shares an entry.

Every button is a DynamicItem whose custom ID carries what it acts on,
registered in setup_hook, so buttons keep working after a restart. The forms
are not: discord.py keeps one in memory, under a random custom ID, for
MODAL_TIMEOUT. Do not call stop() on these views after sending them.
"""

import re
from collections.abc import Awaitable, Callable
from datetime import date, datetime, timedelta
from typing import Any, Self

import discord
from discord import app_commands

from bot.adapters.driving.discord.ui import theme
from bot.adapters.driving.discord.ui.messages import (
    Show,
    begin,
    client_of,
    explain,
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
from bot.core.domain.errors import DomainError, NoTaskRunning, TaskAlreadyRunning
from bot.core.domain.rewards import BONUS_XP, COMEBACK_DAYS, Bonus
from bot.core.domain.task import TITLE_MAX_LENGTH
from bot.core.ports.driving.commands.journaling import DeleteEntryRequest, LogEntryRequest
from bot.core.ports.driving.commands.tasks import EndTaskRequest, StartTaskRequest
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
    TaskView,
)

MODAL_TIMEOUT = 60 * 60  # seconds: how long a member has to send a form
MODAL_TITLE_MAX_LENGTH = 45
SELECT_OPTIONS_MAX = 25  # Discord's limits for a select menu
SELECT_LABEL_MAX_LENGTH = 100  # Discord's limit for a form's title
PLACEHOLDER_MAX_LENGTH = 100  # Discord's limit for a text box's placeholder and a label's description
LONG_GAP = timedelta(minutes=90)  # a gap the day view marks with an hourglass
DESCRIPTION_BUDGET = 3800  # characters of an embed's description the day view fills (Discord allows 4096)
FIELD_VALUE_MAX_LENGTH = 1024  # Discord's limit for an embed field's value
DRIFT_PICKS_MAX = 3  # distractions a member can pick in the drift form: one often leads to the next
# Room for the picks ("Phone, social media, a rabbit hole online: ") before what they type, so the two always fit.
DRIFT_WORDS_MAX_LENGTH = TEXT_MAX_LENGTH - (
    sum(sorted(len(label) for _, label in theme.DISTRACTIONS)[-DRIFT_PICKS_MAX:]) + 2 * DRIFT_PICKS_MAX
)

BONUS_LABEL = {
    Bonus.NEXT_STEP: f"{theme.NEXT_EMOJI} next step",
    Bonus.FEELING: "\N{THOUGHT BALLOON} feeling",
    Bonus.FIRST_TODAY: "\N{SUN WITH FACE} first today",
    Bonus.COMEBACK: "\N{SUNRISE} welcome back",
    Bonus.FOCUS: f"{theme.TOMATO_EMOJI} after a focus",
}


# --- Buttons that log ----------------------------------------------------------------

LOG_BUTTONS: dict[EntryKind, tuple[str, str, discord.ButtonStyle]] = {  # label, emoji, style
    EntryKind.START: ("Start a task", theme.START_EMOJI, discord.ButtonStyle.success),
    EntryKind.NOTE: ("Log a moment", "\N{MEMO}", discord.ButtonStyle.primary),
    EntryKind.BREAK: ("Break", "\N{HOT BEVERAGE}", discord.ButtonStyle.secondary),
    EntryKind.DRIFT: ("I drifted", "\N{CYCLONE}", discord.ButtonStyle.secondary),
    EntryKind.END: ("End task", theme.END_EMOJI, discord.ButtonStyle.secondary),
    EntryKind.WRAP: ("Wrap up my day", "\N{CRESCENT MOON}", discord.ButtonStyle.secondary),
}

NO_TASK_TO_END = (
    "No task is running, so there's nothing to end. \N{SLIGHTLY SMILING FACE} "
    "Tap **Start a task** when you begin something."
)
FREE_BREAK = (
    "\N{HOT BEVERAGE} You're between tasks, so this pause is all yours: there's nothing to log. "
    "When you're ready, start your next task."
)


def log_custom_id(kind: EntryKind) -> str:
    return f"journal:log:{kind.value}"


def on_row(item: discord.ui.Item, row: int) -> discord.ui.Item:
    item.row = row
    return item


class LogButton(
    discord.ui.DynamicItem[discord.ui.Button], template=r"journal:log:(?P<kind>note|break|drift|wrap|start|end)"
):
    """Start a task and End task (open their forms), Log a moment (opens the form), Break and I drifted
    (one tap), Wrap up my day (opens its form)."""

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
    """Open the form for this kind of entry, or log a break or a drift at once.

    Moments, breaks and drifts live inside a task, so the bot first reads
    whether one runs (quickly: a form must be the first answer). With none
    running, a moment or a drift opens the start form instead, and a break is
    the member's own. A start always asks for the task's name; during a task,
    its form says that starting the new one ends the running one (a switch).

    done is a message to delete once the entry is logged, such as the nudge it answers.
    """
    if kind is EntryKind.WRAP:
        await interaction.response.send_modal(WrapModal(channel_id, done=done))
        return
    prompt = await client_of(interaction).use_cases.get_log_prompt.execute(GetLogPromptRequest(interaction.user.id))
    task = prompt.task
    match kind:
        case EntryKind.START:
            await interaction.response.send_modal(StartTaskModal(channel_id, prompt, done=done))
        case EntryKind.END if task is None:
            await interaction.response.send_message(NO_TASK_TO_END, view=start_view(), ephemeral=True)
        case EntryKind.END:
            await interaction.response.send_modal(EndTaskModal(channel_id, task, prompt.on_task_for, done=done))
        case EntryKind.BREAK if task is None:
            await interaction.response.send_message(FREE_BREAK, view=start_view(), ephemeral=True)
            await delete_quietly(done)
        case _ if task is None:  # A moment or a drift: first, what are they working on?
            await interaction.response.send_modal(StartTaskModal(channel_id, prompt, asked=True, done=done))
        case EntryKind.NOTE:
            await interaction.response.send_modal(LogModal(channel_id, prompt, done=done))
        case EntryKind.DRIFT:
            await interaction.response.send_modal(DriftModal(channel_id, prompt, done=done))
        case _:
            await begin(interaction, Show.NEW)
            await log_and_show(interaction, LogEntryRequest(interaction.user.id, channel_id, kind), done=done)


async def write_and_show(
    interaction: discord.Interaction, write: Callable[[], Awaitable[int]], *, done: discord.Message | None = None
) -> None:
    """Run the command that writes an entry, and show the entry's receipt, after begin(interaction, Show.NEW)."""
    try:
        entry_id = await write()
        receipt = await client_of(interaction).use_cases.get_entry_receipt.execute(
            GetEntryReceiptRequest(user_id=interaction.user.id, entry_id=entry_id)
        )
    except DomainError as error:
        await refuse_with_way_out(interaction, error)
        return
    await interaction.followup.send(embed=receipt_embed(receipt), view=receipt_view(receipt), ephemeral=True)
    await delete_quietly(done)


async def log_and_show(
    interaction: discord.Interaction, request: LogEntryRequest, *, done: discord.Message | None = None
) -> None:
    """Log the entry and show its receipt, after begin(interaction, Show.NEW)."""
    log_entry = client_of(interaction).use_cases.log_entry
    await write_and_show(interaction, lambda: log_entry.execute(request), done=done)


async def start_and_show(
    interaction: discord.Interaction, request: StartTaskRequest, *, done: discord.Message | None = None
) -> None:
    """Start the task and show its start's receipt, after begin(interaction, Show.NEW)."""
    start_task = client_of(interaction).use_cases.start_task
    await write_and_show(interaction, lambda: start_task.execute(request), done=done)


async def end_and_show(
    interaction: discord.Interaction, request: EndTaskRequest, *, done: discord.Message | None = None
) -> None:
    """End the task and show its end's receipt, which asks about the next task, after begin(interaction, Show.NEW)."""
    end_task = client_of(interaction).use_cases.end_task
    await write_and_show(interaction, lambda: end_task.execute(request), done=done)


async def refuse_with_way_out(interaction: discord.Interaction, error: DomainError) -> None:
    """Say why the bot refused, with the button that gets the member going again, if there is one."""
    view = way_out(error)
    if view is None:
        await refuse(interaction, error)
    else:
        await interaction.followup.send(explain(error), view=view, ephemeral=True)


def way_out(error: DomainError) -> discord.ui.View | None:
    match error:
        case NoTaskRunning():
            return start_view()
        case TaskAlreadyRunning():
            view = discord.ui.View(timeout=None)
            view.add_item(LogButton(EntryKind.START))
            view.add_item(LogButton(EntryKind.END))
            return view
        case _:
            return None


async def delete_quietly(message: discord.Message | None) -> None:
    if message is not None:
        try:
            await message.delete()
        except discord.HTTPException:
            pass  # Already gone (it deletes itself after a while).


# --- Tasks -----------------------------------------------------------------------------


def start_view() -> discord.ui.View:
    view = discord.ui.View(timeout=None)
    view.add_item(LogButton(EntryKind.START))
    return view


def task_counts(task: TaskView, *, zeros: bool = False) -> str:
    """What was logged in the task, such as "📝 2 moments · ☕ 1 break · 🍅 1 focus", or "" if nothing yet.

    zeros: name every kind of entry, even those not logged ("🌀 0 drifts").
    Pomodoro focuses are named only once there are some.
    """
    parts = [
        (task.moments, theme.KIND_EMOJI[EntryKind.NOTE], "moment", None),
        (task.breaks, theme.KIND_EMOJI[EntryKind.BREAK], "break", None),
        (task.drifts, theme.KIND_EMOJI[EntryKind.DRIFT], "drift", None),
    ]
    shown = [f"{emoji} {theme.plural(count, word, words)}" for count, emoji, word, words in parts if count or zeros]
    if task.focuses:
        shown.append(f"{theme.TOMATO_EMOJI} {theme.plural(task.focuses, 'focus', 'focuses')}")
    return " \N{MIDDLE DOT} ".join(shown)


def suggested_task(prompt: LogPrompt) -> str | None:
    """The name to offer for the next task: what's next from the last task's end, or tomorrow's first step."""
    last = prompt.last
    if last is not None and last.kind in (EntryKind.END, EntryKind.WRAP) and last.next_step:
        return last.next_step[:TITLE_MAX_LENGTH]
    return None


class StartTaskModal(discord.ui.Modal):
    """The start form: what the task is (needed, filled in with what's next), its tiny first step, and how they feel.

    The task can be typed, or picked from the member's recent tasks: a picked
    one wins over the box, which is filled in with what's next and so may not
    be what they chose. asked: the member tapped Log a moment or I drifted with
    no task running, so the bot asks for the task first. During a task, the
    form says that starting the new one ends the running one, and it ends only
    that one; that task isn't offered.

    With the pomodoro timer on (or focus: the member typed /focus with no task
    running), the form offers a focus on the new task, ticked.
    """

    def __init__(
        self,
        channel_id: int,
        prompt: LogPrompt,
        *,
        asked: bool = False,
        focus: bool = False,
        done: discord.Message | None = None,
    ) -> None:
        self.ending = prompt.task
        if asked or focus:
            title = f"{theme.START_EMOJI} First, what's your task?"
        elif self.ending is not None:
            title = f"{theme.START_EMOJI} Switch to a new task"
        else:
            title = f"{theme.START_EMOJI} Start a task"
        super().__init__(title=title, timeout=MODAL_TIMEOUT)
        self.channel_id = channel_id
        self.done = done
        suggestion = suggested_task(prompt)
        running = self.ending.title if self.ending is not None else None
        self.recent = [title for title in prompt.recent_tasks if title != running][:SELECT_OPTIONS_MAX]
        self.task_input = discord.ui.TextInput(
            placeholder="e.g. Write the quarterly report",
            default=suggestion,
            required=not self.recent,  # with recent tasks, a pick will do
            min_length=None if self.recent else 1,
            max_length=TITLE_MAX_LENGTH,
        )
        self.recent_input = recent_task_select(self.recent) if self.recent else None
        self.step_input = discord.ui.TextInput(
            placeholder="e.g. Open the doc. Tiny steps win!",
            required=False,
            max_length=NEXT_STEP_MAX_LENGTH,
        )
        self.mood_input = mood_choice()
        settings = prompt.pomodoro
        self.focus_input = discord.ui.Checkbox(default=True) if focus or settings.enabled else None
        if focus:
            description = "A timer runs inside a task. What are you working on?"
        elif asked:
            description = "Logs live inside a task. What are you working on?"
        elif self.ending is not None:
            spent = f", {theme.duration(prompt.on_task_for)} in" if prompt.on_task_for is not None else ""
            description = f"Starting it ends {theme.snippet(self.ending.title, 50)}{spent}."
        elif suggestion:
            description = "You said this was next. Keep it, or change it."
        elif self.recent:
            description = "Type it, or pick a recent one below."
        else:
            description = "One line: what you're about to work on."
        self.add_item(
            discord.ui.Label(text="What's the task?", description=_fit(description), component=self.task_input)
        )
        if self.recent_input is not None:
            self.add_item(
                discord.ui.Label(
                    text="Or pick a recent task",
                    description="Picking one replaces what's typed above.",
                    component=self.recent_input,
                )
            )
        self.add_item(
            discord.ui.Label(
                text="Your tiny first step",
                description="Starting is the hard part: make it so small it's almost silly.",
                component=self.step_input,
            )
        )
        self.add_item(discord.ui.Label(text="How do you feel?", component=self.mood_input))
        if self.focus_input is not None:
            self.add_item(
                discord.ui.Label(
                    text=f"{theme.TOMATO_EMOJI} Focus with a pomodoro timer",
                    description=_fit(
                        f"{settings.focus_minutes} min of focus, then a {settings.short_break_minutes}-min break. "
                        "Untick to skip it this time."
                    ),
                    component=self.focus_input,
                )
            )

    async def on_submit(self, interaction: discord.Interaction) -> None:
        try:
            await begin(interaction, Show.NEW)
            await start_and_show(
                interaction,
                StartTaskRequest(
                    user_id=interaction.user.id,
                    channel_id=self.channel_id,
                    title=self.chosen_title(),
                    first_step=self.step_input.value,
                    mood=chosen_mood(self.mood_input),
                    ending_task_id=self.ending.task_id if self.ending is not None else None,
                    focus=self.focus_input is not None and self.focus_input.value,
                ),
                done=self.done,
            )
        except Exception as error:
            await report_failure(interaction, error)

    def chosen_title(self) -> str:
        """The recent task picked, if any; else what's typed (blank if neither: the core refuses it)."""
        if self.recent_input is not None and self.recent_input.values:
            return self.recent[int(self.recent_input.values[0])]
        return self.task_input.value


def recent_task_select(titles: list[str]) -> discord.ui.Select:
    """The member's recent tasks, newest first. A value is the task's place in the list (a name may be too long)."""
    return discord.ui.Select(
        placeholder="Pick one (optional)",
        min_values=0,
        max_values=1,
        required=False,
        options=[
            discord.SelectOption(label=theme.snippet(title, SELECT_LABEL_MAX_LENGTH), value=str(place))
            for place, title in enumerate(titles)
        ],
    )


class EndTaskModal(discord.ui.Modal):
    """The end form: what got done, what's next, and how they feel. All optional: ending can take one tap.

    It ends the task it shows, not whichever runs when it is sent.
    """

    def __init__(
        self,
        channel_id: int,
        task: TaskView,
        on_task_for: timedelta | None,
        *,
        done: discord.Message | None = None,
    ) -> None:
        title = theme.snippet(f"{theme.END_EMOJI} Done: {task.title}", MODAL_TITLE_MAX_LENGTH)
        super().__init__(title=title, timeout=MODAL_TIMEOUT)
        self.channel_id = channel_id
        self.task_id = task.task_id
        self.done = done
        self.done_input = discord.ui.TextInput(
            style=discord.TextStyle.paragraph,
            placeholder="e.g. Drafted the intro and the charts. Proud of the intro!",
            required=False,
            max_length=TEXT_MAX_LENGTH,
        )
        self.next_input = discord.ui.TextInput(
            placeholder="e.g. Reply to Sam's email",
            required=False,
            max_length=NEXT_STEP_MAX_LENGTH,
        )
        self.mood_input = mood_choice()
        spent = f"{theme.duration(on_task_for)} on it. " if on_task_for is not None else ""
        self.add_item(
            discord.ui.Label(
                text="What got done?",
                description=_fit(f"{spent}Wins count, even tiny ones."),
                component=self.done_input,
            )
        )
        self.add_item(
            discord.ui.Label(
                text="What's next?",
                description="Your next task: I'll offer to start it.",
                component=self.next_input,
            )
        )
        self.add_item(discord.ui.Label(text="How do you feel?", component=self.mood_input))

    async def on_submit(self, interaction: discord.Interaction) -> None:
        try:
            await begin(interaction, Show.NEW)
            await end_and_show(
                interaction,
                EndTaskRequest(
                    user_id=interaction.user.id,
                    channel_id=self.channel_id,
                    task_id=self.task_id,
                    done=self.done_input.value,
                    next_step=self.next_input.value,
                    mood=chosen_mood(self.mood_input),
                ),
                done=self.done,
            )
        except Exception as error:
            await report_failure(interaction, error)


# --- The forms -------------------------------------------------------------------------


def mood_choice() -> discord.ui.RadioGroup:
    """How they feel, as radio buttons: all five in view, one tap, no menu to open. Optional.

    Discord allows no buttons in a form; a radio group is the form's one-tap choice.
    """
    return discord.ui.RadioGroup(
        required=False,
        options=[
            discord.RadioGroupOption(
                label=f"{theme.MOOD_EMOJI[mood]} {theme.MOOD_LABEL[mood].capitalize()}", value=str(int(mood))
            )
            for mood in reversed(Mood)
        ],
    )


def chosen_mood(choice: discord.ui.RadioGroup) -> Mood | None:
    return Mood(int(choice.value)) if choice.value else None


def _fit(text: str) -> str:
    return theme.snippet(text, PLACEHOLDER_MAX_LENGTH)


def form_wording(prompt: LogPrompt) -> tuple[str, str, str]:
    """The log form's title, and the first box's description and placeholder, picking up where they left off."""
    last = prompt.last
    if prompt.focus_done is not None:
        title = f"{theme.TOMATO_EMOJI} Focus {prompt.focus_done.round} done!"
        description = f"What did it get done? A sentence or two is plenty (+{BONUS_XP[Bonus.FOCUS]} XP)."
    elif last is not None and last.kind is EntryKind.BREAK and prompt.since_last is not None and not prompt.first_today:
        title = "\N{HOT BEVERAGE} Welcome back from your break"
        description = f"Your break lasted {theme.duration(prompt.since_last)}. Where are you now?"
    elif prompt.first_today:
        title = "\N{SUN WITH FACE} First check-in today"
        description = "How are you arriving? What's on your plate?"
    elif prompt.task is not None:
        title = "\N{MEMO} Log a moment"
        spent = f" \N{MIDDLE DOT} {theme.duration(prompt.on_task_for)} in" if prompt.on_task_for is not None else ""
        description = f"On {prompt.task.title}{spent}. A sentence or two is plenty."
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
        self.mood_input = mood_choice()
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


class DriftModal(discord.ui.Modal):
    """I drifted: what pulled them away and their tiny step back (all optional), and how they feel.

    What pulled them away can be picked from common distractions (a tap is
    quicker than typing), said in their own words, or both: the drift's text is
    the picks, then their words ("Phone, videos or TV: one message, then 20 min").

    Noticing a drift is coming back from it, so sending this form logs the drift
    and says they're back on track. Discord names a form's button Submit, and
    bots can't rename it, so the form's title says it instead.
    """

    def __init__(self, channel_id: int, prompt: LogPrompt, *, done: discord.Message | None = None) -> None:
        super().__init__(title=f"{theme.NEXT_EMOJI} I'm back on track", timeout=MODAL_TIMEOUT)
        self.channel_id = channel_id
        self.done = done
        last = prompt.last
        planned = f"You planned: {last.next_step}" if last is not None and last.next_step else None
        self.pulled_input = distraction_select()
        self.text_input = discord.ui.TextInput(
            placeholder="e.g. Checked one message, then 20 min of videos",
            required=False,
            max_length=DRIFT_WORDS_MAX_LENGTH,
        )
        self.next_input = discord.ui.TextInput(
            placeholder=_fit(planned or "e.g. Reopen the doc. Tiny steps win!"),
            required=False,
            max_length=NEXT_STEP_MAX_LENGTH,
        )
        self.mood_input = mood_choice()
        self.add_item(
            discord.ui.Label(
                text="What pulled you away?",
                description="Optional. No shame: noticing the drift is the skill.",
                component=self.pulled_input,
            )
        )
        self.add_item(
            discord.ui.Label(
                text="In your own words",
                description="Optional: what the list doesn't say.",
                component=self.text_input,
            )
        )
        self.add_item(
            discord.ui.Label(
                text="Your tiny step back",
                description="The one thing to do now. So small it's almost silly.",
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
                    kind=EntryKind.DRIFT,
                    text=drift_text(self.pulled_input.values, self.text_input.value),
                    next_step=self.next_input.value,
                    mood=chosen_mood(self.mood_input),
                ),
                done=self.done,
            )
        except Exception as error:
            await report_failure(interaction, error)


def distraction_select() -> discord.ui.Select:
    """Common distractions, up to three picks. A value is the distraction's words, saved as they are."""
    return discord.ui.Select(
        placeholder=f"Pick what fits (up to {DRIFT_PICKS_MAX})",
        min_values=0,
        max_values=DRIFT_PICKS_MAX,
        required=False,
        options=[discord.SelectOption(label=label, value=label, emoji=emoji) for emoji, label in theme.DISTRACTIONS],
    )


def drift_text(picks: list[str], words: str) -> str:
    """What pulled them away: the distractions picked, then their own words; blank if neither.

    "Phone, social media: saw one post" reads as one line: the picks after the
    first start in lower case, as in a sentence.
    """
    pulled = ", ".join(pick if place == 0 else pick[:1].lower() + pick[1:] for place, pick in enumerate(picks))
    words = words.strip()
    if pulled and words:
        return f"{pulled}: {words}"
    return pulled or words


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
        self.mood_input = mood_choice()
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
    EntryKind.DRIFT: f"\N{CYCLONE} Drift caught: back on track! {theme.NEXT_EMOJI}",
    EntryKind.WRAP: "\N{CRESCENT MOON} Day wrapped up",
    EntryKind.REFLECT: "\N{MIRROR} Reflection saved",
    EntryKind.START: f"{theme.START_EMOJI} Task started",
    EntryKind.END: f"{theme.DONE_EMOJI} Task done!",
}
FIRST_EVER_GUIDE = (
    "**Start a task** when you begin something: name it, and its tiny first step. As you go, **log a "
    "moment**: what you just did, how you feel, and what's next. Tap **Break** when you step away and "
    "**I drifted** when you notice you got distracted. Noticing *is* the skill. **End task** when you're "
    "done, and I'll ask about the next one. That's it! " + theme.PRIVATE_NOTE
)
NOT_NOW_LINE = "No rush. **Start a task** is on the journal card whenever you're ready. \N{PURPLE HEART}"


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
    return f"{theme.TIME_EMOJI} **{gap}** since your last entry."


def xp_line(entry: EntryView, switch_end: EntryView | None = None) -> str:
    """The XP the entry earned, with its bonuses; for a switch, with what the task it ended earned."""
    parts = [f"Task done +{switch_end.xp}"] if switch_end is not None else []
    parts += [f"{BONUS_LABEL[bonus]} +{BONUS_XP[bonus]}" for bonus in entry.bonuses]
    total = entry.xp + (switch_end.xp if switch_end is not None else 0)
    return f"+{total} XP (" + " \N{MIDDLE DOT} ".join(parts) + ")" if parts else f"+{total} XP"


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


def switch_line(ended: TaskView) -> str:
    """The task a switch ended, in place of the time since the last entry: how long it took, and what was logged."""
    took = theme.duration((ended.ended_at or ended.started_at) - ended.started_at)
    counts = task_counts(ended)
    return f"{theme.DONE_EMOJI} Done: **{ended.title}** \N{MIDDLE DOT} {took}" + (f"\n{counts}" if counts else "")


def task_line(entry: EntryView, task: TaskView) -> str:
    """The task the entry belongs to: started, done (how long it took, what was logged), or how far in."""
    match entry.kind:
        case EntryKind.START:
            return f"{theme.START_EMOJI} **{task.title}**"
        case EntryKind.END:
            took = theme.duration((task.ended_at or entry.logged_at) - task.started_at)
            counts = task_counts(task)
            return f"{theme.DONE_EMOJI} **{task.title}** \N{MIDDLE DOT} {took}" + (f"\n{counts}" if counts else "")
        case _:
            return f"{theme.START_EMOJI} {task.title} \N{MIDDLE DOT} {theme.duration(entry.logged_at - task.started_at)} in"


def receipt_embed(receipt: EntryReceipt, *, asking_next: bool = True) -> discord.Embed:
    """The entry, its task, the time since the last one, and what it earned. Only its author sees it.

    A task's end asks whether to start another, unless asking_next is False (they said not now).
    """
    entry = receipt.entry
    switch_end = receipt.previous if receipt.switched_from is not None else None
    said = switch_line(receipt.switched_from) if receipt.switched_from is not None else time_line(entry, receipt.previous)
    lines = [f"{theme.ts(entry.logged_at)} \N{MIDDLE DOT} {said}"]
    if receipt.task is not None:
        lines += ["", task_line(entry, receipt.task)]
        if receipt.timer is not None and receipt.timer.task_id == receipt.task.task_id:
            lines.append(theme.timer_line(receipt.timer))
    if entry.text:
        lines += ["", theme.quote(entry.text)]
    if entry.next_step:
        label = "First step" if entry.kind is EntryKind.START else "Next"
        nudge = " That's your only job now." if entry.kind in (EntryKind.NOTE, EntryKind.START, EntryKind.DRIFT) else ""
        lines += ["", f"{theme.NEXT_EMOJI} **{label}:** {entry.next_step}{nudge}"]
    if entry.mood is not None:
        lines.append(f"{theme.MOOD_EMOJI[entry.mood]} Feeling {theme.MOOD_LABEL[entry.mood]}")
    if entry.kind is EntryKind.BREAK:
        lines += ["", "Enjoy it. When you log again, I'll tell you how long it lasted."]
    elif entry.kind is EntryKind.DRIFT:
        lines += ["", "Noticing the drift *is* the skill, and you're back. \N{PURPLE HEART}"]
    elif entry.kind is EntryKind.START:
        lines += ["", "Log moments as you go. Tap **End task** when you're done."]
    elif entry.kind is EntryKind.END:
        lines += ["", "**Start another task?**" if asking_next else NOT_NOW_LINE]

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
    embed.add_field(
        name=f"{theme.XP_EMOJI} {xp_line(entry, switch_end)}", value=level_lines(receipt.progress), inline=True
    )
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


def receipt_view(receipt: EntryReceipt, *, asking_next: bool = True) -> discord.ui.View:
    """What to do next on the first row (log in the task, end it, or start another); then the entry's own buttons."""
    entry = receipt.entry
    running = receipt.task is not None and receipt.task.running
    actions: list[discord.ui.Item] = []
    match entry.kind:
        case EntryKind.START | EntryKind.NOTE | EntryKind.DRIFT if running:  # what can come next, one tap away
            actions = [LogButton(kind) for kind in (EntryKind.NOTE, EntryKind.BREAK, EntryKind.DRIFT)]
        case EntryKind.END if asking_next:
            actions = [LogButton(EntryKind.START, label="Start another task"), NotNowButton(entry.entry_id)]
        case EntryKind.BREAK:
            actions = [LogButton(EntryKind.NOTE, label="I'm back", style=discord.ButtonStyle.success)]
    if running:
        actions.append(LogButton(EntryKind.END))
        actions += timer_buttons(receipt)
    view = discord.ui.View(timeout=None)
    for item in actions:
        view.add_item(on_row(item, 0))
    row = 1 if actions else 0
    view.add_item(on_row(DayButton(None, Show.NEW, label="My day"), row))
    if shareable(entry):
        view.add_item(on_row(ShareButton(entry.entry_id), row))
    view.add_item(on_row(UndoButton(entry.entry_id), row))
    if not receipt.timezone_set:
        view.add_item(on_row(SettingsButton(SettingsAction.TIMEZONE, Show.NEW, label="Set timezone"), row))
    return view


def timer_buttons(receipt: EntryReceipt) -> list[discord.ui.Item]:
    """The pomodoro timer, during a task: its card while it runs, or Focus if the member turned the timer on."""
    # ui/pomodoro.py imports this module (its cards log entries), so it is imported here, once both are loaded.
    from bot.adapters.driving.discord.ui.pomodoro import TimerAction, TimerButton

    if receipt.timer is not None:
        return [TimerButton(TimerAction.SHOW, Show.NEW, label="Timer")]
    if receipt.pomodoro.enabled:
        return [TimerButton(TimerAction.FOCUS, Show.NEW, label="Focus")]
    return []


def shareable(entry: EntryView) -> bool:
    """Entries with something to say: text, or the task a member starts or finishes (body doubling)."""
    return bool(entry.text) or entry.kind in (EntryKind.START, EntryKind.END)


class NotNowButton(discord.ui.DynamicItem[discord.ui.Button], template=r"journal:later:(?P<entry_id>[0-9]+)"):
    """On a task's end: no next task for now. Redraws the receipt without the question."""

    def __init__(self, entry_id: int) -> None:
        super().__init__(
            discord.ui.Button(
                label="Not now",
                emoji="\N{RAISED HAND}",
                style=discord.ButtonStyle.secondary,
                custom_id=f"journal:later:{entry_id}",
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
                receipt = await client_of(interaction).use_cases.get_entry_receipt.execute(
                    GetEntryReceiptRequest(user_id=interaction.user.id, entry_id=self.entry_id)
                )
            except DomainError as error:
                await refuse(interaction, error)
                return
            await present(
                interaction,
                Show.EDIT,
                embed=receipt_embed(receipt, asking_next=False),
                view=receipt_view(receipt, asking_next=False),
            )
        except Exception as error:
            await report_failure(interaction, error)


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
    if entry.kind in (EntryKind.START, EntryKind.END) and entry.task_title:
        verb = "Starting" if entry.kind is EntryKind.START else "Done"
        lines = [f"{verb}: **{entry.task_title}**"]
        if entry.text:
            lines += ["", entry.text]
    else:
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


IN_TASK = "\N{EM SPACE}\N{EM SPACE}"  # how far a task's logs are indented under its start


def timeline(entries: tuple[EntryView, ...]) -> list[str]:
    """One line per entry, with its time (in the viewer's clock), and the gap since the one before.

    A task's start shows its name, the logs inside it are indented below, and
    its end says how long it took. A task started on an earlier day gets its
    name as a heading.
    """
    lines: list[str] = []
    shown_task: int | None = None  # the task whose name is on a line above
    started: dict[int, datetime] = {}
    for before, entry in zip((None, *entries), entries):
        if before is not None:
            gap = entry.logged_at - before.logged_at
            mark = " \N{HOURGLASS WITH FLOWING SAND}" if gap >= LONG_GAP else ""
            lines.append(f"\N{EM SPACE}\N{PRESENTATION FORM FOR VERTICAL TWO DOT LEADER} *{theme.duration(gap)}*{mark}")
        if entry.kind is EntryKind.START and entry.task_id is not None:
            started[entry.task_id] = entry.logged_at
        elif entry.task_id is not None and entry.task_id != shown_task:
            title = theme.snippet(entry.task_title or "", 120)
            lines.append(f"{theme.START_EMOJI} **{title}** *(started earlier)*")
        shown_task = entry.task_id if entry.kind is not EntryKind.END else None

        indent = IN_TASK if entry.kind.logged_while_working else ""
        mood = f" {theme.MOOD_EMOJI[entry.mood]}" if entry.mood is not None else ""
        lines.append(f"{indent}{theme.ts(entry.logged_at)} {theme.KIND_EMOJI[entry.kind]} {entry_text(entry, started)}{mood}")
        if entry.next_step:
            lines.append(
                f"{indent}\N{EM SPACE}\N{EM SPACE}\N{RIGHTWARDS ARROW WITH HOOK} {theme.NEXT_EMOJI} "
                f"{theme.snippet(entry.next_step, 100)}"
            )
    return lines


def entry_text(entry: EntryView, started: dict[int, datetime]) -> str:
    """What a timeline line says: the task's name for a start, "Done" (and how long) for an end, else the text."""
    if entry.kind is EntryKind.START and entry.task_title:
        return f"**{theme.snippet(entry.task_title, 120)}**"
    if entry.kind is EntryKind.END:
        start = started.get(entry.task_id) if entry.task_id is not None else None
        took = f" ({theme.duration(entry.logged_at - start)})" if start is not None else ""
        return f"Done{took}" + (f": {theme.snippet(entry.text, 120)}" if entry.text else "")
    return theme.snippet(entry.text, 140) if entry.text else f"*{theme.KIND_LABEL[entry.kind]}*"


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
        description = "A fresh page. \N{SPARKLES}\nTap **Start a task** when you begin something: one line is plenty."
    else:
        description = "Nothing logged this day, and that's completely okay. \N{PURPLE HEART}"
    embed = discord.Embed(title=title, description=description, colour=theme.BRAND)
    if is_today and view.running_task is not None:
        task = view.running_task
        embed.add_field(
            name=f"{theme.START_EMOJI} On it now",
            value=f"**{theme.snippet(task.title, 200)}** \N{MIDDLE DOT} started {theme.ts(task.started_at, 'R')}",
            inline=False,
        )
    if view.entries:
        entries = view.entries
        breaks = sum(1 for e in entries if e.kind is EntryKind.BREAK)
        drifts = sum(1 for e in entries if e.kind is EntryKind.DRIFT)
        done = sum(1 for e in entries if e.kind is EntryKind.END)
        moods = "".join(theme.MOOD_EMOJI[e.mood] for e in entries if e.mood is not None)
        glance = [
            f"\N{JIGSAW PUZZLE PIECE} {len(entries)} entries \N{MIDDLE DOT} {theme.DONE_EMOJI} "
            f"{theme.plural(done, 'task')} done \N{MIDDLE DOT} \N{HOT BEVERAGE} {breaks} \N{MIDDLE DOT} \N{CYCLONE} {drifts}",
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
    if view.running_task is not None:
        items.add_item(LogButton(EntryKind.NOTE))
        items.add_item(LogButton(EntryKind.END))
    else:
        items.add_item(LogButton(EntryKind.START))
    if view.day == view.today:
        items.add_item(LogButton(EntryKind.WRAP))
    return items


# --- Slash commands ----------------------------------------------------------------------


@app_commands.command(name="end", description="End your task: what got done, and what's next. Private.")
@app_commands.describe(
    done="What got done (leave both empty to open the form)",
    next_step="What's next: I'll offer it as your next task",
)
@app_commands.rename(next_step="next")
@app_commands.guild_only()
async def end_command(interaction: discord.Interaction, done: str | None = None, next_step: str | None = None) -> None:
    channel_id = await guard(interaction)
    if channel_id is None:
        return
    if not done and not next_step:
        await start_entry(interaction, channel_id, EntryKind.END)
        return
    await begin(interaction, Show.NEW)
    await end_and_show(interaction, EndTaskRequest(interaction.user.id, channel_id, done=done, next_step=next_step))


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
    """Without a note, the same as the button (with no task: a free break, or the start form); with one, log it."""
    channel_id = await guard(interaction)
    if channel_id is None:
        return
    if not note:
        await start_entry(interaction, channel_id, kind)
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
