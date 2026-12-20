"""What the Discord UI draws: within Discord's limits, kind in its words, and with buttons that survive a restart."""

import asyncio
import re
from datetime import UTC, date, datetime, timedelta
from types import SimpleNamespace

import discord
import pytest
from discord import app_commands

from bot.adapters.driving.discord.client import COMMANDS, DYNAMIC_ITEMS
from bot.adapters.driving.discord.ui import theme
from bot.adapters.driving.discord.ui.channel_card import ChannelCards, is_card
from bot.adapters.driving.discord.ui.hints import LogHints
from bot.adapters.driving.discord.ui.home import card_embed, card_view, home_embed, home_view
from bot.adapters.driving.discord.ui.journal import (
    LogModal,
    WrapModal,
    day_embed,
    day_view,
    fit_lines,
    form_wording,
    receipt_embed,
    receipt_view,
    time_line,
)
from bot.adapters.driving.discord.ui.messages import explain
from bot.adapters.driving.discord.ui.nudges import nudge_view
from bot.adapters.driving.discord.ui.review import ReflectModal, progress_embed, progress_view, week_embed, week_view
from bot.adapters.driving.discord.ui.settings import (
    NudgeModal,
    Show,
    TimezoneModal,
    erase_view,
    export_markdown,
    settings_embed,
    settings_view,
)
from bot.core.domain import errors
from bot.core.domain.achievements import Achievement, Goal
from bot.core.domain.entry import NEXT_STEP_MAX_LENGTH, TEXT_MAX_LENGTH, EntryKind, Mood
from bot.core.domain.nudges import NUDGES_OFF, NudgeSettings
from bot.core.domain.rewards import Bonus, level_for
from bot.core.domain.streaks import Streak
from bot.core.ports.driving.queries.journaling import DayView, EntryReceipt, EntryView, LogPrompt, Progress
from bot.core.ports.driving.queries.review import DaySummary, JournalExport, ProgressCard, UnlockedAchievement, WeekView
from bot.core.ports.driving.queries.settings import SettingsView
from tests.discord_fakes import FakeClient, FakeInteraction, FakeTextChannel

NOW = datetime(2026, 12, 19, 9, 0, tzinfo=UTC)
TODAY = NOW.date()
LONGEST = "W" * TEXT_MAX_LENGTH
LONGEST_STEP = "S" * NEXT_STEP_MAX_LENGTH


def entry(entry_id=1, *, kind=EntryKind.NOTE, text=LONGEST, next_step=LONGEST_STEP, mood=Mood.GREAT, at=NOW, offset=0):
    return EntryView(
        entry_id=entry_id,
        channel_id=10,
        kind=kind,
        text=text,
        next_step=next_step,
        mood=mood,
        logged_at=at,
        local_day=(at + timedelta(minutes=offset)).date(),
        utc_offset_minutes=offset,
        xp=999_999,
        bonuses=tuple(Bonus),
    )


def progress(xp=123_456, streak=Streak(current=99, best=120, logged_today=True, at_risk=False)):
    return Progress(total_xp=xp, level=level_for(xp), streak=streak, entries_today=999)


def check_limits(embed: discord.Embed) -> None:
    """Discord refuses a message whose embed breaks these limits."""
    assert len(embed) <= 6000
    assert len(embed.title or "") <= 256
    assert len(embed.description or "") <= 4096
    assert len(embed.fields) <= 25
    for field in embed.fields:
        assert 0 < len(field.name) <= 256
        assert 0 < len(field.value) <= 1024
    assert len(embed.footer.text or "") <= 2048


def check_view(view: discord.ui.View) -> None:
    """Every button has a custom ID that a registered DynamicItem reads back after a restart."""
    rows: dict[int, int] = {}
    for item in view.children:
        assert len(item.custom_id) <= 100
        assert any(re.fullmatch(dynamic.__discord_ui_compiled_template__, item.custom_id) for dynamic in DYNAMIC_ITEMS), item.custom_id
        rows[item.row or 0] = rows.get(item.row or 0, 0) + 1
    assert all(count <= 5 for count in rows.values())
    assert len({item.custom_id for item in view.children}) == len(view.children)


def check_modal(modal: discord.ui.Modal) -> None:
    assert len(modal.title) <= 45
    assert len(modal.children) <= 5
    for label in modal.children:
        assert len(label.text) <= 45
        assert len(label.description or "") <= 100
        component = label.component
        if isinstance(component, discord.ui.TextInput):
            assert len(component.placeholder or "") <= 100
        else:
            assert 1 <= len(component.options) <= 25
            assert all(len(option.label) <= 100 for option in component.options)


def run(make):
    """Views and modals need a running event loop to be built."""

    async def build():
        return make()

    return asyncio.run(build())


# --- Words ------------------------------------------------------------------------------------


def all_subclasses(cls):
    for sub in cls.__subclasses__():
        yield sub
        yield from all_subclasses(sub)


@pytest.mark.parametrize("error_type", list(all_subclasses(errors.DomainError)))
def test_every_refusal_is_explained_in_its_own_words(error_type):
    error = error_type("Narnia") if error_type is errors.UnknownTimezone else error_type()
    assert explain(error) != explain(errors.DomainError())


@pytest.mark.parametrize(
    ("previous", "expected"),
    [
        (None, "Your very first entry"),
        (entry(kind=EntryKind.BREAK, at=NOW - timedelta(minutes=18)), "Your break lasted **18 min**"),
        (entry(kind=EntryKind.DRIFT, at=NOW - timedelta(minutes=7)), "Back on track after **7 min**"),
        (entry(at=NOW - timedelta(minutes=42)), "**42 min** since your last entry"),
        (entry(at=NOW - timedelta(days=1)), "First entry of the day"),
        (entry(at=NOW - timedelta(days=4)), "It's been 4 days"),
    ],
)
def test_the_receipt_makes_time_visible(previous, expected):
    assert expected in time_line(entry(), previous)


@pytest.mark.parametrize(
    ("prompt", "title"),
    [
        (LogPrompt(last=None, first_today=True, since_last=None), "First check-in today"),
        (LogPrompt(last=entry(kind=EntryKind.BREAK), first_today=False, since_last=timedelta(minutes=12)), "Welcome back from your break"),
        (LogPrompt(last=entry(kind=EntryKind.DRIFT), first_today=False, since_last=timedelta(minutes=3)), "Back on track"),
        (LogPrompt(last=entry(), first_today=False, since_last=timedelta(minutes=30)), "Log a moment"),
    ],
)
def test_the_form_picks_up_where_they_left_off(prompt, title):
    form_title, description, placeholder = form_wording(prompt)
    assert title in form_title
    assert len(description) <= 100 and len(placeholder) <= 100
    if prompt.last is not None:
        assert placeholder.startswith("You planned: SSS")


@pytest.mark.parametrize(
    ("span", "text"),
    [
        (timedelta(seconds=20), "under a minute"),
        (timedelta(minutes=1), "1 min"),
        (timedelta(minutes=60), "1h"),
        (timedelta(minutes=65), "1h 05m"),
        (timedelta(hours=26), "26h"),
        (timedelta(days=3, hours=5), "3 days"),
    ],
)
def test_durations_read_naturally(span, text):
    assert theme.duration(span) == text


# --- Within Discord's limits ------------------------------------------------------------------


def test_many_badges_at_once_are_named_rather_than_described():
    receipt = EntryReceipt(entry(), None, tuple(Achievement), progress(), False, False, True)
    badges = receipt_embed(receipt).fields[0]
    assert badges.name == "\N{TROPHY} Badge unlocked!"
    assert "**First Page**" in badges.value and "Log your very first moment" not in badges.value


def test_the_biggest_receipt_fits():
    receipt = EntryReceipt(
        entry=entry(),
        previous=entry(at=NOW - timedelta(minutes=5)),
        unlocked=tuple(Achievement),
        progress=progress(),
        level_up=True,
        first_ever=True,
        timezone_set=False,
    )
    check_limits(receipt_embed(receipt))
    check_view(run(lambda: receipt_view(receipt)))


@pytest.mark.parametrize("kind", list(EntryKind))
def test_every_kind_of_receipt_fits(kind):
    text = None if not kind.needs_text else "Done"
    receipt = EntryReceipt(entry(kind=kind, text=text, next_step=None, mood=None), None, (), progress(0, Streak(0, 0, False, False)), False, False, True)
    check_limits(receipt_embed(receipt))
    view = run(lambda: receipt_view(receipt))
    check_view(view)
    assert ("journal:share:1" in [item.custom_id for item in view.children]) == (text is not None)


def test_a_huge_day_fits_and_keeps_the_newest_entries():
    entries = tuple(entry(n, at=NOW + timedelta(minutes=n)) for n in range(1, 301))
    view = DayView(day=TODAY, today=TODAY, entries=entries, progress=progress())
    embed = day_embed(view)
    check_limits(embed)
    assert "earlier lines" in embed.description
    assert theme.ts(entries[-1].logged_at) in embed.description
    check_view(run(lambda: day_view(view)))


def test_fit_lines_keeps_everything_that_fits():
    assert fit_lines(["a", "b"]) == ["a", "b"]


def test_the_day_view_cannot_go_past_today():
    view = run(lambda: day_view(DayView(day=TODAY, today=TODAY, entries=(), progress=progress())))
    back, forward = view.children[:2]
    assert (back.item.disabled, forward.item.disabled) == (False, True)
    past = run(lambda: day_view(DayView(day=TODAY - timedelta(days=3), today=TODAY, entries=(), progress=progress())))
    assert "journal:log:wrap" not in [item.custom_id for item in past.children]


def test_the_fullest_progress_card_fits():
    card = ProgressCard(
        progress=progress(),
        unlocked=tuple(UnlockedAchievement(a, NOW) for a in Achievement),
        goals=(Goal(Achievement.ENTRIES_500, 499, 500),),
        entries=99_999,
        next_steps=99_999,
        drifts=99_999,
        active_days=9_999,
        first_day=date(2020, 1, 1),
    )
    check_limits(progress_embed(card))
    check_view(run(progress_view))


def test_a_new_members_progress_card_invites_the_first_entry():
    card = ProgressCard(progress(0, Streak(0, 0, False, False)), (), (Goal(Achievement.FIRST_ENTRY, 0, 1),), 0, 0, 0, 0, None)
    embed = progress_embed(card)
    check_limits(embed)
    assert "None yet" in embed.fields[-1].value


def test_the_busiest_week_fits():
    days = tuple(DaySummary(TODAY - timedelta(days=6 - n), 999, 99, 99, 4.5) for n in range(7))
    week = WeekView(days, 6993, 999, 693, 693, 23, 600, progress())
    check_limits(week_embed(week))
    check_view(run(week_view))


def test_settings_cards_fit():
    for settings in (
        SettingsView(None, NOW, NUDGES_OFF, None, None),
        SettingsView("America/Argentina/ComodRivadavia", NOW, NudgeSettings(180, 22, 2), 1234567890123456789, NOW),
    ):
        check_limits(settings_embed(settings))
        check_view(run(lambda: settings_view(settings)))
    check_view(run(erase_view))


def test_the_card_the_home_and_nudges_fit():
    check_limits(card_embed())
    check_view(run(card_view))
    interaction = FakeInteraction(FakeClient(), 1)
    check_limits(home_embed(interaction))
    check_view(run(home_view))
    check_view(run(lambda: nudge_view(1234567890123456789)))


def test_every_form_fits():
    settings = SettingsView("UTC", NOW, NudgeSettings(60), 1, None)
    for make in (
        lambda: LogModal(1, LogPrompt(last=entry(), first_today=False, since_last=timedelta(minutes=5))),
        lambda: WrapModal(1),
        lambda: ReflectModal(1),
        lambda: TimezoneModal(Show.EDIT, "Asia/Kolkata"),
        lambda: NudgeModal(Show.EDIT, settings),
    ):
        check_modal(run(make))


# --- Commands and buttons ---------------------------------------------------------------------


def test_the_commands_have_unique_names_and_fit_discord():
    tree = app_commands.CommandTree(discord.Client(intents=discord.Intents.none()))
    names = [command.name for command in COMMANDS]
    assert len(names) == len(set(names))
    for command in COMMANDS:
        payload = command.to_dict(tree)
        assert 1 <= len(payload["description"]) <= 100
        for option in payload.get("options", []):
            assert len(option["description"]) <= 100


# --- Export -----------------------------------------------------------------------------------


def test_the_export_is_readable_markdown_on_the_members_clock():
    export = JournalExport(
        timezone="Asia/Kolkata",
        entries=(
            entry(1, text="Wrote the intro\nand the outline", next_step="email Sam", mood=Mood.GOOD, offset=330),
            entry(2, kind=EntryKind.BREAK, text=None, next_step=None, mood=None, at=NOW + timedelta(minutes=40), offset=330),
            entry(3, text="Next day", next_step=None, mood=None, at=NOW + timedelta(days=1), offset=330),
        ),
    )
    text = export_markdown(export, TODAY)
    assert text.startswith("# My interstitial journal\n")
    assert "Timezone: Asia/Kolkata" in text
    assert "## Saturday, December 19, 2026" in text
    assert "- **14:30** \N{MEMO} Wrote the intro\n  and the outline\n  - \N{DIRECT HIT} Next: email Sam" in text
    assert "- **15:10** \N{HOT BEVERAGE} Break" in text
    assert "## Sunday, December 20, 2026" in text


# --- The channel card and the privacy hint ----------------------------------------------------


class Message(SimpleNamespace):
    async def delete(self):
        self.channel.deleted.append(self.id)

    async def edit(self, **kwargs):
        self.channel.edited.append(self.id)


class CardChannel(FakeTextChannel):
    """A journal channel with history, for the channel card."""

    def __init__(self, history=(), **kwargs):
        super().__init__(**kwargs)
        self.guild.me = SimpleNamespace(id=777)
        self.messages = list(history)  # newest first
        self.deleted = []
        self.edited = []
        for message in self.messages:
            message.channel = self

    def history(self, limit):
        async def newest_first():
            for message in self.messages[:limit]:
                yield message

        return newest_first()


def card_message(message_id, *, current=True):
    components = [SimpleNamespace(children=[SimpleNamespace(custom_id="journal:log:note")])]
    embed = card_embed() if current else discord.Embed(title="old card")
    return Message(id=message_id, author=SimpleNamespace(id=777), components=components, embeds=[embed])


def member_message(message_id):
    return Message(id=message_id, author=SimpleNamespace(id=5), components=[], embeds=[])


def test_the_card_is_recognised_by_its_log_button():
    assert is_card(card_message(1), bot_id=777)
    assert not is_card(card_message(1), bot_id=778)
    assert not is_card(member_message(2), bot_id=777)


def test_a_card_that_is_newest_stays():
    channel = CardChannel([card_message(3), member_message(2)])
    asyncio.run(ChannelCards().refresh(channel))
    assert (channel.sent, channel.deleted, channel.edited) == ([], [], [])


def test_a_card_below_messages_moves_to_the_bottom():
    channel = CardChannel([member_message(4), card_message(3), member_message(2)])
    asyncio.run(ChannelCards().refresh(channel))
    [post] = channel.sent
    assert post.embed.title == card_embed().title
    assert channel.deleted == [3]


def test_an_old_card_text_is_updated_in_place():
    channel = CardChannel([card_message(3, current=False)])
    asyncio.run(ChannelCards().refresh(channel))
    assert (channel.sent, channel.edited) == ([], [3])


def test_no_card_without_the_permissions():
    channel = CardChannel([], granted=("view_channel",))
    asyncio.run(ChannelCards().refresh(channel))
    assert channel.sent == []


def hint_message(channel, author_id=5, *, bot=False):
    replies = []

    async def reply(**kwargs):
        replies.append(kwargs)

    message = SimpleNamespace(
        channel=channel,
        author=SimpleNamespace(id=author_id, bot=bot),
        webhook_id=None,
        type=discord.MessageType.default,
        reply=reply,
    )
    return message, replies


def test_members_who_write_in_the_channel_get_the_privacy_hint_once_a_day():
    hints = LogHints()
    channel = CardChannel()
    first, first_replies = hint_message(channel)
    again, again_replies = hint_message(channel)
    asyncio.run(hints.offer(first))
    asyncio.run(hints.offer(again))
    assert len(first_replies) == 1 and again_replies == []
    assert first_replies[0]["mention_author"] is False
    assert "private" in first_replies[0]["embed"].description


def test_bots_get_no_hint():
    channel = CardChannel()
    message, replies = hint_message(channel, bot=True)
    asyncio.run(LogHints().offer(message))
    assert replies == []


# --- Why a journal channel can't be used (logged when the bot connects) -------------------------


from bot.adapters.driving.discord.client import unusable_channel  # noqa: E402

SERVERS = [SimpleNamespace(id=1, name="Focus Club"), SimpleNamespace(id=2, name="Study Hall")]


def test_a_channel_of_another_kind_is_named_with_its_kind():
    voice = SimpleNamespace(type=discord.ChannelType.voice, name="cowork", guild=SERVERS[0])
    message = unusable_channel(42, voice, SERVERS)
    assert "is not a text channel: it is the voice channel 'cowork' in 'Focus Club'" in message


def test_a_server_id_is_recognised():
    message = unusable_channel(2, None, SERVERS)
    assert "is the ID of the server 'Study Hall', not of a channel" in message


def test_a_bot_in_no_server_is_told_to_invite_it():
    assert "the bot is in no server" in unusable_channel(42, None, [])


def test_an_unknown_id_lists_the_servers_the_bot_is_in():
    message = unusable_channel(42, None, SERVERS)
    assert "is not a channel the bot can see" in message
    assert "The bot is in: 'Focus Club', 'Study Hall'." in message
