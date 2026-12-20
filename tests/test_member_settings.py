"""A member's own settings: timezone, gentle nudges (and when they come), snooze, and erasing everything."""

import asyncio
from datetime import timedelta

import pytest

from bot.core.domain.entry import EntryKind
from bot.core.domain.errors import CannotViewChannel, InvalidNudgeSettings, NotAJournalChannel, UnknownTimezone
from bot.core.domain.nudges import NUDGES_OFF
from bot.core.ports.driving.commands.journaling import LogEntryRequest
from bot.core.ports.driving.commands.settings import (
    EraseJournalRequest,
    RecordNudgeSentRequest,
    SetNudgesRequest,
    SetTimezoneRequest,
    SnoozeNudgesRequest,
)
from bot.core.ports.driving.queries.review import GetProgressRequest
from bot.core.ports.driving.queries.settings import DueNudge, GetSettingsRequest, ListDueNudgesRequest
from bot.core.use_cases.queries.list_due_nudges import ListDueNudges
from tests.fakes import (
    CHANNEL_ID,
    HIDDEN_CHANNEL_ID,
    MEMBER_ID,
    OTHER_CHANNEL_ID,
    OTHER_MEMBER_ID,
    PLAIN_CHANNEL_ID,
    START,
    nudges_every,
    put_entry,
)

# Moments, breaks and drifts are logged in a running task.
pytestmark = pytest.mark.usefixtures("on_task")


def settings(use_cases, user_id=MEMBER_ID):
    return asyncio.run(use_cases.get_settings.execute(GetSettingsRequest(user_id=user_id)))


def set_nudges(use_cases, interval=60, start=9, end=18, channel_id=CHANNEL_ID, user_id=MEMBER_ID):
    request = SetNudgesRequest(user_id=user_id, channel_id=channel_id, interval_minutes=interval, start_hour=start, end_hour=end)
    asyncio.run(use_cases.set_nudges.execute(request))


def due(use_cases):
    return asyncio.run(use_cases.list_due_nudges.execute(ListDueNudgesRequest()))


def sent(use_cases, user_id=MEMBER_ID):
    asyncio.run(use_cases.record_nudge_sent.execute(RecordNudgeSentRequest(user_id=user_id)))


# --- Timezone -------------------------------------------------------------------------------


def test_a_new_member_is_on_utc_with_nudges_off(use_cases):
    shown = settings(use_cases)
    assert (shown.timezone, shown.nudges, shown.nudge_channel_id, shown.snoozed_until) == (None, NUDGES_OFF, None, None)
    assert shown.local_now == START


def test_a_member_sets_their_timezone_the_way_they_say_it(use_cases):
    asyncio.run(use_cases.set_timezone.execute(SetTimezoneRequest(user_id=MEMBER_ID, timezone="mumbai")))
    shown = settings(use_cases)
    assert shown.timezone == "Asia/Kolkata"
    assert shown.local_now.strftime("%H:%M") == "14:30"


def test_an_unknown_timezone_changes_nothing(use_cases):
    asyncio.run(use_cases.set_timezone.execute(SetTimezoneRequest(user_id=MEMBER_ID, timezone="Berlin")))
    with pytest.raises(UnknownTimezone):
        asyncio.run(use_cases.set_timezone.execute(SetTimezoneRequest(user_id=MEMBER_ID, timezone="Narnia")))
    assert settings(use_cases).timezone == "Europe/Berlin"


# --- Turning nudges on and off ----------------------------------------------------------------


def test_nudges_are_turned_on_in_a_journal_channel(use_cases):
    set_nudges(use_cases, interval=90, start=8, end=20)
    shown = settings(use_cases)
    assert shown.nudges == nudges_every(90, 8, 20)
    assert shown.nudge_channel_id == CHANNEL_ID


def test_nudges_come_only_in_journal_channels_the_member_can_see(use_cases):
    with pytest.raises(NotAJournalChannel):
        set_nudges(use_cases, channel_id=PLAIN_CHANNEL_ID)
    with pytest.raises(CannotViewChannel):
        set_nudges(use_cases, channel_id=HIDDEN_CHANNEL_ID)
    assert settings(use_cases).nudges == NUDGES_OFF


def test_only_offered_intervals_are_accepted(use_cases):
    with pytest.raises(InvalidNudgeSettings):
        set_nudges(use_cases, interval=5)


def test_nudges_can_always_be_turned_off(use_cases):
    set_nudges(use_cases)
    set_nudges(use_cases, interval=None, channel_id=PLAIN_CHANNEL_ID)
    shown = settings(use_cases)
    assert not shown.nudges.enabled
    assert shown.nudge_channel_id is None


# --- When nudges come -----------------------------------------------------------------------------


def test_the_first_nudge_comes_one_interval_after_turning_them_on(use_cases, clock):
    set_nudges(use_cases)
    assert due(use_cases) == []
    clock.advance(minutes=59)
    assert due(use_cases) == []
    clock.advance(minutes=1)
    assert due(use_cases) == [DueNudge(user_id=MEMBER_ID, channel_id=CHANNEL_ID)]


def test_logging_pushes_the_next_nudge_back(use_cases, clock):
    set_nudges(use_cases)
    clock.advance(minutes=50)
    asyncio.run(use_cases.log_entry.execute(LogEntryRequest(user_id=MEMBER_ID, channel_id=OTHER_CHANNEL_ID, kind=EntryKind.BREAK)))
    clock.advance(minutes=50)
    assert due(use_cases) == []
    clock.advance(minutes=10)
    assert [nudge.channel_id for nudge in due(use_cases)] == [CHANNEL_ID]  # nudges stay where they were set


def test_ignored_nudges_back_off_until_the_member_logs_again(use_cases, clock, store):
    set_nudges(use_cases)
    clock.advance(minutes=60)
    sent(use_cases)  # ignored once: wait twice as long
    clock.advance(minutes=119)
    assert due(use_cases) == []
    clock.advance(minutes=1)
    assert due(use_cases)
    sent(use_cases)  # ignored twice: three times as long, and never longer
    assert store.profiles[MEMBER_ID].ignored_nudges == 2
    clock.advance(minutes=179)
    assert due(use_cases) == []
    clock.advance(minutes=1)
    assert due(use_cases)

    asyncio.run(use_cases.log_entry.execute(LogEntryRequest(user_id=MEMBER_ID, channel_id=CHANNEL_ID, kind=EntryKind.BREAK)))
    clock.advance(minutes=60)
    assert due(use_cases)  # back to every hour


def test_no_nudges_outside_the_members_hours(use_cases, clock):
    set_nudges(use_cases, start=9, end=10)
    clock.advance(minutes=60)  # 10:00
    assert due(use_cases) == []


def test_hours_are_on_the_members_clock(use_cases, clock):
    asyncio.run(use_cases.set_timezone.execute(SetTimezoneRequest(user_id=MEMBER_ID, timezone="UTC+05:30")))
    set_nudges(use_cases, start=9, end=18)  # 09:00 UTC is 14:30 for them
    clock.advance(hours=3)  # 17:30 for them
    assert due(use_cases)
    clock.advance(hours=1)  # 18:30 for them
    assert due(use_cases) == []


def test_snoozed_members_are_left_alone_until_the_snooze_ends(use_cases, clock):
    set_nudges(use_cases)
    clock.advance(minutes=60)
    asyncio.run(use_cases.snooze_nudges.execute(SnoozeNudgesRequest(user_id=MEMBER_ID, minutes=120)))
    assert settings(use_cases).snoozed_until == START + timedelta(minutes=180)
    assert due(use_cases) == []
    clock.advance(minutes=119)
    assert due(use_cases) == []
    clock.advance(minutes=1)
    assert due(use_cases)
    assert settings(use_cases).snoozed_until is None


def test_only_offered_snoozes_are_accepted(use_cases):
    with pytest.raises(InvalidNudgeSettings):
        asyncio.run(use_cases.snooze_nudges.execute(SnoozeNudgesRequest(user_id=MEMBER_ID, minutes=7)))


def test_no_nudge_in_a_channel_the_member_can_no_longer_see(use_cases, clock, platform):
    set_nudges(use_cases)
    platform.hidden_from[CHANNEL_ID] = {MEMBER_ID}
    clock.advance(minutes=60)
    assert due(use_cases) == []


def test_no_nudge_in_a_channel_taken_out_of_the_journal_channels(store, platform, clock, use_cases):
    set_nudges(use_cases)
    clock.advance(minutes=60)
    fewer = ListDueNudges(platform=platform, reader=store, clock=clock, journal_channel_ids=frozenset({OTHER_CHANNEL_ID}))
    assert asyncio.run(fewer.execute(ListDueNudgesRequest())) == []


def test_each_member_gets_their_own_nudges(use_cases, clock):
    set_nudges(use_cases, interval=60)
    set_nudges(use_cases, interval=30, user_id=OTHER_MEMBER_ID)
    clock.advance(minutes=30)
    assert [nudge.user_id for nudge in due(use_cases)] == [OTHER_MEMBER_ID]
    clock.advance(minutes=30)
    assert [nudge.user_id for nudge in due(use_cases)] == [MEMBER_ID, OTHER_MEMBER_ID]


# --- Erasing everything ---------------------------------------------------------------------------


def test_a_member_can_erase_their_whole_journal(use_cases, store):
    put_entry(store)
    put_entry(store, user_id=OTHER_MEMBER_ID)
    set_nudges(use_cases)
    asyncio.run(use_cases.erase_journal.execute(EraseJournalRequest(user_id=MEMBER_ID)))

    assert settings(use_cases).nudges == NUDGES_OFF
    assert asyncio.run(use_cases.get_progress.execute(GetProgressRequest(user_id=MEMBER_ID))).entries == 0
    assert asyncio.run(use_cases.get_progress.execute(GetProgressRequest(user_id=OTHER_MEMBER_ID))).entries == 1
    assert due(use_cases) == []
