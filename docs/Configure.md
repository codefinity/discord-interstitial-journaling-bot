# Configure

This guide covers everything the bot needs before it can run. You create the bot in Discord, invite it to your server, choose the journal channels, and fill in the `.env` file. Then follow [Install](Install.md) to run the bot on your computer, or [Deploy](Deploy.md) to run it on a server.

## 1. Create the bot in Discord

1. Open the [Discord Developer Portal](https://discord.com/developers/applications) and sign in.
2. Click **New Application** and give it a name, such as "Journal". Members will see this name on the bot. Click **Create**.
3. On the **General Information** page, copy the **Application ID**. You need it for the invite link in step 2.
4. On the **Bot** page, click **Reset Token** and copy the token. This is your `DISCORD_TOKEN`.
   - Discord shows the token only once. If you lose it, reset it again. The old token then stops working.
   - Anyone who has the token can control the bot, so keep it private. Never commit it to git; the project's `.gitignore` already excludes `.env`.
5. On the same page, under **Privileged Gateway Intents**, turn on **Server Members Intent** and click **Save Changes**. The bot needs it to check quickly which channels each member can see. Leave the other two intents off.

## 2. Invite the bot to your server

You need the **Manage Server** permission on the server.

Open this link, with your Application ID in place of `APPLICATION_ID`:

```
https://discord.com/oauth2/authorize?client_id=APPLICATION_ID&scope=bot+applications.commands&permissions=84992
```

Choose your server and click **Authorize**. If you will have journal channels in several servers, open the link once for each server.

The link asks for four permissions (the number 84992 at its end) and the `applications.commands` scope, which lets the bot add its slash commands (`/start`, `/log`, `/end`, `/today` and the others):

- **View Channels**, to work in the journal channels.
- **Send Messages** and **Embed Links**, for the card with the journal's buttons that the bot keeps as the newest message of each journal channel, for nudges, for entries members choose to share, and for the short privacy hint it replies with when a member writes there.
- **Read Message History**, to find its card again after a restart, and to reply to a message.

The bot needs nothing more: everything else it shows is a private answer to a member's own click or command. Don't give it **Administrator**. It doesn't need the **Message Content Intent** either: it notices that a member wrote, without reading what.

## 3. Choose the journal channels

A journal channel is a text channel where the bot works, such as #journal or #focus-room. The bot answers nowhere else.

1. Create the channels you want, if they don't exist yet. One is enough.
2. In Discord, open **User Settings > Advanced** and turn on **Developer Mode**.
3. Right-click each journal channel and choose **Copy Channel ID**. Together, these IDs make up your `JOURNAL_CHANNEL_IDS`.

Who can journal in a channel follows Discord's own permissions: anyone who can see it. Each member has one journal, whichever journal channel they use, and their entries are private unless they share one.

**Tip:** members journal through the bot's buttons and private forms, not by posting messages. To keep a channel tidy, turn off **Send Messages** for `@everyone` in it (**Edit Channel > Permissions**) and leave it on for the bot. Members can still use every button and command, and shared entries and nudges still appear. The card then never has to move, and nobody needs the privacy hint. To keep the channel a place to chat as well, leave Send Messages on: the bot reminds those who write there that messages are public.

## 4. Fill in the .env file

The bot reads its settings from a file named `.env` in the bot's folder, beside `main.py`. Copy `.env.example` to `.env` and fill in the values:

| Setting | Required | What it is |
|---|---|---|
| `DISCORD_TOKEN` | Yes | The token from step 1. |
| `JOURNAL_CHANNEL_IDS` | Yes | The journal channels' IDs from step 3, separated by commas. One ID is fine. |
| `DATABASE_PATH` | No | Where the bot keeps its SQLite database file. The default is `journal.db` in the folder the bot is started from. The bot creates the file, but the folder must already exist. SQLite also keeps two files beside it while the bot runs, ending in `-wal` and `-shm`. |

For example:

```sh
DISCORD_TOKEN=your-bot-token
JOURNAL_CHANNEL_IDS=123456789012345678,234567890123456789
DATABASE_PATH=/opt/journalbot/journal.db
```

- Keep `.env` private, because it holds the token. On Linux, run `chmod 600 .env`.
- If a setting is also set as an environment variable, the environment variable wins over `.env`.
- Restart the bot after you change `.env`.
- To try changes with settings and a database of their own, in `.env.dev`, see [Develop](Develop.md).

## 5. Check the settings

When the bot starts, it checks the settings and stops if one is wrong:

| Message | What to do |
|---|---|
| `DISCORD_TOKEN is not set. Add the bot's token to the .env file.` | Add the token. Check that the file is named `.env` and is in the bot's folder, beside `main.py`. |
| `JOURNAL_CHANNEL_IDS must list the numeric IDs of the journal text channels, separated by commas.` | Paste the channel IDs only: digits, separated by commas, with no quotes or `#`. |
| `Discord refused the token in DISCORD_TOKEN. ...` | The token is wrong, or it was reset. Copy a new one from the **Bot** page. |
| `Turn on the Server Members Intent ...` | Do step 1.5, then start the bot again. |

Once the bot is connected, it logs one of these for each journal channel:

- `Serving journal channel '<name>' in '<server>'`: that channel is set up.
- An error starting `Journal channel <ID> in JOURNAL_CHANNEL_IDS`, which says what is wrong with that ID. The other channels still work.
  - `... is not a channel the bot can see. ... The bot is in: '<servers>'.`: the ID is wrong, or the channel is in a server the bot isn't in. Copy the ID again (right-click the channel, **Copy Channel ID**), or invite the bot to that server (step 2). If the list doesn't show your server, the token may belong to another bot application than the one you invited.
  - `... can't be found: the bot is in no server.`: invite the bot (step 2), with the Application ID of the bot whose token is in `DISCORD_TOKEN`.
  - `... is the ID of the server '<name>', not of a channel.`: you copied the server's ID. Right-click the channel itself.
  - `... is not a text channel: it is the <kind> channel '<name>' ...`: use a text channel, not a voice channel, forum, category or thread.

If the bot can't post the card in a journal channel, it logs `Can't keep the journal card in channel '<name>' (<ID>): give the bot <permissions> there.` Allow those permissions for the bot in that channel (**Edit Channel > Permissions**), and restart the bot. Members can still use the slash commands meanwhile.

The slash commands can take a minute to appear in Discord the first time. If they don't, restart your Discord app (Ctrl+R on a computer).

## What members set themselves

Each member sets these in `/settings`, for themselves: their **timezone** (until then their days follow UTC), **gentle nudges** (off until they turn them on), and the **pomodoro timer** (off until they turn it on; 25-minute focuses, 5-minute breaks and a 15-minute break after every fourth focus, unless they choose other lengths). Nothing in `.env` changes them.

## Fixed settings

These are set in code, not in `.env`:

- The longest entry text (1000 characters) and next step (200 characters): `bot/core/domain/entry.py`.
- XP, bonuses, levels and badges: `bot/core/domain/rewards.py` and `achievements.py`.
- The nudge intervals offered, snooze lengths and back-off: `bot/core/domain/nudges.py`. A nudge deletes itself after 20 minutes: `bot/adapters/driving/discord/ui/nudges.py`.
- The pomodoro lengths offered, the four focuses of a round, and the 10 minutes after which a timer closes without ringing: `bot/core/domain/pomodoro.py`. The ticker's 30 seconds and a ring's 30-minute lifetime: `ui/pomodoro.py`.
- The privacy hint's interval (24 hours) and lifetime (2 minutes): `ui/hints.py`. The card's 10-second wait before it moves: `ui/channel_card.py`.
