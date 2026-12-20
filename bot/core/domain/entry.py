"""The journal entry: one short, timestamped note, logged within a task or at the end of a day or week.

Interstitial journaling (Tony Stubblebine, 2017) asks for a few lines at every
switch: what you just did, how you feel, and the first, literal action of what
comes next. Entries are short on purpose: the habit survives only if writing
one takes seconds, so the limits here are far below Discord's.

Every entry but a wrap-up or a reflection belongs to a task (task.py): its
start, the moments, breaks and drifts logged while it runs, and its end.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from enum import IntEnum, StrEnum
from typing import TYPE_CHECKING

from bot.core.domain.errors import InvalidNextStep, InvalidText

if TYPE_CHECKING:
    from bot.core.domain.rewards import Bonus

TEXT_MAX_LENGTH = 1000
NEXT_STEP_MAX_LENGTH = 200


class EntryKind(StrEnum):
    """What a member logged."""

    NOTE = "note"
    """A moment between tasks: what they did, how they feel, what's next."""
    BREAK = "break"
    """They are stepping away. One tap, no text needed."""
    DRIFT = "drift"
    """They noticed they got distracted. Noticing is the skill, so it is rewarded, never scolded."""
    WRAP = "wrap"
    """The closing note of their day, with tomorrow's first step."""
    REFLECT = "reflect"
    """A weekly look back: what went well (plus), what didn't (minus), what to try next."""
    START = "start"
    """They started a task: its name is on the task, with their tiny first step here."""
    END = "end"
    """They ended their task: what got done, how they feel, and what's next."""

    @property
    def needs_text(self) -> bool:
        """Whether an entry of this kind must say something. Breaks, drifts, starts and ends may be one tap."""
        return self in (EntryKind.NOTE, EntryKind.WRAP, EntryKind.REFLECT)

    @property
    def in_task(self) -> bool:
        """Whether an entry of this kind belongs to a task. Wrap-ups and reflections look back over a day or a week."""
        return self not in (EntryKind.WRAP, EntryKind.REFLECT)

    @property
    def logged_while_working(self) -> bool:
        """A moment, a break or a drift: what is logged while a task runs, with LogEntry."""
        return self in (EntryKind.NOTE, EntryKind.BREAK, EntryKind.DRIFT)


class Mood(IntEnum):
    """How the member feels, from 1 to 5. Always optional."""

    DRAINED = 1
    LOW = 2
    OKAY = 3
    GOOD = 4
    GREAT = 5


@dataclass(frozen=True)
class NewEntry:
    """An entry as logged, before the repository gives it an ID."""

    user_id: int
    guild_id: int
    channel_id: int
    """The journal channel it was logged in. The journal itself is one per member, across channels."""
    kind: EntryKind
    text: str | None
    next_step: str | None
    mood: Mood | None
    logged_at: datetime  # UTC
    local_day: date
    """The member's own calendar day when they logged it. Streaks and day views count these."""
    utc_offset_minutes: int
    """The member's offset from UTC when they logged it, so their local time can be shown later."""
    xp: int
    bonuses: tuple[Bonus, ...]
    task_id: int | None = None
    """The task it belongs to; None for a wrap-up or a reflection. A task's start gets its task's ID when saved."""


@dataclass(frozen=True)
class Entry:
    """An entry in a member's journal."""

    entry_id: int
    user_id: int
    kind: EntryKind
    text: str | None
    next_step: str | None
    mood: Mood | None
    logged_at: datetime  # UTC
    local_day: date
    task_id: int | None = None


def clean_text(raw: str | None, *, required: bool) -> str | None:
    """Return the text without surrounding blank space, None if blank and allowed, or raise InvalidText.

    Line breaks inside are kept: Discord shows them.
    """
    text = (raw or "").strip()
    if not text:
        if required:
            raise InvalidText
        return None
    if len(text) > TEXT_MAX_LENGTH:
        raise InvalidText
    return text


def clean_next_step(raw: str | None) -> str | None:
    """Return the next step on one line, None if blank, or raise InvalidNextStep if too long."""
    step = " ".join((raw or "").split())
    if not step:
        return None
    if len(step) > NEXT_STEP_MAX_LENGTH:
        raise InvalidNextStep
    return step
