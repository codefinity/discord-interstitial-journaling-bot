"""The domain's rules: entries' text, timezones, XP and levels, forgiving streaks, badges, and nudges."""

from datetime import UTC, datetime, timedelta

import pytest

from bot.core.domain.achievements import (
    ACHIEVEMENTS,
    Achievement,
    JournalActivity,
    Metrics,
    newly_unlocked,
    next_goals,
)
from bot.core.domain.entry import NEXT_STEP_MAX_LENGTH, TEXT_MAX_LENGTH, Entry, EntryKind, clean_next_step, clean_text
from bot.core.domain.errors import InvalidNextStep, InvalidNudgeSettings, InvalidText, UnknownTimezone
from bot.core.domain.nudges import NudgeSettings, check_nudge_settings, check_snooze, nudge_due, within_hours
from bot.core.domain.rewards import REPEAT_XP, Bonus, award_xp, level_for, xp_to_advance
from bot.core.domain.streaks import streak_of
from bot.core.domain.timezones import local_time, resolve_timezone, utc_offset_minutes, zone_of

NOW = datetime(2026, 12, 19, 10, 0, tzinfo=UTC)
TODAY = NOW.date()


# --- Entries -------------------------------------------------------------------------


def test_text_keeps_inner_line_breaks_and_drops_surrounding_space():
    assert clean_text("  Done!\n\nNext up.  ", required=True) == "Done!\n\nNext up."


@pytest.mark.parametrize("raw", ["", "   ", None])
def test_blank_text_is_none_when_allowed_and_refused_when_needed(raw):
    assert clean_text(raw, required=False) is None
    with pytest.raises(InvalidText):
        clean_text(raw, required=True)


def test_text_has_a_maximum_length():
    assert clean_text("x" * TEXT_MAX_LENGTH, required=True)
    with pytest.raises(InvalidText):
        clean_text("x" * (TEXT_MAX_LENGTH + 1), required=True)


def test_next_step_is_one_line_and_short():
    assert clean_next_step("  open\n the   doc ") == "open the doc"
    assert clean_next_step("   ") is None
    with pytest.raises(InvalidNextStep):
        clean_next_step("x" * (NEXT_STEP_MAX_LENGTH + 1))


def test_breaks_and_drifts_need_no_text():
    assert {kind for kind in EntryKind if kind.needs_text} == {EntryKind.NOTE, EntryKind.WRAP, EntryKind.REFLECT}


# --- Timezones -----------------------------------------------------------------------


@pytest.mark.parametrize(
    ("typed", "stored"),
    [
        ("Asia/Kolkata", "Asia/Kolkata"),
        ("asia/kolkata", "Asia/Kolkata"),
        ("Kolkata", "Asia/Kolkata"),
        ("new york", "America/New_York"),
        ("New-York", "America/New_York"),
        ("PST", "America/Los_Angeles"),
        ("ist", "Asia/Kolkata"),
        ("Mumbai", "Asia/Kolkata"),
        ("Berlin", "Europe/Berlin"),
        ("UTC", "UTC"),
        ("gmt", "UTC"),
        ("UTC+5:30", "UTC+05:30"),
        ("+05:30", "UTC+05:30"),
        ("GMT-3", "UTC-03:00"),
        ("utc+0", "UTC"),
        ("UTC+14", "UTC+14:00"),
    ],
)
def test_resolves_what_members_type(typed, stored):
    assert resolve_timezone(typed) == stored


@pytest.mark.parametrize("typed", ["", "   ", "Atlantis", "UTC+15", "UTC-13", "UTC+5:20", "x" * 100])
def test_refuses_what_is_not_a_timezone(typed):
    with pytest.raises(UnknownTimezone) as raised:
        resolve_timezone(typed)
    assert raised.value.text == typed


def test_fixed_offsets_and_names_give_the_right_clock():
    assert local_time(NOW, "UTC+05:30").strftime("%H:%M") == "15:30"
    assert local_time(NOW, "UTC-03:00").strftime("%H:%M") == "07:00"
    assert local_time(NOW, "Asia/Kolkata").strftime("%H:%M") == "15:30"
    assert utc_offset_minutes(NOW, "Asia/Kolkata") == 330
    assert utc_offset_minutes(NOW, None) == 0


def test_daylight_saving_is_followed():
    summer = datetime(2026, 7, 1, 12, 0, tzinfo=UTC)
    assert utc_offset_minutes(summer, "America/New_York") == -240
    assert utc_offset_minutes(NOW, "America/New_York") == -300


def test_an_unknown_stored_name_means_utc():
    assert zone_of("Nowhere/Special") is UTC
    assert zone_of(None) is UTC


# --- XP and levels ----------------------------------------------------------------------


def previous_entry(kind=EntryKind.NOTE, *, ago=timedelta(minutes=30), day=TODAY):
    return Entry(1, 7, kind, "x", None, None, NOW - ago, day)


def test_a_full_entry_earns_every_bonus_it_qualifies_for():
    award = award_xp(
        kind=EntryKind.NOTE, has_next_step=True, has_mood=True, logged_at=NOW, local_day=TODAY, previous=None
    )
    assert award.bonuses == (Bonus.NEXT_STEP, Bonus.FEELING, Bonus.FIRST_TODAY)
    assert award.points == 10 + 5 + 3 + 10


def test_only_the_first_entry_of_the_day_gets_the_first_today_bonus():
    later = award_xp(
        kind=EntryKind.NOTE, has_next_step=False, has_mood=False, logged_at=NOW, local_day=TODAY, previous=previous_entry()
    )
    assert later.bonuses == ()
    assert later.points == 10


def test_coming_back_after_days_away_is_rewarded_not_punished():
    award = award_xp(
        kind=EntryKind.NOTE,
        has_next_step=False,
        has_mood=False,
        logged_at=NOW,
        local_day=TODAY,
        previous=previous_entry(ago=timedelta(days=4), day=TODAY - timedelta(days=4)),
    )
    assert award.bonuses == (Bonus.FIRST_TODAY, Bonus.COMEBACK)
    assert award.points == 10 + 10 + 20


def test_noticing_a_drift_earns_more_than_a_break():
    drift = award_xp(kind=EntryKind.DRIFT, has_next_step=False, has_mood=False, logged_at=NOW, local_day=TODAY, previous=previous_entry())
    pause = award_xp(kind=EntryKind.BREAK, has_next_step=False, has_mood=False, logged_at=NOW, local_day=TODAY, previous=previous_entry())
    assert drift.points > pause.points > 0


def test_the_same_button_twice_in_a_row_still_counts_but_is_not_farmed():
    award = award_xp(
        kind=EntryKind.BREAK,
        has_next_step=False,
        has_mood=False,
        logged_at=NOW,
        local_day=TODAY,
        previous=previous_entry(EntryKind.BREAK, ago=timedelta(seconds=10)),
    )
    assert award.points == REPEAT_XP
    # A drift, then logging "back on track" at once, is the intended flow: full XP.
    back = award_xp(
        kind=EntryKind.NOTE,
        has_next_step=True,
        has_mood=False,
        logged_at=NOW,
        local_day=TODAY,
        previous=previous_entry(EntryKind.DRIFT, ago=timedelta(seconds=10)),
    )
    assert back.points == 15


@pytest.mark.parametrize(("xp", "level", "into"), [(0, 1, 0), (99, 1, 99), (100, 2, 0), (249, 2, 149), (250, 3, 0)])
def test_levels_grow_gently(xp, level, into):
    reached = level_for(xp)
    assert (reached.number, reached.xp_into_level, reached.xp_to_next) == (level, into, xp_to_advance(level))


def test_levels_past_the_last_title_keep_counting():
    total = sum(xp_to_advance(n) for n in range(1, 20))
    reached = level_for(total)
    assert reached.number == 20
    assert reached.title.endswith(" 6")  # 15 titles, then the last one numbered


# --- Streaks -------------------------------------------------------------------------------


def days_ago(*offsets):
    return [TODAY - timedelta(days=offset) for offset in offsets]


def test_no_entries_no_streak():
    streak = streak_of([], TODAY)
    assert (streak.current, streak.best, streak.logged_today, streak.at_risk) == (0, 0, False, False)


def test_consecutive_days_make_a_streak():
    streak = streak_of(days_ago(0, 1, 2), TODAY)
    assert (streak.current, streak.best, streak.logged_today) == (3, 3, True)


def test_one_missed_day_never_breaks_a_streak():
    streak = streak_of(days_ago(0, 2, 3, 5), TODAY)
    assert streak.current == 4  # active days only; the rest days don't count, nor break it


def test_two_missed_days_in_a_row_end_it():
    streak = streak_of(days_ago(0, 3, 4, 5), TODAY)
    assert (streak.current, streak.best) == (1, 3)


def test_missing_yesterday_puts_the_streak_at_risk_but_keeps_it():
    streak = streak_of(days_ago(2, 3), TODAY)
    assert (streak.current, streak.logged_today, streak.at_risk) == (2, False, True)


def test_a_streak_not_yet_logged_today_is_alive_and_safe():
    streak = streak_of(days_ago(1, 2), TODAY)
    assert (streak.current, streak.logged_today, streak.at_risk) == (2, False, False)


def test_a_streak_ended_long_ago_shows_only_the_best():
    streak = streak_of(days_ago(10, 11, 12, 13), TODAY)
    assert (streak.current, streak.best) == (0, 4)


# --- Badges --------------------------------------------------------------------------------


def activity(**overrides):
    metrics = Metrics(
        entries=overrides.pop("entries", 1),
        next_steps=overrides.pop("next_steps", 0),
        drifts=overrides.pop("drifts", 0),
        streak=overrides.pop("streak", 1),
        entries_today=overrides.pop("entries_today", 1),
    )
    values = {"wraps": 0, "reflections": 0, "kind": EntryKind.NOTE, "local_hour": 10, "days_away": None}
    values.update(overrides)
    return JournalActivity(metrics=metrics, **values)


def test_the_first_entry_unlocks_first_page():
    assert newly_unlocked(activity(), set()) == [Achievement.FIRST_ENTRY]


def test_a_badge_is_unlocked_only_once():
    assert newly_unlocked(activity(), {Achievement.FIRST_ENTRY}) == []


def test_counted_badges_unlock_at_their_target():
    unlocked = newly_unlocked(
        activity(entries=10, next_steps=25, drifts=10, streak=7, entries_today=8), {Achievement.FIRST_ENTRY}
    )
    assert set(unlocked) >= {
        Achievement.ENTRIES_10,
        Achievement.STEPS_25,
        Achievement.DRIFT_CATCHER,
        Achievement.STREAK_3,
        Achievement.STREAK_7,
        Achievement.FULL_DAY,
        Achievement.FIRST_STEP,
    }
    assert Achievement.ENTRIES_50 not in unlocked


@pytest.mark.parametrize(("hour", "badge"), [(5, Achievement.EARLY_BIRD), (23, Achievement.NIGHT_OWL), (2, Achievement.NIGHT_OWL)])
def test_time_of_day_badges(hour, badge):
    assert badge in newly_unlocked(activity(local_hour=hour), set())


def test_a_wrap_after_a_full_day_closes_the_circle():
    unlocked = newly_unlocked(activity(kind=EntryKind.WRAP, wraps=1, entries_today=4), set())
    assert {Achievement.FIRST_WRAP, Achievement.FULL_CIRCLE} <= set(unlocked)
    assert Achievement.FULL_CIRCLE not in newly_unlocked(activity(kind=EntryKind.NOTE, entries_today=4), set())


def test_coming_back_unlocks_comeback_kid():
    assert Achievement.COMEBACK in newly_unlocked(activity(days_away=3), set())
    assert Achievement.COMEBACK not in newly_unlocked(activity(days_away=2), set())


def test_every_badge_can_be_reached():
    """No badge is listed without a rule that unlocks it."""
    everything = activity(
        entries=500,
        next_steps=25,
        drifts=10,
        streak=100,
        entries_today=8,
        wraps=1,
        reflections=1,
        kind=EntryKind.WRAP,
        days_away=5,
        local_hour=5,
    )
    night = activity(local_hour=23)
    assert set(newly_unlocked(everything, set())) | set(newly_unlocked(night, set())) == set(Achievement)


def test_next_goals_offer_the_nearest_lowest_badges():
    goals = next_goals(
        Metrics(entries=8, next_steps=1, drifts=0, streak=2, entries_today=1),
        {Achievement.FIRST_ENTRY, Achievement.FIRST_STEP},
    )
    assert [(goal.achievement, goal.remaining) for goal in goals] == [
        (Achievement.ENTRIES_10, 2),
        (Achievement.STREAK_3, 1),
        (Achievement.FULL_DAY, 7),
    ]


def test_a_new_member_is_first_pointed_at_their_first_page():
    goals = next_goals(Metrics(entries=0, next_steps=0, drifts=0, streak=0, entries_today=0), set())
    assert [goal.achievement for goal in goals] == [Achievement.FIRST_ENTRY, Achievement.FIRST_STEP, Achievement.STREAK_3]


def test_a_goal_already_reached_is_not_offered():
    goals = next_goals(Metrics(entries=1, next_steps=0, drifts=0, streak=1, entries_today=1), set())
    assert Achievement.FIRST_ENTRY not in [goal.achievement for goal in goals]


def test_every_badge_has_a_name_an_emoji_and_xp():
    assert set(ACHIEVEMENTS) == set(Achievement)
    for info in ACHIEVEMENTS.values():
        assert info.name and info.emoji and info.description and info.xp > 0


# --- Nudges ---------------------------------------------------------------------------------


def due(settings, **overrides):
    values = {
        "now": NOW,
        "local_hour": 10,
        "last_entry_at": NOW - timedelta(minutes=61),
        "last_nudged_at": None,
        "snoozed_until": None,
        "ignored": 0,
    }
    values.update(overrides)
    return nudge_due(settings, **values)


EVERY_HOUR = NudgeSettings(interval_minutes=60, start_hour=9, end_hour=18)


def test_a_nudge_is_due_an_interval_after_the_last_entry():
    assert due(EVERY_HOUR)
    assert not due(EVERY_HOUR, last_entry_at=NOW - timedelta(minutes=59))


def test_no_nudge_when_off_snoozed_or_outside_their_hours():
    assert not due(NudgeSettings(interval_minutes=None))
    assert not due(EVERY_HOUR, snoozed_until=NOW + timedelta(minutes=5))
    assert due(EVERY_HOUR, snoozed_until=NOW - timedelta(minutes=5))
    assert not due(EVERY_HOUR, local_hour=8)
    assert not due(EVERY_HOUR, local_hour=18)


def test_the_wait_counts_from_the_last_nudge_too():
    assert not due(EVERY_HOUR, last_entry_at=None, last_nudged_at=NOW - timedelta(minutes=30))


def test_ignored_nudges_back_off_up_to_three_times_the_interval():
    long_ago = NOW - timedelta(hours=5)
    assert due(EVERY_HOUR, last_entry_at=long_ago, last_nudged_at=NOW - timedelta(minutes=120), ignored=1)
    assert not due(EVERY_HOUR, last_entry_at=long_ago, last_nudged_at=NOW - timedelta(minutes=119), ignored=1)
    assert due(EVERY_HOUR, last_entry_at=long_ago, last_nudged_at=NOW - timedelta(minutes=180), ignored=9)


def test_nudges_every_15_minutes_back_off_to_30_and_45():
    every_15 = NudgeSettings(interval_minutes=15, start_hour=9, end_hour=18)
    assert due(every_15, last_entry_at=NOW - timedelta(minutes=15))
    assert not due(every_15, last_entry_at=NOW - timedelta(minutes=14))
    long_ago = NOW - timedelta(hours=5)
    for ignored, wait in ((1, 30), (2, 45), (9, 45)):
        assert due(every_15, last_entry_at=long_ago, last_nudged_at=NOW - timedelta(minutes=wait), ignored=ignored)
        assert not due(
            every_15, last_entry_at=long_ago, last_nudged_at=NOW - timedelta(minutes=wait - 1), ignored=ignored
        )


@pytest.mark.parametrize(
    ("start", "end", "hour", "inside"),
    [(9, 18, 9, True), (9, 18, 17, True), (9, 18, 18, False), (20, 2, 23, True), (20, 2, 1, True), (20, 2, 12, False), (0, 0, 3, True)],
)
def test_hours_can_run_past_midnight_or_all_day(start, end, hour, inside):
    assert within_hours(NudgeSettings(60, start, end), hour) is inside


def test_only_offered_settings_are_accepted():
    check_nudge_settings(NudgeSettings(90, 8, 20))
    check_nudge_settings(NudgeSettings(15, 9, 18))  # the shortest
    for wrong in (NudgeSettings(7, 9, 18), NudgeSettings(60, 24, 18), NudgeSettings(60, 9, -1)):
        with pytest.raises(InvalidNudgeSettings):
            check_nudge_settings(wrong)
    assert check_snooze(60) == 60
    with pytest.raises(InvalidNudgeSettings):
        check_snooze(61)


def test_nudge_settings_are_off_by_default():
    assert not NudgeSettings(interval_minutes=None).enabled
