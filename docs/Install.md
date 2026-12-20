# Install

This guide installs the bot on your own computer and runs it there, to try it out or to work on it. To keep the bot running day and night on a server, follow [Deploy](Deploy.md) instead.

## What you need

- A computer running Windows, macOS or Linux, with an internet connection.
- The bot set up in Discord, as described in [Configure](Configure.md), steps 1 to 3.
- [uv](https://docs.astral.sh/uv/), which installs Python 3.14 and the bot's libraries. You don't need to install Python yourself.

## 1. Install uv

On Windows, in PowerShell:

```powershell
powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
```

On macOS or Linux:

```sh
curl -LsSf https://astral.sh/uv/install.sh | sh
```

Open a new terminal, then check that uv works:

```sh
uv --version
```

## 2. Get the code

Clone the repository, or copy the project folder to your computer, and open a terminal in that folder:

```sh
git clone <repository-url> discord-interstitial-journaling-bot
cd discord-interstitial-journaling-bot
```

## 3. Install Python and the libraries

```sh
uv sync
```

This command:

- downloads Python 3.14 if your computer doesn't have it;
- creates a `.venv` folder in the project;
- installs discord.py, SQLAlchemy, aiosqlite, python-dotenv, tzdata and the test tools into that folder.

To install only what the bot needs to run, without the test tools, use `uv sync --no-dev`.

## 4. Create the .env file

Copy `.env.example` to `.env`:

```sh
cp .env.example .env               # macOS or Linux
Copy-Item .env.example .env        # Windows PowerShell
```

Then fill in the values, as described in [Configure](Configure.md#4-fill-in-the-env-file).

## 5. Run the bot

```sh
uv run main.py
```

The bot logs its progress in the terminal. When it is ready, it logs `Serving journal channel '<name>' in '<server>'` for each journal channel.

To check that it works:

1. Open a journal channel in Discord. Its newest message is the bot's card, **What are you working on?**, with **Start a task**, **End task**, **Log a moment**, **Break** and **I drifted**.
2. Click **Start a task**, name the task and its first step, pick a feeling, and send it. The bot shows you, and only you, the receipt: the XP, your level and streak, and your first badges.
3. Click **Break**. Wait a minute, then click **I'm back** on the receipt and log a moment: the receipt tells you how long your break lasted.
4. Click **End task** and send the form: the bot asks whether to start another task.
5. Type `/today` to see your day as a timeline, and `/settings` to set your timezone.

The bot creates its database, `journal.db`, in the project folder, unless `DATABASE_PATH` says otherwise.

To stop the bot, press **Ctrl+C**.

Run only one copy of the bot with the same token. Two copies would both answer every member. So stop the copy on your computer before you start one on a server. To try changes without touching the real database, use the dev profile, as in [Develop](Develop.md).

### Run it from VS Code

You can also run the bot in VS Code's debugger, to stop at breakpoints. The debugger always uses the dev profile: the settings in `.env.dev` and the database `journal-dev.db`, never `.env` and `journal.db`. So first create `.env.dev`, as in [Develop](Develop.md#1-create-the-envdev-file).

1. Install the **Python** extension (it adds the Python Debugger).
2. Run `uv sync` once, so that the `.venv` folder exists.
3. Open **Run and Debug** (Ctrl+Shift+D), choose **Run bot (dev)**, and press **F5**.

The bot runs with the Python in `.venv`, in the project folder, as `uv run main.py --profile dev` would. To stop it, press **Shift+F5**. **Run tests** runs pytest in the debugger the same way. To run the real bot, with `.env`, use `uv run main.py` in a terminal.

VS Code's Python debugger puts the variables of an env file into the program's environment, and environment variables win over the bot's settings file. By default that file is `.env`, so the project's `.vscode/launch.json` and `.vscode/settings.json` name `.env.dev` instead (`envFile` and `python.envFile`). Keep them that way, or the debugger would give the dev profile the values in `.env`.

## Run the tests

```sh
uv run pytest
```

The tests don't connect to Discord and don't need a `.env` file. The database tests use temporary SQLite files.

## Update the bot

Get the new code, then install any new libraries and start the bot again:

```sh
git pull
uv sync
uv run main.py
```

The bot adds any new table to an existing database when it starts. It doesn't change tables that already exist.
