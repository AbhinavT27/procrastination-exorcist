#!/usr/bin/env python3
"""Turn a dreaded task + deadline into a starter plan: the demon (why you're avoiding it), one first action,
a fill-in first line, 3-6 chunks sized to the time left, and check-in times that skip 11 PM - 7 AM.

Usage:
  python3 scripts/exorcist.py --task "call my landlord about the leak" [--deadline "friday 5pm"] [--why "he gets annoyed"]
                              [--minutes 20] [--now "2026-12-23 14:00"]
  python3 scripts/exorcist.py notes.txt          # free text, or lines like "Task: ...", "Due: ...", "Why: ...", "Minutes: ...", "Now: ..."
  python3 scripts/exorcist.py --demo

Writes .exorcist/plan.json and .exorcist/checkins.ics, prints a digest.
Exit codes: 0 plan written, 2 bad input, 3 crisis stop (respond to the person, not the task).
"""
import argparse
import json
import math
import re
import sys
from datetime import date, datetime, time, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
REF = ROOT / "references"
DEMONS = json.loads((REF / "demons.json").read_text(encoding="utf-8"))
TASKS = json.loads((REF / "tasks.json").read_text(encoding="utf-8"))
VERBS = {l.strip() for l in (REF / "verbs.txt").read_text(encoding="utf-8").splitlines() if l.strip() and not l.startswith("#")}

NIGHT_START, NIGHT_END = 23, 7      # no chunks or check-ins in [23:00, 07:00) unless the deadline forces it
MORNING = time(9, 0)
SHORT_HOURS = 6                     # deadline closer than this: chunks go back to back (5-minute breaks), not spread out
PLAN_DAY = (time(9, 0), time(22, 0))   # later chunks are spread over these hours
WEEKDAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
WD_ABBR = {"mon": 0, "tue": 1, "tues": 1, "wed": 2, "weds": 2, "thu": 3, "thur": 3, "thurs": 3, "fri": 4, "sat": 5, "sun": 6}
MONTHS = {m: i + 1 for i, m in enumerate(["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"])}
NUMWORD = {"a": 1, "an": 1, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9,
           "ten": 10, "twelve": 12, "fifteen": 15, "twenty": 20, "thirty": 30, "forty": 40, "forty-five": 45, "ninety": 90, "couple": 2, "few": 3}

DANGER = re.compile(r"\b(kill(?:ing)? myself|end it all|end my life|(?:don'?t|do not) want to (?:be here|live|exist|wake up)|want to die|wanna die|"
                    r"suicid\w*|self[- ]harm\w*|hurt(?:ing)? myself|cut(?:ting)? myself|no reason to live|better off without me|"
                    r"better off dead)\b", re.I)
STRUGGLING = re.compile(r"\b((?:can'?t|cannot|haven'?t been able to) (?:get|got) out of bed (?:for|in) (?:weeks|days|a week|a month|months)|"
                        r"(?:haven'?t|have not) (?:left|gotten out of) (?:my )?(?:bed|room|the house) (?:for|in) (?:weeks|days|a week|a month)|"
                        r"nothing matters(?: anymore)?|(?:i )?feel (?:so )?hopeless|what'?s the point of (?:anything|living|any of it)|"
                        r"can'?t (?:function|go on|keep going like this)|can'?t stop crying|want to disappear|empty inside)\b", re.I)
HEALTH = re.compile(r"\b(adhd|add\b|depress\w*|anxiety|anxious disorder|executive dysfunction|bipolar|ocd|autis\w*|burn ?out|burnt out|meds|medication)\b", re.I)


class ExorcistError(ValueError):
    pass


# ---------------------------------------------------------------- time helpers

def fmt_clock(dt):
    h = dt.hour % 12 or 12
    return f"{h}:{dt.minute:02d} {'AM' if dt.hour < 12 else 'PM'}"


def fmt_dt(dt):
    return f"{dt.strftime('%a')} {dt.strftime('%b')} {dt.day}, {fmt_clock(dt)}"


def fmt_span(minutes):
    m = int(round(abs(minutes)))
    d, rem = divmod(m, 1440)
    h, mm = divmod(rem, 60)
    parts = []
    if d:
        parts.append(f"{d} day{'s' if d != 1 else ''}")
    if h:
        parts.append(f"{h} hour{'s' if h != 1 else ''}")
    if mm and not d:
        parts.append(f"{mm} minute{'s' if mm != 1 else ''}")
    return ", ".join(parts) or "0 minutes"


def is_night(dt):
    return dt.hour >= NIGHT_START or dt.hour < NIGHT_END


def ceil15(dt):
    dt = dt.replace(second=0, microsecond=0)
    add = (-dt.minute) % 15
    return dt + timedelta(minutes=add)


def parse_now(s):
    s = s.strip().replace("T", " ")
    for f in ("%Y-%m-%d %H:%M", "%Y-%m-%d %H:%M:%S", "%Y-%m-%d"):
        try:
            return datetime.strptime(s, f)
        except ValueError:
            pass
    raise ExorcistError(f"couldn't read --now '{s}'. Use YYYY-MM-DD HH:MM")


def parse_clock(s):
    """Return (time, phrase) for the first clock time or time-of-day word in s, or (None, None)."""
    m = re.search(r"\b(\d{1,2})(?::(\d{2}))?\s*(a\.?m\.?|p\.?m\.?)(?![a-z])", s, re.I)
    if m:
        h, mi = int(m.group(1)), int(m.group(2) or 0)
        pm = m.group(3).lower().startswith("p")
        if not (1 <= h <= 12 and mi < 60):
            raise ExorcistError(f"'{m.group(0)}' isn't a real time")
        h = h % 12 + (12 if pm else 0)
        return time(h, mi), m.group(0)
    m = re.search(r"\b([01]?\d|2[0-3]):([0-5]\d)\b", s)
    if m:
        return time(int(m.group(1)), int(m.group(2))), m.group(0)
    m = re.search(r"(?:\bat\s+|\b(?:tomorrow|tmrw|tmr|today|tonight|monday|tuesday|wednesday|thursday|friday|saturday|sunday|mon|tue|tues|wed|thu|thurs|fri|sat|sun)\s+)"
                  r"(\d{1,2})\b(?!\s*(?:/|-|:|st\b|nd\b|rd\b|th\b|days?|hours?|hrs?|min|weeks?|questions?|pages?))", s, re.I)
    if m and 1 <= int(m.group(1)) <= 12:
        h = int(m.group(1))
        h = h if 7 <= h <= 11 else (12 if h == 12 else h + 12)
        return time(h, 0), m.group(0).strip() + " (no am/pm: read as " + fmt_clock(datetime(2000, 1, 1, h, 0)) + ")"
    for word, t in (("noon", time(12, 0)), ("midday", time(12, 0)), ("midnight", time(23, 59)), ("end of (?:the )?day", time(17, 0)),
                    ("eod", time(17, 0)), ("close of business", time(17, 0)), ("cob", time(17, 0)), ("morning", time(9, 0)),
                    ("afternoon", time(15, 0)), ("evening", time(19, 0)), ("tonight", time(23, 59))):
        m = re.search(rf"\b{word}\b", s, re.I)
        if m:
            return t, m.group(0)
    return None, None


def us_holiday(d):
    """Name of a major US holiday on date d (when people are hard to reach), or None. Kept short on purpose."""
    fixed = {(1, 1): "New Year's Day", (7, 4): "the Fourth of July", (12, 24): "Christmas Eve", (12, 25): "Christmas Day",
             (12, 31): "New Year's Eve"}
    if (d.month, d.day) in fixed:
        return fixed[(d.month, d.day)]
    if d.month == 11 and d.weekday() == 3 and 22 <= d.day <= 28:   # fourth Thursday of November
        return "Thanksgiving"
    return None


def next_weekday(today, wd, allow_today=True):
    delta = (wd - today.weekday()) % 7
    if delta == 0 and not allow_today:
        delta = 7
    return today + timedelta(days=delta)


def parse_deadline(text, now):
    """Read a deadline phrase. Returns (datetime or None, [assumptions])."""
    s = text.strip().lower()
    s = re.sub(r"^(?:it'?s\s+|is\s+)?(?:due|by|before|on|at|until|till|deadline(?: is)?:?)\s+", "", s)
    s = re.sub(r"\bthis coming\s+", "", s).strip()
    notes = []
    today = now.date()
    if not s:
        return None, notes
    m = re.search(r"\bin\s+(?:like\s+|about\s+|around\s+|roughly\s+|maybe\s+|just\s+|only\s+)?(\d+|a|an|one|two|three|four|five|six|seven|eight|nine|ten|twelve|fifteen|twenty|thirty|forty|forty-five|ninety|a couple of|a few|couple|few|half an)\s*"
                  r"(minutes?|mins?|hours?|hrs?|days?|weeks?)\b", s)
    if m:
        q = m.group(1).replace("a couple of", "couple").replace("a few", "few")
        n = 0.5 if q == "half an" else (int(q) if q.isdigit() else NUMWORD[q])
        unit = m.group(2)
        if unit.startswith("min"):
            return now + timedelta(minutes=n), notes
        if unit.startswith(("hour", "hr")):
            return now + timedelta(hours=n), notes
        days = n * (7 if unit.startswith("week") else 1)
        d = today + timedelta(days=days)
        t, _ = parse_clock(s)
        if t is None:
            notes.append(f"\"{m.group(0)}\" read as the end of {d.strftime('%a %b')} {d.day}, 11:59 PM")
            t = time(23, 59)
        return datetime.combine(d, t), notes

    d, t = None, None
    t, tphrase = parse_clock(s)
    # explicit dates
    m = re.search(r"\b(\d{4})-(\d{1,2})-(\d{1,2})\b", s)
    if m:
        d = date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
    if d is None:
        m = re.search(r"\b(\d{1,2})/(\d{1,2})(?:/(\d{2,4}))?\b", s)
        if m:
            mo, dy = int(m.group(1)), int(m.group(2))
            yr = int(m.group(3)) if m.group(3) else today.year
            yr = yr + 2000 if yr < 100 else yr
            try:
                d = date(yr, mo, dy)
            except ValueError:
                raise ExorcistError(f"'{m.group(0)}' isn't a real date (dates are read month/day)")
            if not m.group(3) and d < today - timedelta(days=60):
                d = date(yr + 1, mo, dy)
    if d is None:
        m = re.search(r"\b(jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*\.?\s+(\d{1,2})(?:st|nd|rd|th)?\b|"
                      r"\b(\d{1,2})(?:st|nd|rd|th)?\s+(?:of\s+)?(jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*\b", s)
        if m:
            mon = (m.group(1) or m.group(4))[:3]
            dy = int(m.group(2) or m.group(3))
            try:
                d = date(today.year, MONTHS[mon], dy)
            except ValueError:
                raise ExorcistError(f"'{m.group(0)}' isn't a real date")
            if d < today - timedelta(days=60):
                d = date(today.year + 1, MONTHS[mon], dy)
    if d is None:
        if re.search(r"\bday after tomorrow\b", s):
            d = today + timedelta(days=2)
        elif re.search(r"\b(?:tomorrow|tmrw|tmr|tomorow)\b", s):
            d = today + timedelta(days=1)
        elif re.search(r"\byesterday\b", s):
            d = today - timedelta(days=1)
        elif re.search(r"\b(?:today|tonight|tn)\b", s):
            d = today
        elif re.search(r"\bend of (?:the )?month\b", s):
            nxt = date(today.year + (today.month == 12), today.month % 12 + 1, 1)
            d = nxt - timedelta(days=1)
            notes.append("\"end of the month\" read as the last day of the month")
        elif re.search(r"\b(?:by|before) (?:the )?weekend\b|\bend of (?:the )?week\b|\beow\b", text.lower()):
            d = next_weekday(today, 4)
            if t is None:
                t = time(17, 0)
                notes.append("\"by the weekend / end of the week\" read as Friday 5:00 PM")
        elif re.search(r"\b(?:this |the |over the )?weekend\b", s):
            d = next_weekday(today, 6)
            if t is None:
                t = time(21, 0)
                notes.append("\"the weekend\" read as Sunday 9:00 PM")
        elif re.search(r"\bnext week\b", s):
            d = next_weekday(today, 4, allow_today=False)
            if d - today < timedelta(days=7):
                d += timedelta(days=7)
            notes.append("\"next week\" read as Friday of next week")
        else:
            m = re.search(r"\b(next\s+)?(monday|tuesday|wednesday|thursday|friday|saturday|sunday|mon|tues?|weds?|thu(?:rs?)?|fri|sat|sun)\b", s)
            if m:
                key = m.group(2)
                wd = WEEKDAYS.index(key) if key in WEEKDAYS else WD_ABBR[key]
                d = next_weekday(today, wd, allow_today=not m.group(1))
                if d == today and t is not None and datetime.combine(d, t) <= now:
                    d += timedelta(days=7)
                if m.group(1):
                    notes.append(f"\"{m.group(0).strip()}\" read as {d.strftime('%a %b')} {d.day}; say so if you meant the week after")
    if d is None and t is None:
        return None, notes
    # a clock time with no am/pm (11:59, "at 9"): "tonight"/"this evening" means PM; otherwise prefer the next time it comes round
    hm = t is not None and tphrase and re.fullmatch(r"\d{1,2}:\d{2}", tphrase)
    ambiguous = bool(hm and 1 <= int(tphrase.split(":")[0]) <= 11) or bool(t and tphrase and "no am/pm" in tphrase and 7 <= t.hour <= 11)
    if ambiguous:
        label = tphrase.split(" (")[0]
        day = d or today
        pm = time(t.hour + 12, t.minute)
        evening = re.search(r"\b(?:tonight|tonite|tn|this evening|evening|night)\b", s)
        if evening:
            t = pm
            notes.append(f"\"{label}\" with \"{evening.group(0)}\" read as {fmt_clock(datetime.combine(day, pm))}")
            tphrase = label
        elif day == today and datetime.combine(day, t) <= now:
            notes.append(f"\"{label}\" has no am/pm and {fmt_clock(datetime.combine(day, t))} has passed, so read it as {fmt_clock(datetime.combine(day, pm))} today")
            t, d, tphrase = pm, today, label
        elif hm:
            notes.append(f"\"{label}\" has no am/pm, so read it as {fmt_clock(datetime.combine(day, t))}")
    if d is None:
        d = today
        if datetime.combine(d, t) <= now:
            d += timedelta(days=1)
            notes.append(f"{tphrase} has already passed today, so read it as tomorrow")
    if t is None:
        t = time(23, 59)
        notes.append("no time given, so assumed 11:59 PM")
    elif tphrase and "no am/pm" in tphrase:
        notes.append(f"\"{tphrase.split(' (')[0]}\" has no am/pm, so read it as {fmt_clock(datetime.combine(d, t))}")
    elif tphrase and tphrase.lower() == "midnight":
        notes.append("\"midnight\" read as 11:59 PM that day")
    return datetime.combine(d, t), notes


# ---------------------------------------------------------------- reading the input

KV = re.compile(r"^\s*(task|todo|to do|what|deadline|due|when|why|reason|because|minutes|time|time available|now|today)\s*[:=]\s*(.*)$", re.I)


def read_blob(text):
    """Split a pasted note into task / deadline / why / minutes / now. Lines like 'Task: ...' win; the rest is task text."""
    fields, rest = {}, []
    for line in text.replace("\r\n", "\n").split("\n"):
        m = KV.match(line)
        if m and m.group(2).strip():
            k = m.group(1).lower()
            k = {"todo": "task", "to do": "task", "what": "task", "due": "deadline", "when": "deadline", "reason": "why",
                 "because": "why", "time": "minutes", "time available": "minutes", "today": "now"}.get(k, k)
            fields[k] = (fields.get(k, "") + " " + m.group(2).strip()).strip()
        elif line.strip() and not line.strip().startswith("#"):
            rest.append(line.strip())
    if rest:
        fields["task"] = (fields.get("task", "") + " " + " ".join(rest)).strip()
    return fields


def find_deadline_phrase(text):
    m = re.search(r"\b(?:due|deadline(?: is)?:?|has to be (?:in|done|sent|submitted) by|needs to be (?:in|done|sent|submitted) by|"
                  r"must be (?:in|done|sent|submitted) by|by|before|until|till)\s+([^,.;!?\n()]+)", text, re.I)
    cands = []
    if m:
        cands.append(m.group(0))
    m2 = re.search(r"\bin\s+(?:like\s+|about\s+|around\s+|roughly\s+|maybe\s+|just\s+)?(?:\d+|a|an|one|two|three|four|five|six|seven|ten|a couple of|a few|half an)\s*(?:minutes?|mins?|hours?|hrs?|days?|weeks?)\b(?!\s+ago)", text, re.I)
    if m2:
        cands.append(m2.group(0))
    m3 = re.search(r"\b(?:today|tonight|tomorrow|tmrw|(?:next |this )?(?:monday|tuesday|wednesday|thursday|friday|saturday|sunday))\b[^,.;!?\n]{0,14}", text, re.I)
    if m3:
        cands.append(m3.group(0))
    out = []
    for c in cands:
        c = re.split(r"\s(?:and|but|because|cause|cuz|so|since|which|it'?s|i'?m|i|if)\b", c, flags=re.I)[0].strip()
        if c:
            out.append(c)
    return out


def find_minutes(text):
    m = re.search(r"\b(?:have|got|only|free|spare|with|maybe)\s+(?:like\s+|about\s+|maybe\s+|around\s+|roughly\s+|only\s+)?"
                  r"(\d+|ten|fifteen|twenty|thirty|forty|forty-five|ninety|an|a|half an|one|two)\s*(min(?:ute)?s?|hours?|hrs?)\b(?!\s+(?:left|until|till|ago))", text, re.I)
    if not m:
        m = re.search(r"\b(\d+)\s*(min(?:ute)?s?|hours?|hrs?)\s+(?:free|to spare|before (?:work|class|my shift|practice|dinner|bed))", text, re.I)
    if not m:
        return None
    q = m.group(1).lower()
    n = 0.5 if q == "half an" else (int(q) if q.isdigit() else NUMWORD.get(q, 1))
    return int(round(n * (60 if m.group(2).lower().startswith("h") else 1)))


AVOID_CUE = re.compile(r"\b(?:avoid\w*|putting (?:it|this|that) off|put(?:ting)? (?:it|this|that)? ?off|keep (?:not|putting|avoiding|scrolling|"
                       r"checking|getting distracted|stalling)|kept (?:not|putting|avoiding)|procrastinat\w*|dread\w*|scared|afraid|terrified|"
                       r"nervous|anxious|worried|hate|can'?t (?:make|bring|get) myself|don'?t know (?:where|how|what)|no idea|overwhelm\w*|"
                       r"too (?:big|much|long|hard)|perfect\w*|boring|tedious|(?:haven'?t|havent|have not) (?:even )?(?:opened|started|looked|touched|begun)|"
                       r"doom ?scroll\w*|scrolling|distract\w*|embarrass\w*|judg\w*|stuck|confus\w*)", re.I)
BECAUSE = re.compile(r"\b(?:because|cause|cuz|bc|since)\b\s*", re.I)


def extract_why(text):
    """Pull the 'why I'm avoiding it' words out of a free-text message, in their words. '' if there's none."""
    flat = re.sub(r"\s+", " ", text.replace("\r", " ")).strip()
    flat = re.sub(r"\b(Dr|Mr|Mrs|Ms|Mx|Prof|St|Jr|Sr)\.", r"\1<dot>", flat)
    out = []
    for sent in re.split(r"(?<=[.!?])\s+|\n+", flat):
        sent = sent.replace("<dot>", ".").strip().rstrip(".!? ")
        cue = AVOID_CUE.search(sent)
        if not cue:
            continue
        bec = BECAUSE.search(sent, cue.start())
        if bec and sent[bec.end():].strip():          # "I keep not calling because <reason>"
            out.append(sent[bec.end():].strip())
            continue
        parts = re.split(r",\s*|\s+(?:and|but)\s+", sent)
        for i, part in enumerate(parts):              # drop leading clauses that are the task or deadline
            if AVOID_CUE.search(part):
                start = sum(len(x) for x in parts[:i])
                out.append(sent[sent.find(part, start if i else 0):].strip())
                break
    return ". ".join(out)


def first_clause(task):
    t = re.sub(r"\b(Dr|Mr|Mrs|Ms|Mx|Prof|St|Jr|Sr)\.", r"\1", task.strip())
    for _ in range(4):
        t = re.sub(r"^(?:ugh+|okay|ok|so|help|pls|please|hi|hey|um+|uh+|honestly|basically)\b[,!. ]*", "", t, flags=re.I)
    t = re.sub(r"^(?:i\s+)?(?:really\s+)?(?:need|have|gotta|got|must|should|keep avoiding|keep putting off|have been avoiding|'ve been avoiding|"
               r"am avoiding|'m avoiding|can'?t make myself|can'?t bring myself)\s*(?:to\s+)?", "", t, flags=re.I)
    t = re.split(r"[,.;!?(\n]|\s+-\s+|\b(?:due|by|before|because|but|and i|since|deadline)\b", t, flags=re.I)[0].strip()
    t = re.sub(r"^(?:to\s+)", "", t, flags=re.I)
    return t


STOPTAIL = {"for", "the", "to", "a", "an", "about", "on", "of", "in", "with", "my", "at", "from", "dr", "mr", "mrs", "ms", "mx", "prof", "professor", "your", "lol", "pls", "please", "ugh"}


def trim_tail(words):
    words = list(words)
    while words and words[-1].lower().strip(".,!?") in STOPTAIL:
        words.pop()
    return words


def short_name(task):
    clause = first_clause(use_names(task))
    head = re.split(r"\s(?:for|about|regarding|on|with)\s", clause, maxsplit=1, flags=re.I)[0]
    if len(head.split()) >= 3:
        clause = head
    words = trim_tail(clause.split()[:8])
    s = " ".join(words) if words else "the task"
    s = re.sub(r"\bmy\b", "your", s, flags=re.I)
    s = re.sub(r"\bI\b", "you", s)
    return s.strip() or "the task"


def youify(s):
    return re.sub(r"\bmy\b", "your", re.sub(r"\bour\b", "your", s, flags=re.I), flags=re.I)


TITLES = r"(?:dr|mr|mrs|ms|mx|prof|professor|coach|dean|officer)"


NAME = rf"(?:(?i:{TITLES})\.?\s+[A-Z][\w'-]*|(?!I['’])[A-Z][\w'-]+(?:\s+(?!I\b)[A-Z][\w'-]+)?)"


def use_names(task):
    """'my landlord (Mr. Quillfeather)' / 'my landlord, Mr. Quillfeather' -> 'Mr. Quillfeather': keep the name they gave."""
    role = r"(?:my|our|the)\s+(?:[a-z][\w-]*\s+)?([a-z][\w-]*)"

    def keep(m):
        noun, name = m.group(1), m.group(2)
        if re.fullmatch(TITLES, noun, re.I) and not re.match(rf"(?i:{TITLES})\b", name):
            return noun.capitalize() + " " + name      # 'my professor Lindqvist' -> 'Professor Lindqvist'
        return name
    t = re.sub(rf"\b{role}\s*\(\s*({NAME})\s*\)", keep, task)
    t = re.sub(rf"\b{role}(?:,\s*|\s+)({NAME})(?=[\s,.;!?)]|$)", keep, t)
    return t


def find_person(task):
    task = use_names(task)
    m = re.search(rf"\b(?:call|phone|ring|email|e-mail|text|message|dm|ask|tell|reply to|respond to|write to|talk to|follow up with)\s+"
                  rf"((?:my|the|our)\s+)?((?i:{TITLES})\.?\s+[A-Z][\w'-]*|[A-Z][\w'.-]*(?:\s+[A-Z][\w'.-]*)?|"
                  rf"[a-z]+(?:\s+(?:manager|office|advisor|adviser|teacher|professor|landlord|boss|doctor|dentist))?)", task)
    if not m:
        return None, None
    who = m.group(2).strip()
    if who.lower() in {"about", "back", "it", "up", "them", "him", "her", "for", "to", "a", "an", "someone", "people", "in", "out", "myself", "me", "i"}:
        return None, None
    if re.match(rf"(?i:{TITLES})\.?\s+[A-Z]", who):
        who = who[0].upper() + who[1:]
        return who, who
    if re.match(r"[A-Z]", who) and not m.group(1):
        return who, who
    det = (m.group(1) or "").strip().lower()
    return (("your " if det in ("my", "our") else "the " if det == "the" else "") + who).strip(), None


def find_topic(task):
    m = re.search(r"\b(?:about|regarding|re:|concerning|asking for|asking about|to ask for)\s+([^,.;!?\n()]+)", task, re.I)
    if not m:
        return None
    t = re.split(r"\b(?:and|but|because|cause|since|before|so|which|it'?s|i'?m|i)\b", m.group(1), flags=re.I)[0].strip()
    words = t.split()[:7]
    return " ".join(words) if words else None   # kept in their words: it goes into lines they'll say


def classify(patterns, texts):
    """texts: list of (text, weight). Returns (score, [matched phrases])."""
    score, phrases = 0, []
    for p in patterns:
        rx = re.compile(p, re.I)
        for text, w in texts:
            for m in rx.finditer(text):
                score += w
                ph = m.group(0).strip()
                if ph.lower() not in [x.lower() for x in phrases]:
                    phrases.append(ph)
    return score, phrases


def task_kind(task):
    head = " ".join(first_clause(task).split()[:4])
    best, scores = "generic", {}
    for k in TASKS["order"]:
        sc, ph = classify(TASKS["kinds"][k]["patterns"], [(task, 1)])
        hsc, _ = classify(TASKS["kinds"][k]["patterns"], [(head, 1)])
        if sc:
            scores[k] = {"score": sc + 2 * min(hsc, 1), "matched": ph}
    if scores:
        best = max(TASKS["order"], key=lambda k: (scores.get(k, {}).get("score", 0), -TASKS["order"].index(k)))
    return best, scores


def demon_of(task, why, kind):
    texts = [(task, 1)] + ([(why, 2)] if why else [])
    found = []
    for k in DEMONS["order"]:
        sc, ph = classify(DEMONS["demons"][k]["patterns"], texts)
        if sc:
            found.append((sc, -DEMONS["order"].index(k), k, ph))
    found.sort(reverse=True)
    if found:
        k, ph = found[0][2], found[0][3]
        main = {"type": k, "name": DEMONS["demons"][k]["name"], "phrases": ph[:3], "inferred": False}
        others = [{"type": f[2], "name": DEMONS["demons"][f[2]]["name"], "phrases": f[3][:2]} for f in found[1:3]]
    else:
        k = DEMONS["inferred_from_kind"].get(kind, "unclear")
        main = {"type": k, "name": DEMONS["demons"][k]["name"], "phrases": [], "inferred": True}
        others = []
    main["reason"] = DEMONS["demons"][k]["reason"]
    main["counter"] = DEMONS["demons"][k]["counter"]
    return main, others


# ---------------------------------------------------------------- planning

def fill(tpl, person, person_short, topic, short):
    s = tpl
    s = s.replace("{person}'s", f"{person}'s" if person else "the")
    s = s.replace("to {person}", f"to {person}" if person else "to ___")
    s = s.replace("{person_short}", person_short or "___")
    s = s.replace("{person}", person or "___")
    s = s.replace("{topic}", topic or "___")
    s = s.replace("{short}", short)
    return s


def first_action_for(kind, demon_type, person, topic, short):
    k = TASKS["kinds"][kind]
    tpl = k.get("first_action_by_demon", {}).get(demon_type, k["first_action"])
    act = fill(tpl, person, None, topic, " ".join(trim_tail(short.split()[:4])) or "the task")
    if len(act.split()) > 20:  # long names: fall back to the plain template
        act = fill(tpl, None, None, None, "your task")
    return act


def merge_steps(steps, n):
    """Keep n steps: the last (finish/submit) stays alone, the others are split into even, in-order groups."""
    steps = list(steps)
    if len(steps) <= n:
        return steps
    head, groups = steps[:-1], []
    size, extra = divmod(len(head), n - 1)
    i = 0
    for g in range(n - 1):
        k = size + (1 if g < extra else 0)
        part = head[i:i + k]
        i += k
        groups.append(part[0] + "".join(" + " + x[0].lower() + x[1:] for x in part[1:]))
    return groups + [steps[-1]]


def mode_for(now, deadline):
    if deadline is None:
        return "no_deadline"
    left = (deadline - now).total_seconds() / 60
    if left <= 0:
        return "passed"
    if left <= 20:
        return "last_minutes"
    if left < 60:
        return "under_1h"
    if left < 24 * 60:
        return "today"
    return "normal"


def chunk_count(mode, left_min):
    if mode in ("passed", "under_1h", "last_minutes"):
        return 3
    if mode == "no_deadline":
        return 4
    if left_min < 24 * 60:
        return 4
    if left_min < 72 * 60:
        return 5
    return 6


def push_out_of_night(start, dur, deadline):
    """Move a chunk that would touch 11 PM - 7 AM to 9 AM (or 7 AM) if it still ends before the deadline."""
    end = start + timedelta(minutes=dur)
    late = datetime.combine(start.date(), time(NIGHT_START, 0))
    if not is_night(start) and end <= late:
        return start, False
    day = start.date() + timedelta(days=1) if start.hour >= NIGHT_END else start.date()
    for t in (MORNING, time(NIGHT_END, 0)):
        cand = datetime.combine(day, t)
        if deadline is None or cand + timedelta(minutes=dur) <= deadline:
            return cand, False
    return start, True


def waking_timeline(a, b):
    """Daytime pieces (9:00 AM - 10:00 PM) between a and b, used to spread chunks over waking hours only."""
    out, day = [], a.date()
    while day <= b.date():
        lo = max(a, datetime.combine(day, PLAN_DAY[0]))
        hi = min(b, datetime.combine(day, PLAN_DAY[1]))
        if hi > lo:
            out.append((lo, hi))
        day += timedelta(days=1)
    return out


def at_offset(timeline, minutes):
    for lo, hi in timeline:
        span = (hi - lo).total_seconds() / 60
        if minutes <= span:
            return lo + timedelta(minutes=minutes)
        minutes -= span
    return timeline[-1][1]


def build_plan(task, deadline_text=None, why=None, minutes=None, now=None, raw=None):
    task = (task or "").strip()
    why = (why or "").strip()
    if not task or not re.search(r"[A-Za-z]{2,}", task):
        raise ExorcistError("tell me the task you're avoiding, in a few words (for example: 'call my landlord about the leak')")
    if len(task) > 4000:
        raise ExorcistError("that's a lot of text for one task: pick the one you're avoiding most and run it alone")
    now = (now or datetime.now()).replace(second=0, microsecond=0)
    why_extracted = False
    if not why:
        why = extract_why(task)
        why_extracted = bool(why)
    alltext = task + " " + why
    hit = DANGER.search(alltext) or STRUGGLING.search(alltext)
    if hit:
        return {"crisis": True, "level": "danger" if DANGER.search(alltext) else "struggling", "signal": hit.group(0),
                "now": now.isoformat(timespec="minutes"), "input": {"task": task, "why": why}}

    # deadline
    deadline, notes, unparsed = None, [], None
    if deadline_text:
        deadline, notes = parse_deadline(deadline_text, now)
        if deadline is None:
            unparsed = deadline_text
    else:
        for cand in find_deadline_phrase(task + ". " + why):
            try:
                deadline, notes = parse_deadline(cand, now)
            except ExorcistError:
                deadline = None
            if deadline:
                deadline_text = cand
                break
    if minutes is None:
        minutes = find_minutes(alltext)
    if minutes is not None and minutes <= 0:
        raise ExorcistError("minutes available has to be more than 0")

    kind, kind_scores = task_kind(task)
    demon, others = demon_of(task, why, kind)
    person, person_short = find_person(task)
    topic = find_topic(task)
    short = short_name(task)
    school = bool(re.search(TASKS["school_words"], alltext, re.I)) and kind in ("writing", "applying")
    personal = bool(re.search(TASKS["personal_words"], alltext, re.I))
    mode = mode_for(now, deadline)
    left = (deadline - now).total_seconds() / 60 if deadline else None

    # session length and the horizon we plan inside
    late_night = is_night(now) and (deadline is None or left > 12 * 60)
    session = int(max(10, min(120, minutes or 25)))
    first_len = 10 if late_night else session
    tips = []
    if mode == "passed":
        horizon = now + timedelta(hours=24)
    elif mode == "no_deadline":
        horizon = now + timedelta(days=3)
    else:
        horizon = deadline
    span = (horizon - now).total_seconds() / 60
    buffer = 0 if mode in ("under_1h", "last_minutes") else max(5, min(span * 0.1, 12 * 60))
    finish_by = horizon - timedelta(minutes=buffer)
    if buffer:
        finish_by = finish_by.replace(minute=finish_by.minute - finish_by.minute % 15, second=0, microsecond=0)

    # chunks
    kdef = TASKS["kinds"][kind]
    crunch = mode in ("passed", "under_1h", "last_minutes")
    steps = kdef.get("crunch") if crunch and kdef.get("crunch") else kdef["chunks"]
    n = max(3, min(len(steps), chunk_count(mode, span)))
    titles = merge_steps(steps, n)
    chunks = []
    front = kdef.get("front_load") if not late_night and mode not in ("under_1h", "last_minutes") else None
    if front:
        # short task: do the first chunks right now, back to back; spread whatever doesn't fit in the minutes they have
        window = minutes or sum(front)
        t, i = now, 0
        while i < n and (i == 0 or (t - now).total_seconds() / 60 + front[i] <= window):
            chunks.append({"n": i + 1, "title": titles[i], "minutes": front[i], "start": t})
            t += timedelta(minutes=front[i])
            i += 1
        if i < n:
            stop = min(finish_by, t + timedelta(hours=24))
            timeline = waking_timeline(t + timedelta(minutes=60), stop - timedelta(minutes=front[n - 1]))
            total = sum((b - a).total_seconds() / 60 for a, b in timeline)
            prev_end = t
            for j in range(i, n):
                st = at_offset(timeline, total * (j - i + 1) / (n - i + 1)) if timeline and total > 0 else prev_end + timedelta(minutes=5)
                st = max(ceil15(st), ceil15(prev_end + timedelta(minutes=5)))
                st, forced = push_out_of_night(st, front[j], horizon if mode != "no_deadline" else None)
                chunks.append({"n": j + 1, "title": titles[j], "minutes": front[j], "start": st, "night_forced": forced})
                prev_end = st + timedelta(minutes=front[j])
    elif mode in ("under_1h", "last_minutes"):
        usable = max(3, int(span) - (2 if mode == "last_minutes" else 5))
        first = min(10, usable // 2) if mode == "last_minutes" else min(10, usable // 3 + 1) if usable < 30 else 10
        first = max(2, first)
        rest = max(1, (usable - first) // (n - 1))
        if rest >= 5:
            rest -= rest % 5
        durs = [first] + [rest] * (n - 1)
        t = now
        for i, (ti, du) in enumerate(zip(titles, durs), 1):
            chunks.append({"n": i, "title": ti, "minutes": du, "start": t})
            t = t + timedelta(minutes=du)
    else:
        durs = [first_len] + [session] * (n - 1)
        need = sum(durs) + 10 * (n - 1)
        window = (finish_by - now).total_seconds() / 60
        if need > window:  # tight: shrink sessions, back to back with 5-minute breaks
            each = max(10, int((window - 5 * (n - 1)) / n))
            each -= each % 5
            durs = [min(first_len, max(10, each))] + [max(10, each)] * (n - 1)
        chunks.append({"n": 1, "title": titles[0], "minutes": durs[0], "start": now})
        end1 = now + timedelta(minutes=durs[0])
        last_start = finish_by - timedelta(minutes=durs[-1])
        timeline = waking_timeline(end1 + timedelta(minutes=5), last_start)
        total = sum((b - a).total_seconds() / 60 for a, b in timeline)
        prev_end = end1
        # time is short (deadline within SHORT_HOURS): no spreading out, chunks run back to back with 5-minute breaks
        short_on_time = mode == "today" and left <= SHORT_HOURS * 60
        for i in range(2, n + 1):
            if short_on_time:
                st = prev_end + timedelta(minutes=5)
                chunks.append({"n": i, "title": titles[i - 1], "minutes": durs[i - 1], "start": st, "night_forced": False})
                prev_end = st + timedelta(minutes=durs[i - 1])
                continue
            if timeline and total > 0:
                st = at_offset(timeline, total * (i - 1) / (n - 1))
            else:  # no daytime left before the deadline: back to back
                st = prev_end + timedelta(minutes=5)
            st = max(ceil15(st), ceil15(prev_end + timedelta(minutes=5)))
            st, forced = push_out_of_night(st, durs[i - 1], horizon if mode != "no_deadline" else None)
            if st < prev_end + timedelta(minutes=5):
                st = ceil15(prev_end + timedelta(minutes=5))
            chunks.append({"n": i, "title": titles[i - 1], "minutes": durs[i - 1], "start": st, "night_forced": forced})
            prev_end = st + timedelta(minutes=durs[i - 1])
    for c in chunks:
        c["end"] = c["start"] + timedelta(minutes=c["minutes"])
        c.setdefault("night_forced", False)
        if c["n"] > 1 and is_night(c["start"]):
            c["night_forced"] = True

    if late_night and len(chunks) > 1:
        tips.append(f"it's late: the plan is the 10-minute starter now, then sleep; the next chunk is {fmt_dt(chunks[1]['start'])}")

    # check-ins
    checkins = []

    def add_ci(at, q, why_tag):
        at = at.replace(second=0, microsecond=0)
        if any(abs((x["at"] - at).total_seconds()) < 5 * 60 for x in checkins):
            return
        checkins.append({"at": at, "question": q, "kind": why_tag})

    if mode != "last_minutes":
        add_ci(now + timedelta(minutes=10), "Did the first action happen? Is the 10-minute timer done?", "starter")
    if chunks[0]["minutes"] > 10 or mode == "last_minutes":
        add_ci(chunks[0]["end"], f"End of the first session. What got done? Write the next tiny step for \"{chunks[1]['title']}\".", "session")
    if front:
        for c in chunks[1:]:
            if c["start"] - chunks[c["n"] - 2]["end"] <= timedelta(minutes=1):  # done right now, back to back
                add_ci(c["end"], f"Chunk {c['n']} done? ({c['title']})", "session")
    later = [c for c in chunks[1:] if not front or c["start"] - chunks[c["n"] - 2]["end"] > timedelta(minutes=1)]
    for c in later:
        add_ci(c["start"], f"Time for chunk {c['n']}: {c['title']}. Start a {c['minutes']}-minute timer.", "chunk")
    if mode in ("under_1h", "last_minutes"):
        add_ci(chunks[-1]["end"], "Submitted? If not, send what you have now. Done beats perfect right now.", "finish")
    elif mode != "no_deadline" and deadline:
        fin = finish_by if mode != "passed" else chunks[-1]["end"]
        add_ci(fin, "Finish line: is it sent / submitted / done? If not, what's the one thing left?", "finish")
    checkins.sort(key=lambda x: x["at"])
    if len(checkins) > 7:  # keep the first two, the last, and spread the rest
        keep = checkins[:2] + checkins[2:-1][::max(1, math.ceil((len(checkins) - 3) / 4))][:4] + checkins[-1:]
        checkins = sorted({id(x): x for x in keep}.values(), key=lambda x: x["at"])
    for ci in checkins:
        ci["night_forced"] = is_night(ci["at"]) and ci["kind"] not in ("starter", "session")

    # major US holidays: the reply can warn that people may be hard to reach
    holidays = []
    dated = ([("the deadline", deadline)] if deadline and mode != "passed" else []) + [("a check-in", c["at"]) for c in checkins]
    for what, dt in dated:
        name = us_holiday(dt.date())
        if not name:
            continue
        hit = next((h for h in holidays if h["date"] == dt.date().isoformat()), None)
        if hit:
            if what not in hit["what"]:
                hit["what"].append(what)
            continue
        holidays.append({"date": dt.date().isoformat(), "name": name, "what": [what]})
    for h in holidays:
        d0 = date.fromisoformat(h["date"])
        tips.append(f"{d0.strftime('%a %b')} {d0.day} is {h['name']} ({' and '.join(h['what'])} land{'s' if len(h['what']) == 1 else ''} on it): "
                    "offices and people may be hard to reach, so do anything that needs someone else before then")

    # starter ritual, script, stall moves
    action = first_action_for(kind, None if demon["inferred"] else demon["type"], person, topic, short)
    lines = kdef.get("script_personal") if (kind in ("writing", "applying") and personal and kdef.get("script_personal")) else kdef["script"]
    lines = [fill(l, person, person_short, topic, short) for l in lines]
    passed_note = None
    if mode == "passed":
        passed_note = "Send a two-line heads-up to whoever is waiting: \"I'm late on ___. You'll have it by ___.\""
    stall = [TASKS["stall_by_demon"][demon["type"]], kdef["stall"][0]] + TASKS["stall_general"]
    starter = [
        "Do the first action (it takes under 2 minutes).",
        "Set a timer for 10 minutes. Phone face down, out of reach.",
        f"Say it out loud: \"I see you, {demon['name'].replace('the ', '', 1)}. You get ten minutes of being ignored.\"",
        "Work on only this until the timer rings. Stopping then is allowed."
        + (f" Want more? Keep going for the rest of the {chunks[0]['minutes']}-minute session." if chunks[0]["minutes"] > 10 else ""),
    ]
    health = sorted({m.group(0).lower() for m in HEALTH.finditer(alltext)})

    def ser(dt):
        return dt.isoformat(timespec="minutes") if dt else None

    plan = {
        "crisis": False,
        "input": {"task": task, "deadline_text": deadline_text, "why": why or None, "minutes": minutes},
        "why_extracted": why_extracted,
        "raw_input": raw.strip() if raw and raw.split() and raw.split() != task.split() else None,   # only when it adds something
        "now": ser(now), "now_display": fmt_dt(now),
        "task_short": short, "kind": kind, "kind_scores": kind_scores,
        "school_writing": school, "personal_essay": personal and kind in ("writing", "applying"),
        "person": person, "topic": topic,
        "demon": demon, "other_demons": others,
        "deadline": ser(deadline), "deadline_display": fmt_dt(deadline) if deadline else None,
        "deadline_assumptions": notes, "deadline_unparsed": unparsed, "notes": tips,
        "mode": mode,
        "time_left_minutes": int(round(left)) if left is not None else None,
        "time_left_display": (fmt_span(left) + (" ago" if left < 0 else "")) if left is not None else None,
        "finish_by": ser(finish_by) if deadline else None, "finish_by_display": fmt_dt(finish_by) if deadline and mode not in ("under_1h", "last_minutes") else None,
        "session_minutes": chunks[0]["minutes"], "late_night": late_night,
        "first_action": action, "first_action_words": len(action.split()),
        "starter": {"minutes": 10, "steps": starter},
        "script": {"label": kdef["script_label"], "lines": lines, "fill_in_only": True},
        "passed_note": passed_note,
        "chunks": [{"n": c["n"], "title": c["title"], "minutes": c["minutes"], "start": ser(c["start"]), "start_display": fmt_dt(c["start"]),
                    "end": ser(c["end"]), "end_display": fmt_dt(c["end"]), "night_forced": c["night_forced"]} for c in chunks],
        "checkins": [{"at": ser(c["at"]), "display": fmt_dt(c["at"]), "question": c["question"], "night_forced": c["night_forced"]} for c in checkins],
        "stall_moves": stall,
        "health_mention": health,
        "holidays": holidays,
    }
    if mode == "passed":
        plan["soft_deadline"] = ser(horizon)
        plan["soft_deadline_display"] = fmt_dt(horizon)
    return plan


def ics(plan):
    def stamp(iso):
        return datetime.fromisoformat(iso).strftime("%Y%m%dT%H%M00")
    out = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//procrastination-exorcist//EN", "CALSCALE:GREGORIAN"]
    for i, c in enumerate(plan["checkins"], 1):
        st = datetime.fromisoformat(c["at"])
        q = c["question"].replace(",", "\\,").replace(";", "\\;")
        out += ["BEGIN:VEVENT", f"UID:exorcist-{stamp(c['at'])}-{i}@local", f"DTSTAMP:{stamp(plan['now'])}",
                f"DTSTART:{stamp(c['at'])}", f"DTEND:{(st + timedelta(minutes=5)).strftime('%Y%m%dT%H%M00')}",
                f"SUMMARY:Exorcist check-in {i}: {plan['task_short'][:40]}", f"DESCRIPTION:{q}",
                "BEGIN:VALARM", "ACTION:DISPLAY", "TRIGGER:PT0M", f"DESCRIPTION:{q}", "END:VALARM", "END:VEVENT"]
    out.append("END:VCALENDAR")
    return "\r\n".join(out) + "\r\n"


def digest(p):
    L = [f"Task: {p['task_short']}  (kind: {p['kind']}" + (", school writing: fill-in shapes only" if p["school_writing"] else "") + ")"]
    L.append(f"Now: {p['now_display']}.  " + (f"Deadline: {p['deadline_display']}  ({p['time_left_display']}{' left' if p['mode'] != 'passed' else ''})"
                                               if p["deadline"] else "No deadline given."))
    if p["deadline_assumptions"]:
        L.append("Assumed: " + "; ".join(p["deadline_assumptions"]))
    for t in p["notes"]:
        L.append("Note: " + t)
    if p["deadline_unparsed"]:
        L.append(f"Couldn't read the deadline '{p['deadline_unparsed']}': ask for a date and time.")
    L.append(f"Mode: {p['mode']}" + (f"  (soft deadline {p['soft_deadline_display']})" if p.get("soft_deadline") else ""))
    d = p["demon"]
    L.append(f"Demon: {d['name']} ({d['type']})" + (f"  <- {', '.join(repr(x) for x in d['phrases'])}" if d["phrases"] else "  <- a guess from the task kind; ask the real reason"))
    for o in p["other_demons"]:
        L.append(f"  also: {o['name']} <- {', '.join(repr(x) for x in o['phrases'])}")
    L.append(f"First action ({p['first_action_words']} words): {p['first_action']}")
    L.append(f"Script ({p['script']['label']}): " + " / ".join(p["script"]["lines"]))
    L.append("Chunks:")
    for c in p["chunks"]:
        L.append(f"  {c['n']}. {c['title']}  {c['minutes']} min @ {c['start_display']}" + ("  [night: deadline forces it]" if c["night_forced"] else ""))
    L.append("Check-ins:")
    for c in p["checkins"]:
        L.append(f"  {c['display']}: {c['question']}" + ("  [night: deadline forces it]" if c["night_forced"] else ""))
    if p["finish_by_display"]:
        L.append(f"Aim to be done by {p['finish_by_display']}.")
    if p["health_mention"]:
        L.append(f"Health words mentioned ({', '.join(p['health_mention'])}): no diagnosis, no medication talk.")
    return "\n".join(L)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("file", nargs="?", help="a text file with the task (or - for stdin)")
    ap.add_argument("--task")
    ap.add_argument("--deadline")
    ap.add_argument("--why")
    ap.add_argument("--minutes", type=int)
    ap.add_argument("--now", help="the user's local time, YYYY-MM-DD HH:MM (default: this machine's clock)")
    ap.add_argument("--out", default=".exorcist/plan.json")
    ap.add_argument("--demo", action="store_true")
    a = ap.parse_args(argv)
    try:
        fields, raw = {}, None
        if a.demo or (not a.file and not a.task):
            fields = read_blob((ROOT / "samples" / "scholarship-essay.txt").read_text(encoding="utf-8"))
        elif a.file:
            text = sys.stdin.read() if a.file == "-" else Path(a.file).read_text(encoding="utf-8")
            fields = read_blob(text)
            raw = text
        if a.task:
            fields["task"] = a.task
        for k in ("deadline", "why", "now"):
            if getattr(a, k):
                fields[k] = getattr(a, k)
        mins = a.minutes
        if mins is None and fields.get("minutes"):
            mins = find_minutes("have " + fields["minutes"]) or (int(re.search(r"\d+", fields["minutes"]).group(0)) if re.search(r"\d+", fields["minutes"]) else None)
        now = parse_now(fields["now"]) if fields.get("now") else None
        plan = build_plan(fields.get("task"), fields.get("deadline"), fields.get("why"), mins, now, raw=raw)
    except FileNotFoundError:
        print(f"error: no file at {a.file}", file=sys.stderr); return 2
    except ExorcistError as e:
        print(f"error: {e}", file=sys.stderr); return 2
    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(plan, indent=1, ensure_ascii=False), encoding="utf-8")
    if plan["crisis"]:
        print(f"STOP ({plan['level']}): the message says \"{plan['signal']}\". Don't make a productivity plan. "
              "Respond to the person first (see SKILL.md section 5 and references/crisis.md).")
        return 3
    (out.parent / "checkins.ics").write_text(ics(plan), encoding="utf-8")
    print(digest(plan))
    print(f"Saved {out} and {out.parent / 'checkins.ics'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
