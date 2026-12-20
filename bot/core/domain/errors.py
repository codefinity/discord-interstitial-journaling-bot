"""Errors for requests the bot refuses because they break a business rule.

The Discord adapter turns each of these into a friendly reply for the member
(ui/messages.explain). Every new error needs a message there;
tests/test_discord_ui.py fails if one is missing.
"""


class DomainError(Exception):
    """Base class for requests the bot refuses."""


class NotAJournalChannel(DomainError):
    """The channel is not one of the journal channels in .env, or the bot cannot see it."""


class CannotViewChannel(DomainError):
    """The member is not in the channel's server, or cannot see the channel."""


class InvalidText(DomainError):
    """The entry's text is missing where it is needed, or too long."""


class InvalidNextStep(DomainError):
    """The next step is too long."""


class EntryNotFound(DomainError):
    """There is no entry with this ID in the member's journal."""


class UnknownTimezone(DomainError):
    """The text names no timezone the bot knows."""

    def __init__(self, text: str) -> None:
        super().__init__(text)
        self.text = text


class InvalidNudgeSettings(DomainError):
    """The nudge interval, the hours, or the snooze length is not one the bot offers."""


class InvalidTaskTitle(DomainError):
    """The task's name is missing or too long."""


class NoTaskRunning(DomainError):
    """The member has no task running (or not the one they meant): moments, breaks and drifts need one."""


class TaskAlreadyRunning(DomainError):
    """The member already has a task running: they end it before starting the next."""

    def __init__(self, title: str) -> None:
        super().__init__(title)
        self.title = title


class InvalidPomodoroSettings(DomainError):
    """The focus or break length is not one the bot offers."""


class CannotUndoTask(DomainError):
    """The task has moved on: its start can't be undone once it has logs, nor its end once another task runs."""
