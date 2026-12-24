#!/usr/bin/env python3
"""NextAction live-channel readiness wizard.

One command that does everything possible without the owner's
credentials, then says plainly what only the owner can finish:

  python3 wizard.py [--profile NAME] [--store PATH] [--json]
                    [--skip-install] [--add-cron] [--strict]

It detects OpenClaw, installs the skill, checks Gateway, model,
channel, and morning-digest cron state through the OpenClaw CLI,
creates and verifies the store, and runs a self-test message
through the installed skill engine in a throwaway store. It never
asks for, reads, or prints a credential, and it never claims live
chat intake works until a channel and model are actually present.
"""
import argparse
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError, available_timezones
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SKILL_DIR = ROOT / "skill" / "nextaction"
SKILL_FILES = ("SKILL.md", "INTAKE-PROMPT.md", "EXTRACTION.md",
               "REFERENCE.md", "nextaction.py",
               "scripts/nextaction.py", "scripts/score.py",
               "scripts/test_score.py")
CRON_NAME = "nextaction-morning-digest"
CRON_MESSAGE = ("Use the nextaction skill. Run the NextAction "
                "morning digest for today with --format relay, "
                "and reply with the relay field exactly, "
                "nothing before or after it.")


def cron_message(tz=None):
    """Cron prompt carrying the owner zone: the job fires at 08:00
    owner time, but the engine defaults "today" to the host zone
    (a UTC VPS is a day off at the edges) unless NEXTACTION_TZ
    names the owner zone in the command the agent runs."""
    if tz and valid_timezone(tz):
        return ("Use the nextaction skill. Run the NextAction "
                "morning digest for today with "
                f"NEXTACTION_TZ={tz} set for the engine command, "
                "digest --format relay, and reply with the relay "
                "field exactly, nothing before or after it.")
    return CRON_MESSAGE
ROUTING_BEGIN = "<!-- nextaction-routing:begin -->"
ROUTING_END = "<!-- nextaction-routing:end -->"
def routing_block(tz=None):
    block = ROUTING_BEGIN + """
## NextAction routing (installed by the NextAction wizard)

Customer or deal messages always go through NextAction, never
generic task, reminder, cron, or memory tools. When the owner
forwards or pastes a customer message, or asks in natural words
what is due, queue, pipeline, board, digest or morning list,
search, timeline, review, snooze, correct, import, export,
backup, restore, undo, draft a follow-up, save, list, approve,
or reject a draft, set a draft sign-off name or profile name,
or who promised what: read `skills/nextaction/SKILL.md` first
and follow it, even when they never say NextAction. A draft is
the engine stored draft in `nextaction-store.json`, never a
file in a drafts folder. For board, digest, drafts, queue,
search, timeline, and review, reply with the engine output or
relay field exactly, every line, nothing summarized or claimed
without pasting it. Storage means
the engine CLI writing `nextaction-store.json` in this workspace
root. After applying a message, run the engine `confirm
--source-msg-id <id>` command; say stored only when it returns
ok. A memory note or your summary is not storage. A forwarded
or pasted customer message is itself the instruction to store it:
never answer NO_REPLY or stay silent on one, even when it reads
like a quote from someone else. Always reply with the engine
relay line after confirm.
""" + ROUTING_END
    if tz and valid_timezone(tz):
        block = block.replace(
            "relay line after confirm.",
            "relay line after confirm. The owner timezone is "
            f"{tz}: run every engine command with "
            f"NEXTACTION_TZ={tz} set, so today, due dates, and "
            "overdue read in owner time, not host time.")
    return block


ROUTING_BLOCK = routing_block()


def installed_skill_stale(workspace_dir):
    """Skill files in the workspace copy that differ from this
    tree. Telegram QA bark 2026-12-23: `skills install` returned
    ok and the wizard self-tested the installed engine, yet every
    workspace skill file was still the 2026-12-22 copy, so live
    Telegram would have run yesterday's extraction contract and
    engine while the report claimed the current skill installed."""
    dest = Path(workspace_dir) / "skills" / "nextaction"
    stale = []
    for rel in SKILL_FILES:
        src = SKILL_DIR / rel
        dst = dest / rel
        try:
            if not dst.is_file() or dst.read_bytes() != src.read_bytes():
                stale.append(rel)
        except OSError:
            stale.append(rel)
    return stale


def sync_installed_skill(workspace_dir):
    """Copy this tree's skill into the workspace the agent reads.
    Returns (ok, detail, changed_files). Only the named skill
    files move; OpenClaw's own .openclaw metadata stays put."""
    dest = Path(workspace_dir) / "skills" / "nextaction"
    changed = []
    try:
        for rel in SKILL_FILES:
            src = SKILL_DIR / rel
            dst = dest / rel
            data = src.read_bytes()
            if not dst.is_file() or dst.read_bytes() != data:
                dst.parent.mkdir(parents=True, exist_ok=True)
                dst.write_bytes(data)
                changed.append(rel)
    except OSError as e:
        return False, f"could not update {dest}: {e}", changed
    stale = installed_skill_stale(workspace_dir)
    if stale:
        return False, ("workspace skill still differs from this "
                       "tree: " + ", ".join(stale)), changed
    if changed:
        return True, ("workspace skill updated from this tree: "
                      + ", ".join(changed)), changed
    return True, "installed copy is the latest version", changed


def install_routing_line(workspace_dir, tz=None):
    """Idempotently put the NextAction routing block in the
    workspace AGENTS.md, the file the agent reads every session.
    Live bark 2026-12-22: skill eligible and model-visible, yet
    fresh sessions never read it and claimed stored through
    generic tools. Returns (ok, detail). Backs up AGENTS.md once
    before the first change; a current block is left untouched."""
    agents = Path(workspace_dir) / "AGENTS.md"
    try:
        current = agents.read_text(encoding="utf-8") \
            if agents.is_file() else ""
    except OSError as e:
        return False, f"could not read {agents}: {e}"
    block = routing_block(tz)
    if block in current:
        return True, "routing block already current in AGENTS.md"
    if ROUTING_BEGIN in current and ROUTING_END in current:
        head, rest = current.split(ROUTING_BEGIN, 1)
        _, tail = rest.split(ROUTING_END, 1)
        updated = head + block + tail
    else:
        updated = current.rstrip() + ("\n\n" if current.strip()
                                      else "") + block + "\n"
    try:
        if agents.is_file():
            backup = agents.with_name("AGENTS.md.nextaction-backup")
            if not backup.exists():
                backup.write_text(current, encoding="utf-8")
        agents.parent.mkdir(parents=True, exist_ok=True)
        agents.write_text(updated, encoding="utf-8")
    except OSError as e:
        return False, f"could not write {agents}: {e}"
    return True, ("routing block written to workspace AGENTS.md "
                  "(previous file backed up to "
                  "AGENTS.md.nextaction-backup)")


def run(cmd, timeout=60):
    """Run a command, return (returncode, combined output)."""
    try:
        p = subprocess.run(cmd, capture_output=True, text=True,
                           timeout=timeout)
        return p.returncode, (p.stdout or "") + (p.stderr or "")
    except subprocess.TimeoutExpired:
        return 124, f"timed out after {timeout}s"
    except OSError as e:
        return 127, str(e)


def parse_json(text):
    """First JSON object in CLI output, or None. OpenClaw prints
    warnings around JSON, so scan for the outermost braces."""
    start = text.find("{")
    end = text.rfind("}")
    if start < 0 or end <= start:
        return None
    try:
        return json.loads(text[start:end + 1])
    except json.JSONDecodeError:
        return None


def valid_timezone(name):
    """True only for a real IANA zone. A typo'd --timezone used to
    pass the whole wizard, get baked into the rerun and cron
    commands, and fail (or silently never fire) at cron-add time,
    after the owner was told to expect an 08:00 digest in it."""
    if not name or name.strip() != name:
        return False
    try:
        ZoneInfo(name)
        return True
    except (ZoneInfoNotFoundError, ValueError, KeyError):
        # No tzdata on this machine at all: fall back to shape so
        # a valid zone is not rejected for a missing database.
        return (not available_timezones()
                and re.fullmatch(r"[A-Za-z_]+(/[A-Za-z0-9_+\-]+)+",
                                 name) is not None)


def detect_timezone():
    tz = os.environ.get("TZ", "").strip()
    if valid_timezone(tz):
        return tz
    try:
        link = os.readlink("/etc/localtime")
        if "zoneinfo/" in link:
            name = link.split("zoneinfo/", 1)[1]
            if valid_timezone(name):
                return name
    except OSError:
        pass
    try:
        name = Path("/etc/timezone").read_text().strip()
        if valid_timezone(name):
            return name
    except OSError:
        pass
    return None


class Wizard:
    def __init__(self, args):
        self.args = args
        self.checks = []          # {name, ok, detail}
        self.owner_steps = []     # plain words, only what owner must do
        self.openclaw = None
        self.managed_skills_dir = None
        self.workspace_dir = None
        self.started = time.monotonic()
        self._local = threading.local()

    def check(self, name, ok, detail):
        target = getattr(self._local, "checks", None)
        (target if target is not None else self.checks).append(
            {"name": name, "ok": bool(ok), "detail": detail})
        return ok

    def owner_step(self, text):
        target = getattr(self._local, "steps", None)
        (target if target is not None else self.owner_steps).append(text)

    def oc(self, *argv):
        cmd = [self.openclaw]
        if self.args.profile:
            cmd += ["--profile", self.args.profile]
        cmd += list(argv)
        return run(cmd, timeout=self.args.timeout)

    def oc_cmd(self):
        """Exact openclaw invocation for owner steps. Live bark
        2026-12-22 (lane A): steps said bare `openclaw channels
        add` and `rerun python3 wizard.py` even when the wizard
        ran with --profile, so an owner following them literally
        configured the default profile and rechecked the wrong
        one. Every printed command now carries the same profile
        and binary the wizard itself used."""
        binary = self.args.openclaw or "openclaw"
        cmd = shlex.quote(binary)
        if self.args.profile:
            cmd += f" --profile {shlex.quote(self.args.profile)}"
        return cmd

    def rerun_cmd(self):
        cmd = "python3 wizard.py"
        if self.args.profile:
            cmd += f" --profile {shlex.quote(self.args.profile)}"
        if self.args.openclaw:
            cmd += f" --openclaw {shlex.quote(self.args.openclaw)}"
        if self.args.store:
            cmd += f" --store {shlex.quote(self.args.store)}"
        if self.args.timezone:
            cmd += f" --timezone {shlex.quote(self.args.timezone)}"
        return cmd

    def store_path(self):
        """Store the agent will actually use: explicit --store,
        else the workspace root (where SKILL.md runs the engine),
        else beside wizard.py, the same default setup.sh uses.
        Before this, the no-workspace fallback was the current
        folder, so setup from one folder and the wizard from
        another created two stores, both reported ok."""
        if self.args.store:
            return Path(self.args.store)
        if self.workspace_dir:
            return Path(self.workspace_dir) / "nextaction-store.json"
        return ROOT / "nextaction-store.json"

    # -- steps -----------------------------------------------------
    def step_python(self):
        v = sys.version_info
        return self.check(
            "Python 3", v >= (3, 8),
            f"python3 {v.major}.{v.minor}.{v.micro}; engine is "
            "standard-library only, nothing else to install")

    def step_detect_openclaw(self):
        candidate = self.args.openclaw or shutil.which("openclaw")
        if candidate and not (os.path.isfile(candidate)
                              and os.access(candidate, os.X_OK)):
            # A path that does not exist or cannot run is not
            # "found"; claiming it was sends every later probe
            # into confusing failures.
            self.check("OpenClaw found", False,
                       f"{candidate} does not exist or is not "
                       "executable")
            self.owner_step(
                f"Install OpenClaw, then rerun: {self.rerun_cmd()}")
            return False
        if not candidate:
            self.check("OpenClaw found", False,
                       "openclaw CLI is not on PATH")
            self.owner_step(
                f"Install OpenClaw, then rerun: {self.rerun_cmd()}")
            return False
        self.openclaw = candidate
        return self.check("OpenClaw found", True,
                          f"{candidate} (version not probed; each "
                          "OpenClaw CLI call waits on the Gateway, "
                          "so the wizard makes as few as possible)")

    def probe_skill(self):
        """One `skills check` call, cached. Wizard-latency bark
        2026-12-23: a healthy rerun made 6 sequential OpenClaw
        calls (87.98s live, 5-32s each), starting with a reinstall
        of an already-current skill in total silence, and the
        wizard tells the owner to rerun after every owner step.
        Registration is proven by this probe; file currency is
        verified and synced separately, so reinstall only runs
        when the probe says the skill is not registered."""
        if getattr(self, "_skill_probe", None) is None:
            rc, out = self.oc("skills", "check", "--json")
            data = parse_json(out) if rc == 0 else None
            if data:
                self.managed_skills_dir = data.get(
                    "managedSkillsDir")
                self.workspace_dir = data.get("workspaceDir")
            self._skill_probe = data
        return self._skill_probe

    def step_install_skill(self):
        if self.args.skip_install:
            return self.check("Skill installed", True,
                              "skipped (--skip-install); checking "
                              "current state only")
        data = self.probe_skill()
        if data and "nextaction" in (data.get("eligible") or []) \
                and "nextaction" in (data.get("modelVisible")
                                     or []):
            return self.check(
                "Skill installed", True,
                "already installed, eligible, and visible to the "
                "model; reinstall skipped, workspace copy "
                "currency is verified below")
        rc, out = self.oc("skills", "install", str(SKILL_DIR))
        self._skill_probe = None  # re-probe fresh after install
        if rc != 0 and "already" in out.lower():
            rc = 0
        ok = self.check(
            "Skill installed", rc == 0,
            "OpenClaw accepted the install; the workspace copy "
            "is verified next" if rc == 0 else
            "install did not complete; usual cause is an "
            "unconfigured Gateway. After configuring it, run: "
            f"{self.oc_cmd()} skills install ./skill/nextaction")
        return ok

    def step_skill_ready(self):
        data = self.probe_skill()
        if not data:
            return self.check("Skill ready in OpenClaw", False,
                              "could not read `openclaw skills check`")
        eligible = "nextaction" in (data.get("eligible") or [])
        visible = "nextaction" in (data.get("modelVisible") or [])
        if eligible and visible:
            detail = "nextaction is eligible and visible to the model"
        elif eligible:
            detail = "nextaction installed but not visible to the model"
        else:
            detail = ("nextaction is not in the eligible skills list; "
                      "it may be installed in a different profile or "
                      "workspace than the one checked")
        return self.check("Skill ready in OpenClaw",
                          eligible and visible, detail)

    def step_skill_current(self, gateway_ok):
        if not self.workspace_dir:
            return self.check(
                "Latest version in place", False,
                "workspace not known yet; it comes from "
                "`openclaw skills check`, so the installed copy "
                "cannot be verified")
        if self.args.skip_install:
            stale = installed_skill_stale(self.workspace_dir)
            if stale:
                self.owner_step(
                    "The workspace skill is older than this tree "
                    "(" + ", ".join(stale) + "). Rerun without "
                    "--skip-install to update it, restart the "
                    "Gateway, then rerun " + self.rerun_cmd())
                return self.check(
                    "Latest version in place", False,
                    "workspace skill is stale: " + ", ".join(stale))
            return self.check(
                "Latest version in place", True,
                "installed copy is the latest version")
        ok, detail, changed = sync_installed_skill(
            self.workspace_dir)
        if ok and changed and gateway_ok:
            # The Gateway caches the skill list at startup, so a
            # copy updated under a running Gateway is not proven
            # loaded until restart and a clean rerun.
            self.owner_step(
                "Restart the Gateway so it loads the updated "
                f"skill: {self.oc_cmd()} gateway restart. Then "
                f"rerun {self.rerun_cmd()}")
            return self.check(
                "Latest version in place", False,
                detail + "; Gateway restart still needed to load it")
        return self.check("Latest version in place", ok, detail)

    def step_routing(self):
        if not self.workspace_dir:
            return self.check(
                "New sessions will use NextAction", False,
                "workspace not known yet; it comes from "
                "`openclaw skills check`, so routing waits on "
                "the skill check answering")
        ok, detail = install_routing_line(
            self.workspace_dir,
            self.args.timezone or detect_timezone())
        return self.check("New sessions will use NextAction", ok, detail)

    def step_gateway(self):
        # Cron goes through the Gateway, so its answer doubles as a
        # Gateway probe that needs no credential from us.
        # --json: the human table truncates job names, which made a
        # scheduled digest look missing in the live proof run.
        rc, out = self.oc("cron", "list", "--json")
        self._cron_out = out
        self._cron_rc = rc
        low = out.lower()
        # Bark 2026-12-23: exit 0 alone passed, so a CLI printing
        # garbage (broken wrapper, wrong binary, warning-only
        # output) read "Gateway reachable" while nothing had
        # answered. The probe asked for --json; only a parsed
        # object carrying a jobs list proves cron answered
        # through the Gateway.
        cron_data = parse_json(out) if rc == 0 else None
        if rc == 0 and isinstance(cron_data, dict) \
                and isinstance(cron_data.get("jobs"), list):
            return self.check(
                "Gateway reachable", True,
                f"cron list answered through the Gateway; keep it "
                f"alive as a service with one command, "
                f"{self.oc_cmd()} gateway install, and restart it "
                f"after config changes with "
                f"{self.oc_cmd()} gateway restart")
        if "requires credentials" in low or "gateway.auth" in low:
            self.owner_step(
                f"Configure the Gateway and pair this device: "
                f"{self.oc_cmd()} configure (choose Gateway), then "
                f"install it as a persistent service so it survives "
                f"the terminal closing: {self.oc_cmd()} gateway "
                f"install. Restart after config changes: "
                f"{self.oc_cmd()} gateway restart. Then rerun "
                f"{self.rerun_cmd()}")
            return self.check(
                "Gateway reachable", False,
                "Gateway auth is not configured yet, so cron and "
                "chat delivery cannot be verified from here")
        self.owner_step(
            f"Start or configure the Gateway: {self.oc_cmd()} "
            f"configure, then {self.oc_cmd()} gateway install so "
            f"it runs as a persistent service, not a foreground "
            f"shell process. Restart with {self.oc_cmd()} gateway "
            f"restart. Then rerun {self.rerun_cmd()}")
        if rc == 0:
            return self.check(
                "Gateway reachable", False,
                "cron list exited cleanly but its answer was not "
                "readable cron JSON, so the Gateway is not proven "
                "reachable: "
                + (out.strip().splitlines()[0][:160]
                   if out.strip() else "empty answer"))
        return self.check("Gateway reachable", False,
                          "cron list did not answer: "
                          + out.strip().splitlines()[0][:160]
                          if out.strip() else "no answer")

    def step_model(self):
        rc, out = self.oc("models", "status", "--json")
        data = parse_json(out) if rc == 0 else None
        if not data:
            return self.check("Model provider configured", False,
                              "could not read `openclaw models status`")
        model = data.get("defaultModel") or data.get("resolvedDefault")
        if model:
            return self.check("Model provider configured", True,
                              f"default model: {model}")
        self.owner_step(
            f"Add a model provider with your own key or login: "
            f"{self.oc_cmd()} configure (choose model provider), "
            f"then rerun {self.rerun_cmd()}")
        return self.check(
            "Model provider configured", False,
            "no default model set; extraction cannot run in chat yet")

    def step_channel(self, gateway_ok=False):
        rc, out = self.oc("channels", "list")
        low = out.lower()
        if rc == 0 and "no configured chat channels" in low:
            self.owner_step(
                f"Connect the chat account you will forward from: "
                f"{self.oc_cmd()} channels add (guided), for "
                f"example Telegram or WhatsApp, then rerun "
                f"{self.rerun_cmd()}")
            return self.check(
                "Chat channel connected", False,
                "no configured chat channels; live intake is not "
                "proven until one is connected")
        if rc == 0 and out.strip():
            # Bark 2026-12-22: any non-empty output passed, so a
            # disabled Telegram, an unpaired WhatsApp, and even a
            # config warning all read "live ready" while intake
            # was dead. Bark 2026-12-23: the dead-word list alone
            # still passed awaiting-pairing, stopped, offline,
            # not-configured, invalid-token, and a bare
            # update-available line as live. A channel counts
            # only on a positive state word, dead markers
            # override it, and an unknown state is not proven
            # live: this wizard never claims intake works until
            # a channel is actually present.
            dead = ("disabled", "not paired", "unpaired",
                    "disconnected", "not connected",
                    "no configured", "not configured",
                    "logged out", "unauthorized", "invalid",
                    "expired", "revoked", "pairing pending",
                    "pairing required", "awaiting", "pending",
                    "waiting", "stopped", "offline",
                    "not running", "needs login", "scan qr",
                    "starting", "unknown", "setup required",
                    "incomplete", "missing", "error", "failed",
                    "inactive", "unlinked", "unhealthy",
                    "not ready", "not active", "not online",
                    "not enabled", "not linked", "not healthy",
                    "not listening")
            alive = ("connected", "linked", "paired", "running",
                     "online", "active", "ready", "configured",
                     "enabled", "healthy", "listening")

            def _alive_word(low):
                # Bark 2026-12-23: substring matching read
                # "not ready", "inactive", and "unlinked" as
                # live, so live_ready was true with every
                # channel dead. An alive word counts only as
                # a whole word not negated just before it.
                for word in alive:
                    for m in re.finditer(
                            r"(?<![a-z])" + word + r"(?![a-z])",
                            low):
                        before = low[:m.start()].rstrip(" -:")
                        if before.endswith(("not", "no", "never")):
                            continue
                        return True
                return False

            lines = [ln.strip("- ").strip()
                     for ln in out.splitlines()
                     if ln.strip().startswith("-")]
            live = [ln for ln in lines
                    if ln and not any(m in ln.lower()
                                      for m in dead)
                    and _alive_word(ln.lower())]
            if live:
                # Telegram QA bark 2026-12-23: channels list is
                # configuration, not runtime. It read connected
                # while the Gateway and Telegram polling were
                # down. Configured is only a candidate; the
                # Gateway status probe must say running and
                # connected before intake counts as live.
                if not gateway_ok:
                    return self.check(
                        "Chat channel connected", False,
                        "channel is configured (" +
                        "; ".join(live)[:140] +
                        ") but the Gateway is not answering, so "
                        "Telegram/WhatsApp intake is not live")
                rc2, out2 = self.oc("channels", "status")
                lines2 = [ln.strip("- ").strip()
                          for ln in out2.splitlines()
                          if ln.strip().startswith("-")]
                runtime_alive = ("connected", "linked", "paired",
                                 "running", "online", "active",
                                 "ready", "healthy", "listening")
                def _runtime_word(low):
                    for word in runtime_alive:
                        for m in re.finditer(
                                r"(?<![a-z])" + word + r"(?![a-z])",
                                low):
                            before = low[:m.start()].rstrip(" -:")
                            if before.endswith(("not", "no", "never")):
                                continue
                            return True
                    return False
                live2 = [ln for ln in lines2
                         if ln and not any(m in ln.lower()
                                           for m in dead)
                         and _runtime_word(ln.lower())]
                if rc2 == 0 and live2:
                    return self.check(
                        "Chat channel connected", True,
                        "; ".join(live2)[:200])
                state2 = ("; ".join(lines2)[:160]
                          or out2.strip()[:160] or "no answer")
                self.owner_step(
                    "Your chat channel is configured but not "
                    f"running yet ({state2}). Start the Gateway, "
                    "approve pairing for your own account if it "
                    f"asks, then rerun {self.rerun_cmd()}")
                return self.check(
                    "Chat channel connected", False,
                    "channel configured but runtime status is not "
                    f"connected: {state2}")
            state = "; ".join(lines)[:160] or out.strip()[:160]
            self.owner_step(
                f"Your chat channel is not live yet ({state}). "
                f"Finish connecting it: {self.oc_cmd()} channels "
                f"add (guided), approve pairing for your own "
                f"account, then rerun {self.rerun_cmd()}")
            return self.check(
                "Chat channel connected", False,
                f"no live channel in `channels list` output: "
                f"{state}; live intake is not proven")
        self.owner_step(
            f"Connect the chat account you will forward from: "
            f"{self.oc_cmd()} channels add (guided), for example "
            f"Telegram or WhatsApp, then rerun {self.rerun_cmd()}")
        return self.check("Chat channel connected", False,
                          "could not read `openclaw channels list`")

    def cron_command(self):
        tz = self.args.timezone or detect_timezone() or "<your-iana-timezone>"
        return (f"{self.oc_cmd()} cron add --name {CRON_NAME} "
                f"--cron \"0 8 * * *\" --tz {shlex.quote(tz)} "
                f"--session isolated --announce "
                f"--delivery-target owner "
                f"--message {shlex.quote(cron_message(tz))}")

    def cron_problems(self, job, tz):
        """Why an existing digest job would not deliver the
        current digest at 08:00 owner time. Telegram QA bark
        2026-12-23: any enabled job with the right name passed,
        including the live job whose payload had no owner
        timezone and no relay-exact instruction. Name is not
        delivery."""
        problems = []
        if job.get("enabled") is False:
            problems.append("disabled")
        schedule = job.get("schedule") or {}
        if schedule.get("kind") != "cron" or \
                schedule.get("expr") != "0 8 * * *":
            problems.append("schedule is not daily 08:00")
        if not tz:
            problems.append("owner timezone unknown")
        elif schedule.get("tz") != tz:
            problems.append(f"schedule timezone is "
                            f"{schedule.get('tz') or 'unset'}, not {tz}")
        if job.get("sessionTarget") not in (None, "isolated"):
            problems.append("session is not isolated")
        payload = job.get("payload") or {}
        if payload.get("kind") not in (None, "agentTurn") or \
                payload.get("message") != cron_message(tz):
            problems.append("digest prompt is stale")
        delivery = job.get("delivery") or {}
        route = bool(delivery.get("to") or
                     delivery.get("target") == "owner" or
                     (delivery.get("channel") and
                      delivery.get("channel") != "last"))
        if delivery.get("mode") != "announce" or not route:
            problems.append("delivery route is not explicit announce")
        return problems

    def step_cron(self, gateway_ok):
        if not gateway_ok:
            self.owner_step(
                "After the Gateway works, schedule the morning "
                "digest once: " + self.cron_command() +
                " Then confirm the first digest actually arrives "
                "in your chat.")
            return self.check(
                "8am morning list scheduled", False,
                "cannot verify or add the cron job until the "
                "Gateway answers")
        tz = self.args.timezone or detect_timezone()
        cron_data = parse_json(getattr(self, "_cron_out", ""))
        jobs = [j for j in (cron_data or {}).get("jobs", [])
                if isinstance(j, dict)
                and j.get("name") == CRON_NAME]
        if len(jobs) > 1:
            self.owner_step(
                f"Remove the duplicate {CRON_NAME} jobs in "
                "OpenClaw so only one morning digest can fire, "
                f"then rerun {self.rerun_cmd()} --add-cron")
            return self.check(
                "8am morning list scheduled", False,
                f"{len(jobs)} jobs share the {CRON_NAME} name; "
                "duplicate digests would fire")
        if jobs:
            job = jobs[0]
            problems = self.cron_problems(job, tz)
            if not problems:
                return self.check(
                    "8am morning list scheduled", True,
                    f"{CRON_NAME} scheduled daily 08:00 {tz}, "
                    "isolated, explicit announce delivery")
            if not self.args.add_cron:
                self.owner_step(
                    f"The {CRON_NAME} job needs repair (" +
                    "; ".join(problems) + "). Rerun " +
                    self.rerun_cmd() +
                    " --add-cron to repair it in place, then "
                    "confirm the next digest arrives in your chat")
                return self.check(
                    "8am morning list scheduled", False,
                    f"{CRON_NAME} exists but " + "; ".join(problems))
            if not tz:
                return self.check(
                    "8am morning list scheduled", False,
                    "timezone unknown; rerun with --timezone "
                    "Area/City, for example --timezone Asia/Jakarta")
            delivery = job.get("delivery") or {}
            argv = ["cron", "edit", str(job.get("id") or CRON_NAME),
                    "--cron", "0 8 * * *", "--tz", tz,
                    "--session", "isolated", "--enable",
                    "--announce", "--message", cron_message(tz)]
            if delivery.get("channel") and delivery.get("to"):
                argv += ["--channel", str(delivery["channel"]),
                         "--to", str(delivery["to"])]
            else:
                argv += ["--delivery-target", "owner"]
            rc, out = self.oc(*argv)
            if rc != 0:
                return self.check(
                    "8am morning list scheduled", False,
                    "cron repair failed: " +
                    (out.strip().splitlines()[-1][:160]
                     if out.strip() else "no answer"))
            rc, out = self.oc("cron", "list", "--json")
            data = parse_json(out) if rc == 0 else None
            repaired = [j for j in (data or {}).get("jobs", [])
                        if isinstance(j, dict)
                        and j.get("name") == CRON_NAME]
            if len(repaired) == 1 and \
                    not self.cron_problems(repaired[0], tz):
                self.owner_step(
                    "Confirm the next morning digest actually "
                    "arrives in your chat at 08:00 " + tz)
                return self.check(
                    "8am morning list scheduled", True,
                    f"repaired {CRON_NAME}: " + "; ".join(problems))
            return self.check(
                "8am morning list scheduled", False,
                "cron repair did not verify on re-list")
        if self.args.add_cron:
            if not tz:
                return self.check(
                    "8am morning list scheduled", False,
                    "timezone unknown; rerun with --timezone "
                    "Area/City, for example --timezone Asia/Jakarta")
            rc, out = self.oc("cron", "add", "--name", CRON_NAME,
                              "--cron", "0 8 * * *", "--tz", tz,
                              "--session", "isolated", "--announce",
                              "--delivery-target", "owner",
                              "--message", cron_message(tz))
            if rc == 0:
                self.owner_step(
                    "Confirm the first morning digest actually "
                    "arrives in your chat tomorrow at 08:00 " + tz)
                return self.check("8am morning list scheduled", True,
                                  f"added {CRON_NAME} for 08:00 {tz}")
            return self.check(
                "8am morning list scheduled", False,
                "cron add failed: " +
                (out.strip().splitlines()[-1][:160]
                 if out.strip() else "no answer"))
        self.owner_step(
            "Schedule the morning digest once: " + self.cron_command() +
            " (or rerun with --add-cron). Then confirm the first "
            "digest actually arrives in your chat.")
        return self.check("8am morning list scheduled", False,
                          f"{CRON_NAME} is not scheduled yet")

    def engine_path(self):
        """Installed skill engine if present, else the repo copy."""
        candidates = []
        if self.workspace_dir:
            candidates.append(Path(self.workspace_dir) / "skills")
        if self.managed_skills_dir:
            candidates.append(Path(self.managed_skills_dir))
        for base in candidates:
            p = base / "nextaction" / "scripts" / "nextaction.py"
            if p.is_file():
                return p, "installed skill"
        return SKILL_DIR / "scripts" / "nextaction.py", "repo skill copy"

    def step_store(self):
        engine, _ = self.engine_path()
        store = self.store_path()
        if store.is_file():
            rc, out = run([sys.executable, str(engine),
                           "--store", str(store), "verify"])
            detail = "verify failed"
            if rc != 0 and out.strip():
                detail = out.strip().splitlines()[-1][:200]
                try:
                    detail = json.loads(detail).get("error", detail)
                except (ValueError, AttributeError):
                    pass
            return self.check("Store file", rc == 0,
                              f"{store} exists and verifies"
                              if rc == 0 else
                              f"{store} exists but does not verify: "
                              + detail)
        empty = {"people": [], "deals": [], "questions": [], "seq": 0,
                 "seq_p": 0, "seq_d": 0, "applied_events": [],
                 "undo_stack": []}
        try:
            store.parent.mkdir(parents=True, exist_ok=True)
            store.write_text(json.dumps(empty, indent=1))
        except OSError as e:
            return self.check("Store file", False,
                              f"could not create {store}: {e}")
        rc, _ = run([sys.executable, str(engine),
                     "--store", str(store), "verify"])
        return self.check("Store file", rc == 0,
                          f"created and verified {store}")

    def step_self_test(self):
        """One message through the installed skill engine, throwaway
        store, so the owner's real pipeline is never touched."""
        engine, where = self.engine_path()
        due = time.strftime(
            "%Y-%m-%d", time.localtime(time.time() + 86400))
        event = {
            "source_msg_id": "wizard-self-test-1",
            "person": "Wizard Test",
            "company": "Self Test Co",
            "amount": 1000, "currency": "USD",
            "stage": "qualified",
            "next_action": "Send the self-test quote",
            # Due tomorrow so the digest lists it by name; a far
            # future date is correctly hidden from the morning view.
            # Evidence states the date: the date gate rejects a
            # claimed due date the message never promised.
            "due_date": due,
            "confidence": 0.95,
            "evidence": f"budget is $1,000 for the self-test "
                        f"quote by {due}",
            "source_text": "Wizard Test said budget is $1,000 "
                           f"for the self-test quote by {due}",
        }
        with tempfile.TemporaryDirectory() as td:
            store = str(Path(td) / "self-test-store.json")
            # apply reads the event JSON from stdin via heredoc in
            # the skill workflow; feed it the same way.
            try:
                p = subprocess.run(
                    [sys.executable, str(engine), "--store", store,
                     "apply"], input=json.dumps(event),
                    capture_output=True, text=True, timeout=30)
                rc, out = p.returncode, p.stdout + p.stderr
            except (OSError, subprocess.TimeoutExpired) as e:
                return self.check("Test message stored and read back", False, str(e))
            if rc != 0:
                return self.check(
                    "Test message stored and read back", False,
                    "apply failed: " +
                    (out.strip().splitlines()[-1][:160]
                     if out.strip() else "no output"))
            rc2, digest = run([sys.executable, str(engine),
                               "--store", store, "digest",
                               "--format", "md"], timeout=30)
            ok = rc2 == 0 and "Wizard Test" in digest
            return self.check(
                "Test message stored and read back", ok,
                f"one message applied and shown in the digest via "
                f"the {where} engine; throwaway store deleted"
                if ok else "digest did not show the self-test deal")

    # -- report ----------------------------------------------------
    def run_all(self):
        self.step_python()
        have_oc = self.step_detect_openclaw()
        gateway_ok = False
        if have_oc:
            if not self.args.json:
                # No silent half-minutes: live calls took 5-32s
                # each and the first probe printed nothing, so a
                # noob owner reads a working wizard as hung.
                print("  checking skill (each OpenClaw CLI call "
                      "can take ~30s on a small machine)...",
                      file=sys.stderr, flush=True)
            self.step_install_skill()
            # Probes run one at a time. Live proof 2026-12-22:
            # four parallel OpenClaw CLI calls on a small machine
            # starved each other past the timeout and reported a
            # working Gateway, model, and skill as unreadable.
            # Sequential calls took 5-32s each and told the truth.
            gateway_ok = False
            for name, fn in (("skill", self.step_skill_ready),
                             ("gateway", self.step_gateway),
                             ("model", self.step_model)):
                if not self.args.json and name != "skill":
                    print(f"  checking {name}...",
                          file=sys.stderr, flush=True)
                ok = fn()
                if name == "gateway":
                    gateway_ok = ok
                if not self.args.json:
                    print(f"  checked {name}", file=sys.stderr)
            if not self.args.json:
                print("  checking channel...",
                      file=sys.stderr, flush=True)
            self.step_channel(gateway_ok)
            if not self.args.json:
                print("  checked channel", file=sys.stderr)
                print("  checking morning digest cron...",
                      file=sys.stderr, flush=True)
            self.step_skill_current(gateway_ok)
            self.step_routing()
            self.step_cron(gateway_ok)
        else:
            for name in ("Skill installed", "Skill ready in OpenClaw",
                         "Latest version in place",
                         "Gateway reachable",
                         "Model provider configured",
                         "Chat channel connected",
                         "New sessions will use NextAction",
                         "8am morning list scheduled"):
                self.check(name, False, "waiting on OpenClaw install")
        self.step_store()
        self.step_self_test()
        return self.report()

    def report(self):
        live_names = {"Skill ready in OpenClaw",
                      "Latest version in place", "Gateway reachable",
                      "Model provider configured",
                      "Chat channel connected",
                      "New sessions will use NextAction",
                      "8am morning list scheduled", "Test message stored and read back"}
        live_ready = all(c["ok"] for c in self.checks
                         if c["name"] in live_names)
        engine_ready = all(c["ok"] for c in self.checks
                           if c["name"] in ("Python 3", "Store file",
                                            "Test message stored and read back"))
        seconds = round(time.monotonic() - self.started, 2)
        result = {
            "live_ready": live_ready,
            "engine_ready": engine_ready,
            "seconds": seconds,
            "checks": self.checks,
            "owner_steps": self.owner_steps,
            "store": str(self.store_path()),
        }
        if self.args.json:
            print(json.dumps(result, indent=1))
        else:
            print("NextAction readiness wizard")
            print("===========================")
            for c in self.checks:
                mark = "ok  " if c["ok"] else "TODO"
                print(f"[{mark}] {c['name']}: {c['detail']}")
            print()
            if live_ready:
                print("Ready. Try it now: forward this mock message "
                      "to your bot: 'Hi, this is Maya Chen from "
                      "Northwind Bakery. We agreed $4,500 for the "
                      "revised quote. Please send it by Friday.' "
                      "Expect a reply naming Maya, $4,500, and the "
                      "due date, or one short question. Then send "
                      "'queue' and check she is listed. The first "
                      "8am morning list still needs your eyes to "
                      "confirm it arrived.")
            elif engine_ready:
                print("Engine ready, live chat not ready yet. The "
                      "store and self-test work; chat intake is "
                      "not proven until the steps below are done.")
            else:
                print("Not ready. Fix the TODO lines above first.")
            if self.owner_steps:
                print()
                print("Only you can finish these (your accounts "
                      "and keys):")
                for i, step in enumerate(self.owner_steps, 1):
                    print(f"{i}. {step}")
            print()
            print(f"Wizard took {seconds}s, most of it waiting on "
                  "OpenClaw CLI calls. No credential was asked "
                  "for, read, or printed.")
        if self.args.strict and not live_ready:
            return 2
        return 0 if engine_ready else 1


def main(argv=None):
    ap = argparse.ArgumentParser(
        description="NextAction live-channel readiness wizard")
    ap.add_argument("--profile", help="OpenClaw profile name")
    ap.add_argument("--openclaw", help="path to the openclaw CLI")
    ap.add_argument("--store", default=None,
                    help="store file path (default: "
                         "nextaction-store.json in the OpenClaw "
                         "workspace root, the store the chat agent "
                         "uses; beside wizard.py, matching "
                         "setup.sh, if no workspace is known yet)")
    ap.add_argument("--timezone", help="IANA timezone for the "
                    "morning digest, for example Asia/Jakarta")
    ap.add_argument("--skip-install", action="store_true",
                    help="check state without installing the skill "
                         "(the AGENTS.md routing block is still "
                         "written, idempotently, with a backup)")
    ap.add_argument("--add-cron", action="store_true",
                    help="add the morning digest cron job when the "
                         "Gateway answers and it is missing")
    ap.add_argument("--timeout", type=int, default=180,
                    help="seconds to wait per OpenClaw command "
                         "(live proof: single CLI calls took "
                         "27-32s on a small machine)")
    ap.add_argument("--json", action="store_true",
                    help="machine-readable report")
    ap.add_argument("--strict", action="store_true",
                    help="exit 2 unless fully live-ready")
    args = ap.parse_args(argv)
    if args.timeout < 1:
        ap.error("--timeout must be at least 1 second")
    if args.timezone and not valid_timezone(args.timezone):
        ap.error(f"--timezone {args.timezone!r} is not a real IANA "
                 "timezone; use Area/City, for example "
                 "--timezone Asia/Jakarta")
    return Wizard(args).run_all()


if __name__ == "__main__":
    sys.exit(main())
