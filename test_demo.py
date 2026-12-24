"""Demo lane tests: one-command sample, safe reset, plain refusals."""
import io
import json
import os
import shutil
import subprocess
import tempfile
import unittest
from contextlib import redirect_stdout

import demo


def run(argv):
    out = io.StringIO()
    with redirect_stdout(out):
        code = demo.main(argv)
    return code, out.getvalue()


class DemoTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.store = os.path.join(self.dir, "nextaction-demo-store.json")

    def test_build_shows_full_digest(self):
        code, out = run(["--store", self.store, "--today", "2026-12-21"])
        self.assertEqual(code, 0)
        for needle in ("Sample pipeline built", "Start here",
                       "Maya Chen", "Jonah Park", "Priya Nair",
                       "Sam Lee", "Recently lost", "Chose a cheaper",
                       "demo.py --reset", "demo.py --remove",
                       "Target: $50,000", "Still to win:",
                       "In real use you do none of this in a terminal"):
            self.assertIn(needle, out)
        with open(self.store) as f:
            self.assertTrue(json.load(f)["nextaction_demo"])

    def test_readme_first_screen_shows_verbatim_digest(self):
        # Q13 five-second scan: person, promise, and money must sit
        # in the first screen, and every quoted digest line must be
        # a line the demo really prints, never marketing copy.
        here = os.path.dirname(os.path.abspath(__file__))
        readme = None
        for cand in (os.path.join(here, "README.md"),
                     os.path.join(here, "repo", "README.md")):
            if os.path.exists(cand):
                with open(cand) as f:
                    readme = f.read()
                break
        self.assertIsNotNone(readme)
        first_screen = readme[:1600]
        for needle in ("Maya Chen", "$4,500", "Start here",
                       "Sample morning list, invented people", "python3 demo.py",
                       "nothing sends", "Telegram intake",
                       "WhatsApp intake is not proven yet",
                       "477 of 477"):
            self.assertIn(needle, first_screen)
        code, out = run(["--store", self.store,
                         "--today", "2026-12-23"])
        self.assertEqual(code, 0)
        for line in readme.splitlines():
            if line.startswith(("Start here:", "Overdue on you:",
                                "Open: $", "Likely value:")):
                self.assertIn(line, out)

    def test_readme_wizard_count_matches_suite(self):
        # Bark 2026-12-23: README still claimed "wizard tests 4 of
        # 4" after the suite grew to 18, so the boundary-proof
        # number a judge verifies had rotted. Count the real suite
        # and require the README claim to match it exactly.
        import re
        here = os.path.dirname(os.path.abspath(__file__))
        with open(os.path.join(here, "test_wizard.py")) as f:
            count = len(re.findall(r"^\s+def test_", f.read(),
                                   re.M))
        self.assertGreater(count, 0)
        readme = None
        for cand in (os.path.join(here, "README.md"),
                     os.path.join(here, "repo", "README.md")):
            if os.path.exists(cand):
                with open(cand) as f:
                    readme = f.read()
                break
        self.assertIsNotNone(readme)
        self.assertIn(f"wizard tests {count} of {count}", readme)

    def test_rerun_keeps_state_reset_rebuilds(self):
        run(["--store", self.store, "--today", "2026-12-21"])
        code, out = run(["--store", self.store, "--today", "2026-12-21"])
        self.assertEqual(code, 0)
        self.assertIn("already here", out)
        code, out = run(["--store", self.store, "--reset",
                         "--today", "2026-12-22"])
        self.assertEqual(code, 0)
        self.assertIn("Sample pipeline built", out)

    def test_next_day_rerun_rebuilds_stale_sample(self):
        # Bark 2026-12-23: demo built one day, rerun the next,
        # showed Overdue $11,800 against the README verbatim
        # $4,500 because sample dates slid. Same-day state is
        # kept (test above); a stale sample rebuilds for today.
        run(["--store", self.store, "--today", "2026-12-22"])
        code, out = run(["--store", self.store,
                         "--today", "2026-12-23"])
        self.assertEqual(code, 0)
        self.assertIn("Rebuilt fresh for today", out)
        self.assertIn("Overdue on you: $4,500.", out)
        self.assertNotIn("$11,800", out)

    def test_refuses_real_store_and_remove_is_safe(self):
        real = os.path.join(self.dir, "nextaction-store.json")
        with open(real, "w") as f:
            json.dump({"people": [], "deals": []}, f)
        for argv in (["--store", real], ["--store", real, "--reset"],
                     ["--store", real, "--remove"]):
            code, out = run(argv)
            self.assertEqual(code, 2)
            self.assertIn("will not touch it", out)
            self.assertTrue(os.path.exists(real))
        run(["--store", self.store])
        code, out = run(["--store", self.store, "--remove"])
        self.assertEqual(code, 0)
        self.assertFalse(os.path.exists(self.store))
        code, out = run(["--store", self.store, "--remove"])
        self.assertEqual(code, 0)
        self.assertIn("Nothing was changed", out)

    def test_undo_then_reset_still_recognises_sample(self):
        run(["--store", self.store, "--today", "2026-12-21"])
        import nextaction
        store = nextaction.Store(self.store)
        self.assertTrue(store.undo()["ok"])
        code, out = run(["--store", self.store, "--reset",
                         "--today", "2026-12-21"])
        self.assertEqual(code, 0)
        self.assertIn("Sample pipeline built", out)

    def test_printed_reset_remove_name_the_custom_store(self):
        # Bark 2026-12-22: with --store my-sample.json the printed
        # Remove line omitted --store, so following it verbatim
        # said "No sample store to remove" and left the sample
        # behind (or would delete the default sample instead).
        code, out = run(["--store", self.store,
                         "--today", "2026-12-21"])
        self.assertEqual(code, 0)
        for verb in ("--reset", "--remove"):
            line = next(l for l in out.splitlines() if verb in l
                        and ("Start over" in l or "Remove it" in l))
            self.assertIn(f"--store {self.store}", line)
        code, out = run(["--store", self.store,
                         "--today", "2026-12-21"])
        self.assertIn(f"--reset --store {self.store}", out)

    def test_printed_start_for_real_line_is_runnable(self):
        # Bark 2026-12-23 fresh-copy journey: demo printed
        # "bash 'bash setup.sh'", which copy-pasted literally fails
        # rc127, and from another folder "python3 wizard.py" named
        # a file that is not there. Printed lines must run as-is.
        code, out = run(["--store", self.store,
                         "--today", "2026-12-21"])
        self.assertEqual(code, 0)
        line = next(l for l in out.splitlines()
                    if l.startswith("Start for real:"))
        self.assertNotIn("'bash setup.sh'", line)
        here = os.path.dirname(os.path.abspath(__file__))
        if os.path.abspath(os.getcwd()) == here:
            self.assertIn("bash setup.sh", line)
            self.assertIn("then python3 wizard.py", line)
        else:
            self.assertIn(os.path.join(here, "setup.sh"), line)
            self.assertIn(os.path.join(here, "wizard.py"), line)

    def test_bad_date_plain_error(self):
        code, out = run(["--store", self.store, "--today", "21/12/2026"])
        self.assertEqual(code, 2)
        self.assertIn("YYYY-MM-DD", out)
        self.assertFalse(os.path.exists(self.store))

    def test_reset_and_remove_conflict_refused(self):
        run(["--store", self.store])
        code, out = run(["--store", self.store, "--reset",
                         "--remove"])
        self.assertEqual(code, 2)
        self.assertIn("Pick one", out)
        self.assertTrue(os.path.exists(self.store))

    def test_build_refuses_non_demo_directly(self):
        real = os.path.join(self.dir, "real.json")
        with open(real, "w") as f:
            json.dump({"people": []}, f)
        import datetime
        with self.assertRaises(ValueError):
            demo.build(real, datetime.date(2026, 12, 22))
        self.assertTrue(os.path.exists(real))


    def test_setup_skip_openclaw_honest_verdict_no_json_wall(self):
        # First-run bark 2026-12-22: setup.sh printed the raw verify
        # JSON, then "Done. Forward a message..." even with no
        # OpenClaw installed, telling a noob to do the impossible.
        here = os.path.dirname(os.path.abspath(__file__))
        work = tempfile.mkdtemp()
        shutil.copy(os.path.join(here, "setup.sh"),
                    os.path.join(work, "setup.sh"))
        engine_dir = os.path.join(work, "skill", "nextaction",
                                  "scripts")
        os.makedirs(engine_dir)
        shutil.copy(os.path.join(here, "skill", "nextaction",
                                 "scripts", "nextaction.py"),
                    os.path.join(engine_dir, "nextaction.py"))
        proc = subprocess.run(
            ["bash", "setup.sh", "--skip-openclaw"], cwd=work,
            capture_output=True, text=True, timeout=60)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertNotIn('"ok": true', proc.stdout)
        self.assertNotIn("Done. Forward", proc.stdout)
        self.assertIn("live chat is not ready", proc.stdout)
        self.assertIn("Empty store created and verified",
                      proc.stdout)
        # Second run: existing store, digest header must not claim
        # the pipeline is empty until a first forward.
        proc = subprocess.run(
            ["bash", "setup.sh", "--skip-openclaw"], cwd=work,
            capture_output=True, text=True, timeout=60)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("Existing store verified", proc.stdout)
        self.assertNotIn("empty until your first forwarded",
                         proc.stdout)

    def test_setup_gates_openclaw_steps_until_openclaw_ready(self):
        # First-run bark 2026-12-23: fresh-copy setup with no
        # OpenClaw told the noob at steps 4-6 to run openclaw
        # channels/cron commands that cannot run yet, and only
        # the bottom line said install OpenClaw first. Steps 4-6
        # must read as later steps, gated per live state, and the
        # --skip-openclaw verdict must not say install OpenClaw.
        here = os.path.dirname(os.path.abspath(__file__))
        work = tempfile.mkdtemp()
        shutil.copy(os.path.join(here, "setup.sh"),
                    os.path.join(work, "setup.sh"))
        engine_dir = os.path.join(work, "skill", "nextaction",
                                  "scripts")
        os.makedirs(engine_dir)
        shutil.copy(os.path.join(here, "skill", "nextaction",
                                 "scripts", "nextaction.py"),
                    os.path.join(engine_dir, "nextaction.py"))
        proc = subprocess.run(
            ["bash", "setup.sh", "--skip-openclaw"], cwd=work,
            capture_output=True, text=True, timeout=60)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        gate = proc.stdout.index("steps 4-6 are for")
        step4 = proc.stdout.index("4. Connect Telegram")
        self.assertLess(gate, step4)
        self.assertIn("When OpenClaw is ready, rerun:", proc.stdout)
        self.assertNotIn("Install OpenClaw, configure", proc.stdout)
        # No OpenClaw on PATH: same gate, install-first wording.
        env = dict(os.environ)
        env["PATH"] = "/usr/bin:/bin"
        proc = subprocess.run(
            ["bash", "setup.sh"], cwd=work, env=env,
            capture_output=True, text=True, timeout=60)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        if "OpenClaw CLI not found" in proc.stdout:
            gate = proc.stdout.index("Do not run them now")
            step4 = proc.stdout.index("4. Connect Telegram")
            self.assertLess(gate, step4)
            self.assertIn("Install OpenClaw, configure", proc.stdout)

    def test_setup_store_path_errors_are_plain_no_traceback(self):
        # First-run bark 2026-12-23: `setup.sh --store` with no value
        # died on an unbound variable, and a store path that was a
        # folder or sat in a missing folder dumped a raw Python
        # traceback. Q2's bar is plain errors a noob can act on.
        here = os.path.dirname(os.path.abspath(__file__))
        work = tempfile.mkdtemp()
        shutil.copy(os.path.join(here, "setup.sh"),
                    os.path.join(work, "setup.sh"))
        engine_dir = os.path.join(work, "skill", "nextaction",
                                  "scripts")
        os.makedirs(engine_dir)
        shutil.copy(os.path.join(here, "skill", "nextaction",
                                 "scripts", "nextaction.py"),
                    os.path.join(engine_dir, "nextaction.py"))

        def run(*args):
            return subprocess.run(
                ["bash", "setup.sh", "--skip-openclaw", *args],
                cwd=work, capture_output=True, text=True, timeout=60)

        proc = run("--store")
        self.assertEqual(proc.returncode, 2, proc.stdout + proc.stderr)
        self.assertIn("--store needs a file path", proc.stdout)
        self.assertNotIn("unbound variable", proc.stderr)
        self.assertNotIn("Traceback", proc.stdout + proc.stderr)

        proc = run("--store", work)
        self.assertEqual(proc.returncode, 1, proc.stdout + proc.stderr)
        self.assertIn("is a folder, not a file", proc.stdout)
        self.assertNotIn("Traceback", proc.stdout + proc.stderr)

        nested = os.path.join(work, "new", "folder", "store.json")
        proc = run("--store", nested)
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn("Created the folder", proc.stdout)
        self.assertTrue(os.path.exists(nested))
        self.assertNotIn("Traceback", proc.stdout + proc.stderr)

    def test_first_run_commands_work_from_another_folder(self):
        # Bark 2026-12-23: demo run from another folder printed a
        # bare relative sample-store path, so its copy-paste and
        # remove lines acted on a different file after a cd; setup
        # silently cd'd to the repo, put an explicit relative
        # --store there instead of the caller's folder, and printed
        # rerun/wizard/backup commands that failed from the caller.
        here = os.path.dirname(os.path.abspath(__file__))
        work = tempfile.mkdtemp()
        elsewhere = tempfile.mkdtemp()
        shutil.copy(os.path.join(here, "setup.sh"),
                    os.path.join(work, "setup.sh"))
        shutil.copy(os.path.join(here, "demo.py"),
                    os.path.join(work, "demo.py"))
        engine_dir = os.path.join(work, "skill", "nextaction",
                                  "scripts")
        os.makedirs(engine_dir)
        for name in ("nextaction.py",):
            shutil.copy(os.path.join(here, "skill", "nextaction",
                                     "scripts", name),
                        os.path.join(engine_dir, name))
        shutil.copy(os.path.join(here, "nextaction.py"),
                    os.path.join(work, "nextaction.py"))

        proc = subprocess.run(
            ["python3", os.path.join(work, "demo.py")],
            cwd=elsewhere, capture_output=True, text=True,
            timeout=60)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        sample = os.path.join(elsewhere, "nextaction-demo-store.json")
        self.assertTrue(os.path.exists(sample))
        remove_line = next(l for l in proc.stdout.splitlines()
                           if "Remove it:" in l)
        self.assertIn(f"--store {sample}", remove_line)

        proc = subprocess.run(
            ["bash", os.path.join(work, "setup.sh"),
             "--skip-openclaw", "--store", "mystore.json"],
            cwd=elsewhere, capture_output=True, text=True,
            timeout=60)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertTrue(os.path.exists(
            os.path.join(elsewhere, "mystore.json")))
        self.assertFalse(os.path.exists(
            os.path.join(work, "mystore.json")))
        self.assertIn(os.path.join(elsewhere, "mystore.json"),
                      proc.stdout)
        self.assertIn(os.path.join(work, "wizard.py"), proc.stdout)
        self.assertIn(os.path.join(work, "setup.sh"), proc.stdout)


    def test_setup_timezone_owner_word_beats_host(self):
        # First-run bark 2026-12-23: TZ/NEXTACTION_TZ=Asia/Jakarta
        # on a UTC host still printed cron --tz Etc/UTC, so the
        # copy-paste morning digest landed 15:00 WIB. Owner's zone
        # must win, be named, and a typo must fail plainly.
        here = os.path.dirname(os.path.abspath(__file__))
        work = tempfile.mkdtemp()
        shutil.copy(os.path.join(here, "setup.sh"),
                    os.path.join(work, "setup.sh"))
        engine_dir = os.path.join(work, "skill", "nextaction",
                                  "scripts")
        os.makedirs(engine_dir)
        shutil.copy(os.path.join(here, "skill", "nextaction",
                                 "scripts", "nextaction.py"),
                    os.path.join(engine_dir, "nextaction.py"))

        def run(args, extra_env):
            env = dict(os.environ, **extra_env)
            return subprocess.run(
                ["bash", "setup.sh", "--skip-openclaw", *args],
                cwd=work, capture_output=True, text=True,
                timeout=60, env=env)

        proc = run([], {"NEXTACTION_TZ": "Asia/Jakarta",
                        "TZ": "Asia/Jakarta"})
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("--tz Asia/Jakarta", proc.stdout)
        self.assertIn("Timezone below: Asia/Jakarta "
                      "(from NEXTACTION_TZ)", proc.stdout)
        self.assertNotIn("--tz Etc/UTC", proc.stdout)

        proc = run(["--timezone", "Europe/London"],
                   {"NEXTACTION_TZ": "Asia/Jakarta"})
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("--tz Europe/London", proc.stdout)

        proc = run(["--timezone", "Jakarta"], {})
        self.assertEqual(proc.returncode, 2, proc.stdout)
        self.assertIn("not a real IANA timezone", proc.stdout)
        self.assertNotIn("Traceback", proc.stdout + proc.stderr)

        proc = run(["--timezone"], {})
        self.assertEqual(proc.returncode, 2, proc.stdout)
        self.assertIn("--timezone needs an IANA zone", proc.stdout)



    def test_demo_ends_with_share_and_feedback_ask(self):
        code, out = run(["--store", self.store, "--today", "2026-12-23"])
        self.assertEqual(code, 0)
        self.assertIn("Know one solo seller", out)
        self.assertIn("github.com/bO-05/nextaction-openclaw", out)
        self.assertIn("Did the morning list make sense in five seconds?", out)
        self.assertIn("What would your first real forward be?", out)


    def test_demo_today_is_owner_zone_not_host(self):
        # Bark 2026-12-24 00:30 WIB: host UTC still 23 Dec,
        # NEXTACTION_TZ=Asia/Jakarta set, demo printed 23 Dec and
        # silently ignored a bad zone. Demo today must be the
        # engine owner_today(); bad zone refuses plainly.
        import datetime as _dt
        from unittest import mock
        with mock.patch.object(demo, "owner_today",
                               return_value=_dt.date(2026, 12, 24)):
            code, out = run(["--store", self.store])
        self.assertEqual(code, 0)
        self.assertIn("Morning list, 24 Dec 2026", out)
        with open(self.store) as f:
            self.assertEqual(json.load(f)["nextaction_demo_built_on"],
                             "2026-12-24")
        bad = os.path.join(self.dir, "bad-zone-demo.json")
        with mock.patch.dict(os.environ,
                             {"NEXTACTION_TZ": "Not/AZone"}):
            code, out = run(["--store", bad])
        self.assertEqual(code, 2)
        self.assertIn("not a known IANA timezone", out)
        self.assertFalse(os.path.exists(bad))


if __name__ == "__main__":
    unittest.main()
