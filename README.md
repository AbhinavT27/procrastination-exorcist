# Procrastination Exorcist 🕯️

**The task isn't hard. Something is haunting it. Let's name it and get you moving in the next two minutes.**

A free Claude skill for the thing you keep not doing. Tell it the dreaded task (plus the deadline and why you're avoiding it, if you know) and a cheerful, slightly theatrical exorcist **names the demon** behind the avoidance (too big, foggy next step, the scroll pull, boring, fear of judgment, perfectionism, dreading a person, no time) **without shaming you**, then hands back **one exact first action** you can do in under 2 minutes, a **10-minute starter ritual**, a **fill-in-the-blank first line** (call opener, email opener, first-sentence shape), **3-6 chunks sized to the time you have left**, and **check-in times** that skip the middle of the night, with a calendar file so your phone does the nagging. Funny name, serious plan.

![Procrastination Exorcist demo](assets/demo.gif)

## Install

Pick the one that matches how you use Claude. All three are free and take under 2 minutes. No API key, no account beyond your normal Claude login.

### Option A: Claude app or claude.ai (no coding)

1. **Download the skill:** [**procrastination-exorcist.zip**](https://github.com/AbhinavT27/procrastination-exorcist/raw/main/download/procrastination-exorcist.zip)
   Use this file, not GitHub's green "Download ZIP" button. Claude needs the folder inside the ZIP to be named `procrastination-exorcist`, and GitHub's button names it `procrastination-exorcist-main`.
2. **Turn on file creation** (one time): **Settings → Capabilities →** turn on **Code execution and file creation** (called **Create and edit files** in the newer Settings layout).
3. **Upload it:** click **Plugins** in the sidebar (or go to [claude.ai/plugins](https://claude.ai/plugins)) → **Add** → **Upload plugin** → choose `procrastination-exorcist.zip`.
   *If your sidebar still says **Customize**:* **Customize → Skills → + → Create skill → Upload a skill.*
4. It shows up under **Your plugins**. You're done.

### Option B: Claude Code (one command)

```bash
git clone https://github.com/AbhinavT27/procrastination-exorcist ~/.claude/skills/procrastination-exorcist
```

### Option C: any agent (Claude Code, Codex, Cursor and others)

```bash
npx skills add AbhinavT27/procrastination-exorcist
```

## How to use it

**Try the demo first (under a minute):**

```
START demo
```

It exorcises a made-up 650-word scholarship essay due Friday at 5 PM, written by someone who rewrites the first sentence "like twenty times".

**Then use your own.** Just say what you're avoiding, as messily as you like:

```
ugh I need to call my landlord about the leak, he gets annoyed and I hate confrontation. I have 20 minutes before work
```

```
40-question housing form due in 3 days, it's so boring I keep closing the tab
```

## What you get

- **🕯️ The demon:** which of eight avoidance demons has the task (the Perfection Poltergeist, the Confrontation Ghoul, the Fog Wraith...), the exact phrase of yours that gave it away, what it's doing to you, and the counter-move. If you didn't say why, it guesses from the task and asks.
- **⏱️ Your 10-minute starter:** one first action (starts with a verb, 20 words max, under 2 minutes), then a 10-minute timer ritual where stopping when it rings is allowed.
- **📜 First-line script:** the opener for the call, email or text, or the *shape* of a first sentence for an essay, with blanks you fill in. For school work and applications it never writes your sentence for you.
- **🧩 The chunks:** 3-6 steps sized to the time left, each with minutes and a start time. Short tasks (a call, an email) happen right now, back to back. Under an hour left? You get a crunch plan.
- **📅 Check-ins:** 10 minutes from now, the end of your first session, the start of each chunk and a finish line before the deadline. Nothing between 11 PM and 7 AM unless the deadline forces it. Saved as `.exorcist/checkins.ics` for your calendar.
- **🧯 If you stall:** three or four moves for when it slips, the first one aimed at your specific demon.

It also handles a deadline that already passed (plus a heads-up message with blanks), "it's 1:30 AM" (do the starter, then sleep), and deadlines like "tmrw 9", "by the weekend" or "in like 2 days" (and says what it assumed).

## Examples

| Input | What it did |
|---|---|
| Scholarship essay, "it has to be perfect" (the demo) | Named the Perfection Poltergeist from their own words. First action: type the worst possible first sentence on purpose. 5 chunks and 7 check-ins to Friday 5 PM, with a fill-in first line, never their essay. |
| Messy paragraph: call the landlord about a 2-week leak, "I hate confrontation" | The Confrontation Ghoul. A fill-in call opener, the call scheduled inside the 20 minutes before work, and a heads-up that the deadline it read lands on a holiday. |
| "Lab report due tonight 11:59, I keep scrolling" | Read 11:59 as PM, back-to-back 25-minute chunks, a fill-in discussion-section shape, and a finish-line check-in at 11:30 PM. |
| "Can't get out of bed for weeks, nothing matters" | Stopped the productivity plan, answered with care, suggested talking to someone and gave the 988 line. |

Full, unedited outputs from real test runs are in [`tests/runs/`](tests/runs).

## The numbers are checked

```bash
python3 scripts/exorcist.py --demo          # plan the sample, writes .exorcist/plan.json and .exorcist/checkins.ics
python3 scripts/check_exorcist.py reply.md --plan .exorcist/plan.json
```

`check_exorcist.py` fails a reply if a section is missing or out of order, the demon isn't named or the giveaway phrase isn't quoted, there are zero or two first actions, the first action doesn't start with a verb or runs past 20 words, the script has no blanks (or reads like a finished essay), a chunk or check-in is missing, any time, date, weekday or duration isn't in the plan, it uses a shaming phrase ("lazy", "just do it", "no excuses"...), it diagnoses anything, or it promises to remind you itself.

## What's inside

```
SKILL.md                         the skill (instructions Claude follows)
scripts/exorcist.py              reads messy task text and deadlines, names the demon, picks the first action and script,
                                 sizes the chunks, schedules check-ins away from 11 PM - 7 AM, writes plan.json + checkins.ics
scripts/check_exorcist.py        checks a reply against the plan
references/demons.json           the eight demons: trigger phrases, what each is doing, the counter-move
references/tasks.json            task kinds: first actions, fill-in scripts, chunk steps, stall moves
references/banned-phrases.md     words that shame (never used)
references/crisis.md             when the plan stops and what to say instead
references/verbs.txt             verbs a first action may start with
samples/                         made-up tasks: scholarship essay (demo), landlord call, housing form, lab report due tonight
tests/                           unit tests (+ recorded runs)
tools/                           dev scripts (demo GIF, upload ZIP)
```

## Limitations (honest)

- **The demon comes from keyword matching.** It's a good first guess, not psychology. If your words don't give it away, it says it's guessing and asks.
- **Deadlines are read in plain English only,** month/day order, and "next Friday" is read as the coming Friday (it tells you). If it can't read a deadline, it asks instead of guessing.
- **Times assume your local clock.** In some setups Claude's computer runs on a different time zone; it says which time it assumed so you can correct it.
- **It can't ping you.** The check-ins are times for your alarms, a friend, or the calendar file. Claude won't remind you on its own.
- **Not medical advice.** If starting things is hard almost all the time, a doctor or counselor can help more than any ritual. If you mention not wanting to be here or not being able to function for weeks, it drops the plan and talks to you instead.
- **It doesn't write your essay or application,** only the blanks-shaped first line.
- **English only so far, and tested with 4 recorded runs** (see `tests/`), not a large study.
