"""Members' timezones: which calendar day an entry belongs to, and when nudges may come.

Discord shows times in each viewer's own clock (<t:...> timestamps), so the bot
never needs a timezone to display a time. It needs one for days: what "today"
is, whether a streak goes on, and the hours a member wants nudges in. Discord
doesn't tell bots a member's timezone, so members set it (UTC until they do).

Members type a city, an abbreviation or an offset; resolve_timezone turns it
into a name the bot stores: an IANA name such as "Asia/Kolkata", or a fixed
offset written as "UTC+05:30".
"""

import re
from datetime import UTC, datetime, timedelta, timezone, tzinfo
from functools import cache
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError, available_timezones

from bot.core.domain.errors import UnknownTimezone

DEFAULT_TIMEZONE = "UTC"
TIMEZONE_MAX_LENGTH = 64

# Common abbreviations and cities that are not IANA names themselves. An
# abbreviation can mean several zones (IST is also Israel's and Ireland's); this
# picks the one most members mean, and they can always type a city instead.
ALIASES = {
    "pst": "America/Los_Angeles",
    "pdt": "America/Los_Angeles",
    "pacific": "America/Los_Angeles",
    "mst": "America/Denver",
    "mdt": "America/Denver",
    "mountain": "America/Denver",
    "cst": "America/Chicago",
    "cdt": "America/Chicago",
    "central": "America/Chicago",
    "est": "America/New_York",
    "edt": "America/New_York",
    "eastern": "America/New_York",
    "bst": "Europe/London",
    "cet": "Europe/Paris",
    "cest": "Europe/Paris",
    "eet": "Europe/Athens",
    "ist": "Asia/Kolkata",
    "india": "Asia/Kolkata",
    "jst": "Asia/Tokyo",
    "kst": "Asia/Seoul",
    "aest": "Australia/Sydney",
    "aedt": "Australia/Sydney",
    "nzst": "Pacific/Auckland",
    "nzdt": "Pacific/Auckland",
    "mumbai": "Asia/Kolkata",
    "delhi": "Asia/Kolkata",
    "new_delhi": "Asia/Kolkata",
    "bangalore": "Asia/Kolkata",
    "bengaluru": "Asia/Kolkata",
    "chennai": "Asia/Kolkata",
    "hyderabad": "Asia/Kolkata",
    "pune": "Asia/Kolkata",
    "calcutta": "Asia/Kolkata",
    "san_francisco": "America/Los_Angeles",
    "seattle": "America/Los_Angeles",
    "portland": "America/Los_Angeles",
    "boston": "America/New_York",
    "washington": "America/New_York",
    "miami": "America/New_York",
    "atlanta": "America/New_York",
    "dallas": "America/Chicago",
    "houston": "America/Chicago",
    "austin": "America/Chicago",
    "beijing": "Asia/Shanghai",
    "hong_kong": "Asia/Hong_Kong",
    "dubai": "Asia/Dubai",
    "abu_dhabi": "Asia/Dubai",
    "munich": "Europe/Berlin",
    "frankfurt": "Europe/Berlin",
    "hamburg": "Europe/Berlin",
    "barcelona": "Europe/Madrid",
    "milan": "Europe/Rome",
    "manchester": "Europe/London",
    "edinburgh": "Europe/London",
}
_UTC_NAMES = {"utc", "gmt", "z", "zulu", "etc/utc", "etc/gmt", "universal"}
_OFFSET = re.compile(r"^(?:utc|gmt)?\s*(?P<sign>[+-])\s*(?P<hours>\d{1,2})(?::?(?P<minutes>\d{2}))?$")
_SKIPPED_PREFIXES = ("Etc/", "SystemV/", "posix/", "right/", "US/", "Canada/", "Mexico/", "Brazil/", "Chile/")


def resolve_timezone(raw: str) -> str:
    """Return the timezone the member means, as the name the bot stores, or raise UnknownTimezone.

    Accepts an IANA name in any case ("europe/berlin"), a city ("Kolkata",
    "new york"), a common abbreviation ("PST"), or an offset ("UTC+5:30", "-3").
    """
    text = " ".join(raw.split())
    if not text or len(text) > TIMEZONE_MAX_LENGTH:
        raise UnknownTimezone(raw)
    key = text.casefold()
    if key in _UTC_NAMES:
        return DEFAULT_TIMEZONE
    if (offset := _OFFSET.match(key)) is not None:
        return _offset_name(offset, raw)
    normalized = key.replace(" ", "_").replace("-", "_")
    if normalized in ALIASES:
        return ALIASES[normalized]
    names = _zone_names()
    if (name := names.get(key.replace(" ", "_"))) is not None:
        return name
    if (name := _cities().get(normalized)) is not None:
        return name
    raise UnknownTimezone(raw)


def zone_of(name: str | None) -> tzinfo:
    """The tzinfo for a stored name. A missing or unknown name means UTC."""
    if name is None or name == DEFAULT_TIMEZONE:
        return UTC
    if name.startswith("UTC") and len(name) == len("UTC+05:30"):
        sign = 1 if name[3] == "+" else -1
        hours, minutes = int(name[4:6]), int(name[7:9])
        return timezone(sign * timedelta(hours=hours, minutes=minutes), name)
    try:
        return ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError):
        return UTC


def local_time(at: datetime, name: str | None) -> datetime:
    """The member's wall-clock time at a moment (an aware datetime)."""
    return at.astimezone(zone_of(name))


def utc_offset_minutes(at: datetime, name: str | None) -> int:
    """The member's offset from UTC at a moment, in minutes (daylight saving included)."""
    offset = local_time(at, name).utcoffset()
    return int(offset.total_seconds() // 60) if offset is not None else 0


def _offset_name(match: re.Match[str], raw: str) -> str:
    hours, minutes = int(match["hours"]), int(match["minutes"] or 0)
    sign = match["sign"]
    total = hours * 60 + minutes
    # Real offsets run from UTC-12:00 to UTC+14:00, in whole, half or quarter hours.
    if minutes not in (0, 15, 30, 45) or (sign == "-" and total > 12 * 60) or (sign == "+" and total > 14 * 60):
        raise UnknownTimezone(raw)
    if total == 0:
        return DEFAULT_TIMEZONE
    return f"UTC{sign}{hours:02d}:{minutes:02d}"


@cache
def _zone_names() -> dict[str, str]:
    """Every IANA name, keyed by its casefolded form."""
    return {name.casefold(): name for name in available_timezones()}


@cache
def _cities() -> dict[str, str]:
    """IANA names keyed by their last part, the city ("kolkata" -> "Asia/Kolkata").

    Where two names share a city (an old alias and its new name), the shorter
    one wins; both mean the same clock.
    """
    cities: dict[str, str] = {}
    for name in sorted(available_timezones(), key=lambda name: (len(name), name)):
        if "/" not in name or name.startswith(_SKIPPED_PREFIXES):
            continue
        cities.setdefault(name.rsplit("/", 1)[1].casefold(), name)
    return cities
