"""The bot's look and voice: colours, emoji, and the small formatting helpers every card shares.

The voice is warm, short and never shaming. ADHD brains get enough of
"you should have"; here a drift is a catch, a gap is a rest, and coming back
is celebrated. Messages that repeat come from pools of variations, so the
reward stays a little surprising (variable rewards keep a habit interesting).
"""

import random
from datetime import date, datetime, timedelta

import discord

from bot.core.domain.entry import EntryKind, Mood
from bot.core.domain.pomodoro import FOCUSES_PER_ROUND, Phase
from bot.core.ports.driving.queries.journaling import TimerView

BRAND = discord.Colour(0x7C5CFF)
GOLD = discord.Colour(0xF5C542)
DANGER = discord.Colour(0xE5484D)

KIND_COLOUR = {
    EntryKind.NOTE: BRAND,
    EntryKind.BREAK: discord.Colour(0x2EC4B6),
    EntryKind.DRIFT: discord.Colour(0xFFB020),
    EntryKind.WRAP: discord.Colour(0x3D5AFE),
    EntryKind.REFLECT: discord.Colour(0xFF6B9D),
    EntryKind.START: discord.Colour(0x4F8CFF),
    EntryKind.END: discord.Colour(0x3BA55D),
}
START_EMOJI = "\N{BLACK RIGHT-POINTING TRIANGLE}"
END_EMOJI = "\N{BLACK SQUARE FOR STOP}"  # the End task button
DONE_EMOJI = "\N{WHITE HEAVY CHECK MARK}"  # a task that ended
KIND_EMOJI = {
    EntryKind.NOTE: "\N{MEMO}",
    EntryKind.BREAK: "\N{HOT BEVERAGE}",
    EntryKind.DRIFT: "\N{CYCLONE}",
    EntryKind.WRAP: "\N{CRESCENT MOON}",
    EntryKind.REFLECT: "\N{MIRROR}",
    EntryKind.START: START_EMOJI,
    EntryKind.END: DONE_EMOJI,
}
KIND_LABEL = {  # what a timeline line says when the entry has no text
    EntryKind.NOTE: "Moment",
    EntryKind.BREAK: "Break",
    EntryKind.DRIFT: "Drifted, and noticed",
    EntryKind.WRAP: "Wrapped up the day",
    EntryKind.REFLECT: "Weekly reflection",
    EntryKind.START: "Started a task",
    EntryKind.END: "Ended a task",
}
MOOD_EMOJI = {
    Mood.DRAINED: "\N{WEARY FACE}",
    Mood.LOW: "\N{CONFUSED FACE}",
    Mood.OKAY: "\N{NEUTRAL FACE}",
    Mood.GOOD: "\N{SLIGHTLY SMILING FACE}",
    Mood.GREAT: "\N{GRINNING FACE WITH STAR EYES}",
}
MOOD_LABEL = {
    Mood.DRAINED: "drained",
    Mood.LOW: "low",
    Mood.OKAY: "okay",
    Mood.GOOD: "good",
    Mood.GREAT: "great",
}

TOMATO_EMOJI = "\N{TOMATO}"
TIMER_COLOUR = {
    Phase.FOCUS: discord.Colour(0xE5533D),  # tomato
    Phase.SHORT_BREAK: KIND_COLOUR[EntryKind.BREAK],
    Phase.LONG_BREAK: KIND_COLOUR[EntryKind.BREAK],
}
PHASE_EMOJI = {
    Phase.FOCUS: TOMATO_EMOJI,
    Phase.SHORT_BREAK: "\N{HOT BEVERAGE}",
    Phase.LONG_BREAK: "\N{PALM TREE}",
}

NEXT_EMOJI = "\N{DIRECT HIT}"
TIME_EMOJI = "\N{STOPWATCH}"
STREAK_EMOJI = "\N{FIRE}"
XP_EMOJI = "\N{SPARKLES}"
PRIVATE_NOTE = "\N{LOCK} Only you can see your journal."

ENCOURAGEMENTS = {
    EntryKind.NOTE: (
        "Tiny notes, big clarity. \N{SPARKLES}",
        "Loop closed. Your brain can let that one go. \N{BRAIN}",
        "You just turned a blur into a timeline. \N{STOPWATCH}",
        "That's the whole method, and you're doing it. \N{PURPLE HEART}",
        "Future you will love this breadcrumb. \N{BREAD}",
        "Clear head, next step, go. \N{ROCKET}",
        "Momentum beats motivation. Keep rolling. \N{ROLLER SKATE}",
        "Small steps add up. \N{BRICK}",
    ),
    EntryKind.BREAK: (
        "Rest is part of the work. \N{HERB}",
        "Go stretch, sip, breathe. I'll keep time. \N{HOURGLASS WITH FLOWING SAND}",
        "Breaks recharge focus. Enjoy it! \N{BATTERY}",
        "Step away, guilt-free. \N{CLOUD}",
    ),
    EntryKind.DRIFT: (
        "Noticing is the skill, and you just did it. \N{FISHING POLE AND FISH}",
        "Zero shame here. Catching it is the win. \N{FLEXED BICEPS}",
        "Drift caught! One more rep for your focus muscle. \N{WEIGHT LIFTER}",
        "Every catch makes the next one easier. \N{BRAIN}",
    ),
    EntryKind.WRAP: (
        "Day closed. Tomorrow's first step is waiting for you. \N{CRESCENT MOON}",
        "You showed up today. That counts. \N{PURPLE HEART}",
        "Loops closed, brain unloaded. Rest well. \N{SLEEPING FACE}",
    ),
    EntryKind.REFLECT: (
        "Looking back is how you move forward. \N{MIRROR}",
        "Patterns spotted = superpowers unlocked. \N{SUPERHERO}",
        "A week of breadcrumbs, a minute of wisdom. \N{CHART WITH UPWARDS TREND}",
    ),
    EntryKind.START: (
        "Starting is the hardest part, and you just did it. \N{SEEDLING}",
        "Named it, started it. That's momentum. \N{DIRECT HIT}",
        "One task, one tiny step. You've got this. \N{PURPLE HEART}",
        "Off you go! I'll be here between tasks. \N{ROCKET}",
    ),
    EntryKind.END: (
        "Done is a gift to future you. \N{WRAPPED PRESENT}",
        "Loop closed. Your brain can let that one go. \N{BRAIN}",
        "Finished! Take a breath before the next one. \N{WIND BLOWING FACE}",
        "Another one in the books. \N{BOOKS}",
    ),
}

FOCUS_TIPS = (
    "One thing at a time. I'll ping you when it's over. \N{TOMATO}",
    "Phone face down? Tabs closed? You've got this. \N{FLEXED BICEPS}",
    "Drifted? Tap I drifted and come right back: catching it is the skill. \N{CYCLONE}",
    "A thought popped up? Log it as a moment and let it go. \N{MEMO}",
    "Only the next tiny step matters right now. \N{DIRECT HIT}",
)
BREAK_TIPS = (
    "Stand up, stretch, sip some water. Screens can wait. \N{HERB}",
    "Look at something far away for a bit. Your eyes say thanks. \N{EYES}",
    "Move a little: a walk to the window counts. \N{FOOTPRINTS}",
    "Rest is part of the work. I'll tell you when it's over. \N{HOURGLASS WITH FLOWING SAND}",
)

# What the drift form offers for "What pulled you away?": common pulls, screens first, then the
# room around them, then their own state. A pick is saved as the drift's words, so renaming one
# never changes old entries.
DISTRACTIONS = (
    ("\N{MOBILE PHONE}", "Phone"),
    ("\N{SPEECH BALLOON}", "Messages or chat"),
    ("\N{E-MAIL SYMBOL}", "Email"),
    ("\N{GLOBE WITH MERIDIANS}", "Social media"),
    ("\N{TELEVISION}", "Videos or TV"),
    ("\N{NEWSPAPER}", "News"),
    ("\N{VIDEO GAME}", "Games"),
    ("\N{SHOPPING TROLLEY}", "Online shopping"),
    ("\N{RABBIT}", "A rabbit hole online"),
    ("\N{TWISTED RIGHTWARDS ARROWS}", "Another task"),
    ("\N{WAVING HAND SIGN}", "Someone interrupted me"),
    ("\N{SPEAKER WITH THREE SOUND WAVES}", "Noise around me"),
    ("\N{THOUGHT BALLOON}", "A stray thought or worry"),
    ("\N{COOKIE}", "Hungry or thirsty"),
    ("\N{SLEEPING FACE}", "Tired or low energy"),
    ("\N{PERSEVERING FACE}", "Stuck or overwhelmed"),
)

_rng = random.Random()


def pick(options: tuple[str, ...]) -> str:
    """One of the variations, at random."""
    return _rng.choice(options)


def ts(moment: datetime, style: str = "t") -> str:
    """A Discord timestamp: each viewer sees it in their own clock (t: 9:41 AM, R: 5 minutes ago, F: full)."""
    return f"<t:{int(moment.timestamp())}:{style}>"


def duration(span: timedelta) -> str:
    """A length of time as people say it: "under a minute", "42 min", "1h 05m", "3 days"."""
    minutes = round(span.total_seconds() / 60)
    if minutes < 1:
        return "under a minute"
    if minutes < 60:
        return f"{minutes} min"
    hours, minutes = divmod(minutes, 60)
    if hours >= 48:
        return f"{hours // 24} days"
    return f"{hours}h" if minutes == 0 else f"{hours}h {minutes:02d}m"


def bar(fraction: float, width: int = 10) -> str:
    """A progress bar such as ▰▰▰▱▱▱▱▱▱▱."""
    filled = max(0, min(width, round(fraction * width)))
    return "\N{BLACK PARALLELOGRAM}" * filled + "\N{WHITE PARALLELOGRAM}" * (width - filled)


def hour_label(hour: int) -> str:
    """0 -> "12 AM", 9 -> "9 AM", 13 -> "1 PM"."""
    suffix = "AM" if hour < 12 else "PM"
    return f"{hour % 12 or 12} {suffix}"


def clock_label(moment: datetime) -> str:
    """A wall-clock time such as "9:05 PM", for a time already in the member's timezone."""
    return f"{moment.hour % 12 or 12}:{moment.minute:02d} {'AM' if moment.hour < 12 else 'PM'}"


def day_label(day: date, today: date) -> str:
    """ "Today", "Yesterday", or a date such as "Friday, December 18"."""
    if day == today:
        return "Today"
    if day == today - timedelta(days=1):
        return "Yesterday"
    return long_date(day)


def long_date(day: date) -> str:
    return f"{day:%A}, {day:%B} {day.day}"


def plural(count: int, word: str, words: str | None = None) -> str:
    """ "1 moment", "3 moments"; words for an irregular plural."""
    return f"{count} {word if count == 1 else words or word + 's'}"


def snippet(text: str, limit: int) -> str:
    """The text on one line, cut to the limit with an ellipsis."""
    line = " ".join(text.split())
    return line if len(line) <= limit else line[: limit - 1].rstrip() + "\N{HORIZONTAL ELLIPSIS}"


def quote(text: str, limit: int = 700) -> str:
    """The text as a Discord block quote, cut to the limit."""
    cut = text if len(text) <= limit else text[: limit - 1].rstrip() + "\N{HORIZONTAL ELLIPSIS}"
    return "\n".join(f"> {line}" if line else ">" for line in cut.splitlines())


def phase_name(phase: Phase, round: int) -> str:
    """ "Focus 2 of 4", "Short break", "Long break"."""
    match phase:
        case Phase.FOCUS:
            return f"Focus {round} of {FOCUSES_PER_ROUND}"
        case Phase.SHORT_BREAK:
            return "Short break"
        case Phase.LONG_BREAK:
            return "Long break"


def tomatoes(done: int, *, growing: bool = False) -> str:
    """The round so far, such as 🍅🌱⚪⚪: a tomato per focus done, a seedling for the one under way."""
    done = max(0, min(done, FOCUSES_PER_ROUND))
    marks = [TOMATO_EMOJI] * done
    if growing and done < FOCUSES_PER_ROUND:
        marks.append("\N{SEEDLING}")
    marks += ["\N{MEDIUM WHITE CIRCLE}"] * (FOCUSES_PER_ROUND - len(marks))
    return "".join(marks)


def timer_line(timer: TimerView) -> str:
    """A running timer in a line, such as "🍅 **Focus 2 of 4** · ends 10:25 (in 14 minutes)"; Discord counts down."""
    return (
        f"{PHASE_EMOJI[timer.phase]} **{phase_name(timer.phase, timer.round)}** \N{MIDDLE DOT} "
        f"ends {ts(timer.ends_at)} ({ts(timer.ends_at, 'R')})"
    )
