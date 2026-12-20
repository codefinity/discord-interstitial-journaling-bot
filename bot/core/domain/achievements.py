"""Achievements (badges): surprise rewards for milestones, each worth bonus XP.

They reward the habits interstitial journaling builds: showing up, naming the
next tiny step, catching drifts, closing the day, reflecting on the week, and
coming back after time away. None of them rewards long entries or punishes a
gap. A badge is unlocked once, by the entry that reached it, and kept forever.
"""

from dataclasses import dataclass
from enum import StrEnum

from bot.core.domain.entry import EntryKind


class Achievement(StrEnum):
    FIRST_ENTRY = "first_entry"
    FIRST_STEP = "first_step"
    FIRST_WRAP = "first_wrap"
    FIRST_REFLECT = "first_reflect"
    ENTRIES_10 = "entries_10"
    ENTRIES_50 = "entries_50"
    ENTRIES_100 = "entries_100"
    ENTRIES_500 = "entries_500"
    STEPS_25 = "steps_25"
    STREAK_3 = "streak_3"
    STREAK_7 = "streak_7"
    STREAK_30 = "streak_30"
    STREAK_100 = "streak_100"
    FULL_DAY = "full_day"
    FULL_CIRCLE = "full_circle"
    EARLY_BIRD = "early_bird"
    NIGHT_OWL = "night_owl"
    DRIFT_CATCHER = "drift_catcher"
    COMEBACK = "comeback"


class Metric(StrEnum):
    """A count a member works up, for the badges that are reached by counting."""

    ENTRIES = "entries"
    NEXT_STEPS = "next_steps"
    DRIFTS = "drifts"
    STREAK = "streak"
    ENTRIES_TODAY = "entries_today"


@dataclass(frozen=True)
class AchievementInfo:
    emoji: str
    name: str
    description: str
    xp: int
    goal: tuple[Metric, int] | None = None
    """For a badge reached by counting: what is counted, and how far. Shown as "3 more to go"."""


ACHIEVEMENTS: dict[Achievement, AchievementInfo] = {
    Achievement.FIRST_ENTRY: AchievementInfo(
        "\N{MEMO}", "First Page", "Log your very first moment.", 25, (Metric.ENTRIES, 1)
    ),
    Achievement.FIRST_STEP: AchievementInfo(
        "\N{FOOTPRINTS}", "First Step", "Write down a tiny next step.", 25, (Metric.NEXT_STEPS, 1)
    ),
    Achievement.FIRST_WRAP: AchievementInfo(
        "\N{CRESCENT MOON}", "Day Closer", "Wrap up a day with a closing note.", 25
    ),
    Achievement.FIRST_REFLECT: AchievementInfo(
        "\N{MIRROR}", "Mirror, Mirror", "Do your first weekly reflection.", 40
    ),
    Achievement.ENTRIES_10: AchievementInfo(
        "\N{KEYCAP TEN}", "Getting the Hang", "Log 10 moments.", 30, (Metric.ENTRIES, 10)
    ),
    Achievement.ENTRIES_50: AchievementInfo(
        "\N{BRICK}", "Habit Builder", "Log 50 moments.", 60, (Metric.ENTRIES, 50)
    ),
    Achievement.ENTRIES_100: AchievementInfo(
        "\N{HUNDRED POINTS SYMBOL}", "Centurion", "Log 100 moments.", 100, (Metric.ENTRIES, 100)
    ),
    Achievement.ENTRIES_500: AchievementInfo(
        "\N{BOOKS}", "Chronicler", "Log 500 moments.", 250, (Metric.ENTRIES, 500)
    ),
    Achievement.STEPS_25: AchievementInfo(
        "\N{COMPASS}", "Step Master", "Write 25 next steps.", 50, (Metric.NEXT_STEPS, 25)
    ),
    Achievement.STREAK_3: AchievementInfo(
        "\N{FIRE}", "Warming Up", "Reach a 3-day streak.", 30, (Metric.STREAK, 3)
    ),
    Achievement.STREAK_7: AchievementInfo(
        "\N{SPIRAL CALENDAR PAD}", "One Week Wonder", "Reach a 7-day streak.", 60, (Metric.STREAK, 7)
    ),
    Achievement.STREAK_30: AchievementInfo(
        "\N{ROCKET}", "Monthly Momentum", "Reach a 30-day streak.", 150, (Metric.STREAK, 30)
    ),
    Achievement.STREAK_100: AchievementInfo(
        "\N{GEM STONE}", "Unstoppable", "Reach a 100-day streak.", 400, (Metric.STREAK, 100)
    ),
    Achievement.FULL_DAY: AchievementInfo(
        "\N{RAINBOW}", "Full Spectrum", "Log 8 moments in one day.", 40, (Metric.ENTRIES_TODAY, 8)
    ),
    Achievement.FULL_CIRCLE: AchievementInfo(
        "\N{CLOCKWISE RIGHTWARDS AND LEFTWARDS OPEN CIRCLE ARROWS}",
        "Full Circle",
        "Wrap up a day with 4 or more moments logged.",
        40,
    ),
    Achievement.EARLY_BIRD: AchievementInfo("\N{BIRD}", "Early Bird", "Log a moment before 7 AM.", 25),
    Achievement.NIGHT_OWL: AchievementInfo("\N{OWL}", "Night Owl", "Log a moment after 11 PM.", 25),
    Achievement.DRIFT_CATCHER: AchievementInfo(
        "\N{FISHING POLE AND FISH}",
        "Drift Catcher",
        "Notice 10 drifts. Catching them is the skill!",
        50,
        (Metric.DRIFTS, 10),
    ),
    Achievement.COMEBACK: AchievementInfo(
        "\N{SUNRISE}", "Comeback Kid", "Come back after 3 or more days away.", 40
    ),
}

EARLY_BIRD_HOURS = range(4, 7)  # 4:00 to 6:59
NIGHT_OWL_HOURS = (23, 0, 1, 2, 3)
COMEBACK_DAYS = 3
FULL_CIRCLE_ENTRIES = 4


@dataclass(frozen=True)
class Metrics:
    """What a member has done so far, for the badges reached by counting."""

    entries: int
    next_steps: int
    drifts: int
    streak: int
    entries_today: int

    def value(self, metric: Metric) -> int:
        return getattr(self, metric.value)


@dataclass(frozen=True)
class JournalActivity:
    """A member's journal just after a new entry, and that entry, to decide which badges it unlocks."""

    metrics: Metrics
    wraps: int
    reflections: int
    kind: EntryKind
    """The new entry's kind."""
    local_hour: int
    """The hour on the member's clock when they logged the new entry."""
    days_away: int | None
    """Days between the member's entry before this one and this one, or None if this is their first."""


def newly_unlocked(activity: JournalActivity, already: set[Achievement]) -> list[Achievement]:
    """The badges this entry unlocks: those it reaches that the member doesn't have yet, in the listed order."""
    metrics = activity.metrics
    reached = {
        Achievement.FIRST_ENTRY: metrics.entries >= 1,
        Achievement.FIRST_STEP: metrics.next_steps >= 1,
        Achievement.FIRST_WRAP: activity.wraps >= 1,
        Achievement.FIRST_REFLECT: activity.reflections >= 1,
        Achievement.FULL_CIRCLE: (
            activity.kind is EntryKind.WRAP and metrics.entries_today >= FULL_CIRCLE_ENTRIES
        ),
        Achievement.EARLY_BIRD: activity.local_hour in EARLY_BIRD_HOURS,
        Achievement.NIGHT_OWL: activity.local_hour in NIGHT_OWL_HOURS,
        Achievement.COMEBACK: activity.days_away is not None and activity.days_away >= COMEBACK_DAYS,
    }
    for achievement, info in ACHIEVEMENTS.items():
        if info.goal is not None:
            metric, target = info.goal
            reached[achievement] = metrics.value(metric) >= target
    return [
        achievement
        for achievement in ACHIEVEMENTS
        if reached.get(achievement, False) and achievement not in already
    ]


@dataclass(frozen=True)
class Goal:
    """A badge a member is working towards, and how far they are."""

    achievement: Achievement
    progress: int
    target: int

    @property
    def remaining(self) -> int:
        return self.target - self.progress


def next_goals(metrics: Metrics, unlocked: set[Achievement], *, limit: int = 3) -> list[Goal]:
    """The counted badges the member is closest to, nearest first: the "almost there" that pulls them back.

    Only the lowest locked badge of each metric is offered (10 entries before 50).
    """
    goals: dict[Metric, Goal] = {}
    for achievement, info in ACHIEVEMENTS.items():
        if info.goal is None or achievement in unlocked:
            continue
        metric, target = info.goal
        current = goals.get(metric)
        if current is None or target < current.target:
            goals[metric] = Goal(achievement, min(metrics.value(metric), target), target)
    ahead = [goal for goal in goals.values() if goal.remaining > 0]  # Reached ones unlock with the next entry.
    ordered = sorted(ahead, key=lambda goal: (goal.remaining / goal.target, goal.remaining))
    return ordered[:limit]
