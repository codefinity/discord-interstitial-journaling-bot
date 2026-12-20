"""Experience points and levels: a small, immediate reward for every entry.

ADHD brains run on interest and quick feedback, so every entry earns XP the
moment it is logged, and the parts of the method that matter most earn a
little more: naming the next tiny step, noting how you feel, showing up today,
coming back after time away (welcomed, never scolded), and saying what a
pomodoro focus got done.
"""

from dataclasses import dataclass
from datetime import date, datetime
from enum import StrEnum

from bot.core.domain.entry import Entry, EntryKind

BASE_XP = {
    EntryKind.NOTE: 10,
    EntryKind.BREAK: 4,
    EntryKind.DRIFT: 6,  # More than a break: noticing a drift is the skill being built.
    EntryKind.WRAP: 20,
    EntryKind.REFLECT: 30,
    EntryKind.START: 10,  # Starting is the hardest part for an ADHD brain.
    EntryKind.END: 15,  # Finishing deserves a cheer.
}
COMEBACK_DAYS = 3
"""Days between two entries that make the second a comeback."""
REPEAT_SECONDS = 60
"""An entry of the same kind as the one just before, within this many seconds, earns REPEAT_XP.
So does ending a task that started less than this many seconds ago."""
REPEAT_XP = 1


class Bonus(StrEnum):
    """Why an entry earned more than its base XP."""

    NEXT_STEP = "next_step"
    FEELING = "feeling"
    FIRST_TODAY = "first_today"
    COMEBACK = "comeback"
    FOCUS = "focus"


BONUS_XP = {
    Bonus.NEXT_STEP: 5,
    Bonus.FEELING: 3,
    Bonus.FIRST_TODAY: 10,
    Bonus.COMEBACK: 20,
    Bonus.FOCUS: 5,
}
FOCUS_BONUS_KINDS = frozenset({EntryKind.NOTE, EntryKind.END})
"""The entries that say what a focus got done: logged after one completes, they earn Bonus.FOCUS."""


@dataclass(frozen=True)
class XpAward:
    points: int
    bonuses: tuple[Bonus, ...]


def award_xp(
    *,
    kind: EntryKind,
    has_next_step: bool,
    has_mood: bool,
    logged_at: datetime,
    local_day: date,
    previous: Entry | None,
    task_started_at: datetime | None = None,
    focus_done: bool = False,
) -> XpAward:
    """The XP a new entry earns, given the member's entry just before it (None for their first).

    task_started_at is when the task an end entry ends was started. focus_done:
    a pomodoro focus was completed since the member's previous entry.
    """
    if (
        previous is not None
        and previous.kind is kind
        and (logged_at - previous.logged_at).total_seconds() < REPEAT_SECONDS
    ):
        # The same button twice in a row: it still counts, but it isn't farmed.
        return XpAward(REPEAT_XP, ())
    if (
        kind is EntryKind.END
        and task_started_at is not None
        and (logged_at - task_started_at).total_seconds() < REPEAT_SECONDS
    ):
        # Starting and ending tasks back to back isn't farmed either.
        return XpAward(REPEAT_XP, ())
    bonuses = []
    if has_next_step:
        bonuses.append(Bonus.NEXT_STEP)
    if has_mood:
        bonuses.append(Bonus.FEELING)
    if previous is None or previous.local_day != local_day:
        bonuses.append(Bonus.FIRST_TODAY)
    if previous is not None and (local_day - previous.local_day).days >= COMEBACK_DAYS:
        bonuses.append(Bonus.COMEBACK)
    if focus_done and kind in FOCUS_BONUS_KINDS:
        bonuses.append(Bonus.FOCUS)
    return XpAward(BASE_XP[kind] + sum(BONUS_XP[bonus] for bonus in bonuses), tuple(bonuses))


# --- Levels --------------------------------------------------------------------

LEVEL_TITLES: tuple[tuple[str, str], ...] = (  # (emoji, title), for levels 1, 2, 3, ...
    ("\N{PAGE FACING UP}", "Fresh Page"),
    ("\N{PENCIL}", "Note Taker"),
    ("\N{BUTTERFLY}", "Moment Catcher"),
    ("\N{STOPWATCH}", "Time Spotter"),
    ("\N{WATER WAVE}", "Flow Finder"),
    ("\N{DIRECT HIT}", "Focus Crafter"),
    ("\N{DRUM WITH DRUMSTICKS}", "Rhythm Keeper"),
    ("\N{MANTELPIECE CLOCK}", "Clock Whisperer"),
    ("\N{DECIDUOUS TREE}", "Mind Gardener"),
    ("\N{LION FACE}", "Time Tamer"),
    ("\N{COMPASS}", "Zen Navigator"),
    ("\N{MAGE}", "Chrono Sage"),
    ("\N{SHOOTING STAR}", "Star Chronicler"),
    ("\N{MILKY WAY}", "Galaxy Brain"),
    ("\N{CROWN}", "Legend of the Gaps"),
)


def xp_to_advance(level: int) -> int:
    """XP needed to go from this level to the next: 100, then 50 more for each level."""
    return 100 + 50 * (level - 1)


@dataclass(frozen=True)
class Level:
    number: int
    emoji: str
    title: str
    xp_into_level: int
    """XP earned since reaching this level."""
    xp_to_next: int
    """XP this level takes in all, from reaching it to reaching the next."""

    @property
    def fraction(self) -> float:
        return self.xp_into_level / self.xp_to_next


def level_for(total_xp: int) -> Level:
    """The level a member has reached with this much XP. Everyone starts at level 1."""
    number, remaining = 1, max(total_xp, 0)
    while remaining >= xp_to_advance(number):
        remaining -= xp_to_advance(number)
        number += 1
    emoji, title = LEVEL_TITLES[min(number, len(LEVEL_TITLES)) - 1]
    if number > len(LEVEL_TITLES):
        title = f"{title} {number - len(LEVEL_TITLES) + 1}"
    return Level(
        number=number, emoji=emoji, title=title, xp_into_level=remaining, xp_to_next=xp_to_advance(number)
    )
