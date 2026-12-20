"""Fake driven ports, for testing use cases without Discord, a database, or the real clock."""

from dataclasses import replace
from datetime import UTC, date, datetime, timedelta

from bot.core.domain.achievements import Achievement
from bot.core.domain.entry import Entry, EntryKind, Mood, NewEntry
from bot.core.domain.nudges import NudgeSettings
from bot.core.domain.profile import Profile
from bot.core.domain.rewards import Bonus
from bot.core.ports.driven.achievement_repository import AchievementRepository
from bot.core.ports.driven.chat_platform import ChannelInfo, ChatPlatform
from bot.core.ports.driven.clock import Clock
from bot.core.ports.driven.entry_repository import EntryCounts, EntryRepository
from bot.core.ports.driven.journal_reader import (
    AchievementRecord,
    JournalReader,
    JournalTotals,
    NudgeCandidate,
    ProfileRecord,
)
from bot.core.ports.driven.profile_repository import ProfileRepository
from bot.core.ports.driving.queries.journaling import EntryView

GUILD_ID = 1
OTHER_GUILD_ID = 2
CHANNEL_ID = 10  # a journal channel everyone can see
OTHER_CHANNEL_ID = 11  # another journal channel in the same server
HIDDEN_CHANNEL_ID = 12  # a journal channel MEMBER cannot see
GONE_CHANNEL_ID = 13  # a journal channel in .env that the bot cannot see (deleted)
ELSEWHERE_CHANNEL_ID = 30  # a journal channel in OTHER_GUILD, where MEMBER is not
PLAIN_CHANNEL_ID = 20  # a text channel that is not a journal channel
JOURNAL_CHANNEL_IDS = frozenset({CHANNEL_ID, OTHER_CHANNEL_ID, HIDDEN_CHANNEL_ID, GONE_CHANNEL_ID, ELSEWHERE_CHANNEL_ID})

MEMBER_ID = 100
OTHER_MEMBER_ID = 101
STRANGER_ID = 999  # in no server the bot is in

# A Saturday morning, UTC.
START = datetime(2026, 12, 19, 9, 0, tzinfo=UTC)


class FakeClock(Clock):
    def __init__(self, now: datetime = START) -> None:
        self.current = now

    def now(self) -> datetime:
        return self.current

    def advance(self, **kwargs: float) -> None:
        self.current += timedelta(**kwargs)


class FakeChatPlatform(ChatPlatform):
    """Discord as a few collections: the text channels the bot sees, who is in each server, and who sees what."""

    def __init__(self) -> None:
        self.channels: dict[int, ChannelInfo] = {
            CHANNEL_ID: ChannelInfo(CHANNEL_ID, GUILD_ID, "journal"),
            OTHER_CHANNEL_ID: ChannelInfo(OTHER_CHANNEL_ID, GUILD_ID, "focus-room"),
            HIDDEN_CHANNEL_ID: ChannelInfo(HIDDEN_CHANNEL_ID, GUILD_ID, "staff-journal"),
            ELSEWHERE_CHANNEL_ID: ChannelInfo(ELSEWHERE_CHANNEL_ID, OTHER_GUILD_ID, "journal"),
            PLAIN_CHANNEL_ID: ChannelInfo(PLAIN_CHANNEL_ID, GUILD_ID, "general"),
        }
        self.members: dict[int, set[int]] = {GUILD_ID: {MEMBER_ID, OTHER_MEMBER_ID}, OTHER_GUILD_ID: {OTHER_MEMBER_ID}}
        self.hidden_from: dict[int, set[int]] = {HIDDEN_CHANNEL_ID: {MEMBER_ID}}

    async def get_text_channel(self, channel_id):
        return self.channels.get(channel_id)

    async def can_view_channel(self, *, guild_id, channel_id, user_id):
        channel = self.channels.get(channel_id)
        return (
            user_id in self.members.get(guild_id, set())
            and channel is not None
            and channel.guild_id == guild_id
            and user_id not in self.hidden_from.get(channel_id, set())
        )


class FakeStore(EntryRepository, ProfileRepository, AchievementRepository, JournalReader):
    """The database as dictionaries, behind both the write side's ports and the read side's."""

    def __init__(self) -> None:
        self.entries: dict[int, NewEntry] = {}
        self.profiles: dict[int, Profile] = {}
        self.badges: dict[tuple[int, Achievement], tuple[int | None, int, datetime]] = {}  # -> entry, xp, when
        self._last_id = 0

    # --- Write side: entries ---

    async def add(self, entry):
        assert entry.user_id in self.profiles, "the database refuses an entry without a profile"
        self._last_id += 1
        self.entries[self._last_id] = entry
        return self._last_id

    async def get(self, entry_id):
        entry = self.entries.get(entry_id)
        return _entity(entry_id, entry) if entry is not None else None

    async def latest(self, user_id):
        mine = self._ids_of(user_id)
        return _entity(mine[-1], self.entries[mine[-1]]) if mine else None

    async def delete(self, entry_id):
        if self.entries.pop(entry_id, None) is None:
            return False
        for key, (badge_entry, xp, at) in list(self.badges.items()):
            if badge_entry == entry_id:
                self.badges[key] = (None, xp, at)
        return True

    async def counts(self, user_id, *, day):
        mine = [self.entries[i] for i in self._ids_of(user_id)]
        return EntryCounts(
            entries=len(mine),
            next_steps=sum(1 for e in mine if e.next_step is not None),
            drifts=sum(1 for e in mine if e.kind is EntryKind.DRIFT),
            wraps=sum(1 for e in mine if e.kind is EntryKind.WRAP),
            reflections=sum(1 for e in mine if e.kind is EntryKind.REFLECT),
            entries_on_day=sum(1 for e in mine if e.local_day == day),
            active_days=tuple(sorted({e.local_day for e in mine})),
        )

    # --- Write side: profiles ---

    async def get_or_create(self, user_id):
        return self.profiles.setdefault(user_id, Profile(user_id=user_id))

    async def save_timezone(self, user_id, timezone):
        self.profiles[user_id] = replace(await self.get_or_create(user_id), timezone=timezone)

    async def save_nudges(self, user_id, settings, *, channel_id, now):
        self.profiles[user_id] = replace(
            await self.get_or_create(user_id),
            nudges=settings,
            nudge_channel_id=channel_id,
            last_nudged_at=now,
            snoozed_until=None,
            ignored_nudges=0,
        )

    async def record_nudge(self, user_id, *, at):
        if user_id in self.profiles:
            profile = self.profiles[user_id]
            self.profiles[user_id] = replace(profile, last_nudged_at=at, ignored_nudges=profile.ignored_nudges + 1)

    async def reset_ignored_nudges(self, user_id):
        if user_id in self.profiles:
            self.profiles[user_id] = replace(self.profiles[user_id], ignored_nudges=0)

    async def snooze(self, user_id, *, until):
        self.profiles[user_id] = replace(await self.get_or_create(user_id), snoozed_until=until)

    async def erase(self, user_id):
        for entry_id in self._ids_of(user_id):
            del self.entries[entry_id]
        for key in [key for key in self.badges if key[0] == user_id]:
            del self.badges[key]
        self.profiles.pop(user_id, None)

    # --- Write side: badges ---

    async def unlocked(self, user_id):
        return {achievement for (owner, achievement) in self.badges if owner == user_id}

    async def unlock(self, *, user_id, achievement, entry_id, xp, at):
        if (user_id, achievement) in self.badges:
            return False
        self.badges[(user_id, achievement)] = (entry_id, xp, at)
        return True

    # --- Read side ---

    async def entry(self, *, user_id, entry_id):
        entry = self.entries.get(entry_id)
        return _view(entry_id, entry) if entry is not None and entry.user_id == user_id else None

    async def entry_before(self, *, user_id, entry_id):
        before = [i for i in self._ids_of(user_id) if i < entry_id]
        return _view(before[-1], self.entries[before[-1]]) if before else None

    async def latest_entry(self, user_id):
        mine = self._ids_of(user_id)
        return _view(mine[-1], self.entries[mine[-1]]) if mine else None

    async def entries_between(self, user_id, first_day, last_day):
        return [
            _view(i, self.entries[i])
            for i in self._ids_of(user_id)
            if first_day <= self.entries[i].local_day <= last_day
        ]

    async def all_entries(self, user_id):
        return [_view(i, self.entries[i]) for i in self._ids_of(user_id)]

    async def achievements(self, user_id):
        records = [
            AchievementRecord(achievement=a, unlocked_at=at, entry_id=entry_id, xp=xp)
            for (owner, a), (entry_id, xp, at) in self.badges.items()
            if owner == user_id
        ]
        return sorted(records, key=lambda r: (r.unlocked_at, r.entry_id or 0, r.achievement.value))

    async def totals(self, user_id, *, today):
        mine = [self.entries[i] for i in self._ids_of(user_id)]
        badge_xp = sum(xp for (owner, _), (_, xp, _) in self.badges.items() if owner == user_id)
        return JournalTotals(
            entries=len(mine),
            xp=sum(e.xp for e in mine) + badge_xp,
            next_steps=sum(1 for e in mine if e.next_step is not None),
            drifts=sum(1 for e in mine if e.kind is EntryKind.DRIFT),
            breaks=sum(1 for e in mine if e.kind is EntryKind.BREAK),
            active_days=tuple(sorted({e.local_day for e in mine})),
            entries_today=sum(1 for e in mine if e.local_day == today),
        )

    async def profile(self, user_id):
        profile = self.profiles.get(user_id)
        return _record(profile) if profile is not None else None

    async def nudge_candidates(self):
        return [
            NudgeCandidate(
                user_id=user_id,
                profile=_record(profile),
                last_entry_at=max((self.entries[i].logged_at for i in self._ids_of(user_id)), default=None),
            )
            for user_id, profile in sorted(self.profiles.items())
            if profile.nudges.enabled
        ]

    def _ids_of(self, user_id: int) -> list[int]:
        return sorted(i for i, entry in self.entries.items() if entry.user_id == user_id)


def _entity(entry_id: int, entry: NewEntry) -> Entry:
    return Entry(
        entry_id=entry_id,
        user_id=entry.user_id,
        kind=entry.kind,
        text=entry.text,
        next_step=entry.next_step,
        mood=entry.mood,
        logged_at=entry.logged_at,
        local_day=entry.local_day,
    )


def _view(entry_id: int, entry: NewEntry) -> EntryView:
    return EntryView(
        entry_id=entry_id,
        channel_id=entry.channel_id,
        kind=entry.kind,
        text=entry.text,
        next_step=entry.next_step,
        mood=entry.mood,
        logged_at=entry.logged_at,
        local_day=entry.local_day,
        utc_offset_minutes=entry.utc_offset_minutes,
        xp=entry.xp,
        bonuses=entry.bonuses,
    )


def _record(profile: Profile) -> ProfileRecord:
    return ProfileRecord(
        timezone=profile.timezone,
        nudges=profile.nudges,
        nudge_channel_id=profile.nudge_channel_id,
        last_nudged_at=profile.last_nudged_at,
        snoozed_until=profile.snoozed_until,
        ignored_nudges=profile.ignored_nudges,
    )


def put_entry(
    store: FakeStore,
    *,
    user_id: int = MEMBER_ID,
    kind: EntryKind = EntryKind.NOTE,
    text: str | None = "Did a thing",
    next_step: str | None = None,
    mood: Mood | None = None,
    at: datetime = START,
    day: date | None = None,
    offset_minutes: int = 0,
    xp: int = 10,
    bonuses: tuple[Bonus, ...] = (),
) -> int:
    """Put an entry straight in the store, as if logged at that time, and return its ID."""
    store.profiles.setdefault(user_id, Profile(user_id=user_id))
    store._last_id += 1
    store.entries[store._last_id] = NewEntry(
        user_id=user_id,
        guild_id=GUILD_ID,
        channel_id=CHANNEL_ID,
        kind=kind,
        text=text if kind.needs_text or text is not None else None,
        next_step=next_step,
        mood=mood,
        logged_at=at,
        local_day=day or at.date(),
        utc_offset_minutes=offset_minutes,
        xp=xp,
        bonuses=bonuses,
    )
    return store._last_id


def nudges_every(minutes: int | None, start_hour: int = 9, end_hour: int = 18) -> NudgeSettings:
    return NudgeSettings(interval_minutes=minutes, start_hour=start_hour, end_hour=end_hour)
