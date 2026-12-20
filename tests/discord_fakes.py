"""Fake discord.py objects, for testing the Discord UI's flows without a connection to Discord."""

import asyncio
from types import SimpleNamespace

import discord

from bot.adapters.driving.discord.ui.pomodoro import TimerCards
from main import build_use_cases
from tests.fakes import CHANNEL_ID, GUILD_ID, JOURNAL_CHANNEL_IDS, MEMBER_ID

CAN_POST = ("view_channel", "send_messages", "embed_links", "read_message_history")


def fake_guild(guild_id: int = GUILD_ID, name: str = "Focus Club") -> SimpleNamespace:
    return SimpleNamespace(id=guild_id, name=name, default_role=object(), me=object())


class FakeTextChannel(discord.TextChannel):
    """Passes isinstance(channel, discord.TextChannel), and records what the bot sends there."""

    def __init__(  # without super().__init__, which needs Discord's data
        self,
        channel_id: int = CHANNEL_ID,
        *,
        name: str = "journal",
        guild: SimpleNamespace | None = None,
        granted: tuple[str, ...] = CAN_POST,
    ) -> None:
        self.id = channel_id
        self.name = name
        self.guild = guild if guild is not None else fake_guild()
        self.granted = granted
        self.sent: list[SimpleNamespace] = []
        self.fail_with: Exception | None = None

    def permissions_for(self, obj):
        return discord.Permissions(**dict.fromkeys(self.granted, True))

    async def send(self, content=None, **kwargs):
        if self.fail_with is not None:
            raise self.fail_with
        self.sent.append(SimpleNamespace(content=content, **kwargs))


class FakeChannelCards:
    def __init__(self) -> None:
        self.arrived: list[int] = []

    def message_arrived(self, channel) -> None:
        self.arrived.append(channel.id)


class FakeClient:
    """The parts of JournalClient that the UI uses."""

    def __init__(self, channels=(), *, journal_channel_ids=JOURNAL_CHANNEL_IDS) -> None:
        self.channels = {channel.id: channel for channel in channels}
        self.journal_channel_ids = journal_channel_ids
        self.channel_cards = FakeChannelCards()
        self.timer_cards = TimerCards()
        self.command_mentions: dict[str, str] = {}
        self.use_cases = None

    def get_channel(self, channel_id):
        return self.channels.get(channel_id)


def connect(platform, store, clock, *channels) -> FakeClient:
    """A client with the real use cases, as main.py wires them, over the fake driven ports."""
    client = FakeClient(channels)
    client.use_cases = build_use_cases(
        platform=platform,
        entries=store,
        profiles=store,
        achievements=store,
        tasks=store,
        pomodoros=store,
        reader=store,
        clock=clock,
        journal_channel_ids=JOURNAL_CHANNEL_IDS,
    )
    return client


class FakeResponse:
    def __init__(self) -> None:
        self.deferred: dict | None = None
        self.sent: list[tuple[str | None, dict]] = []
        self.modal: discord.ui.Modal | None = None
        self.edited: dict | None = None

    def is_done(self) -> bool:
        return any([self.deferred is not None, self.sent, self.modal is not None, self.edited is not None])

    async def edit_message(self, **kwargs):
        assert not self.is_done(), "an interaction is answered once"
        self.edited = kwargs

    async def defer(self, **kwargs):
        assert not self.is_done(), "an interaction is answered once"
        self.deferred = kwargs

    async def send_message(self, content=None, **kwargs):
        assert not self.is_done(), "an interaction is answered once"
        self.sent.append((content, kwargs))

    async def send_modal(self, modal):
        assert not self.is_done(), "an interaction is answered once"
        self.modal = modal


class FakeFollowup:
    def __init__(self) -> None:
        self.sent: list[tuple[str | None, dict]] = []
        self.messages: list[FakeSentMessage] = []

    async def send(self, content=None, wait=False, **kwargs):
        self.sent.append((content, kwargs))
        if wait:
            message = FakeSentMessage()
            self.messages.append(message)
            return message
        return None


class FakeSentMessage:
    """A private message the bot sent and kept, to edit it later (a timer card)."""

    def __init__(self) -> None:
        self.edits: list[dict] = []
        self.fail_with: Exception | None = None

    async def edit(self, **kwargs):
        if self.fail_with is not None:
            raise self.fail_with
        self.edits.append(kwargs)


class FakeMessage:
    """A message of the bot's, as an interaction with one of its buttons carries it."""

    def __init__(self, message_id: int = 5000) -> None:
        self.id = message_id
        self.deleted = False

    async def delete(self):
        self.deleted = True


class FakeInteraction:
    """A member's command, click or form, in a channel (not a thread) of a server."""

    def __init__(
        self,
        client: FakeClient,
        user_id: int,
        *,
        channel_id: int | None = CHANNEL_ID,
        channel=None,
        message: FakeMessage | None = None,
    ) -> None:
        self.client = client
        self.user = SimpleNamespace(
            id=user_id, display_name=f"member{user_id}", display_avatar=SimpleNamespace(url="https://cdn.example/a.png")
        )
        self.message = message
        self.channel_id = channel_id
        self.channel = channel
        self.guild = fake_guild()
        self.response = FakeResponse()
        self.followup = FakeFollowup()
        self.edits: list[dict] = []

    async def edit_original_response(self, **kwargs):
        self.edits.append(kwargs)

    def replies(self) -> list[str]:
        """Every text the member was shown, in order."""
        texts = [content for content, _ in self.response.sent if content]
        texts += [content for content, _ in self.followup.sent if content]
        texts += [edit["content"] for edit in self.edits if edit.get("content")]
        return texts

    def shown_embeds(self) -> list[discord.Embed]:
        embeds = [kwargs["embed"] for _, kwargs in self.response.sent + self.followup.sent if "embed" in kwargs]
        embeds += [edit["embed"] for edit in self.edits if edit.get("embed") is not None]
        if self.response.edited and self.response.edited.get("embed") is not None:
            embeds.append(self.response.edited["embed"])
        return embeds


# --- Acting as a member ---------------------------------------------------------------------


def interact(client, action, *, user_id=MEMBER_ID, channel_id=CHANNEL_ID, channel=None, message=None):
    """Run action(interaction) for a member's click, form or command, and return the interaction."""
    interaction = FakeInteraction(client, user_id, channel_id=channel_id, channel=channel, message=message)
    asyncio.run(action(interaction))
    return interaction


def click(client, make_button, **kwargs):
    async def action(interaction):
        await make_button().callback(interaction)

    return interact(client, action, **kwargs)


def submit(client, make_modal, fill, **kwargs):
    """Fill a form as the member would, and send it."""

    async def action(interaction):
        modal = make_modal()
        fill(modal)
        await modal.on_submit(interaction)

    return interact(client, action, **kwargs)


def typed(text_input, value):
    text_input._value = value


def picked(choice, *values):
    """Pick values in a select menu, or one value (or none) in a radio group, as a member would."""
    if isinstance(choice, discord.ui.RadioGroup):
        choice._value = values[0] if values else None
    else:
        choice._values = list(values)


def receipt_title(interaction):
    [(_, sent)] = interaction.followup.sent
    assert sent["ephemeral"] is True
    return sent["embed"].title


def custom_ids(view):
    return [item.custom_id for item in view.children]
