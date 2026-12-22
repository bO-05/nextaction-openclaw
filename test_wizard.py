#!/usr/bin/env python3
"""Wizard tests with a fake openclaw CLI. No credentials, no network."""
import json
import os
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent

FAKE = r'''#!/usr/bin/env python3
import json, os, sys
args = [a for a in sys.argv[1:] if not a.startswith("--profile")
        and a != os.environ.get("FAKE_PROFILE", "")]
mode = os.environ.get("FAKE_MODE", "unconfigured")
if args[:1] == ["--version"]:
    print("OpenClaw 2026.12.16 (fake)"); raise SystemExit(0)
if args[:2] == ["skills", "install"]:
    print("installed"); raise SystemExit(0)
if args[:2] == ["skills", "check"]:
    print(json.dumps({"managedSkillsDir": os.environ["FAKE_SKILLS"],
                      "eligible": ["nextaction"],
                      "modelVisible": ["nextaction"]}))
    raise SystemExit(0)
if args[:2] == ["cron", "list"]:
    if mode == "ready":
        print(json.dumps({"jobs": [{"name":
              "nextaction-morning-digest"}]}))
        raise SystemExit(0)
    print("gateway cron.list requires credentials before opening "
          "a websocket\nFix: configure gateway.auth token/password")
    raise SystemExit(1)
if args[:2] == ["models", "status"]:
    print(json.dumps({"defaultModel":
                      "fake/model" if mode == "ready" else None}))
    raise SystemExit(0)
if args[:2] == ["channels", "list"]:
    print("- telegram (configured)" if mode == "ready" else
          "Chat channels:\n- no configured chat channels")
    raise SystemExit(0)
print("unknown", args); raise SystemExit(2)
'''


def run_wizard(mode, extra=()):
    with tempfile.TemporaryDirectory() as td:
        td = Path(td)
        fake = td / "openclaw"
        fake.write_text(FAKE)
        fake.chmod(fake.stat().st_mode | stat.S_IEXEC)
        skills = td / "skills"
        (skills / "nextaction" / "scripts").mkdir(parents=True)
        # Installed-skill engine: point at the real repo engine.
        (skills / "nextaction" / "scripts" / "nextaction.py").write_text(
            "import runpy, sys\n"
            f"sys.argv[0] = {str(ROOT / 'skill/nextaction/scripts/nextaction.py')!r}\n"
            f"runpy.run_path({str(ROOT / 'skill/nextaction/scripts/nextaction.py')!r}, run_name='__main__')\n")
        env = dict(os.environ, FAKE_MODE=mode, FAKE_SKILLS=str(skills))
        p = subprocess.run(
            [sys.executable, str(ROOT / "wizard.py"), "--json",
             "--openclaw", str(fake),
             "--store", str(td / "store.json"), *extra],
            capture_output=True, text=True, env=env, timeout=120)
        return p.returncode, json.loads(p.stdout), p.stderr


class WizardTests(unittest.TestCase):
    def test_unconfigured_is_honest_not_ready(self):
        rc, data, err = run_wizard("unconfigured")
        self.assertEqual(rc, 0, err)
        self.assertTrue(data["engine_ready"])
        self.assertFalse(data["live_ready"])
        names = {c["name"]: c["ok"] for c in data["checks"]}
        self.assertTrue(names["Skill ready in OpenClaw"])
        self.assertTrue(names["Self-test message"])
        self.assertFalse(names["Gateway reachable"])
        self.assertIn("openclaw gateway install",
                      " ".join(data["owner_steps"]))
        self.assertFalse(names["Model provider configured"])
        self.assertFalse(names["Chat channel connected"])
        self.assertFalse(names["Morning digest cron"])
        steps = " ".join(data["owner_steps"])
        self.assertIn("openclaw configure", steps)
        self.assertIn("openclaw channels add", steps)
        self.assertIn("cron add", steps)

    def test_ready_when_gateway_model_channel_cron_present(self):
        rc, data, err = run_wizard("ready", ["--strict"])
        self.assertEqual(rc, 0, err)
        self.assertTrue(data["live_ready"])
        self.assertEqual(data["owner_steps"], [])

    def test_strict_fails_when_not_live(self):
        rc, data, _ = run_wizard("unconfigured", ["--strict"])
        self.assertEqual(rc, 2)
        self.assertFalse(data["live_ready"])

    def test_no_openclaw_still_self_tests(self):
        with tempfile.TemporaryDirectory() as td:
            env = dict(os.environ, PATH="/usr/bin:/bin")
            p = subprocess.run(
                [sys.executable, str(ROOT / "wizard.py"), "--json",
                 "--openclaw", str(Path(td) / "missing"),
                 "--store", str(Path(td) / "store.json")],
                capture_output=True, text=True, env=env, timeout=120)
            # --openclaw pointing at a missing file: detect fails
            # or version fails; engine must still self-test.
            data = json.loads(p.stdout)
            self.assertTrue(data["engine_ready"])
            self.assertFalse(data["live_ready"])

    def test_missing_openclaw_path_not_claimed_found(self):
        with tempfile.TemporaryDirectory() as td:
            p = subprocess.run(
                [sys.executable, str(ROOT / "wizard.py"), "--json",
                 "--openclaw", str(Path(td) / "missing"),
                 "--store", str(Path(td) / "store.json")],
                capture_output=True, text=True, timeout=120)
            data = json.loads(p.stdout)
            names = {c["name"]: c["ok"] for c in data["checks"]}
            self.assertFalse(names["OpenClaw found"])
            self.assertTrue(data["engine_ready"])

    def test_bad_timeout_refused_plainly(self):
        p = subprocess.run(
            [sys.executable, str(ROOT / "wizard.py"),
             "--timeout", "0"],
            capture_output=True, text=True, timeout=30)
        self.assertEqual(p.returncode, 2)
        self.assertIn("--timeout must be at least 1", p.stderr)


if __name__ == "__main__":
    unittest.main()
