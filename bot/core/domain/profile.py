"""A member's profile: their timezone and nudge settings.

It is created the first time a member logs or changes a setting. Discord owns
everything else about them (name, avatar, servers), so none of it is kept here.
"""

from dataclasses import dataclass
from datetime import datetime

from bot.core.domain.nudges import NUDGES_OFF, NudgeSettings


@dataclass(frozen=True)
class Profile:
    user_id: int
    timezone: str | None = None
    """The timezone the member set (see timezones.py), or None until they do: UTC is used meanwhile."""
    nudges: NudgeSettings = NUDGES_OFF
    nudge_channel_id: int | None = None
    """The journal channel nudges are posted in: where the member turned them on."""
    last_nudged_at: datetime | None = None  # UTC
    snoozed_until: datetime | None = None  # UTC
    ignored_nudges: int = 0
    """Nudges sent since the member last logged. Each stretches the wait before the next."""
