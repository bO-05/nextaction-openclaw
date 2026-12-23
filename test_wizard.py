#!/usr/bin/env python3
"""Wizard tests with a fake openclaw CLI. No credentials, no network."""
import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent

FAKE = r'''#!/usr/bin/env python3
import json, os, sys
_raw = sys.argv[1:]; args = []; _skip = False
for _a in _raw:
    if _skip: _skip = False; continue
    if _a == "--profile": _skip = True; continue
    args.append(_a)
mode = os.environ.get("FAKE_MODE", "unconfigured")
if args[:1] == ["--version"]:
    print("OpenClaw 2026.12.16 (fake)"); raise SystemExit(0)
if args[:2] == ["skills", "install"]:
    print("installed"); raise SystemExit(0)
if args[:2] == ["skills", "check"]:
    print(json.dumps({"managedSkillsDir": os.environ["FAKE_SKILLS"],
                      "workspaceDir": os.environ["FAKE_WORKSPACE"],
                      "eligible": ["nextaction"],
                      "modelVisible": ["nextaction"]}))
    raise SystemExit(0)
if args[:2] == ["cron", "list"]:
    if mode == "disabled":
        print(json.dumps({"jobs": [{"name":
              "nextaction-morning-digest", "enabled": False}]}))
        raise SystemExit(0)
    if mode in ("ready", "deadstates", "mixedlive", "negated"):
        print(json.dumps({"jobs": [{"name":
              "nextaction-morning-digest"}]}))
        raise SystemExit(0)
    print("gateway cron.list requires credentials before opening "
          "a websocket\nFix: configure gateway.auth token/password")
    raise SystemExit(1)
if args[:2] == ["models", "status"]:
    print(json.dumps({"defaultModel":
                      "fake/model" if mode in ("ready", "disabled", "deadstates", "mixedlive", "negated") else None}))
    raise SystemExit(0)
if args[:2] == ["channels", "list"]:
    print("- telegram (configured)" if mode == "ready" else
          "- telegram (disabled)\n- whatsapp (not paired)"
          if mode == "disabled" else
          "- whatsapp (awaiting pairing)\n- telegram (stopped)"
          "\n- discord (not configured)"
          "\n- update available: run openclaw update"
          if mode == "deadstates" else
          "- whatsapp (awaiting pairing)\n- telegram (connected)"
          if mode == "mixedlive" else
          "- telegram (not ready)\n- whatsapp (inactive)"
          "\n- signal (unlinked)\n- discord (not online)"
          if mode == "negated" else
          "Chat channels:\n- no configured chat channels")
    raise SystemExit(0)
print("unknown", args); raise SystemExit(2)
'''


def run_wizard(mode, extra=(), use_store=True):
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
        workspace = td / "workspace"; workspace.mkdir()
        (workspace / "AGENTS.md").write_text("# Owner rules\nBe kind.\n")
        env = dict(os.environ, FAKE_MODE=mode, FAKE_SKILLS=str(skills),
                   FAKE_WORKSPACE=str(workspace))
        p = subprocess.run(
            [sys.executable, str(ROOT / "wizard.py"), "--json",
             "--openclaw", str(fake),
             *(["--store", str(td / "store.json")] if use_store
               else []), *extra],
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

    def test_disabled_channel_and_cron_not_live_ready(self):
        # Bark 2026-12-22: disabled channel + disabled cron both
        # passed, so live_ready was true while intake and the
        # morning digest were dead.
        rc, data, err = run_wizard("disabled", ["--strict"])
        self.assertEqual(rc, 2, err)
        self.assertFalse(data["live_ready"])
        names = {c["name"]: c["ok"] for c in data["checks"]}
        self.assertFalse(names["Chat channel connected"])
        self.assertFalse(names["Morning digest cron"])
        steps = " ".join(data["owner_steps"])
        self.assertIn("not live yet", steps)
        self.assertIn("exists but is disabled", steps)

    def test_dead_or_unknown_channel_states_not_live_ready(self):
        # Bark 2026-12-23: awaiting-pairing, stopped,
        # not-configured, and a bare update-available dash line
        # all counted as a connected channel, so the wizard
        # said live ready while intake was dead. Only a
        # positive state word counts; unknown is not proven.
        rc, data, err = run_wizard("deadstates", ["--strict"])
        self.assertEqual(rc, 2, err)
        self.assertFalse(data["live_ready"])
        names = {c["name"]: c["ok"] for c in data["checks"]}
        self.assertFalse(names["Chat channel connected"])
        self.assertIn("not live yet",
                      " ".join(data["owner_steps"]))

    def test_one_live_channel_beside_dead_one_is_ready(self):
        rc, data, err = run_wizard("mixedlive", ["--strict"])
        self.assertEqual(rc, 0, err)
        self.assertTrue(data["live_ready"])


    def test_negated_channel_states_not_live_ready(self):
        # Bark 2026-12-23: "not ready", "inactive", "unlinked"
        # contain alive substrings, so live_ready was true and
        # --strict exited 0 with every channel dead.
        rc, data, err = run_wizard("negated", ["--strict"])
        self.assertEqual(rc, 2, err)
        self.assertFalse(data["live_ready"])
        names = {c["name"]: c["ok"] for c in data["checks"]}
        self.assertFalse(names["Chat channel connected"])

    def test_owner_steps_carry_profile_and_exact_rerun(self):
        # Lane A live bark 2026-12-22: steps dropped --profile, so
        # literal following configured the default profile instead.
        rc, data, err = run_wizard(
            "unconfigured",
            ["--profile", "fresh-a", "--timezone", "Asia/Jakarta"])
        steps = " ".join(data["owner_steps"])
        self.assertIn("--profile fresh-a configure", steps)
        self.assertIn("--profile fresh-a channels add", steps)
        self.assertIn("--profile fresh-a cron add", steps)
        self.assertIn("python3 wizard.py --profile fresh-a", steps)
        self.assertIn("--timezone Asia/Jakarta", steps)
        self.assertNotIn("openclaw configure", steps)
        self.assertNotIn("openclaw channels add", steps)
        self.assertNotIn("rerun python3 wizard.py)", steps)

    def test_store_defaults_to_workspace_root(self):
        # The chat agent reads the workspace-root store; a wizard
        # run from elsewhere must verify that store, not a second
        # one in the current folder.
        rc, data, err = run_wizard("ready", use_store=False)
        self.assertTrue(
            data["store"].endswith("/workspace/nextaction-store.json"),
            data["store"])

    def test_no_workspace_store_anchors_beside_wizard(self):
        # First-run bark 2026-12-23: setup.sh anchors its default
        # store beside itself, but the wizard fallback used the
        # caller folder, so the same noob got two stores, both ok.
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            home = td / "clone"; home.mkdir()
            shutil.copy(ROOT / "wizard.py", home / "wizard.py")
            (home / "skill").symlink_to(ROOT / "skill",
                                         target_is_directory=True)
            elsewhere = td / "elsewhere"; elsewhere.mkdir()
            env = dict(os.environ, PATH="/usr/bin:/bin")
            p = subprocess.run(
                [sys.executable, str(home / "wizard.py"), "--json",
                 "--openclaw", str(td / "missing")],
                capture_output=True, text=True, env=env,
                cwd=elsewhere, timeout=120)
            data = json.loads(p.stdout)
            self.assertEqual(data["store"],
                             str(home / "nextaction-store.json"))
            self.assertTrue((home / "nextaction-store.json").exists())
            self.assertFalse(
                (elsewhere / "nextaction-store.json").exists())

    def test_typo_timezone_rejected_before_any_setup(self):
        # First-run bark 2026-12-22: --timezone Not/AZone passed
        # the whole wizard and was baked into rerun/cron commands.
        with tempfile.TemporaryDirectory() as td:
            store = Path(td) / "store.json"
            p = subprocess.run(
                [sys.executable, str(ROOT / "wizard.py"), "--json",
                 "--openclaw", str(Path(td) / "missing"),
                 "--store", str(store),
                 "--timezone", "Asia/Jakrta"],
                capture_output=True, text=True, timeout=60)
            self.assertEqual(p.returncode, 2, p.stdout + p.stderr)
            self.assertIn("not a real IANA timezone", p.stderr)
            self.assertIn("Asia/Jakarta", p.stderr)
            self.assertFalse(store.exists())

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


class RoutingLineTests(unittest.TestCase):
    def test_idempotent_with_backup_and_owner_text_kept(self):
        sys.path.insert(0, str(ROOT))
        import wizard
        with tempfile.TemporaryDirectory() as td:
            agents = Path(td) / "AGENTS.md"
            agents.write_text("# Owner rules\nBe kind.\n")
            ok, _ = wizard.install_routing_line(td)
            self.assertTrue(ok)
            first = agents.read_text()
            self.assertIn("Be kind.", first)
            self.assertIn("never\ngeneric task", first)
            self.assertIn("confirm", first)
            backup = Path(td) / "AGENTS.md.nextaction-backup"
            self.assertEqual(backup.read_text(),
                             "# Owner rules\nBe kind.\n")
            ok, detail = wizard.install_routing_line(td)
            self.assertTrue(ok)
            self.assertIn("already current", detail)
            self.assertEqual(agents.read_text(), first)
            self.assertEqual(first.count(wizard.ROUTING_BEGIN), 1)

    def test_stale_block_replaced_not_duplicated(self):
        sys.path.insert(0, str(ROOT))
        import wizard
        with tempfile.TemporaryDirectory() as td:
            agents = Path(td) / "AGENTS.md"
            agents.write_text("head\n" + wizard.ROUTING_BEGIN +
                              "\nold routing\n" + wizard.ROUTING_END +
                              "\ntail\n")
            ok, _ = wizard.install_routing_line(td)
            self.assertTrue(ok)
            text = agents.read_text()
            self.assertEqual(text.count(wizard.ROUTING_BEGIN), 1)
            self.assertNotIn("old routing", text)
            self.assertIn("head", text); self.assertIn("tail", text)

    def test_creates_agents_md_when_missing(self):
        sys.path.insert(0, str(ROOT))
        import wizard
        with tempfile.TemporaryDirectory() as td:
            ok, _ = wizard.install_routing_line(td)
            self.assertTrue(ok)
            self.assertIn("NextAction routing",
                          (Path(td) / "AGENTS.md").read_text())

    def test_owner_timezone_persists_into_routing_and_cron(self):
        # Bark 2026-12-23: wizard knew --timezone for cron --tz
        # but persisted it nowhere the engine reads, so on a UTC
        # VPS today/due/overdue defaulted to host date.
        sys.path.insert(0, str(ROOT))
        import wizard
        with tempfile.TemporaryDirectory() as td:
            ok, _ = wizard.install_routing_line(td, "Asia/Jakarta")
            self.assertTrue(ok)
            text = (Path(td) / "AGENTS.md").read_text()
            self.assertIn("NEXTACTION_TZ=Asia/Jakarta", text)
            # Rerun with same zone is idempotent, one block.
            ok, detail = wizard.install_routing_line(
                td, "Asia/Jakarta")
            self.assertIn("already current", detail)
            self.assertEqual(
                (Path(td) / "AGENTS.md").read_text().count(
                    wizard.ROUTING_BEGIN), 1)
        self.assertIn("NEXTACTION_TZ=Asia/Jakarta",
                      wizard.cron_message("Asia/Jakarta"))
        # Unknown zone never invents an env value.
        self.assertEqual(wizard.cron_message("Not/AZone"),
                         wizard.CRON_MESSAGE)
        self.assertNotIn("NEXTACTION_TZ",
                         wizard.routing_block("Not/AZone"))

if __name__ == "__main__":
    unittest.main()
