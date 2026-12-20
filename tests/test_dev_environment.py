"""Debugging in VS Code uses the dev profile's settings, .env.dev, never the real bot's .env.

VS Code's Python debugger puts the variables of an env file in the program's
environment, ${workspaceFolder}/.env unless told otherwise, and environment
variables win over the settings file. So each launch configuration names
.env.dev, and so does python.envFile for the Testing panel.
"""

import json
from pathlib import Path

from main import PROJECT_DIR, load_settings

VSCODE = PROJECT_DIR / ".vscode"
DEV_ENV_FILE = "${workspaceFolder}/.env.dev"


def configurations():
    return json.loads((VSCODE / "launch.json").read_text(encoding="utf-8"))["configurations"]


def test_every_launch_configuration_loads_env_dev():
    assert {config["name"]: config.get("envFile") for config in configurations()} == {
        config["name"]: DEV_ENV_FILE for config in configurations()
    }


def test_the_bot_is_debugged_with_the_dev_profile():
    bots = [config for config in configurations() if config.get("program", "").endswith("main.py")]

    assert bots
    assert all(config["args"] == ["--profile", "dev"] for config in bots)


def test_vscode_takes_env_dev_for_everything_else_and_not_into_terminals():
    settings = json.loads((VSCODE / "settings.json").read_text(encoding="utf-8"))

    assert settings["python.envFile"] == DEV_ENV_FILE
    assert settings["python.terminal.useEnvFile"] is False


def test_the_dev_profile_reads_the_environment_the_debugger_sets_from_env_dev(tmp_path):
    dev = {"DISCORD_TOKEN": "test-token", "JOURNAL_CHANNEL_IDS": "3"}
    (tmp_path / ".env").write_text("DISCORD_TOKEN=real-token\nJOURNAL_CHANNEL_IDS=1\n", encoding="utf-8")
    (tmp_path / ".env.dev").write_text("".join(f"{k}={v}\n" for k, v in dev.items()), encoding="utf-8")

    settings = load_settings("dev", environ=dev, directory=tmp_path)

    assert (settings.token, settings.journal_channel_ids) == ("test-token", {3})
    assert settings.database_path == Path("journal-dev.db")


def test_the_example_settings_name_every_setting_the_bot_reads():
    example = (PROJECT_DIR / ".env.example").read_text(encoding="utf-8")
    for name in ("DISCORD_TOKEN=", "JOURNAL_CHANNEL_IDS=", "DATABASE_PATH="):
        assert name in example
