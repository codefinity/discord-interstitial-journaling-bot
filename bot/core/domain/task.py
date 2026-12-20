"""The task: what a member is working on, and the parent of every entry logged while they work on it.

A member starts a task by naming it (with its tiny first step), logs moments,
breaks and drifts as they go, and ends it when they choose, saying what got
done and what's next. Ending one is the switch interstitial journaling is
about, so the bot then offers to start the next. A member has at most one task
running at a time: starting a task while another runs switches to it, ending
the running one at the same moment. Wrap-ups and reflections look back over a
day or a week, so they belong to no task.
"""

from dataclasses import dataclass
from datetime import datetime
from typing import Protocol

from bot.core.domain.entry import EntryKind
from bot.core.domain.errors import InvalidTaskTitle

TITLE_MAX_LENGTH = 200
RECENT_TASKS = 20
"""How many of a member's latest tasks (by name) the start form offers, so they can pick one instead of typing."""


@dataclass(frozen=True)
class NewTask:
    """A task as started, before the repository gives it an ID."""

    user_id: int
    guild_id: int
    channel_id: int
    """The journal channel it was started in."""
    title: str
    started_at: datetime  # UTC


@dataclass(frozen=True)
class Task:
    task_id: int
    user_id: int
    title: str
    started_at: datetime  # UTC
    ended_at: datetime | None  # UTC; None while it runs

    @property
    def running(self) -> bool:
        return self.ended_at is None


def clean_title(raw: str | None) -> str:
    """Return the task's name on one line, or raise InvalidTaskTitle if it is blank or too long."""
    title = " ".join((raw or "").split())
    if not title or len(title) > TITLE_MAX_LENGTH:
        raise InvalidTaskTitle
    return title


class LoggedEntry(Protocol):
    @property
    def kind(self) -> EntryKind: ...
    @property
    def logged_at(self) -> datetime: ...


def is_switch(earlier: LoggedEntry, later: LoggedEntry) -> bool:
    """Whether two consecutive entries are one switch: a task's end, and the start that ended it.

    A switch logs both at the same moment. An end and a start the member logs
    one after the other never share one.
    """
    return earlier.kind is EntryKind.END and later.kind is EntryKind.START and earlier.logged_at == later.logged_at
