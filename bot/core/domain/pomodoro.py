"""The pomodoro timer: a task worked in short, timed focuses, with a break after each.

Time blindness makes "I'll work until it's done" a trap: a countdown you can
see gives the stretch an edge, and its end is a switch the journal can catch.
So the timer lives inside the journal. It is a choice, never a rule: off until
a member turns it on, then offered (ticked) each time they start a task, and
always one /focus away. A timer belongs to a task: ending or switching the
task stops it, and so does taking a break during a focus. When a focus ends,
its break starts on its own (a long one after every FOCUSES_PER_ROUND-th
focus of the task); the next focus waits for the member's tap.
"""

from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import StrEnum

from bot.core.domain.errors import InvalidPomodoroSettings

FOCUS_MINUTES = (15, 20, 25, 30, 45, 50)
"""The focus lengths offered, in minutes."""
SHORT_BREAK_MINUTES = (3, 5, 10)
LONG_BREAK_MINUTES = (10, 15, 20, 30)
FOCUSES_PER_ROUND = 4
"""A long break follows every fourth focus of a task."""
LATE_LIMIT = timedelta(minutes=10)
"""A timer that ended longer ago than this (the bot was away) closes quietly: no ping, and no break after it."""


class Phase(StrEnum):
    FOCUS = "focus"
    SHORT_BREAK = "short_break"
    LONG_BREAK = "long_break"


@dataclass(frozen=True)
class PomodoroSettings:
    enabled: bool = False
    """Offer the timer (ticked) whenever the member starts a task. /focus works either way."""
    focus_minutes: int = 25
    short_break_minutes: int = 5
    long_break_minutes: int = 15


POMODORO_DEFAULTS = PomodoroSettings()


def check_pomodoro_settings(settings: PomodoroSettings) -> PomodoroSettings:
    """Return the settings, or raise InvalidPomodoroSettings if they aren't ones the bot offers."""
    if (
        settings.focus_minutes not in FOCUS_MINUTES
        or settings.short_break_minutes not in SHORT_BREAK_MINUTES
        or settings.long_break_minutes not in LONG_BREAK_MINUTES
    ):
        raise InvalidPomodoroSettings
    return settings


@dataclass(frozen=True)
class NewTimer:
    """A timer as started, before the repository gives it an ID."""

    user_id: int
    task_id: int
    guild_id: int
    channel_id: int
    """The journal channel it was started in: its end is announced there."""
    phase: Phase
    round: int
    """Which focus of the round it is (1 to FOCUSES_PER_ROUND), or for a break, the focus it follows."""
    started_at: datetime  # UTC
    ends_at: datetime  # UTC


@dataclass(frozen=True)
class Timer:
    timer_id: int
    user_id: int
    task_id: int
    guild_id: int
    channel_id: int
    phase: Phase
    round: int
    started_at: datetime  # UTC
    ends_at: datetime  # UTC
    closed_at: datetime | None  # UTC; None while it runs

    @property
    def live(self) -> bool:
        return self.closed_at is None


def focus_round(completed_focuses: int) -> int:
    """The number of a task's next focus within its round: 1 after a long break, up to FOCUSES_PER_ROUND."""
    return completed_focuses % FOCUSES_PER_ROUND + 1


def focus_timer(
    settings: PomodoroSettings,
    *,
    user_id: int,
    task_id: int,
    guild_id: int,
    channel_id: int,
    completed_focuses: int,
    at: datetime,
) -> NewTimer:
    """A focus on the task, starting now, after the focuses it has completed."""
    return NewTimer(
        user_id=user_id,
        task_id=task_id,
        guild_id=guild_id,
        channel_id=channel_id,
        phase=Phase.FOCUS,
        round=focus_round(completed_focuses),
        started_at=at,
        ends_at=at + timedelta(minutes=settings.focus_minutes),
    )


def break_after(focus: Timer, settings: PomodoroSettings) -> NewTimer:
    """The break that follows a completed focus: it starts the moment the focus ended, however late it is noticed."""
    long = focus.round >= FOCUSES_PER_ROUND
    minutes = settings.long_break_minutes if long else settings.short_break_minutes
    return NewTimer(
        user_id=focus.user_id,
        task_id=focus.task_id,
        guild_id=focus.guild_id,
        channel_id=focus.channel_id,
        phase=Phase.LONG_BREAK if long else Phase.SHORT_BREAK,
        round=focus.round,
        started_at=focus.ends_at,
        ends_at=focus.ends_at + timedelta(minutes=minutes),
    )


def closing_time(timer: Timer, now: datetime) -> datetime:
    """When a timer closed now really ended: now, or its end if it ran out before anyone noticed."""
    return min(now, timer.ends_at)


def is_late(ends_at: datetime, now: datetime) -> bool:
    """Whether a timer ended so long ago that announcing it now would only confuse (the bot was away)."""
    return now - ends_at > LATE_LIMIT


def ran_full_length(*, ends_at: datetime, closed_at: datetime | None) -> bool:
    """Whether a timer closed at its end: a completed focus or break, not one stopped early."""
    return closed_at is not None and closed_at >= ends_at
