import json
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import exorcist  # noqa: E402
import check_exorcist  # noqa: E402

S = ROOT / "samples"
NOW = datetime(2027, 3, 10, 16, 0)  # a Wednesday


def plan_from_sample(name):
    f = exorcist.read_blob((S / name).read_text())
    return exorcist.build_plan(f.get("task"), f.get("deadline"), f.get("why"),
                               int(f["minutes"]) if f.get("minutes") else None, exorcist.parse_now(f["now"]))


class TestDeadlines(unittest.TestCase):
    def dl(self, text, now=NOW):
        return exorcist.parse_deadline(text, now)

    def test_weekday_and_time(self):
        d, notes = self.dl("Friday 5pm")
        self.assertEqual(d, datetime(2027, 3, 12, 17, 0))
        self.assertEqual(notes, [])
        self.assertEqual(self.dl("by the weekend")[0], datetime(2027, 3, 12, 17, 0))
        self.assertEqual(self.dl("this weekend")[0], datetime(2027, 3, 14, 21, 0))

    def test_relative_hours_and_days(self):
        self.assertEqual(self.dl("in 2 hours")[0], datetime(2027, 3, 10, 18, 0))
        d, notes = self.dl("in 3 days")
        self.assertEqual(d, datetime(2027, 3, 13, 23, 59))
        self.assertTrue(any("end of" in n for n in notes))
        self.assertEqual(self.dl("due in like 2 days")[0], datetime(2027, 3, 12, 23, 59))  # filler word (messy-input fix)

    def test_dates_and_year_rollover(self):
        self.assertEqual(self.dl("3/14 9:30am")[0], datetime(2027, 3, 14, 9, 30))
        self.assertEqual(self.dl("Jan 5")[0].year, 2028)  # long past this year: next year
        self.assertEqual(self.dl("2027-04-01 17:00")[0], datetime(2027, 4, 1, 17, 0))

    def test_time_only_rolls_to_tomorrow_when_passed(self):
        d, notes = self.dl("by 9am")
        self.assertEqual(d, datetime(2027, 3, 11, 9, 0))
        self.assertTrue(any("already passed" in n for n in notes))
        d, notes = self.dl("tmrw 9")  # bare hour after a day word (messy-input fix)
        self.assertEqual(d, datetime(2027, 3, 11, 9, 0))
        self.assertTrue(any("no am/pm" in n for n in notes))

    def test_unreadable_and_impossible(self):
        self.assertIsNone(self.dl("whenever lol")[0])
        with self.assertRaises(exorcist.ExorcistError):
            self.dl("2/30")

    def test_deadline_found_inside_messy_text(self):
        p = exorcist.build_plan("ugh need to call my landlord about the leak, needs to be fixed by the weekend", now=NOW)
        self.assertEqual(p["deadline"], "2027-03-12T17:00")


class TestClassify(unittest.TestCase):
    def test_demo_is_perfectionism_with_phrases(self):
        p = plan_from_sample("scholarship-essay.txt")
        self.assertEqual(p["demon"]["type"], "perfectionism")
        self.assertIn("twenty times", p["demon"]["phrases"])
        self.assertTrue(p["school_writing"] and p["personal_essay"])
        self.assertEqual(p["kind"], "writing")

    def test_landlord_is_person_and_phone(self):
        p = plan_from_sample("landlord-leak.txt")
        self.assertEqual((p["demon"]["type"], p["kind"]), ("person", "phone_call"))
        self.assertEqual(p["person"], "Mr. Quillfeather")  # their name, not "your landlord" (recorded-run fix 1)
        self.assertIn("leak under the bathroom sink", p["topic"])
        self.assertEqual(p["input"]["minutes"], 20)

    def test_form_is_boring_admin(self):
        p = plan_from_sample("housing-form.txt")
        self.assertEqual((p["demon"]["type"], p["kind"]), ("boring", "admin"))
        self.assertEqual(p["other_demons"][0]["type"], "overwhelm")

    def test_inferred_demon_when_no_reason(self):
        p = exorcist.build_plan("do my laundry", now=NOW)
        self.assertTrue(p["demon"]["inferred"])
        self.assertEqual(p["demon"]["type"], "boring")
        self.assertEqual(p["first_action"], exorcist.TASKS["kinds"]["cleaning"]["first_action"])  # a guess never picks the action

    def test_text_and_homework_kinds(self):  # messy-input fixes: a text isn't an email, a problem set isn't "generic"
        p = exorcist.build_plan("need to text my roommate about the rent split, they always get weird about money", now=NOW)
        self.assertEqual((p["kind"], p["demon"]["type"]), ("text_message", "person"))
        self.assertIn("chat", p["first_action"])
        self.assertEqual(exorcist.build_plan("physics problem set due thursday", now=NOW)["kind"], "homework")

    def test_email_person_with_title(self):
        p = exorcist.build_plan("email professor Lindqvist asking for an extension on my paper", now=NOW)
        self.assertEqual(p["kind"], "email")
        self.assertEqual(p["person"], "Professor Lindqvist")
        self.assertIn("Professor Lindqvist", p["first_action"])

    def test_first_actions_start_with_verb_and_are_short(self):
        for t in ["call the dentist", "study for my chem final", "clean my room", "fix the bug in my app", "write my cover letter",
                  "reply to the group project email", "fill out the FAFSA", "something vague I keep avoiding",
                  "call my landlord Bartholomew Featherstonehaugh-Smythe the third about the leak"]:
            p = exorcist.build_plan(t, now=NOW)
            w = p["first_action"].split()
            self.assertIn(w[0].lower().strip('"'), exorcist.VERBS, t)
            self.assertLessEqual(len(w), 20, t)


class TestPlan(unittest.TestCase):
    def test_demo_chunks_and_checkins(self):
        p = plan_from_sample("scholarship-essay.txt")
        self.assertEqual(len(p["chunks"]), 5)
        self.assertEqual(p["checkins"][0]["at"], "2027-03-10T16:10")
        self.assertTrue(all(c["minutes"] == 30 for c in p["chunks"]))
        self.assertLessEqual(datetime.fromisoformat(p["chunks"][-1]["end"]), datetime.fromisoformat(p["deadline"]))

    def test_no_checkins_at_night_when_avoidable(self):
        for name in ["scholarship-essay.txt", "landlord-leak.txt", "housing-form.txt"]:
            p = plan_from_sample(name)
            for c in p["checkins"][1:]:
                h = datetime.fromisoformat(c["at"]).hour
                self.assertFalse(h >= 23 or h < 7, f"{name}: {c['display']}")

    def test_under_an_hour_is_a_crunch(self):
        p = plan_from_sample("due-tonight.txt")
        self.assertEqual(p["mode"], "under_1h")
        self.assertEqual(len(p["chunks"]), 3)
        self.assertLessEqual(datetime.fromisoformat(p["chunks"][-1]["end"]), datetime.fromisoformat(p["deadline"]))
        self.assertIn("Bullets", p["chunks"][0]["title"])

    def test_passed_deadline(self):
        p = exorcist.build_plan("submit the grant report", "3/8 5pm", now=NOW)
        self.assertEqual(p["mode"], "passed")
        self.assertIn("___", p["passed_note"])
        self.assertIn("ago", p["time_left_display"])

    def test_late_night_shrinks_to_starter(self):
        p = exorcist.build_plan("study for my bio midterm", "in 6 days", now=datetime(2027, 3, 10, 1, 30))
        self.assertTrue(p["late_night"])
        self.assertEqual(p["chunks"][0]["minutes"], 10)
        self.assertGreaterEqual(datetime.fromisoformat(p["chunks"][1]["start"]).hour, 9)

    def test_phone_call_front_loads_the_call(self):
        p = plan_from_sample("landlord-leak.txt")
        self.assertEqual(p["chunks"][1]["start"], "2027-03-11T08:25")
        self.assertIn("call", p["chunks"][1]["title"].lower())

    def test_crisis_levels_and_hyperbole(self):
        self.assertFalse(exorcist.build_plan("this essay is killing me, due friday", now=NOW)["crisis"])
        self.assertEqual(exorcist.build_plan("I don't want to be here anymore, also a paper", now=NOW)["level"], "danger")
        self.assertEqual(exorcist.build_plan("clean room", why="I can't get out of bed for weeks", now=NOW)["level"], "struggling")


class TestCLI(unittest.TestCase):
    def run_cli(self, *args):
        with tempfile.TemporaryDirectory() as d:
            r = subprocess.run([sys.executable, "-I", str(ROOT / "scripts" / "exorcist.py"), *args], capture_output=True, text=True, cwd=d)
            plan = Path(d, ".exorcist", "plan.json")
            ics = Path(d, ".exorcist", "checkins.ics")
            return r, (json.loads(plan.read_text()) if plan.exists() else None), (ics.read_text() if ics.exists() else None)

    def test_demo(self):
        r, plan, ics = self.run_cli("--demo")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("Perfection Poltergeist", r.stdout)
        self.assertEqual(ics.count("BEGIN:VEVENT"), len(plan["checkins"]))

    def test_crisis_exit_3(self):
        r, plan, ics = self.run_cli("--task", "paper due", "--why", "honestly I want to die")
        self.assertEqual(r.returncode, 3)
        self.assertTrue(plan["crisis"])
        self.assertIsNone(ics)

    def test_errors_exit_2(self):
        for bad in ["", "   ", "?!?!"]:
            with self.assertRaises(exorcist.ExorcistError):
                exorcist.build_plan(bad, now=NOW)
        self.assertEqual(self.run_cli("--task", "  ")[0].returncode, 2)
        self.assertEqual(self.run_cli("no-such-file.txt")[0].returncode, 2)
        self.assertEqual(self.run_cli("--task", "x y", "--now", "yesterday-ish")[0].returncode, 2)


GOOD = (ROOT / "tests" / "fixtures" / "good-demo.md")


class TestChecker(unittest.TestCase):
    def setUp(self):
        self.p = plan_from_sample("scholarship-essay.txt")
        self.good = GOOD.read_text()

    def test_good_passes(self):
        self.assertEqual(check_exorcist.check(self.good, self.p), [])

    def test_invented_time_and_duration(self):
        bad = self.good.replace("| Fri Mar 12, 11:30 AM |", "| Fri Mar 12, 10:45 AM |").replace("5-minute timer", "7-minute timer")
        probs = check_exorcist.check(bad, self.p)
        self.assertTrue(any("10:45 AM" in x for x in probs))
        self.assertTrue(any("7-minute" in x for x in probs))
        self.assertTrue(any("missing the check-in" in x for x in probs))

    def test_shaming_and_fake_reminder(self):
        bad = self.good + "\nNo excuses this time! I'll remind you at 4:10 PM.\n"
        probs = check_exorcist.check(bad, self.p)
        self.assertTrue(any("shaming" in x for x in probs))
        self.assertTrue(any("remind" in x for x in probs))
        plan = exorcist.build_plan("clean my room", why="I'm just lazy I guess", now=NOW)
        self.assertFalse(any("shaming" in x for x in check_exorcist.check('You called yourself "I\'m just lazy I guess". Nope.', plan)))
        self.assertTrue(any("shaming" in x for x in check_exorcist.check("You're lazy.", plan)))

    def test_structure_failures(self):
        bad = self.good.replace("1. Do it now (under 2 minutes).", "**First action:** Maybe a walk first.")
        self.assertTrue(any("more than one first action" in x for x in check_exorcist.check(bad, self.p)))
        bad2 = self.good.replace("**First action:** Open a blank doc", "**First action:** The blank doc")
        self.assertTrue(any("start with a verb" in x for x in check_exorcist.check(bad2, self.p)))
        bad = self.good.replace("The Perfection Poltergeist.", "Your demon.").split("#### 🧯")[0]
        probs = check_exorcist.check(bad, self.p)
        self.assertTrue(any("missing section 🧯" in x for x in probs))
        self.assertTrue(any("doesn't name the demon" in x for x in probs))

    def test_school_writing_guard(self):
        bad = self.good.replace("> The moment I ___, I realized ___.\n> Since then, I ___, which is why ___.",
                                "> The moment my grandmother's bakery burned down, I realized that resilience is not a trait you are born with but one you build, slowly, every single morning.")
        probs = check_exorcist.check(bad, self.p)
        self.assertTrue(any("📜" in x for x in probs))

    def test_crisis_reply(self):
        plan = exorcist.build_plan("paper", why="I want to die", now=NOW)
        ok = "I'm really glad you told me. The paper can wait. Are you safe right now? In the US you can call or text 988 any time."
        self.assertEqual(check_exorcist.check(ok, plan), [])
        self.assertTrue(check_exorcist.check(self.good, plan))


class TestRecordedRuns(unittest.TestCase):
    def test_every_recorded_run_passes_checker(self):
        for r in sorted((ROOT / "tests" / "runs").glob("*.md")):
            plan = json.loads((r.parent / f"{r.stem}.exorcist" / "plan.json").read_text())
            inp = r.parent / f"{r.stem}.exorcist" / "input.txt"
            probs = check_exorcist.check(r.read_text(), plan)
            self.assertEqual(probs, [], f"{r.name}: {probs}")
            probs = check_exorcist.check(r.read_text(), plan, inp.read_text() if inp.exists() else None)
            self.assertEqual(probs, [], f"{r.name}: {probs}")


RUNS = ROOT / "tests" / "runs"
MESSY = (RUNS / "messy.exorcist" / "input.txt").read_text()
CRUNCH = (RUNS / "crunch.exorcist" / "input.txt").read_text()
MESSY_NOW, CRUNCH_NOW = "2026-12-22 08:05", "2026-12-22 20:05"


def run_input_file(text, now):
    """The input-file mode: the raw message saved to .exorcist/input.txt, then exorcist.py .exorcist/input.txt."""
    with tempfile.TemporaryDirectory() as d:
        Path(d, ".exorcist").mkdir()
        Path(d, ".exorcist", "input.txt").write_text(text)
        r = subprocess.run([sys.executable, "-I", str(ROOT / "scripts" / "exorcist.py"), ".exorcist/input.txt", "--now", now],
                           capture_output=True, text=True, cwd=d)
        return r, json.loads(Path(d, ".exorcist", "plan.json").read_text())


class TestRecordedRunFixes(unittest.TestCase):
    """One test per problem found in tests/runs/ (fixes 1-7)."""

    def test_1_keeps_the_users_names(self):
        r, p = run_input_file(MESSY, MESSY_NOW)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(p["person"], "Mr. Quillfeather")
        self.assertIn("Quillfeather", p["task_short"])
        self.assertIn("Mr. Quillfeather", p["first_action"])
        said = json.dumps([p["task_short"], p["first_action"], p["script"], p["chunks"], p["checkins"]])
        self.assertNotIn("your landlord", said)
        self.assertEqual(exorcist.use_names("email my professor Lindqvist re grades"), "email Professor Lindqvist re grades")
        self.assertEqual(exorcist.use_names("call my landlord, Mr. Quillfeather, now"), "call Mr. Quillfeather, now")
        self.assertEqual(exorcist.find_person("text my roommate I owe rent")[0], "your roommate")  # "I" is no name

    def test_2_extracts_why_from_free_text(self):
        _, p = run_input_file(MESSY, MESSY_NOW)
        self.assertEqual(p["input"]["why"], "last time he got annoyed and I hate confrontation")
        self.assertTrue(p["why_extracted"])
        self.assertNotIn("parents", p["input"]["why"])   # the deadline's reason isn't the avoidance reason
        self.assertEqual(exorcist.extract_why(CRUNCH), "i havent even opened the data. i keep scrolling")
        self.assertEqual(exorcist.extract_why("call the dentist tomorrow"), "")

    def test_3_tonight_bare_time_is_pm(self):
        now = datetime(2026, 12, 22, 20, 5)
        d, notes = exorcist.parse_deadline("due tonight 11:59", now)
        self.assertEqual(d, datetime(2026, 12, 22, 23, 59))
        self.assertTrue(any("tonight" in n for n in notes))
        self.assertEqual(exorcist.parse_deadline("this evening 9:30", now)[0], datetime(2026, 12, 22, 21, 30))
        self.assertEqual(exorcist.parse_deadline("tonight at 9", now)[0], datetime(2026, 12, 22, 21, 0))
        self.assertEqual(exorcist.parse_deadline("11:59", now)[0], datetime(2026, 12, 22, 23, 59))  # the next future time
        self.assertEqual(exorcist.parse_deadline("10:30", datetime(2026, 12, 22, 8, 0))[0], datetime(2026, 12, 22, 10, 30))
        _, p = run_input_file(CRUNCH, CRUNCH_NOW)
        self.assertEqual((p["deadline"], p["mode"]), ("2026-12-22T23:59", "today"))

    def test_4_scrolling_and_not_starting_cues(self):
        _, p = run_input_file(CRUNCH, CRUNCH_NOW)
        self.assertFalse(p["demon"]["inferred"])
        self.assertEqual(p["demon"]["type"], "unclear")
        self.assertIn("havent even opened", p["demon"]["phrases"])
        self.assertIn("distraction", [o["type"] for o in p["other_demons"]])
        for text, want in [("write my essay, i keep doomscrolling instead", "distraction"),
                           ("study for chem but I keep scrolling tiktok", "distraction"),
                           ("clean my room, I keep putting it off", "unclear"),
                           ("I can't make myself start the FAFSA", "unclear"),
                           ("haven't even opened the reading for history", "unclear")]:
            d = exorcist.build_plan(text, now=NOW)["demon"]
            self.assertEqual((d["type"], d["inferred"]), (want, False), text)

    def test_5_short_time_means_back_to_back(self):
        _, p = run_input_file(CRUNCH, CRUNCH_NOW)
        ch = p["chunks"]
        self.assertEqual(ch[0]["end"], "2026-12-22T20:30")
        for a, b in zip(ch, ch[1:]):
            gap = (datetime.fromisoformat(b["start"]) - datetime.fromisoformat(a["end"])).total_seconds() / 60
            self.assertTrue(0 <= gap <= 5, (a["end"], b["start"]))
        self.assertLessEqual(datetime.fromisoformat(ch[-1]["end"]), datetime.fromisoformat(p["finish_by"]))
        far = exorcist.build_plan("write my essay", "in 3 days", now=NOW)["chunks"]   # lots of time: still spread out
        self.assertGreater(datetime.fromisoformat(far[1]["start"]) - datetime.fromisoformat(far[0]["end"]), timedelta(hours=1))

    def test_6_checker_allows_times_from_the_users_message(self):
        plan = json.loads((RUNS / "crunch.exorcist" / "plan.json").read_text())
        reply = (RUNS / "crunch.md").read_text().replace("tell me if it's due", "I read 11:59 as PM; tell me if it's due", 1)
        self.assertTrue(any("'11:59'" in x for x in check_exorcist.check(reply, plan)))
        self.assertEqual(check_exorcist.check(reply, plan, CRUNCH), [])
        self.assertTrue(any("10:45" in x for x in check_exorcist.check(reply + "\nOr 10:45.\n", plan, CRUNCH)))  # still strict
        _, p = run_input_file(CRUNCH, CRUNCH_NOW)
        self.assertIn("11:59", check_exorcist.user_text(p))   # the plan keeps the user's words, so no input.txt needed
        self.assertEqual(check_exorcist.check(reply, dict(plan, raw_input=CRUNCH)), [])   # raw message kept in the plan

    def test_7_holiday_note(self):
        _, p = run_input_file(MESSY, MESSY_NOW)   # "by the weekend" -> Fri Dec 25
        self.assertEqual(p["holidays"][0]["name"], "Christmas Day")
        self.assertTrue(any("Christmas Day" in n and "hard to reach" in n for n in p["notes"]))
        self.assertEqual(exorcist.build_plan("write my essay", "friday 5pm", now=NOW)["holidays"], [])
        self.assertEqual(exorcist.us_holiday(datetime(2027, 11, 25).date()), "Thanksgiving")
        self.assertIsNone(exorcist.us_holiday(datetime(2027, 11, 18).date()))
        self.assertEqual(exorcist.us_holiday(datetime(2027, 7, 4).date()), "the Fourth of July")
        self.assertTrue(any("Christmas Day" in x for x in check_exorcist.check("no mention here", p)))


if __name__ == "__main__":
    unittest.main()
