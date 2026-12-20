"""Logging between tasks: entries, receipts, Undo, where you left off, and the day's timeline."""

import asyncio
from datetime import date, timedelta

import pytest

from bot.core.domain.achievements import ACHIEVEMENTS, Achievement
from bot.core.domain.entry import EntryKind, Mood
from bot.core.domain.errors import CannotViewChannel, EntryNotFound, InvalidNextStep, InvalidText, NotAJournalChannel
from bot.core.domain.nudges import NudgeSettings
from bot.core.domain.profile import Profile
from bot.core.domain.rewards import Bonus
from bot.core.ports.driving.commands.journaling import DeleteEntryRequest, LogEntryRequest
from bot.core.ports.driving.commands.settings import SetTimezoneRequest
from bot.core.ports.driving.queries.journaling import (
    GetDayRequest,
    GetEntryReceiptRequest,
    GetEntryRequest,
    GetLogPromptRequest,
)
from tests.fakes import (
    CHANNEL_ID,
    ELSEWHERE_CHANNEL_ID,
    GONE_CHANNEL_ID,
    GUILD_ID,
    HIDDEN_CHANNEL_ID,
    MEMBER_ID,
    OTHER_CHANNEL_ID,
    OTHER_MEMBER_ID,
    PLAIN_CHANNEL_ID,
    START,
    STRANGER_ID,
    put_entry,
)

# Moments, breaks and drifts are logged in a running task.
pytestmark = pytest.mark.usefixtures("on_task")


def log(use_cases, *, kind=EntryKind.NOTE, text="Finished the report", next_step=None, mood=None, user_id=MEMBER_ID, channel_id=CHANNEL_ID):
    request = LogEntryRequest(user_id=user_id, channel_id=channel_id, kind=kind, text=text, next_step=next_step, mood=mood)
    return asyncio.run(use_cases.log_entry.execute(request))


def receipt(use_cases, entry_id, user_id=MEMBER_ID):
    return asyncio.run(use_cases.get_entry_receipt.execute(GetEntryReceiptRequest(user_id=user_id, entry_id=entry_id)))


def set_timezone(use_cases, timezone, user_id=MEMBER_ID):
    asyncio.run(use_cases.set_timezone.execute(SetTimezoneRequest(user_id=user_id, timezone=timezone)))


# --- Logging --------------------------------------------------------------------------------


def test_an_entry_is_stamped_and_earns_xp_at_once(use_cases, store):
    entry_id = log(use_cases, text="  Finished the report  ", next_step=" open the slides ", mood=Mood.GOOD)

    entry = store.entries[entry_id]
    assert (entry.user_id, entry.guild_id, entry.channel_id) == (MEMBER_ID, GUILD_ID, CHANNEL_ID)
    assert (entry.text, entry.next_step, entry.mood) == ("Finished the report", "open the slides", Mood.GOOD)
    assert (entry.logged_at, entry.local_day, entry.utc_offset_minutes) == (START, START.date(), 0)
    assert entry.bonuses == (Bonus.NEXT_STEP, Bonus.FEELING, Bonus.FIRST_TODAY)
    assert entry.xp == 28


def test_the_first_entry_creates_the_journal_and_unlocks_badges(use_cases, store):
    entry_id = log(use_cases, next_step="reply to Sam")
    assert MEMBER_ID in store.profiles
    assert {achievement: badge[0] for (_, achievement), badge in store.badges.items()} == {
        Achievement.FIRST_ENTRY: entry_id,
        Achievement.FIRST_STEP: entry_id,
    }


def test_a_badge_is_never_unlocked_twice(use_cases, store):
    log(use_cases)
    log(use_cases)
    assert [achievement for (_, achievement) in store.badges] == [Achievement.FIRST_ENTRY]


@pytest.mark.parametrize("kind", [EntryKind.BREAK, EntryKind.DRIFT])
def test_breaks_and_drifts_need_no_words(use_cases, store, kind):
    entry_id = log(use_cases, kind=kind, text=None)
    assert store.entries[entry_id].text is None


def test_a_note_needs_words(use_cases, store):
    with pytest.raises(InvalidText):
        log(use_cases, text="   ")
    with pytest.raises(InvalidNextStep):
        log(use_cases, next_step="x" * 201)
    assert store.entries == {}


@pytest.mark.parametrize("channel_id", [PLAIN_CHANNEL_ID, GONE_CHANNEL_ID, 12345])
def test_the_bot_only_works_in_journal_channels(use_cases, store, channel_id):
    with pytest.raises(NotAJournalChannel):
        log(use_cases, channel_id=channel_id)
    assert store.entries == {}


@pytest.mark.parametrize(
    ("user_id", "channel_id"),
    [(MEMBER_ID, HIDDEN_CHANNEL_ID), (MEMBER_ID, ELSEWHERE_CHANNEL_ID), (STRANGER_ID, CHANNEL_ID)],
)
def test_only_members_who_can_see_the_channel_can_log_there(use_cases, store, user_id, channel_id):
    with pytest.raises(CannotViewChannel):
        log(use_cases, user_id=user_id, channel_id=channel_id)
    assert store.entries == {}


def test_one_journal_across_journal_channels(use_cases, store):
    first = log(use_cases, channel_id=CHANNEL_ID)
    second = log(use_cases, channel_id=OTHER_CHANNEL_ID)
    assert Bonus.FIRST_TODAY in store.entries[first].bonuses
    assert Bonus.FIRST_TODAY not in store.entries[second].bonuses
    assert store.entries[second].channel_id == OTHER_CHANNEL_ID


def test_entries_belong_to_the_members_own_day(use_cases, store):
    set_timezone(use_cases, "UTC-10")  # 09:00 UTC is 23:00 the evening before
    entry_id = log(use_cases)
    entry = store.entries[entry_id]
    assert (entry.local_day, entry.utc_offset_minutes) == (date(2026, 12, 18), -600)
    assert Achievement.NIGHT_OWL in {achievement for (_, achievement) in store.badges}


def test_logging_answers_every_ignored_nudge(use_cases, store):
    put_entry(store, at=START - timedelta(hours=3))
    store.profiles[MEMBER_ID] = Profile(
        user_id=MEMBER_ID, nudges=NudgeSettings(60), nudge_channel_id=CHANNEL_ID, ignored_nudges=2
    )
    log(use_cases)
    assert store.profiles[MEMBER_ID].ignored_nudges == 0


def test_coming_back_is_celebrated(use_cases, store):
    put_entry(store, at=START - timedelta(days=5))
    entry_id = log(use_cases)
    assert Bonus.COMEBACK in store.entries[entry_id].bonuses
    assert Achievement.COMEBACK in {achievement for (_, achievement) in store.badges}


# --- The receipt ------------------------------------------------------------------------------


def test_the_first_receipt_welcomes_and_shows_what_was_earned(use_cases):
    entry_id = log(use_cases, next_step="reply to Sam")
    shown = receipt(use_cases, entry_id)

    assert shown.entry.entry_id == entry_id
    assert shown.previous is None
    assert shown.first_ever
    assert shown.unlocked == (Achievement.FIRST_ENTRY, Achievement.FIRST_STEP)
    assert shown.progress.entries_today == 1
    assert shown.progress.streak.current == 1
    badge_xp = ACHIEVEMENTS[Achievement.FIRST_ENTRY].xp + ACHIEVEMENTS[Achievement.FIRST_STEP].xp
    assert shown.progress.total_xp == shown.entry.xp + badge_xp == 25 + badge_xp
    assert not shown.level_up
    assert not shown.timezone_set


def test_the_receipt_shows_the_time_since_the_last_entry(use_cases, clock):
    first = log(use_cases)
    clock.advance(minutes=42)
    second = log(use_cases, kind=EntryKind.BREAK, text=None)
    shown = receipt(use_cases, second)

    assert shown.previous.entry_id == first
    assert shown.entry.logged_at - shown.previous.logged_at == timedelta(minutes=42)
    assert not shown.first_ever
    assert shown.unlocked == ()


def test_the_receipt_says_when_an_entry_levels_up(use_cases, store, clock):
    put_entry(store, at=START - timedelta(days=1), xp=95)
    entry_id = log(use_cases, kind=EntryKind.BREAK, text=None)
    shown = receipt(use_cases, entry_id)
    assert shown.level_up
    assert shown.progress.level.number == 2


def test_a_receipt_is_only_for_its_owner(use_cases):
    entry_id = log(use_cases)
    with pytest.raises(EntryNotFound):
        receipt(use_cases, entry_id, user_id=OTHER_MEMBER_ID)
    with pytest.raises(EntryNotFound):
        asyncio.run(use_cases.get_entry.execute(GetEntryRequest(user_id=OTHER_MEMBER_ID, entry_id=entry_id)))
    assert asyncio.run(use_cases.get_entry.execute(GetEntryRequest(user_id=MEMBER_ID, entry_id=entry_id))).entry_id == entry_id


# --- Undo -----------------------------------------------------------------------------------


def test_a_member_can_undo_their_entry_and_keep_its_badges(use_cases, store):
    entry_id = log(use_cases)
    asyncio.run(use_cases.delete_entry.execute(DeleteEntryRequest(user_id=MEMBER_ID, entry_id=entry_id)))
    assert store.entries == {}
    assert store.badges[(MEMBER_ID, Achievement.FIRST_ENTRY)][0] is None
    with pytest.raises(EntryNotFound):
        asyncio.run(use_cases.delete_entry.execute(DeleteEntryRequest(user_id=MEMBER_ID, entry_id=entry_id)))


def test_no_one_can_undo_someone_elses_entry(use_cases, store):
    entry_id = log(use_cases)
    with pytest.raises(EntryNotFound):
        asyncio.run(use_cases.delete_entry.execute(DeleteEntryRequest(user_id=OTHER_MEMBER_ID, entry_id=entry_id)))
    assert entry_id in store.entries


# --- Where you left off --------------------------------------------------------------------


def prompt(use_cases):
    return asyncio.run(use_cases.get_log_prompt.execute(GetLogPromptRequest(user_id=MEMBER_ID)))


def test_a_new_member_starts_their_day(use_cases):
    shown = prompt(use_cases)
    assert (shown.last, shown.first_today, shown.since_last) == (None, True, None)


def test_the_form_remembers_the_next_step_and_the_time_since(use_cases, clock):
    log(use_cases, next_step="open the slides")
    clock.advance(minutes=25)
    shown = prompt(use_cases)
    assert shown.last.next_step == "open the slides"
    assert shown.since_last == timedelta(minutes=25)
    assert not shown.first_today


def test_a_new_day_is_a_fresh_start(use_cases, clock):
    log(use_cases)
    clock.advance(days=1)
    assert prompt(use_cases).first_today


# --- The day's timeline --------------------------------------------------------------------


def day(use_cases, on=None):
    return asyncio.run(use_cases.get_day.execute(GetDayRequest(user_id=MEMBER_ID, day=on)))


def test_today_shows_todays_entries_in_order(use_cases, store, clock):
    put_entry(store, at=START - timedelta(days=1))
    first = log(use_cases)
    clock.advance(minutes=30)
    second = log(use_cases, kind=EntryKind.DRIFT, text=None)

    shown = day(use_cases)
    assert shown.day == shown.today == START.date()
    assert [entry.entry_id for entry in shown.entries] == [first, second]
    assert shown.progress.entries_today == 2


def test_past_days_can_be_browsed_but_not_the_future(use_cases, store):
    yesterday = put_entry(store, at=START - timedelta(days=1))
    assert [entry.entry_id for entry in day(use_cases, START.date() - timedelta(days=1)).entries] == [yesterday]
    assert day(use_cases, START.date() + timedelta(days=3)).day == START.date()


def test_today_follows_the_members_timezone(use_cases):
    set_timezone(use_cases, "Pacific/Honolulu")  # UTC-10: still the 18th there
    assert day(use_cases).today == date(2026, 12, 18)
