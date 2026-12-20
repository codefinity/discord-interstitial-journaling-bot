# Interstitial journaling bot for Discord

This Discord bot helps members keep an **interstitial journal**: a few lines every time they switch tasks, saying what they just did, how they feel, and the tiny first step of what's next. Each entry is timestamped, so the day stops being a blur: members see where their time went, close the loop on each task, and start the next one without the usual friction. It is designed for ADHD brains, and works for anyone.

## How it works

1. A member opens a journal channel. The bot's card, **What are you working on?**, is always the newest message. Its buttons, row by row: **Start a task** and **End task**; **Log a moment**, **Break** and **I drifted**; **My day**, **Progress** and **Settings**.
2. **Start a task** asks what the task is (typed, or picked from their last 20 tasks) and its tiny first step. Every log after that is recorded under the task, until the member ends it. Starting a task during another switches to it: the form says it ends the running one. With no task running, **Log a moment** asks for the task first.
3. **Log a moment** opens a small form: *What did you just do?*, *What's your next tiny step?* and *How do you feel?* (one tap on five buttons). Only the first is needed. The form remembers where they left off: "You planned: open the slides", "Your break lasted 18 min".
4. **Break** takes one tap. **I drifted** opens a short form, *I'm back on track*: what pulled them away (picked from common distractions such as phone, social media or a stray thought, or in their own words) and their tiny step back, all optional. Noticing a drift is the skill, so it's celebrated, not punished.
5. **End task** asks what got done and what's next, then: **Start another task?** **Start another task** offers what's next as the task's name; **Not now** is fine too.
6. Every entry answers with a **receipt**, only for the member: its task, how long since their last entry (time made visible), the XP it earned, their level and streak, and any badge unlocked, with buttons to **Undo** it, **Share** it with the channel, or see **My day**.
7. **A pomodoro timer**, if a member turns it on in Settings: the start form offers to focus with it, and `/focus` starts one in the running task. Its private card shows the time filling a bar, which focus of four it is, and tomatoes for the focuses done. When a focus ends, the bot rings the member in the channel and the break starts on its own; the next focus waits for them. The first moment logged after a focus asks what it got done, for a bonus.
8. **My day** (`/today`) shows the day as a timeline, each task's logs grouped under it, with the gaps between entries. **Wrap up my day** (`/wrap`) closes it with tomorrow's first step. **`/week`** shows the patterns of the last 7 days, and a 2-minute reflection: what went well, what didn't, what to try next.

The journal is **private**: every reply is visible only to its author, unless they tap **Share** on an entry.

## Made to be pleasant, and to come back to

- **Immediate rewards**: XP for every entry, with bonuses for a next step, a feeling, the first entry of the day, coming back and a finished focus; 15 levels; 19 badges, mostly a surprise; "Almost there" goals.
- **A forgiving streak**: one missed day never breaks it. Coming back after days away earns a bonus and a badge: "one line is all it takes. No catching up needed."
- **Gentle nudges**, if a member wants them: a tap in the channel every so often, only in the hours they choose. Ignored nudges back off, and they can snooze. They wait while a pomodoro timer runs.
- **Time made visible**: an optional pomodoro timer (off until a member turns it on) for when starting is hard, and a break that starts on its own when a focus ends, so hyperfocus gets a gentle stop.
- **No guilt**: empty days are "completely okay", patterns are observations, never grades, and there are no leaderboards.

[Features](docs/Features.md) describes every feature, the ADHD-friendly design, the choices made without asking (please confirm them), and the open questions. [Research](docs/Research.md) summarises the research behind it.

## Commands

| Command | What it does |
|---|---|
| `/show` | Show your journal: the first screen, with your running task (on a break or drifted, and its breaks and drifts so far) and every button |
| `/end` | End your task (the form), or `/end done:... next_step:...` to end at once |
| `/log` | Log a moment in your task (the form), or `/log did:... next_step:...` to log at once |
| `/break`, `/drift` | A one-tap break, or the drift form; with a note, either logs at once |
| `/focus` | Your pomodoro timer: start a focus in your task (or name a task first), or see the one running |
| `/wrap` | Wrap up the day, with tomorrow's first step |
| `/today` | Your day as a timeline |
| `/week` | Your last 7 days, and a 2-minute reflection |
| `/progress` | Level, streak and badges |
| `/settings` | Timezone, gentle nudges, pomodoro timer, export, erase |
| `/export` | Download your whole journal as Markdown |
| `/journal` | How it works, and every button in one place |

The bot works only in the journal channels listed in `.env`. Anywhere else, it answers privately with the list of journal channels.

## Limitations

- Discord tells bots nothing when a member opens a channel, and lets a bot show something to one member alone only after that member clicks a button or types a command. So the card in each journal channel is the same public message for everyone; everything after the first click is private.
- When someone posts in a journal channel, the card moves below the new messages once nobody has posted for 10 seconds.
- Nudges are posted in the journal channel, mentioning the member (not by direct message), because the bot works only in the journal channels. They say nothing about the member's journal, and delete themselves after 20 minutes.
- Days follow UTC until a member sets their timezone in `/settings`.
- Discord lets a bot change a private message for only 15 minutes, so the timer card stops redrawing itself after 14. Its countdown keeps running (Discord shows it), and **Refresh** redraws the card. A ring is posted in the channel, mentioning the member, and deletes itself after 30 minutes.
- A form must be sent within an hour of opening it, and before the bot restarts.

## What the bot stores

A small SQLite database with six tables: each member's settings (timezone and nudges), their pomodoro settings, their tasks (title, start and end), their entries, each in its task (kind, text, next step, feeling, time, channel, XP), their pomodoro timers, each in its task (focus or break, start, end, channel), and the badges they unlocked. It stores Discord user, server and channel IDs, never names or messages. Members can undo any entry, download their journal, and erase everything about them.

## Getting started

1. [Configure](docs/Configure.md): create the bot in Discord, invite it to your server, choose the journal channels and fill in the `.env` file.
2. [Install](docs/Install.md): install the bot on your own computer and run it there.
3. [Deploy](docs/Deploy.md): run the bot as a service on an Ubuntu 20.04.6 LTS server.

## Development

The project uses [uv](https://docs.astral.sh/uv/) and Python 3.14.

```sh
uv sync                          # install Python 3.14 if needed, and the dependencies
uv run pytest                    # run the tests (they don't connect to Discord)
uv run main.py                   # run the bot (needs a .env file)
uv run main.py --profile dev     # run with .env.dev and its own database, journal-dev.db
```

[Develop](docs/Develop.md) sets up the dev profile, with its own settings and database, and a demo week of entries to try `/week` and `/progress` with.

These documents describe the design:

- [Features](docs/Features.md): what the bot does, the choices made, and the questions still open.
- [Research](docs/Research.md): interstitial journaling, why it suits ADHD, and the sources.
- [Architecture](docs/Architecture.md): the hexagonal design with CQRS that the code follows.
- [Technology](docs/Technology.md): the libraries and tools used.
