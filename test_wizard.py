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
GOOD_JOB = {"id": "job-1", "name": "nextaction-morning-digest",
            "enabled": True,
            "schedule": {"kind": "cron", "expr": "0 8 * * *",
                         "tz": "Asia/Jakarta"},
            "sessionTarget": "isolated",
            "payload": {"kind": "agentTurn", "message":
                "Use the nextaction skill. Run the NextAction "
                "morning digest for today with "
                "NEXTACTION_TZ=Asia/Jakarta set for the engine "
                "command, digest --format relay, and reply with "
                "the relay field exactly, nothing before or "
                "after it."},
            "delivery": {"mode": "announce",
                         "channel": "telegram", "to": "owner"}}
if args[:2] == ["cron", "edit"]:
    open(os.path.join(os.environ["FAKE_WORKSPACE"],
                      "cron-repaired"), "w").write("yes")
    print(json.dumps({"ok": True})); raise SystemExit(0)
if args[:2] == ["cron", "add"]:
    print(json.dumps({"ok": True})); raise SystemExit(0)
if args[:2] == ["cron", "list"]:
    if mode == "garbagecron":
        print("totally not json {{{")
        raise SystemExit(0)
    if mode == "disabled":
        job = dict(GOOD_JOB, enabled=False)
        print(json.dumps({"jobs": [job]}))
        raise SystemExit(0)
    if mode == "stalecron":
        repaired = os.path.exists(os.path.join(
            os.environ["FAKE_WORKSPACE"], "cron-repaired"))
        job = GOOD_JOB if repaired else dict(
            GOOD_JOB,
            payload={"kind": "agentTurn",
                     "message": "present it"},
            delivery={"mode": "none"})
        print(json.dumps({"jobs": [job]}))
        raise SystemExit(0)
    if mode in ("ready", "deadstates", "mixedlive", "negated",
                "configuredonly"):
        print(json.dumps({"jobs": [GOOD_JOB]}))
        raise SystemExit(0)
    print("gateway cron.list requires credentials before opening "
          "a websocket\nFix: configure gateway.auth token/password")
    raise SystemExit(1)
if args[:2] == ["models", "status"]:
    print(json.dumps({"defaultModel":
                      "fake/model" if mode in ("garbagecron", "ready", "disabled", "deadstates", "mixedlive", "negated", "configuredonly", "stalecron", "channelconfigured") else None}))
    raise SystemExit(0)
if args[:2] == ["channels", "status"]:
    print("- Telegram default: enabled, configured, stopped"
          if mode == "configuredonly" else
          "- Telegram default: enabled, configured, running, "
          "connected, mode:polling")
    raise SystemExit(0)
if args[:2] == ["channels", "list"]:
    print("- Telegram default: installed, configured, enabled"
          if mode in ("ready", "configuredonly", "stalecron",
                      "channelconfigured", "garbagecron") else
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


def run_wizard(mode, extra=(), use_store=True, stale_skill=False):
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
        shutil.copytree(
            ROOT / "skill" / "nextaction",
            workspace / "skills" / "nextaction",
            ignore=shutil.ignore_patterns("__pycache__"))
        if stale_skill:
            old = workspace / "skills" / "nextaction"
            (old / "SKILL.md").write_text("old skill\n")
            (old / "scripts" / "nextaction.py").write_text(
                "old engine\n")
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
        self.assertTrue(names["Test message stored and read back"])
        self.assertFalse(names["Gateway reachable"])
        self.assertIn("openclaw gateway install",
                      " ".join(data["owner_steps"]))
        self.assertFalse(names["Model provider configured"])
        self.assertFalse(names["Chat channel connected"])
        self.assertFalse(names["8am morning list scheduled"])
        steps = " ".join(data["owner_steps"])
        self.assertIn("openclaw configure", steps)
        self.assertIn("openclaw channels add", steps)
        self.assertIn("cron add", steps)

    def test_ready_when_gateway_model_channel_cron_present(self):
        rc, data, err = run_wizard(
            "ready", ["--strict", "--timezone", "Asia/Jakarta"])
        self.assertEqual(rc, 0, err)
        self.assertTrue(data["live_ready"])
        self.assertEqual(data["owner_steps"], [])

    def test_stale_workspace_skill_updated_then_restart_required(self):
        # Telegram QA bark 2026-12-23: skills install returned ok
        # while every workspace skill file stayed yesterday's
        # copy, and the self-test ran that stale engine. The
        # wizard now syncs the workspace copy itself; under a
        # running Gateway it still refuses live-ready until the
        # restart that loads the updated skill.
        rc, data, err = run_wizard("ready", ["--strict"],
                                   stale_skill=True)
        self.assertEqual(rc, 2, err)
        self.assertFalse(data["live_ready"])
        names = {c["name"]: c for c in data["checks"]}
        self.assertFalse(names["Latest version in place"]["ok"])
        self.assertIn("workspace skill updated",
                      names["Latest version in place"]["detail"])
        self.assertIn("gateway restart",
                      " ".join(data["owner_steps"]))

    def test_skip_install_stale_skill_not_live_ready(self):
        rc, data, err = run_wizard(
            "ready", ["--strict", "--skip-install"],
            stale_skill=True)
        self.assertEqual(rc, 2, err)
        self.assertFalse(data["live_ready"])
        names = {c["name"]: c for c in data["checks"]}
        self.assertFalse(names["Latest version in place"]["ok"])
        self.assertIn("stale", names["Latest version in place"]["detail"])

    def test_configured_channel_gateway_down_not_live(self):
        # Telegram QA bark 2026-12-23: channels list said
        # configured/enabled while Gateway and polling were
        # down, and the check read connected.
        rc, data, err = run_wizard(
            "channelconfigured", ["--timezone", "Asia/Jakarta"])
        names = {c["name"]: c for c in data["checks"]}
        self.assertFalse(data["live_ready"])
        self.assertFalse(names["Gateway reachable"]["ok"])
        self.assertFalse(names["Chat channel connected"]["ok"])
        self.assertIn("Gateway is not answering",
                      names["Chat channel connected"]["detail"])

    def test_garbage_cron_answer_not_gateway_reachable(self):
        # Bark 2026-12-23: a CLI exiting 0 with non-JSON garbage
        # read "[ok] Gateway reachable: cron list answered"
        # while no Gateway had answered. Only parsed cron JSON
        # with a jobs list proves reachability; garbage is TODO
        # with an owner step, and the channel cannot count live
        # on top of it.
        rc, data, err = run_wizard(
            "garbagecron", ["--strict", "--timezone", "Asia/Jakarta"])
        self.assertEqual(rc, 2, err)
        self.assertFalse(data["live_ready"])
        names = {c["name"]: c for c in data["checks"]}
        self.assertFalse(names["Gateway reachable"]["ok"])
        self.assertIn("not proven reachable",
                      names["Gateway reachable"]["detail"])
        self.assertFalse(names["Chat channel connected"]["ok"])
        self.assertFalse(names["8am morning list scheduled"]["ok"])
        self.assertIn("gateway install",
                      " ".join(data["owner_steps"]))

    def test_configured_only_channel_status_stopped_not_live(self):
        rc, data, err = run_wizard(
            "configuredonly",
            ["--strict", "--timezone", "Asia/Jakarta"])
        self.assertEqual(rc, 2, err)
        names = {c["name"]: c for c in data["checks"]}
        self.assertTrue(names["Gateway reachable"]["ok"])
        self.assertFalse(names["Chat channel connected"]["ok"])
        self.assertIn("runtime status is not connected",
                      names["Chat channel connected"]["detail"])

    def test_stale_cron_prompt_and_delivery_repaired(self):
        # Name-only cron validation passed a stale prompt with
        # delivery none. Without --add-cron it must fail plain;
        # with it, wizard edits in place and re-lists to verify.
        rc, data, err = run_wizard(
            "stalecron", ["--strict", "--timezone", "Asia/Jakarta"])
        self.assertEqual(rc, 2, err)
        names = {c["name"]: c for c in data["checks"]}
        self.assertFalse(names["8am morning list scheduled"]["ok"])
        self.assertIn("digest prompt is stale",
                      names["8am morning list scheduled"]["detail"])
        rc, data, err = run_wizard(
            "stalecron",
            ["--strict", "--timezone", "Asia/Jakarta",
             "--add-cron"])
        self.assertEqual(rc, 0, err + json.dumps(data))
        self.assertTrue(data["live_ready"])
        names = {c["name"]: c for c in data["checks"]}
        self.assertIn("repaired",
                      names["8am morning list scheduled"]["detail"])

    def test_disabled_channel_and_cron_not_live_ready(self):
        # Bark 2026-12-22: disabled channel + disabled cron both
        # passed, so live_ready was true while intake and the
        # morning digest were dead.
        rc, data, err = run_wizard("disabled", ["--strict"])
        self.assertEqual(rc, 2, err)
        self.assertFalse(data["live_ready"])
        names = {c["name"]: c["ok"] for c in data["checks"]}
        self.assertFalse(names["Chat channel connected"])
        self.assertFalse(names["8am morning list scheduled"])
        steps = " ".join(data["owner_steps"])
        self.assertIn("not live yet", steps)
        self.assertIn("needs repair (disabled", steps)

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
        rc, data, err = run_wizard(
            "mixedlive", ["--strict", "--timezone", "Asia/Jakarta"])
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
        rc, data, err = run_wizard(
            "ready", ["--timezone", "Asia/Jakarta"],
            use_store=False)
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

    def test_setup_first_digest_uses_owner_timezone(self):
        # First-run bark 2026-12-24: setup --timezone Asia/Jakarta
        # on a UTC host printed yesterday's morning list; the zone
        # was detected after the digest and never passed to it.
        from datetime import datetime
        from zoneinfo import ZoneInfo
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            shutil.copy(ROOT / "setup.sh", td / "setup.sh")
            (td / "skill").symlink_to(ROOT / "skill",
                                      target_is_directory=True)
            env = dict(os.environ, PATH="/usr/bin:/bin")
            env.pop("NEXTACTION_TZ", None); env.pop("TZ", None)
            p = subprocess.run(
                ["bash", "setup.sh", "--skip-openclaw",
                 "--timezone", "Pacific/Kiritimati"],
                capture_output=True, text=True, env=env, cwd=td,
                timeout=120)
            self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
            want = datetime.now(
                ZoneInfo("Pacific/Kiritimati")).strftime("%d %b %Y")
            self.assertIn(f"# Morning list, {want}", p.stdout)

    def test_setup_rerun_on_store_with_deals_never_says_empty(self):
        # First-run bark 2026-12-24: fresh-copy activation journey,
        # setup rerun on a store holding 6 people and 6 deals closed
        # with "Your store starts empty" twice, so a returning seller
        # reads it as a wipe. The closing lines must name the kept
        # counts; a truly empty store still says starts empty.
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            shutil.copy(ROOT / "setup.sh", td / "setup.sh")
            (td / "skill").symlink_to(ROOT / "skill",
                                      target_is_directory=True)
            store = td / "store.json"
            store.write_text(json.dumps({
                "people": [{"id": "p001", "name": "Maya Chen"}],
                "deals": [{"id": "d001", "person_id": "p001",
                           "title": "Quote", "stage": "proposal",
                           "amount": 4500, "currency": "USD",
                           "next_action": "Send quote",
                           "due": "2026-12-21"}],
                "questions": [], "seq": 1, "seq_p": 1, "seq_d": 1,
                "applied_events": [], "undo_stack": []}))
            env = dict(os.environ, PATH="/usr/bin:/bin")
            p = subprocess.run(
                ["bash", "setup.sh", "--skip-openclaw",
                 "--store", str(store)],
                capture_output=True, text=True, env=env, cwd=td,
                timeout=120)
            self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
            self.assertNotIn("starts empty", p.stdout)
            self.assertIn("1 people and 1 deals already in this "
                          "store, kept untouched", p.stdout)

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


class SkillSyncTests(unittest.TestCase):
    def test_sync_updates_stale_copy_and_is_idempotent(self):
        sys.path.insert(0, str(ROOT))
        import wizard
        with tempfile.TemporaryDirectory() as td:
            dest = Path(td) / "skills" / "nextaction"
            (dest / "scripts").mkdir(parents=True)
            (dest / "SKILL.md").write_text("old\n")
            (dest / ".openclaw").mkdir()
            (dest / ".openclaw" / "source-origin.json").write_text(
                "{}\n")
            self.assertTrue(wizard.installed_skill_stale(td))
            ok, detail, changed = wizard.sync_installed_skill(td)
            self.assertTrue(ok, detail)
            self.assertIn("SKILL.md", changed)
            self.assertEqual(wizard.installed_skill_stale(td), [])
            self.assertEqual(
                (dest / ".openclaw" / "source-origin.json").read_text(),
                "{}\n")
            ok, detail, changed = wizard.sync_installed_skill(td)
            self.assertTrue(ok, detail)
            self.assertEqual(changed, [])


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

    def test_routing_block_natural_owner_words(self):
        sys.path.insert(0, str(ROOT))
        import wizard
        block = wizard.routing_block("Asia/Jakarta")
        for word in ("draft a follow-up", "save, list, approve",
                     "reject a draft", "sign-off", "board",
                     "queue", "search", "timeline", "review",
                     "import", "backup", "undo",
                     "never a\nfile in a drafts folder",
                     "reply with the engine output or"):
            self.assertIn(word, block)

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

    def test_healthy_rerun_skips_reinstall(self):
        # Wizard-latency bark 2026-12-23: healthy rerun made 6
        # sequential OpenClaw calls (87.98s live), starting with
        # reinstalling an already-current skill in silence, and
        # the wizard tells the owner to rerun after every owner
        # step. Probe first; reinstall only when unregistered.
        sys.path.insert(0, str(ROOT))
        import argparse, wizard
        args = argparse.Namespace(
            profile=None, openclaw="openclaw", store=None,
            timezone="Asia/Jakarta", skip_install=False,
            add_cron=False, timeout=180, json=True, strict=False)
        for eligible, want_installs in ((True, 0), (False, 1)):
            w = wizard.Wizard(args)
            calls = []
            def fake_oc(*argv, eligible=eligible, calls=calls):
                calls.append(argv)
                if argv[:2] == ("skills", "check"):
                    return 0, json.dumps({
                        "managedSkillsDir": "/tmp/m",
                        "workspaceDir": "/tmp/w",
                        "eligible": ["nextaction"] if eligible
                        else [],
                        "modelVisible": ["nextaction"]
                        if eligible else []})
                return 0, "installed"
            w.oc = fake_oc
            w.openclaw = "openclaw"
            self.assertTrue(w.step_install_skill())
            w.step_skill_ready()
            installs = [c for c in calls
                        if c[:2] == ("skills", "install")]
            checks = [c for c in calls
                      if c[:2] == ("skills", "check")]
            self.assertEqual(len(installs), want_installs, calls)
            # Healthy: one probe serves both steps. Unregistered:
            # probe, install, fresh re-probe.
            self.assertEqual(len(checks),
                             1 if eligible else 2, calls)
            if eligible:
                self.assertIn("reinstall skipped",
                              w.checks[0]["detail"])

if __name__ == "__main__":
    unittest.main()
