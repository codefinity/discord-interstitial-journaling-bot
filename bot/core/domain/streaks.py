"""Forgiving streaks: the number of days in a row a member has journaled, where one missed day is allowed.

Strict streaks punish exactly the people this bot is for: one off day wipes
out weeks, and the shame of a lost streak makes coming back harder. So here a
single missed day never breaks a streak (it just doesn't count); only two
missed days in a row end it. Missed days are rest days, not failures.
"""

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date

MAX_GAP_DAYS = 2
"""Two active days this many days apart (one missed day between) are still one streak."""


@dataclass(frozen=True)
class Streak:
    current: int
    """Active days in the run that is still going, or 0 if it has ended."""
    best: int
    """Active days in the longest run ever."""
    logged_today: bool
    at_risk: bool
    """They missed yesterday: logging today keeps the streak, missing today ends it."""


NO_STREAK = Streak(current=0, best=0, logged_today=False, at_risk=False)


def streak_of(active_days: Iterable[date], today: date) -> Streak:
    """The member's streak, from the days they logged something on (in their own calendar)."""
    days = sorted({day for day in active_days if day <= today})
    if not days:
        return NO_STREAK
    best = run = 1
    for before, after in zip(days, days[1:]):
        run = run + 1 if (after - before).days <= MAX_GAP_DAYS else 1
        best = max(best, run)
    since_last = (today - days[-1]).days
    alive = since_last <= MAX_GAP_DAYS
    return Streak(
        current=run if alive else 0,
        best=best,
        logged_today=since_last == 0,
        at_risk=since_last == MAX_GAP_DAYS,
    )
