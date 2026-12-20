# Interstitial journaling: what the bot is built on

This is a summary of the research behind the bot's design. Each design choice in [Features](Features.md) points back to a finding here.

## The method

Tony Stubblebine described interstitial journaling in 2017, and Anne-Laure Le Cunff (Ness Labs) made it widely known. You write a few lines **every time you switch from one task to another**: in the gaps (the *interstices*) between tasks. Each entry has three parts:

1. **A timestamp.** Every entry starts with the time.
2. **What you just did**, and how it went. This closes the loop on the last task.
3. **What you'll do next**, ideally as the literal first action ("open the doc"), not the whole task.

Stubblebine's own words for it: "Every time I take a break, I write a few lines about what I just did, and then I write a few lines about what I plan to do next." He uses it in place of a working to-do list, writes a day-opening note and a day-closing note, and notes procrastination honestly (his example: "fell into a Twitter blackhole").

## Why it works

- **It clears attention residue.** After a switch, part of the mind stays on the last task. Writing down where you left it lets it go. (Ness Labs; Stubblebine)
- **It makes time visible.** The timestamps show where the day went, and how long a "quick" task took. Ness Labs calls it "productivity, journaling and time tracking" in one.
- **It turns a transition into a decision.** Writing the next step is a moment to choose, instead of drifting into whatever is nearest. It also catches procrastination: you notice "I've been on social media for 40 minutes" when you write.
- **It records feelings.** Le Cunff adds a line on how you feel, so that patterns show up over a week: which tasks drain you, when you work best.
- **It needs no system.** Any notes app, or paper, will do. The habit matters more than the tool.

## Why it suits ADHD

The ADHD sources (an ADHD coach's video, and posts by ADHD writers and apps) agree on the same points:

- **Time blindness.** ADHD makes time hard to feel passing. A timestamp at every switch, and the gap between two of them, shows it from the outside.
- **Task initiation.** Starting is the hard part. A next step "so small it's almost silly" (open the file, write one sentence) lowers the bar to start.
- **Working memory.** "Where was I?" is answered by the last entry, so it needn't be held in mind.
- **Drift is normal, and noticing it is the skill.** Writing "I drifted" is a success, not a failure. The sources stress self-compassion: no backfilling, no guilt, just restart with one line.
- **Capture must be near zero friction**, or it won't happen: a few words, in seconds, wherever you already are. Some people use voice notes or a watch.
- **External cues help.** A gentle reminder (a timer, a sticky note, a chime) prompts the habit until it sticks, as long as it doesn't nag.
- **Keep entries short**: two to four sentences, or just a line.
- **Review lightly.** Scroll back every week or two, looking for patterns, not grading yourself. Le Cunff's Plus, Minus, Next (what went well, what didn't, what to try) is a two-minute review.

## The pomodoro timer

Francesco Cirillo's Pomodoro Technique splits work into timed focuses, traditionally 25 minutes, each followed by a short break of about 5 minutes, with a longer break (15 to 30 minutes) after every four. It fits interstitial journaling well: the end of a focus is a switch, so it is a natural moment to write what got done and the next step.

For ADHD, the timer's appeal follows from the points above, rather than from separate studies read for this design:

- It is an **external cue** for time, which time blindness makes hard to feel: the time left is seen, not guessed.
- A short, fixed focus lowers the bar to **start**: "just 15 minutes" is easier than "the whole task".
- A break that starts on its own is a gentle stop for **hyperfocus**, which can run for hours past meals and plans.
- It must stay **optional and forgiving**: a timer that nags, or a missed focus that feels like a failure, works against self-compassion. So the bot keeps it off until a member turns it on, lets the next focus wait for them, and never counts a stopped focus against them.

## What this means for the bot

| Finding | In the bot |
|---|---|
| Write at every switch, in seconds | **Log a moment** opens a three-box form; only the first box is needed. `/log did:...` logs in one line. **Break** is one tap; **I drifted** is a short form whose boxes are all optional. |
| A timestamp on every entry | Every entry is timed. The receipt says how long since the last entry, or how long the break lasted. **My day** shows the gaps. |
| What you just did, then the next step | The form asks both. The next time, the form shows the step you planned: "You planned: open the doc". |
| Write at every switch between tasks | Each task is started and ended in the bot, and every log is kept under its task. Ending one asks what got done, what's next, and "Start another task?", so the switch itself is the cue to write. |
| Literal, tiny next step | The box says "So small it's almost silly", and the step earns bonus XP. |
| How you feel | One tap on five mood buttons, with bonus XP, summed up in the week. |
| Drift is normal; noticing is the skill | **I drifted** opens "I'm back on track": noticing is coming back. It earns more XP than a break and has its own badge. |
| Self-compassion, restart with one line | Streaks survive a missed day. Coming back after days away earns a bonus and a badge, and the receipt says "No catching up needed". |
| Bookend the day | The first entry of the day is welcomed; **Wrap up my day** asks how it went and tomorrow's first step. |
| Light weekly review | `/week` shows the patterns, and **Reflect** asks Plus, Minus, Next. |
| External cues, without nagging | Optional nudges, only in the hours a member chooses; they back off when ignored, and can be snoozed. |
| Time made visible, a gentle stop | An optional pomodoro timer in the task: a card whose bar fills as the focus runs, a ring when it ends, a break that starts on its own, and a bonus for writing what the focus got done. Nudges wait while it runs. |
| Use it where you already are | It lives in the Discord channels the community already uses. |

## Sources

Read for this design:

- Ness Labs, *Interstitial journaling: combining notes, to-do and time tracking*: <https://nesslabs.com/interstitial-journaling>
- Tony Stubblebine, *Replace Your To-Do List With Interstitial Journaling To Increase Productivity* (Better Humans), read through a mirror: <https://readmedium.com/replace-your-to-do-list-with-interstitial-journaling-to-increase-productivity-4e43109d15ef>
- Mick Mel's newsletter, on how interstitial journaling works: <https://mickmel.substack.com/p/how-does-interstitial-journaling-work>
- Actionable Notes, on journaling between tasks in a minute: <https://actionablenotes.substack.com/p/how-to-interstitial-journal-in-one>
- MyLifeNote's guide to interstitial journaling: <https://blog.mylifenote.ai/interstitial-journaling/>
- NoteTime, on interstitial journaling with ADHD: <https://www.notetimeapp.com/blog/interstitial-journaling-adhd>
- Navigate ADHD, on interstitial journaling: <https://navigateadhd.blogspot.com/2026/06/interstitial-journaling.html>

On the pomodoro timer, the technique's own description, from its author:

- Francesco Cirillo, *The Pomodoro Technique* (first published 2006; book edition 2018).

Videos. These couldn't be watched directly, so they were studied through their pages, descriptions and summaries:

- *The BEST Productivity Method Ever for ADHD* (an ADHD coach's walkthrough): <https://www.youtube.com/watch?v=UFidZJhxz84>, with its summary at <https://youtubesummary.com/summary/UFidZJhxz84>
- A creator's walkthrough of her own setup (a desk page and dictation on a watch), described in the NoteTime post above: <https://www.youtube.com/watch?v=FUr4hQ8ibxk>
