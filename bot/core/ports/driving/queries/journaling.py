"""Query ports for logging: the receipt after an entry, the log form's prompt, one entry, and a day's timeline.

Their read models carry the tasks too: the task an entry belongs to, and the
member's running task; and the pomodoro timer, when one runs.
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta, timezone

from bot.core.domain.achievements import Achievement
from bot.core.domain.entry import EntryKind, Mood
from bot.core.domain.pomodoro import POMODORO_DEFAULTS, Phase, PomodoroSettings, ran_full_length
from bot.core.domain.rewards import Bonus, Level
from bot.core.domain.streaks import Streak


@dataclass(frozen=True)
class EntryView:
    """An entry as its author sees it."""

    entry_id: int
    channel_id: int
    kind: EntryKind
    text: str | None
    next_step: str | None
    mood: Mood | None
    logged_at: datetime  # UTC
    local_day: date
    utc_offset_minutes: int
    xp: int
    bonuses: tuple[Bonus, ...]
    task_id: int | None = None
    """The task it belongs to; None for a wrap-up or a reflection."""
    task_title: str | None = None

    @property
    def local_logged_at(self) -> datetime:
        """When it was logged, on the member's clock at the time."""
        zone = UTC if not self.utc_offset_minutes else timezone(timedelta(minutes=self.utc_offset_minutes))
        return self.logged_at.astimezone(zone)


@dataclass(frozen=True)
class TaskView:
    """A task as its member sees it: what it is, when it ran, and what was logged in it."""

    task_id: int
    title: str
    started_at: datetime  # UTC
    ended_at: datetime | None  # UTC; None while it runs
    moments: int
    breaks: int
    drifts: int
    next_step: str | None
    """The latest next step logged while it ran (its first step, or a moment's), or None."""
    focuses: int = 0
    """Its pomodoro focuses that ran their full length."""

    @property
    def running(self) -> bool:
        return self.ended_at is None


@dataclass(frozen=True)
class TimerView:
    """A pomodoro timer: a focus or a break, in a task."""

    timer_id: int
    task_id: int
    channel_id: int
    phase: Phase
    round: int
    """Which focus of the round it is, or for a break, the focus it follows."""
    started_at: datetime  # UTC
    ends_at: datetime  # UTC
    closed_at: datetime | None  # UTC; None while it runs

    @property
    def live(self) -> bool:
        return self.closed_at is None

    @property
    def completed(self) -> bool:
        """It ran its full length (not stopped early)."""
        return ran_full_length(ends_at=self.ends_at, closed_at=self.closed_at)

    @property
    def length(self) -> timedelta:
        return self.ends_at - self.started_at


@dataclass(frozen=True)
class Progress:
    """Where a member stands: their XP and level, their streak, and today's entries."""

    total_xp: int
    level: Level
    streak: Streak
    entries_today: int


@dataclass(frozen=True)
class EntryReceipt:
    """What the member sees right after logging: the entry, the time since their last one, and what it earned."""

    entry: EntryView
    previous: EntryView | None
    """The member's entry just before it, or None if it is their first."""
    unlocked: tuple[Achievement, ...]
    """The badges this entry unlocked (with the end it switched from, for a switch)."""
    progress: Progress
    level_up: bool
    """This entry (with its badges, and for a switch the end before it) took the member to a new level."""
    first_ever: bool
    """This is the only entry in the member's journal."""
    timezone_set: bool
    """The member has set their timezone. Until they do, their days follow UTC."""
    task: TaskView | None = None
    """The task the entry belongs to, as it is now; None for a wrap-up or a reflection."""
    switched_from: TaskView | None = None
    """For a start that switched tasks, the task it ended; previous is that task's end."""
    timer: TimerView | None = None
    """The member's running pomodoro timer, or None."""
    pomodoro: PomodoroSettings = POMODORO_DEFAULTS


@dataclass(frozen=True)
class LogPrompt:
    """What the forms say before the member writes: they pick up where the member left off.

    The bot reads it before every log button, to know whether a task runs: the
    start form needs none, the others one.
    """

    last: EntryView | None
    """The member's latest entry, or None if they have none."""
    first_today: bool
    """They haven't logged anything today, in their calendar."""
    since_last: timedelta | None
    task: TaskView | None = None
    """The member's running task, or None."""
    on_task_for: timedelta | None = None
    """How long the running task has run, or None."""
    recent_tasks: tuple[str, ...] = ()
    """The names of the member's latest tasks (up to RECENT_TASKS), newest first: the start form offers them."""
    pomodoro: PomodoroSettings = POMODORO_DEFAULTS
    """With the timer on, the start form offers it, ticked."""
    timer: TimerView | None = None
    """The member's running pomodoro timer, or None."""
    focus_done: TimerView | None = None
    """A focus that ran its full length since the member's last entry, or None: the log form asks what it got done."""


@dataclass(frozen=True)
class DayView:
    """A member's entries of one day, oldest first: their timeline."""

    day: date
    today: date
    """Today in the member's calendar, so the view knows whether there is a next day."""
    entries: tuple[EntryView, ...]
    progress: Progress
    running_task: TaskView | None = None
    """The member's running task, whatever the day shown."""


@dataclass(frozen=True)
class GetEntryReceiptRequest:
    user_id: int
    entry_id: int


@dataclass(frozen=True)
class GetEntryRequest:
    user_id: int
    entry_id: int


@dataclass(frozen=True)
class GetLogPromptRequest:
    user_id: int


@dataclass(frozen=True)
class GetDayRequest:
    user_id: int
    day: date | None = None
    """The day to show, in the member's calendar, or today if None."""


class GetEntryReceiptUseCase(ABC):
    @abstractmethod
    async def execute(self, request: GetEntryReceiptRequest) -> EntryReceipt:
        """Return the receipt of one of the member's entries. Raises EntryNotFound if it isn't theirs."""


class GetEntryUseCase(ABC):
    @abstractmethod
    async def execute(self, request: GetEntryRequest) -> EntryView:
        """Return one of the member's entries, such as one they share. Raises EntryNotFound if it isn't theirs."""


class GetLogPromptUseCase(ABC):
    @abstractmethod
    async def execute(self, request: GetLogPromptRequest) -> LogPrompt:
        """Return what the member's log form should remind them of."""


class GetDayUseCase(ABC):
    @abstractmethod
    async def execute(self, request: GetDayRequest) -> DayView:
        """Return the member's timeline of one day. A day after today shows today."""
