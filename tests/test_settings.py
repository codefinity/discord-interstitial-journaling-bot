"""Reading the settings from .env, or from a profile's file such as .env.dev."""

from pathlib import Path

import pytest

from main import load_settings, main, parse_channel_ids

REAL = "DISCORD_TOKEN=real-token\nJOURNAL_CHANNEL_IDS=1,2\n"
TEST = "DISCORD_TOKEN=test-token\nJOURNAL_CHANNEL_IDS=3\n"


def write(directory, name, text):
    (directory / name).write_text(text, encoding="utf-8")


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("123", {123}),
        ("123,456", {123, 456}),
        (" 123 , 456 ", {123, 456}),
        ("123,456,", {123, 456}),  # a trailing comma is fine
        ("123,123", {123}),
        ("1234567890123456789", {1234567890123456789}),
    ],
)
def test_parses_channel_ids(raw, expected):
    assert parse_channel_ids(raw) == frozenset(expected)


@pytest.mark.parametrize("raw", ["", "  ", ",", "abc", "123,abc", "123;456", "-5", "12.5", '"123"', "#journal"])
def test_refuses_anything_but_channel_ids(raw):
    with pytest.raises(ValueError):
        parse_channel_ids(raw)


def test_reads_env_by_default(tmp_path):
    write(tmp_path, ".env", REAL)

    settings = load_settings(environ={}, directory=tmp_path)

    assert (settings.token, settings.journal_channel_ids) == ("real-token", {1, 2})
    assert settings.database_path == Path("journal.db")


def test_the_database_can_be_elsewhere(tmp_path):
    write(tmp_path, ".env", REAL + "DATABASE_PATH=/var/lib/journal/journal.db\n")

    assert load_settings(environ={}, directory=tmp_path).database_path == Path("/var/lib/journal/journal.db")


def test_the_journal_channels_are_required(tmp_path):
    write(tmp_path, ".env", "DISCORD_TOKEN=real-token\n")

    with pytest.raises(SystemExit, match="JOURNAL_CHANNEL_IDS must list"):
        load_settings(environ={}, directory=tmp_path)


def test_the_journal_channels_must_be_channel_ids(tmp_path):
    write(tmp_path, ".env", "DISCORD_TOKEN=real-token\nJOURNAL_CHANNEL_IDS=journal\n")

    with pytest.raises(SystemExit, match="JOURNAL_CHANNEL_IDS must list"):
        load_settings(environ={}, directory=tmp_path)


def test_a_missing_token_is_refused(tmp_path):
    write(tmp_path, ".env", "JOURNAL_CHANNEL_IDS=1\nDISCORD_TOKEN=  \n")

    with pytest.raises(SystemExit, match=r"DISCORD_TOKEN is not set\. Add the bot's token to the \.env file"):
        load_settings(environ={}, directory=tmp_path)


def test_settings_can_all_come_from_the_environment(tmp_path):
    settings = load_settings(environ={"DISCORD_TOKEN": "env-token", "JOURNAL_CHANNEL_IDS": "9"}, directory=tmp_path)

    assert (settings.token, settings.journal_channel_ids) == ("env-token", {9})


def test_environment_variables_win_over_the_file(tmp_path):
    write(tmp_path, ".env", REAL)

    settings = load_settings(environ={"JOURNAL_CHANNEL_IDS": "7"}, directory=tmp_path)

    assert settings.journal_channel_ids == {7}


def test_a_profile_reads_only_its_own_file_and_has_its_own_database(tmp_path):
    write(tmp_path, ".env", REAL + "DATABASE_PATH=real.db\n")
    write(tmp_path, ".env.dev", TEST)

    settings = load_settings("dev", environ={}, directory=tmp_path)

    assert (settings.token, settings.journal_channel_ids) == ("test-token", {3})
    assert settings.database_path == Path("journal-dev.db")


def test_a_profile_works_without_env(tmp_path):
    write(tmp_path, ".env.dev", TEST)

    assert load_settings("dev", environ={}, directory=tmp_path).token == "test-token"


def test_a_profile_without_its_file_is_refused(tmp_path):
    write(tmp_path, ".env", REAL)

    with pytest.raises(SystemExit, match=r"no \.env\.dev file .* Copy \.env\.example to \.env\.dev"):
        load_settings("dev", environ={}, directory=tmp_path)


def test_a_missing_token_names_the_profile_file(tmp_path):
    write(tmp_path, ".env.dev", "JOURNAL_CHANNEL_IDS=3\n")

    with pytest.raises(SystemExit, match=r"to the \.env\.dev file"):
        load_settings("dev", environ={}, directory=tmp_path)


def test_a_profile_may_use_the_bot_and_channels_of_env_with_its_own_database(tmp_path):
    write(tmp_path, ".env", REAL)
    write(tmp_path, ".env.dev", REAL)

    settings = load_settings("dev", environ={}, directory=tmp_path)

    assert (settings.token, settings.journal_channel_ids) == ("real-token", {1, 2})
    assert settings.database_path == Path("journal-dev.db")


@pytest.mark.parametrize(
    ("real_database", "test_database"),
    [("", "DATABASE_PATH=journal.db\n"), ("DATABASE_PATH={shared}\n", "DATABASE_PATH={shared}\n")],
)
def test_a_profile_with_the_real_database_is_refused(tmp_path, real_database, test_database):
    shared = tmp_path / "shared.db"
    write(tmp_path, ".env", REAL + real_database.format(shared=shared))
    write(tmp_path, ".env.dev", TEST + test_database.format(shared=shared))

    with pytest.raises(SystemExit, match="same database as .env"):
        load_settings("dev", environ={}, directory=tmp_path)


@pytest.mark.parametrize("profile", ["Dev", "../dev", "", "dev.local", "-dev"])
def test_refuses_anything_but_a_simple_profile_name(tmp_path, profile):
    with pytest.raises(SystemExit, match="not a profile name"):
        load_settings(profile, environ={}, directory=tmp_path)


def test_main_takes_the_profile_from_the_command_line():
    with pytest.raises(SystemExit, match=r"no \.env\.nosuchprofile file"):
        main(["--profile", "nosuchprofile"])
