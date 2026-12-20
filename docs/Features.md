# Features of the bot

## The request

1. Create a Discord interstitial journaling bot.
2. Research interstitial journaling in depth, including the videos about it (see [Research](Research.md)).
3. Make it easy and pleasurable to use, so that members get hooked on it, and make it very engaging.
4. Make it ADHD friendly.
5. Store the data in SQLite.
6. Work only in the channels listed in the `.env` file.
7. Follow the architecture of the knowledge bot (hexagonal, CQRS), with SQLAlchemy for the write side and plain SQL for the read side.

## The idea in one paragraph

Interstitial journaling means writing a few lines every time you switch tasks: what you just did, how you feel, and the very first step of what's next, each entry with its time. The bot makes that take seconds inside Discord. Every entry answers with a private **receipt** that makes time visible ("42 min since your last entry") and rewards the habit (XP, levels, a forgiving streak, badges). The journal is private: only its author sees it, unless they share an entry.

## How each feature is built

### 1. Logging a moment

- Each journal channel has a **card** from the bot, kept as the channel's newest message: "Between tasks? Take 30 seconds.", with the three questions and six buttons: **Log a moment**, **Break**, **I drifted**, then **My day**, **Progress** and **Settings**.
- **Log a moment** opens a small form with three boxes. Only the first is needed:
  1. **What did you just do?** (1 to 1000 characters, line breaks allowed)
  2. **What's next? Your tiny first step** (optional, up to 200 characters, one line): "So small it's almost silly: open the doc."
  3. **How do you feel?** (optional): a menu of five feelings, from Great to Drained, one tap.
- **The form picks up where you left off.** Its title and hints change: "First check-in today", "Welcome back from your break" (with how long it lasted), "Back on track" after a drift. The first box shows the step planned last time: "You planned: open the slides".
- **`/log`** opens the same form. **`/log did:Sent the invoice next:open the pricing email`** logs at once, without the form.
- Every reply is **ephemeral**: only the member sees it.

### 2. One-tap Break and Drift

- **Break** (or `/break`) logs a break in one tap, no typing. The receipt has an **I'm back** button, and the next entry says how long the break lasted.
- **I drifted** (or `/drift`) logs that the member noticed they got distracted. Noticing is the skill, so a drift earns more XP than a break, has its own badge, and its receipt has an **I'm back on track** button.
- Both take an optional note when used as commands: `/break note:walk`.

### 3. The receipt

After every entry the member sees a private card with:

- the time of the entry and **the time since the last one**: "42 min since your last entry", "Your break lasted 18 min", "Back on track after 7 min", "First entry of the day", or "Welcome back! It's been 4 days, and one line is all it takes. No catching up needed.";
- what they wrote, the next step ("That's your only job now."), and the feeling;
- **the XP it earned**, with each bonus named, their **level** with a progress bar, and **the streak** with the day's count;
- **LEVEL UP!** and **Badge unlocked!** when they happen, in gold;
- on the first entry ever, three lines on how the method works; until the timezone is set, a hint to set it;
- a short, varied encouragement in the footer;
- buttons: **My day**, **Share** (if the entry has text), **Undo**, and **Set timezone** until it is set.

**Undo** deletes the entry (a mis-tap shouldn't stay). **Share** posts the entry in the channel for everyone, with the member's name: some people work better in company (body doubling). Sharing is per entry, and only by the author.

### 4. My day

**My day** (or `/today`) shows the day as a timeline: each entry's time (in each viewer's own clock), its kind and text, the next step, and the gap since the entry before; gaps of 90 minutes or more get an hourglass. "At a glance" counts the entries, breaks and drifts, the span of the day and the moods. **◀** and **▶** browse earlier days (not past today). A long day keeps the newest entries and says how many earlier lines `/export` has.

### 5. Wrapping up the day

**Wrap up my day** (on the day view, or `/wrap`) asks "How did today go?" (wins count, even tiny ones), **tomorrow's very first step** ("Decide it now, and tomorrow starts itself"), and the feeling. Tomorrow's first form then shows that step.

### 6. The weekly review

`/week` shows the last 7 days as bars, with each day's average mood, and the patterns, stated as observations, never grades: how many entries, the hour they log most, the typical gap between entries (nights don't count), drifts caught, next steps planned, breaks taken (and a gentle note if 10 or more entries and no breaks). A long typical gap suggests nudges. **Reflect (2 min)** opens Plus, Minus, Next: what went well (needed), what didn't, and one thing to try next week. The reflection is saved as an entry.

### 7. XP, levels, streaks and badges

| Entry | XP | Bonus | XP |
|---|---|---|---|
| Moment | 10 | Next step written | +5 |
| Break | 4 | Feeling picked | +3 |
| Drift | 6 | First entry of the day | +10 |
| Wrap-up | 20 | Back after 3 or more days away | +20 |
| Reflection | 30 | | |

- The same kind of entry again within 60 seconds earns 1 XP, so mashing a button doesn't pay, while a drift followed at once by "I'm back on track" earns its full XP.
- **Levels**: level 1 needs 100 XP, and each level 50 more than the one before. Fifteen titles, from Fresh Page 📄 through Time Spotter ⏱️ and Galaxy Brain 🌌 to Legend of the Gaps 👑; past 15, the last title is numbered.
- **The streak** counts the days with at least one entry, in the member's own calendar. **One missed day never breaks it**; two missed days in a row end it. When yesterday was missed, the bot says so kindly: "log today and the streak lives on". The best streak is kept.
- **19 badges**, each with XP: First Page, First Step, Day Closer (first wrap-up), Mirror, Mirror (first reflection), Getting the Hang (10 entries), Habit Builder (50), Centurion (100), Chronicler (500), Step Master (25 next steps), Warming Up (3-day streak), One Week Wonder (7), Monthly Momentum (30), Unstoppable (100), Full Spectrum (8 entries in a day), Full Circle (a wrap-up after 4 or more entries that day), Early Bird (an entry from 4 to 7 AM), Night Owl (11 PM to 4 AM), Drift Catcher (10 drifts) and Comeback Kid (back after 3 or more days).
- **`/progress`** shows the level and XP to the next, the streak, all-time counts, **Almost there**: the three badges they are closest to ("Getting the Hang: 2 more"), and the badges unlocked; the rest stay a mystery ("12 more to discover").
- A badge is never taken away, even if the entry that unlocked it is undone.

### 8. Gentle nudges

Off by default. In **Settings > Nudges**, a member picks how often (every 30, 45, 60, 90, 120 or 180 minutes, or off) and the hours (from, until, on their own clock; past midnight works, and from = until means all day). Then:

- A nudge comes once a full interval has passed since their last entry or last nudge, only within their hours, and not while snoozed. The first one comes an interval after turning them on.
- It is posted **in the journal channel where they turned nudges on**, because the bot works only in the journal channels. It mentions only them (so Discord notifies them), says nothing about their journal, and deletes itself after 20 minutes. Its buttons, **Log a moment**, **On a break** and **Snooze 1h**, work only for that member, and remove the nudge once used.
- **Unanswered nudges back off**: after one goes unanswered the wait doubles, after two it triples, and stays there until they log again. Logging anything resets it.
- **Pause 2h** on the settings card snoozes them too.
- A nudge is skipped if the member can no longer see the channel, or if the channel was taken out of `JOURNAL_CHANNEL_IDS`.

### 9. Settings, export and erase

`/settings` (or **Settings** on the card) shows:

- **Timezone**: not set means UTC. Members type it the way they say it: a city (`Kolkata`, `New York`), an abbreviation (`PST`, `IST`), an IANA name (`Asia/Kolkata`) or an offset (`UTC+5:30`). The card shows the time it gives, to check. Each entry keeps the calendar day and offset it was logged with, so changing the timezone later doesn't move old entries.
- **Gentle nudges**: as above.
- **Export** (or `/export`): the whole journal as a Markdown file, one section per day, at the member's clock times.
- **Erase...**: asks first, offering Export; then deletes every entry, badge and setting the bot keeps about the member.

### 10. Channels

- The bot works **only in the journal channels**, the text channels listed in `.env` (`JOURNAL_CHANNEL_IDS`). Every command and button checks it first; elsewhere it answers, privately, with the list of journal channels. A thread counts as its channel. The channels can be in several servers.
- **Each member has one journal**, whichever journal channel they log in. An entry remembers its channel and server.
- A member must be able to see a journal channel to log there. The core checks this with Discord on every entry, so an old button stops working for a member who lost access.

### 11. When members write in the channel

The bot can't make ordinary messages private, so when a member writes in a journal channel it replies, once a day per member and channel: "psst: messages here are public. To keep it in your private journal, tap Log a moment, or use /log." The reply doesn't ping and deletes itself after 2 minutes. Once nobody has posted for 10 seconds, the card moves back below the new messages.

## Made for ADHD

| ADHD challenge | What the bot does |
|---|---|
| Starting is hard | One button on the newest message; the only required box is "What did you just do?"; the next step is "so small it's almost silly". |
| Time blindness | Every receipt says how long since the last entry; breaks are timed; the day view shows the gaps; the week finds the typical gap. |
| Working memory | The form reminds you of the step you planned, and how long your break lasted. |
| Distraction | "I drifted" is one tap and a win (more XP than a break, a badge), followed by "I'm back on track". |
| Shame and all-or-nothing thinking | Streaks forgive a missed day; coming back earns a bonus and a badge; empty days say "and that's completely okay"; patterns are observations, never grades; no leaderboards. |
| Few choices up front | Three main buttons; everything else is one row below, or one tap away. |
| Novelty and dopamine | Immediate XP, varied encouragements, level titles, surprise badges, "Almost there" goals. |
| Remembering to do it | Optional nudges, within chosen hours, that back off when ignored and snooze. |
| Overwhelm | Short limits (a line is plenty), one card at a time, every reply private. |

## Choices made without asking (please confirm)

The request left these open. Each has a default; tell us if you want another.

- **Private by default.** Every entry, receipt and view is visible only to its author. A member shares an entry with **Share**. Alternative: public by default, or a channel setting.
- **The card in each channel** is the way in: Discord tells bots nothing when someone opens a channel, and can show a private message only in reply to a click or a command. So the card is public (the same for everyone), and kept as the newest message.
- **One journal per member** across all journal channels and servers. Alternative: a separate journal per channel or per server.
- **Nudges are posted in the journal channel** (as you asked, the bot works only in the listed channels), mentioning the member, with no content from their journal, and deleted after 20 minutes. Alternative: direct messages, which are more private but outside the listed channels.
- **Nudges are off by default** and opt-in, with back-off and snooze, so they can't nag.
- **The streak forgives one missed day**; two in a row end it. Alternatives: a strict daily streak, or "freeze" tokens earned by logging.
- **Days follow UTC until the member sets a timezone.** Discord doesn't tell bots a member's timezone. The receipt asks them to set it until they do.
- **Members can Undo any entry and Erase everything.** Badges already earned are kept when an entry is undone.
- **No leaderboards or public stats**, so nobody is compared or shamed. Alternative: an opt-in server leaderboard of streaks.
- **XP and badge values, level curve and titles** are as in feature 7: early levels come fast (a first entry with a next step and a feeling, plus the two badges it unlocks, earns 78 of the first 100 XP).
- **Text limits**: 1000 characters for what you did, 200 for the next step. Short on purpose: a line is plenty.
- **Weekly review is on demand** (`/week`), not posted automatically. Alternative: a weekly nudge to reflect.
- **No REST API.** The knowledge bot has one; this request didn't ask for one, so the bot has none (see the open questions).
- **The privacy hint** replies at most once a day per member per channel, deleted after 2 minutes.
- **The Server Members intent** is required, to check quickly that a member can see a journal channel.

## Open questions

- Should nudges come by direct message instead, or as well? They would be more private, but outside the journal channels.
- Should there be an opt-in leaderboard, or a weekly "who journaled" shout-out, for servers that want friendly accountability?
- Would you like an AI-written weekly summary of a member's entries? It would mean sending journal text to an AI service, so it should be opt-in.
- Should the bot offer a "parking lot" for stray thoughts and to-dos that come up while working, separate from entries?
- Should there be a REST API, like the knowledge bot's, for example to log from a phone shortcut or a watch?
- Should a server's admins be able to change the defaults (XP values, the hint, nudge limits) per server?
