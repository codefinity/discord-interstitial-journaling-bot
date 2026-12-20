# Develop

The dev profile runs the bot with its own settings, in `.env.dev`, and its own database, `journal-dev.db`. It can use the same bot and the same channels as `.env`. You can try changes, debug, and add or delete test entries without touching the real database, `journal.db`. The dev profile never reads `.env`, and never opens the database that `.env` uses.

**Run one copy at a time.** With the token in `.env`, the dev profile goes online as the real bot, with another database. Two copies online with the same token would both answer every member. So stop the real bot, on your computer or on the server, before you start the dev profile, and start the real bot again when you're done. While the dev profile runs, whatever members log goes to `journal-dev.db`, not to their real journals in `journal.db`. To run both at once, give the dev profile a bot of its own, as in [Use a test bot](#use-a-test-bot).

First follow [Install](Install.md) steps 1 to 3, so that uv, the code and the libraries are in place.

## 1. Create the .env.dev file

Copy `.env.example` to `.env.dev`:

```sh
cp .env.example .env.dev               # macOS or Linux
Copy-Item .env.example .env.dev        # Windows PowerShell
```

Then fill in:

| Setting | What to put |
|---|---|
| `DISCORD_TOKEN` | The bot's token: the same as in `.env`, or a test bot's. |
| `JOURNAL_CHANNEL_IDS` | The journal channels to try, separated by commas: the same as in `.env`, or some of them, or a test server's. |
| `DATABASE_PATH` | Leave it commented out. The dev profile then uses `journal-dev.db`. Any file will do except the database that `.env` uses. |

Git ignores `.env.dev`, as it does `.env`, so the token stays on your computer.

The bot refuses to use the dev profile if `.env.dev` names the same database as `.env`.

## 2. Add a demo week (optional)

An empty journal shows little in `/week` and `/progress`. To fill yours in the dev database with a week of realistic tasks and entries, logged as the bot would log them (with their XP, streak and badges):

```sh
uv run python -m scripts.seed_demo --profile dev --user <your Discord user ID>
```

- To copy your user ID, turn on Developer Mode in Discord (**User Settings > Advanced**), then right-click your name and choose **Copy User ID**.
- Add `--timezone Kolkata` (or your city) to put the entries on your clock and set your timezone.
- The entries go to the first channel of `JOURNAL_CHANNEL_IDS`, or to `--channel <ID>`.
- Each day's moments, breaks and drifts are logged inside tasks, each started and ended. The week has a rest day three days ago, to show that a missed day doesn't break the streak. Today's entries stop at the current time, and today's last task is left running, so you can log in it or end it.
- The script refuses a member who already has entries, and always needs `--profile`, so demo entries never reach the real database.

## 3. Run the bot with the dev profile

Stop the real bot first, if it uses the same token. Then:

```sh
uv run main.py --profile dev
```

Its first log line shows which settings and database it uses:

```
[2026-12-20 09:30:00] [INFO    ] __main__: Settings from .env.dev; database C:\...\discord-interstitial-journaling-bot\journal-dev.db
```

When it is ready, it logs `Serving journal channel '<name>' in '<server>'` for each journal channel in `.env.dev`.

In VS Code, open **Run and Debug** (Ctrl+Shift+D), choose **Run bot (dev)** and press **F5**. You can set breakpoints in the code. Debugging always uses `.env.dev`: the project's VS Code settings load it in place of `.env`, which VS Code would otherwise load. [Install](Install.md#run-it-from-vs-code) explains the setup.

To stop it, press **Ctrl+C** in the terminal, or **Shift+F5** in VS Code. Restart it after you change the code or `.env.dev`.

## 4. Try it in Discord

- Open a journal channel. Its newest message is the card. Click **Start a task** (or **Log a moment**, which asks for the task first), name the task and its first step, and send it: the receipt shows the XP, your level and streak, and the badges unlocked. With the demo week, a task is already running: the form then says that starting the new task ends it, and the receipt names the task you switched from.
- Click **Log a moment**: the form names your task and how long you've been on it.
- Click **Break**, then **I'm back** a minute later: the form says how long your break lasted, and the receipt too.
- Click **I drifted**: the form "I'm back on track" asks what pulled you away (pick up to three common distractions, add your own words, or both) and your tiny step back. Send it: the receipt says you're back, with **Break** and **I drifted** one tap away.
- Click **End task**, fill in what's next, and send it. The receipt asks **Start another task?**: **Start another task** offers what's next as the task's name. Try **Not now** too.
- Click **Break** with no task running: there's nothing to log.
- In `/settings`, click **Pomodoro**, turn it on and pick a 15-minute focus and a 3-minute break. Click **Start a task**: the form has **🍅 Focus with a pomodoro timer**, ticked. Send it, then click **Timer** on the receipt: the card shows the focus filling up, and redraws itself every 30 seconds. When it ends, the bot rings you in the channel and the break starts; **Start focus 2** on the ring starts the next. Log a moment after a focus: the form asks what the focus got done, and the receipt shows **🍅 after a focus**. Type `/focus` with no task running: it asks for the task first.
- Type `/today`, `/week` and `/progress`. Use ◀ on the day view to see earlier days.
- In `/settings`, set your timezone, and turn on nudges every 30 minutes. The first nudge comes 30 minutes later, in the channel, mentioning you. Don't answer it: the next one waits twice as long.
- Post a message in the channel. The bot replies with the privacy hint, which disappears after 2 minutes. About 10 seconds after the last message, the card moves below them.

## Start afresh

To empty the dev database, stop the bot and delete `journal-dev.db` and the files beside it:

```sh
rm -f journal-dev.db journal-dev.db-wal journal-dev.db-shm             # macOS or Linux
Remove-Item journal-dev.db* -ErrorAction SilentlyContinue              # Windows PowerShell
```

This forgets every task, entry, badge and setting in the dev database. The real `journal.db` is not touched. The bot creates a new, empty database when it starts. To erase only your own journal, use **Settings > Erase...** in Discord.

## Use a test bot

To run the dev profile while the real bot runs, for example once it is deployed, give the dev profile a bot of its own in a test server:

1. **Create a test server.** In Discord, click **+** (**Add a Server**) at the bottom of the server list, then **Create My Own**, and give it a name. Create a text channel to journal in.
2. **Create the test bot.** In the [Discord Developer Portal](https://discord.com/developers/applications), create a second application, as in [Configure](Configure.md#1-create-the-bot-in-discord) step 1: copy its Application ID, reset and copy its token, and turn on **Server Members Intent**. Invite it to the test server with the link in [Configure](Configure.md#2-invite-the-bot-to-your-server) step 2, using the test application's ID.
3. **Change `.env.dev`.** Put in the test bot's token and the test server's channel IDs.

A test server also lets you try things you wouldn't do to real members, such as hiding a journal channel from yourself to check that its buttons stop working.

## Run the tests

```sh
uv run pytest
```

The tests need neither `.env` nor `.env.dev`. They connect to nothing, and use temporary databases.

## Other profiles

`--profile NAME` reads `.env.NAME`, and uses the database `journal-NAME.db` unless `DATABASE_PATH` says otherwise. So you can have more than one, such as `--profile staging`. Profile names use lowercase letters, digits, `-` and `_`. Every profile must have a database of its own, different from the one `.env` uses.

Without `--profile`, the bot reads `.env`, as on the server.

## Messages

| Message | What to do |
|---|---|
| `There is no .env.dev file for the dev profile. ...` | Do step 1. The file must be in the project folder, beside `main.py`. |
| `.env.dev uses the same database as .env ...` | Remove `DATABASE_PATH` from `.env.dev`. |
| `Journal channel <ID> in JOURNAL_CHANNEL_IDS ...` | The message says what is wrong with the ID, and lists the servers the bot is in. Check the ID, and that the bot whose token is in `.env.dev` is in that channel's server. |
| `The database ... was made by an older version of the bot ...` | The database predates a change to the tables (such as tasks), and the bot doesn't migrate databases. Start afresh (above), then add the demo week again. |
| `Member <ID> already has entries ...` (seeding) | The demo week is only for a journal with no entries. Erase yours in Discord, or start afresh. |
| A copy of the bot logs that an interaction was already acknowledged | Two copies of the bot run with the same token. Stop one. |
