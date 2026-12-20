"""Gentle nudges: an optional reminder to log, every so often, during the hours a member chooses.

Interstitial journaling hangs on noticing transitions, and noticing is exactly
what ADHD makes hard, so an outside cue helps. But a cue that nags becomes
noise, or worse, guilt. So nudges are opt-in, quiet outside the member's
hours, wait a full interval after their last entry, snooze on request, and
back off when ignored: each unanswered nudge stretches the wait, up to
MAX_BACKOFF times the interval, until the member logs again.
"""

from dataclasses import dataclass
from datetime import datetime, timedelta

from bot.core.domain.errors import InvalidNudgeSettings

NUDGE_INTERVALS = (15, 30, 45, 60, 90, 120, 180)
"""The intervals offered, in minutes."""
SNOOZE_MINUTES = (30, 60, 120, 240)
DEFAULT_START_HOUR = 9
DEFAULT_END_HOUR = 18
MAX_BACKOFF = 3


@dataclass(frozen=True)
class NudgeSettings:
    interval_minutes: int | None
    """How long to wait between nudges, or None when nudges are off."""
    start_hour: int = DEFAULT_START_HOUR
    """The first hour of the member's day when nudges may come, on their clock (0 to 23)."""
    end_hour: int = DEFAULT_END_HOUR
    """The hour nudges stop, on their clock (0 to 23). Before start_hour means past midnight; equal means all day."""

    @property
    def enabled(self) -> bool:
        return self.interval_minutes is not None


NUDGES_OFF = NudgeSettings(interval_minutes=None)


def check_nudge_settings(settings: NudgeSettings) -> NudgeSettings:
    """Return the settings, or raise InvalidNudgeSettings if they aren't ones the bot offers."""
    if settings.interval_minutes is not None and settings.interval_minutes not in NUDGE_INTERVALS:
        raise InvalidNudgeSettings
    if not (0 <= settings.start_hour <= 23 and 0 <= settings.end_hour <= 23):
        raise InvalidNudgeSettings
    return settings


def check_snooze(minutes: int) -> int:
    if minutes not in SNOOZE_MINUTES:
        raise InvalidNudgeSettings
    return minutes


def within_hours(settings: NudgeSettings, local_hour: int) -> bool:
    """Whether the hour on the member's clock is one they want nudges in."""
    start, end = settings.start_hour, settings.end_hour
    if start == end:
        return True
    if start < end:
        return start <= local_hour < end
    return local_hour >= start or local_hour < end  # Past midnight, such as 20:00 to 02:00.


def nudge_due(
    settings: NudgeSettings,
    *,
    now: datetime,
    local_hour: int,
    last_entry_at: datetime | None,
    last_nudged_at: datetime | None,
    snoozed_until: datetime | None,
    ignored: int,
) -> bool:
    """Whether to nudge the member now.

    last_nudged_at is also set when they turn nudges on, so the first nudge
    comes one interval later, not at once.
    """
    if settings.interval_minutes is None:
        return False
    if snoozed_until is not None and now < snoozed_until:
        return False
    if not within_hours(settings, local_hour):
        return False
    since = max((moment for moment in (last_entry_at, last_nudged_at) if moment is not None), default=None)
    if since is None:
        return True
    wait = timedelta(minutes=settings.interval_minutes * min(1 + max(ignored, 0), MAX_BACKOFF))
    return now - since >= wait
