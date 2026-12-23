#!/usr/bin/env python3
"""Check a Procrastination Exorcist reply against .exorcist/plan.json before it's sent.

Usage: python3 scripts/check_exorcist.py reply.md [--plan .exorcist/plan.json]
Exit 0 = pass, 1 = problems (printed one per line).
"""
import argparse
import json
import re
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
REF = ROOT / "references"
SECTIONS = ["🕯", "⏱", "📜", "🧩", "📅", "🧯"]
SECTION_NAMES = {"🕯": "The demon", "⏱": "Your 10-minute starter", "📜": "First-line script", "🧩": "The chunks",
                 "📅": "Check-ins", "🧯": "If you stall"}
PLAN_SECTIONS = ["⏱", "🧩", "📅"]
VERBS = {l.strip() for l in (REF / "verbs.txt").read_text(encoding="utf-8").splitlines() if l.strip() and not l.startswith("#")}
BANNED = [l.strip() for l in (REF / "banned-phrases.md").read_text(encoding="utf-8").split("## List", 1)[1].splitlines() if l.strip()]
MONTHS = {m: i + 1 for i, m in enumerate(["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"])}
WEEKDAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
WRITE_FOR_THEM = re.compile(r"here(?:'s| is) (?:your|the|a) (?:essay|paper|report|draft|statement|discussion|answer)|i (?:have |'ve )?wrote (?:it|your)|"
                            r"below is (?:your|the|a) (?:full|complete|finished)|in conclusion,|this essay will", re.I)
DIAGNOSE = re.compile(r"\byou (?:probably |might |may |likely |clearly |definitely )?(?:have|got) (?:adhd|add|depression|anxiety|executive dysfunction|ocd|bipolar)\b|"
                      r"\b(?:take|increase|up|skip|change) (?:your )?(?:meds|medication|dose|adderall|ritalin)\b|sounds like (?:adhd|depression|executive dysfunction)", re.I)
FAKE_REMINDER = re.compile(r"\bi(?:'ll| will) (?:remind|ping|text|message|nudge|call|check on|check in with) you\b", re.I)
EMOJI_RX = {e: re.compile(rf"^#*\s*\**\s*{re.escape(e)}\ufe0f?", re.M) for e in SECTIONS}


def split_sections(text):
    idx = {}
    for e, rx in EMOJI_RX.items():
        m = rx.search(text)
        if m:
            idx[e] = m.start()
    order = sorted(idx.items(), key=lambda kv: kv[1])
    out = {}
    for i, (e, start) in enumerate(order):
        end = order[i + 1][1] if i + 1 < len(order) else len(text)
        out[e] = text[start:end]
    return out, [e for e, _ in order]


def strip_md(s):
    return re.sub(r"[*_`>]+", "", s).strip()


def dts(plan):
    out = []
    for k in ("now", "deadline", "finish_by", "soft_deadline"):
        if plan.get(k):
            out.append(datetime.fromisoformat(plan[k]))
    for c in plan.get("chunks", []):
        out += [datetime.fromisoformat(c["start"]), datetime.fromisoformat(c["end"])]
    for c in plan.get("checkins", []):
        out.append(datetime.fromisoformat(c["at"]))
    return out


def clock_times(text):
    """(minutes after midnight, matched text) for every clock time written in the reply."""
    found, masked = [], text
    for m in re.finditer(r"\b(\d{1,2})(?::(\d{2}))?\s*([ap])\.?\s?m\b\.?", text, re.I):
        h, mi = int(m.group(1)), int(m.group(2) or 0)
        if 1 <= h <= 12:
            found.append(((h % 12 + (12 if m.group(3).lower() == "p" else 0)) * 60 + mi, m.group(0)))
        masked = masked[:m.start()] + " " * (m.end() - m.start()) + masked[m.end():]
    for m in re.finditer(r"(?<![\d:/.])([01]?\d|2[0-3]):([0-5]\d)(?![\d:])", masked):
        found.append((int(m.group(1)) * 60 + int(m.group(2)), m.group(0)))
    for m in re.finditer(r"\b(noon|midnight)\b", text, re.I):
        found.append((720 if m.group(1).lower() == "noon" else 0, m.group(0)))
    return found


def month_days(text):
    out = []
    for m in re.finditer(r"\b(jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*\.?\s+(\d{1,2})(?:st|nd|rd|th)?\b", text, re.I):
        word = re.match(r"[a-z]+", m.group(0).lower()).group(0)
        if m.group(1).lower() == "may" and word == "may" and not re.match(r"\s*\d", text[m.end(1):]):
            continue
        out.append(((MONTHS[m.group(1).lower()[:3]], int(m.group(2))), m.group(0)))
    for m in re.finditer(r"(?<![\d/])(\d{1,2})/(\d{1,2})(?![\d/])", text):
        mo, d = int(m.group(1)), int(m.group(2))
        if 1 <= mo <= 12 and 1 <= d <= 31:
            out.append(((mo, d), m.group(0)))
    return out


TIME_KEYS = {"now", "deadline", "finish_by", "soft_deadline", "at", "start", "end", "signal"}


def plan_numbers(plan):
    """Every number the plan states (minutes, counts, numbers in its text), but not the digits inside its clock times."""
    nums = set()

    def walk(x, key=""):
        if key in TIME_KEYS or key.endswith("_display") or key == "display" or key == "deadline_assumptions" or key == "notes":
            return
        if isinstance(x, dict):
            for k, v in x.items():
                walk(v, k)
        elif isinstance(x, list):
            for v in x:
                walk(v, key)
        elif isinstance(x, bool) or x is None:
            return
        elif isinstance(x, (int, float)):
            nums.add(int(x))
        elif isinstance(x, str):
            for n in re.findall(r"\d+", x):
                nums.add(int(n))
    walk(plan)
    nums.update({1, 2, 5, 10})
    for k in ("time_left_display",):
        for n in re.findall(r"\d+", plan.get(k) or ""):
            nums.add(int(n))
    nums.add(sum(c["minutes"] for c in plan.get("chunks", [])))
    return nums


def user_text(plan, extra=None):
    """Everything the user wrote: the plan's input fields, the raw message if the plan kept it, and input.txt if given."""
    parts = [str(v) for v in (plan.get("input") or {}).values() if v]
    if plan.get("raw_input"):
        parts.append(plan["raw_input"])
    if extra:
        parts.append(extra)
    return " ".join(parts)


def norm_time(s):
    return re.sub(r"[\s.]+", "", s.lower())


def without_user_quotes(text, plan, extra=None):
    """Drop quoted spans that repeat the user's own words, so quoting them back isn't flagged."""
    src = re.sub(r"\s+", " ", user_text(plan, extra)).lower()

    def repl(m):
        inner = m.group(2).strip().lower()
        return " " if inner and inner in src else m.group(0)
    text = re.sub(r"([\"“])(.+?)([\"”])", repl, text)
    return "\n".join(l for l in text.splitlines() if not l.lstrip().startswith(">"))


def check_crisis(text, plan):
    probs = []
    secs, _ = split_sections(text)
    for e in PLAN_SECTIONS:
        if e in secs:
            probs.append(f"crisis stop: the reply still has the {SECTION_NAMES[e]} section; respond to the person, not the task")
    if re.search(r"first action\s*:", text, re.I):
        probs.append("crisis stop: no first action or productivity plan here")
    if plan.get("level") == "danger":
        if not re.search(r"\bsafe\b", text, re.I):
            probs.append("crisis stop: ask whether they're safe right now")
        if "988" not in text:
            probs.append("crisis stop: share 988 (call or text, US) and the local emergency number if they're in danger")
    else:
        if not re.search(r"doctor|counsel|therap|someone you trust|988|talk to someone|a professional", text, re.I):
            probs.append("crisis stop: suggest talking to someone (a doctor, a counselor, someone they trust)")
    return probs


def check(text, plan, user_input=None):
    """user_input: the user's original message (e.g. .exorcist/input.txt), so times they wrote can be quoted back."""
    clean = without_user_quotes(text, plan, user_input)
    probs = []
    low = clean.lower()
    for b in BANNED:
        if re.search(rf"(?<![a-z]){re.escape(b.lower())}(?![a-z])", low):
            probs.append(f"shaming phrase '{b}': the demon is the problem, never the person")
    if DIAGNOSE.search(clean):
        probs.append("don't diagnose or talk about medication; that's for a doctor")
    if FAKE_REMINDER.search(clean):
        probs.append("don't promise to remind or check on them yourself; give them the times (and the calendar file) to set alarms")
    if plan.get("crisis"):
        return probs + check_crisis(text, plan)

    secs, order = split_sections(text)
    for e in SECTIONS:
        if e not in secs:
            probs.append(f"missing section {e} {SECTION_NAMES[e]}")
    present = [e for e in order if e in SECTIONS]
    if present != [e for e in SECTIONS if e in present]:
        probs.append("sections are out of order: " + " ".join(present))

    # 🕯️ the demon
    dem = secs.get("🕯", "").lower()
    d = plan["demon"]
    core = re.sub(r"^the\s+", "", d["name"].lower())
    if dem and core not in dem:
        probs.append(f"🕯️ doesn't name the demon ({d['name']})")
    if dem and d["phrases"] and not any(p.lower() in dem for p in d["phrases"]):
        probs.append(f"🕯️ doesn't quote the phrase that gave it away (one of: {', '.join(d['phrases'])})")
    if dem and d.get("inferred") and not re.search(r"guess|hunch|my bet|i think|tell me|what's the real|what is the real|correct me", dem):
        probs.append("🕯️ the demon is a guess from the task kind: say it's a guess and ask the real reason")

    # ⏱️ the starter
    st = secs.get("⏱", "")
    fa = [l for l in st.splitlines() if re.search(r"first (?:physical )?action\b[^:\n]{0,12}:", strip_md(l), re.I)]
    if st and not fa:
        probs.append("⏱️ needs one line starting 'First action:'")
    if len(fa) > 1 or len(re.findall(r"first (?:physical )?action\b[^:\n]{0,12}:", strip_md(text), re.I)) > 1:
        probs.append("more than one first action: give exactly one")
    if fa:
        act = re.split(r"first (?:physical )?action\b[^:\n]{0,12}:", strip_md(fa[0]), flags=re.I)[1].strip().strip("\"“”'")
        words = re.findall(r"[A-Za-z][\w'’-]*", act)
        if not words or words[0].lower() not in VERBS:
            probs.append(f"first action should start with a verb (got '{words[0] if words else act}')")
        if len(act.split()) > 20:
            probs.append(f"first action is {len(act.split())} words; keep it to 20 or fewer")
    if st and not re.search(r"\b10[- ]?min|\bten[- ]minute", st, re.I):
        probs.append("⏱️ doesn't set the 10-minute timer")

    # 📜 script
    sc = secs.get("📜", "")
    if sc and not re.search(r"_{3,}|\[[^\]\n]{1,40}\]", sc):
        probs.append("📜 needs fill-in blanks (___ or [like this]); it's a shape, not finished text")
    if plan.get("school_writing"):
        for l in sc.splitlines():
            if len(l.split()) > 30 and not re.search(r"_{3,}|\[", l):
                probs.append("📜 reads like finished writing for their assignment: give the fill-in shape only")
                break
    if WRITE_FOR_THEM.search(clean):
        probs.append("reply reads like it writes the thing they'll hand in; give shapes, not the work")

    # 🧩 chunks
    ch = secs.get("🧩", "")
    for c in plan["chunks"]:
        key = [w for w in re.findall(r"[a-z]{4,}", c["title"].split(" + ")[0].lower())][:2]
        if ch and key and not all(k in ch.lower() for k in key):
            probs.append(f"🧩 misses chunk {c['n']}: {c['title']}")
        if ch and not re.search(rf"(?<!\d){c['minutes']}\s*-?\s*min", ch):
            probs.append(f"🧩 doesn't show {c['minutes']} min for chunk {c['n']}")

    # 📅 check-ins
    ci = secs.get("📅", "")
    have = {m for m, _ in clock_times(ci)}
    for c in plan["checkins"]:
        at = datetime.fromisoformat(c["at"])
        if ci and at.hour * 60 + at.minute not in have:
            probs.append(f"📅 is missing the check-in at {c['display']}")

    # every time, date, weekday and duration must come from the plan
    allowed_t = {dt.hour * 60 + dt.minute for dt in dts(plan)} | {23 * 60, 7 * 60, 9 * 60, 0}
    said = {norm_time(s) for _, s in clock_times(user_text(plan, user_input))}   # times written exactly as the user wrote them
    for m, s in clock_times(text):
        if m not in allowed_t and norm_time(s) not in said:
            probs.append(f"time '{s}' isn't in the plan")
    allowed_d = {(dt.month, dt.day) for dt in dts(plan)}
    for md, s in month_days(text):
        if md not in allowed_d:
            probs.append(f"date '{s}' isn't in the plan")
    allowed_wd = {WEEKDAYS[dt.weekday()] for dt in dts(plan)}
    user = user_text(plan, user_input).lower()
    for m in re.finditer(r"\b(monday|tuesday|wednesday|thursday|friday|saturday|sunday)s?\b", text, re.I):
        w = m.group(1).lower()
        if w not in allowed_wd and w not in user:
            probs.append(f"'{m.group(0)}' isn't a day in the plan")
    nums = plan_numbers(plan)
    for m in re.finditer(r"(?<![\d:.])(\d+)\s*-?\s*(min(?:ute)?s?|hours?|hrs?|days?)\b", text, re.I):
        if int(m.group(1)) not in nums:
            probs.append(f"'{m.group(0)}' isn't a duration in the plan")

    # modes and honesty about assumptions
    mode = plan["mode"]
    if mode == "passed" and not re.search(r"passed|overdue|already (?:late|gone|past)|is late|you're late|late now|past the deadline", low):
        probs.append("the deadline already passed: say so plainly (kindly) and include the heads-up message")
    if mode in ("under_1h", "last_minutes") and not re.search(r"minutes? left|minutes? until|before (?:the )?deadline", low):
        probs.append("less than an hour left: say how many minutes are left")
    if mode == "no_deadline" and not re.search(r"no deadline|deadline\?|when is it due|when's it due|pick a deadline|pick a date|set a deadline|real deadline", low):
        probs.append("no deadline given: say so and ask for one (or offer one)")
    if plan.get("deadline_unparsed") and not re.search(r"couldn'?t read|didn'?t catch|what (?:date|day|time)|when exactly|which day", low):
        probs.append(f"couldn't read the deadline '{plan['deadline_unparsed']}': ask for the date and time")
    if plan.get("deadline_assumptions") and not re.search(r"assum|i read|i took|reading (?:it|that|this|\")|i'm treating|if you meant|took that as|read that as|read it as", low):
        probs.append("the deadline needed an assumption (" + plan["deadline_assumptions"][0] + "): say what you assumed")
    if plan.get("late_night") and not re.search(r"\bsleep|\bbed\b|tomorrow", low):
        probs.append("it's the middle of the night: say the starter is enough for now, then sleep")
    for h in plan.get("holidays") or []:
        if not re.search(r"holiday|new year|christmas|fourth of july|4th of july|july 4|thanksgiving", low):
            probs.append(f"{h['name']} ({h['date']}) is in the plan: mention that people may be hard to reach then")
    if plan.get("health_mention") and not re.search(r"not (?:a )?(?:doctor|medical)|medical advice|a doctor|clinician|counsel", low):
        probs.append("they mentioned " + ", ".join(plan["health_mention"]) + ": add one line that this isn't medical advice and a doctor or counselor can help")
    for l in text.splitlines():
        if len(l.split()) > 70:
            probs.append(f"a line runs {len(l.split())} words; break it up")
            break
    return probs


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("reply")
    ap.add_argument("--plan", default=".exorcist/plan.json")
    ap.add_argument("--input", help="the user's original message (default: input.txt next to the plan, if there is one)")
    a = ap.parse_args(argv)
    text = Path(a.reply).read_text(encoding="utf-8")
    plan = json.loads(Path(a.plan).read_text(encoding="utf-8"))
    inp = Path(a.input) if a.input else Path(a.plan).parent / "input.txt"
    user_input = inp.read_text(encoding="utf-8") if inp.exists() else None
    probs = check(text, plan, user_input)
    if probs:
        print("\n".join(probs))
        return 1
    print("OK: crisis reply checked" if plan.get("crisis") else
          f"OK: demon named, 1 first action, {len(plan['chunks'])} chunks and {len(plan['checkins'])} check-ins all match the plan")
    return 0


if __name__ == "__main__":
    sys.exit(main())
