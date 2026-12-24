#!/usr/bin/env bash
# NextAction one-command setup.
#
# What this does, in order:
#   1. Checks python3 (the engine is standard-library only).
#   2. Installs the skill into OpenClaw when the openclaw CLI is on
#      PATH. When it is not, it prints the exact install command to
#      run after OpenClaw itself is installed, and continues.
#   3. Creates and verifies the local store file, then prints the
#      first digest so you can see the empty pipeline working.
#   4. Prints the morning-digest cron command with your timezone.
#
# What this cannot do for you (owner steps, by design):
#   - Install OpenClaw itself or configure its Gateway.
#   - Enter model-provider credentials or connect a chat channel
#     (WhatsApp, Telegram, ...). Those are your accounts and keys.
#   - Confirm the first cron digest actually arrived in your chat.
#
# Usage: bash setup.sh [--store <path>] [--skip-openclaw]
#                      [--timezone Area/City]
#        bash setup.sh --demo [demo.py options]   sample pipeline, no OpenClaw
#        bash setup.sh --wizard [wizard.py options]
# (bash setup.sh, not ./setup.sh: the file may arrive without its
# executable bit, and the first run restores it for later runs.)
# --wizard runs the readiness wizard instead: detects OpenClaw,
# installs the skill, checks Gateway/model/channel/cron state,
# self-tests through the installed skill, and prints the exact
# owner steps remaining. See wizard.py --help.
set -euo pipefail
# Remember where the owner ran this from: printed next commands and
# an explicit relative --store must work from that folder, not only
# from the repo root this script cds into.
CALLER_DIR="$PWD"
cd "$(dirname "$0")"
SCRIPT_DIR="$PWD"
if [ "$CALLER_DIR" = "$SCRIPT_DIR" ]; then
  SKILL_PATH="./skill/nextaction"
  SKILL_SHOWN="./skill/nextaction"
  WIZARD_CMD="python3 wizard.py"
  SETUP_CMD="bash setup.sh"
  ENGINE_SHOWN="skill/nextaction/scripts/nextaction.py"
else
  SKILL_PATH="$SCRIPT_DIR/skill/nextaction"
  SKILL_SHOWN="$(printf '%q' "$SCRIPT_DIR/skill/nextaction")"
  WIZARD_CMD="python3 $(printf '%q' "$SCRIPT_DIR/wizard.py")"
  SETUP_CMD="bash $(printf '%q' "$SCRIPT_DIR/setup.sh")"
  ENGINE_SHOWN="$(printf '%q' "$SCRIPT_DIR/skill/nextaction/scripts/nextaction.py")"
fi
# Restore the executable bit when the file arrived without it
# (some download and push routes drop file modes), so a later
# ./setup.sh works too. Never fatal.
chmod +x "$0" 2>/dev/null || true

if [ "${1:-}" = "--demo" ]; then
  shift
  exec python3 "$(dirname "$0")/demo.py" "$@"
fi
if [ "${1:-}" = "--wizard" ]; then
  shift
  exec python3 "$(dirname "$0")/wizard.py" "$@"
fi
STORE="nextaction-store.json"
STORE_GIVEN=0
SKIP_OPENCLAW=0
TIMEZONE_GIVEN=""
while [ $# -gt 0 ]; do
  case "$1" in
    --store)
      if [ $# -lt 2 ] || [ -z "$2" ]; then
        echo "Option --store needs a file path, for example:"
        echo "  bash setup.sh --store nextaction-store.json"
        exit 2
      fi
      STORE="$2"; STORE_GIVEN=1; shift 2 ;;
    --skip-openclaw) SKIP_OPENCLAW=1; shift ;;
    --timezone)
      if [ $# -lt 2 ] || [ -z "$2" ]; then
        echo "Option --timezone needs an IANA zone, for example:"
        echo "  bash setup.sh --timezone Asia/Jakarta"
        exit 2
      fi
      TIMEZONE_GIVEN="$2"; shift 2 ;;
    -h|--help) sed -n '2,22p' "$0"; exit 0 ;;
    *) echo "Unknown option: $1 (try --help)"; exit 2 ;;
  esac
done
# An explicit relative --store is relative to the folder the owner
# ran setup from; the default store stays beside this script.
if [ "$STORE_GIVEN" = "1" ]; then
  case "$STORE" in
    /*) ;;
    *) STORE="$CALLER_DIR/$STORE" ;;
  esac
fi
if [ "$CALLER_DIR" = "$SCRIPT_DIR" ]; then
  STORE_SHOWN="$STORE"
else
  case "$STORE" in
    /*) STORE_SHOWN="$(printf '%q' "$STORE")" ;;
    *) STORE_SHOWN="$(printf '%q' "$SCRIPT_DIR/$STORE")" ;;
  esac
fi

echo "NextAction setup"
echo "================"

if ! command -v python3 >/dev/null 2>&1; then
  echo "python3 was not found. Install Python 3 first, then rerun bash setup.sh."
  exit 1
fi
echo "1. python3 found: $(python3 --version 2>&1). Engine needs nothing else."

# A typo'd --timezone must fail plainly before anything is created,
# never land in the copy-paste cron command as a bogus zone.
valid_zone() {
  python3 -c 'import sys; from zoneinfo import ZoneInfo; ZoneInfo(sys.argv[1])' "$1" 2>/dev/null
}
if [ -n "$TIMEZONE_GIVEN" ] && ! valid_zone "$TIMEZONE_GIVEN"; then
  echo "--timezone '$TIMEZONE_GIVEN' is not a real IANA timezone."
  echo "Use Area/City, for example: bash setup.sh --timezone Asia/Jakarta"
  echo "Nothing was changed."
  exit 2
fi

ENGINE="skill/nextaction/scripts/nextaction.py"
# Honest end verdict depends on this: never tell the owner to
# forward a message when no chat path exists yet.
LIVE_STATE="not-ready"
if [ "$SKIP_OPENCLAW" = "1" ]; then
  LIVE_STATE="skipped"
  echo "2. Skipping OpenClaw skill install (--skip-openclaw)."
elif command -v openclaw >/dev/null 2>&1; then
  echo "2. Installing the skill into OpenClaw..."
  if openclaw skills install $SKILL_PATH; then
    LIVE_STATE="skill-installed"
    echo "   Skill installed. Keep the Gateway alive as a service:"
    echo "     openclaw gateway install   (once; restart: openclaw gateway restart)"
  else
    LIVE_STATE="install-failed"
    echo "   Skill install did not complete. The usual cause is an"
    echo "   unconfigured Gateway. Configure the Gateway, then run:"
    echo "     openclaw skills install $SKILL_SHOWN"
  fi
else
  LIVE_STATE="no-openclaw"
  echo "2. OpenClaw CLI not found on PATH, so the skill is not installed yet."
  echo "   Install OpenClaw and configure its Gateway, model provider, and"
  echo "   channel (your accounts, your keys), then run exactly:"
  echo "     openclaw skills install $SKILL_SHOWN"
  echo "   The engine setup below still runs, so the store is ready."
fi

echo "3. Store file: $STORE_SHOWN"
if [ -d "$STORE" ]; then
  echo "   That path is a folder, not a file. Nothing was changed."
  echo "   Rerun with a file path, for example:"
  echo "     $SETUP_CMD --store nextaction-store.json"
  exit 1
fi
STORE_DIR="$(dirname "$STORE")"
if [ ! -d "$STORE_DIR" ]; then
  if mkdir -p "$STORE_DIR" 2>/dev/null; then
    echo "   Created the folder $STORE_DIR for the store."
  else
    echo "   Could not create the folder $STORE_DIR."
    echo "   Nothing was changed. Pick a folder you can write to:"
    echo "     $SETUP_CMD --store nextaction-store.json"
    exit 1
  fi
fi
# Verify quietly: a noob needs one plain line, not the raw JSON
# counts wall. A failed verify still prints its error and stops.
verify_store() {
  if ! VERIFY_OUT="$(python3 "$ENGINE" --store "$STORE" verify 2>&1)"; then
    # Engine errors are JSON for the agent; a noob gets the plain
    # sentence inside it, never the raw object.
    printf '%s' "$VERIFY_OUT" | python3 -c '
import json, sys
raw = sys.stdin.read().strip()
try:
    print("   " + json.loads(raw).get("error", raw))
except Exception:
    print("   " + raw)
' 
    echo "   Store check failed; nothing was changed. Fix the file"
    echo "   above or rerun with --store <another-path>."
    exit 1
  fi
  # Counts for the closing lines: a rerun on a store that already
  # holds deals must never claim the store starts empty.
  STORE_COUNTS="$(printf '%s' "$VERIFY_OUT" | python3 -c '
import json, sys
try:
    d = json.loads(sys.stdin.read())
    print(int(d.get("people", 0)), int(d.get("deals", 0)))
except Exception:
    print(0, 0)
')"
  STORE_PEOPLE="${STORE_COUNTS%% *}"
  STORE_DEALS="${STORE_COUNTS##* }"
}
STORE_EXISTED=0
if [ -f "$STORE" ]; then
  STORE_EXISTED=1
  verify_store
  echo "   Existing store verified, left untouched."
else
  # First apply-free creation: import an empty-but-valid header set
  # would create a deal, so instead let the engine create the store
  # through a dry-run-free no-op: verify reports missing, then the
  # first real message creates it. To leave a ready file behind,
  # write the empty store shape the engine itself writes.
  if ! python3 - "$STORE" <<'PYEOF'
import json, sys
store = {"people": [], "deals": [], "questions": [], "seq": 0,
         "seq_p": 0, "seq_d": 0, "applied_events": [], "undo_stack": []}
try:
    with open(sys.argv[1], "w") as f:
        json.dump(store, f, indent=1)
except OSError as exc:
    print(f"   Could not write the store file: {exc.strerror or exc}.")
    sys.exit(1)
PYEOF
  then
    echo "   Nothing was changed. Pick a file path you can write to:"
    echo "     $SETUP_CMD --store nextaction-store.json"
    exit 1
  fi
  verify_store
  echo "   Empty store created and verified."
fi

# Timezone for the first digest and the cron command: the owner's
# word beats the host's.
# A UTC VPS hosting a Jakarta owner must not print an 08:00 UTC
# "morning" digest. Order: --timezone, NEXTACTION_TZ, TZ,
# /etc/timezone, /etc/localtime. Only a real IANA zone is printed;
# anything else falls through, and no zone at all stays a visible
# placeholder the owner must fill, never a guessed zone.
IANA=""; IANA_SOURCE=""
for pair in "--timezone:$TIMEZONE_GIVEN" \
            "NEXTACTION_TZ:${NEXTACTION_TZ:-}" "TZ:${TZ:-}"; do
  cand="${pair#*:}"; cand="${cand#:}"
  if [ -n "$cand" ] && valid_zone "$cand"; then
    IANA="$cand"; IANA_SOURCE="${pair%%:*}"
    break
  fi
done
if [ -z "$IANA" ]; then
  cand="$(cat /etc/timezone 2>/dev/null || echo "")"
  if [ -n "$cand" ] && valid_zone "$cand"; then
    IANA="$cand"; IANA_SOURCE="this machine"
  fi
fi
if [ -z "$IANA" ]; then
  cand="$(readlink /etc/localtime 2>/dev/null | sed 's|.*/zoneinfo/||' || true)"
  if [ -n "$cand" ] && valid_zone "$cand"; then
    IANA="$cand"; IANA_SOURCE="this machine"
  fi
fi
echo
if [ "$STORE_EXISTED" = "1" ]; then
  echo "Digest from your existing store:"
else
  echo "First digest (empty until your first forwarded message):"
fi
# The digest reads "today" in the owner's zone, not the host's:
# setup already knows the zone above, so a Jakarta owner on a UTC
# host must not be shown yesterday's morning list at first run.
if [ -n "$IANA" ]; then
  NEXTACTION_TZ="$IANA" python3 "$ENGINE" --store "$STORE" digest
else
  python3 "$ENGINE" --store "$STORE" digest
fi
echo
# Steps 4-6 run openclaw commands. When live chat is not ready
# they are later steps, not next steps: a noob who runs them now
# hits "command not found" and thinks setup broke.
case "$LIVE_STATE" in
  no-openclaw)
    echo "Steps 4-6 need OpenClaw, which is not installed yet."
    echo "Do not run them now. Install OpenClaw first (your accounts,"
    echo "your keys), then rerun this setup; it walks you through:"
    ;;
  skipped)
    echo "You skipped the OpenClaw install, so steps 4-6 are for"
    echo "later, once OpenClaw is ready:"
    ;;
  install-failed)
    echo "The skill install did not complete, so steps 4-6 are for"
    echo "later, once the Gateway is configured:"
    ;;
esac
echo "4. Connect Telegram: create your own bot with @BotFather (/newbot),"
echo "   run openclaw channels add --channel telegram, approve your pairing."
echo "5. Run $WIZARD_CMD. It checks everything and names what is left."
echo "6. When the wizard says chat is connected, schedule the 8am morning list:"
if [ -n "$IANA" ]; then
  echo "   Timezone below: $IANA (from $IANA_SOURCE). If that is not"
  echo "   where you live, rerun: $SETUP_CMD --timezone Area/City"
else
  echo "   Your timezone could not be detected; replace"
  echo "   <your-iana-timezone> below with yours, for example Asia/Jakarta."
fi
echo "   openclaw cron add --name nextaction-morning-digest --cron \"0 8 * * *\" \\"
echo "     --tz ${IANA:-<your-iana-timezone>} --session isolated --announce \\"
echo "     --delivery-target owner \\"
echo "     --message \"Use the nextaction skill. Run the NextAction morning digest for today with NEXTACTION_TZ=${IANA:-<your-iana-timezone>} set for the engine command, digest --format relay, and reply with the relay field exactly, nothing before or after it.\""
echo "   The morning list only arrives while the Gateway is running. One command"
 echo "   installs it as a persistent service: openclaw gateway install"
 echo "   Restart after config changes: openclaw gateway restart"
 echo "   Check the first morning list actually arrives in your chat."
echo
echo "Run $WIZARD_CMD once. It teaches new OpenClaw sessions to use"
echo "NextAction for customer messages, and backs up AGENTS.md first."
echo
if [ "${STORE_DEALS:-0}" -gt 0 ] || [ "${STORE_PEOPLE:-0}" -gt 0 ]; then
  echo "Your data: $STORE_PEOPLE people and $STORE_DEALS deals already in this store, kept untouched, on this machine."
  echo "Sample people live only in the separate demo file, never in this store."
else
  echo "Your data: this store starts empty and stays on this machine."
  echo "Sample people live only in the separate demo file, never in this store."
fi
echo "No shared NextAction bot or account. Your bot, your machine."
echo
if [ "$LIVE_STATE" = "skill-installed" ]; then
  echo "Engine ready and skill installed. Run $WIZARD_CMD to"
  echo "check OpenClaw, model, chat, and the 8am list before forwarding"
  echo "your first message; it names any owner step left."
elif [ "$LIVE_STATE" = "skipped" ]; then
  echo "Engine store ready; live chat is not ready yet, so there is"
  echo "nowhere to forward a message to. When OpenClaw is ready, rerun:"
  echo "  $SETUP_CMD"
  echo "  $WIZARD_CMD"
elif [ "$LIVE_STATE" = "install-failed" ]; then
  echo "Engine store ready; live chat is not ready yet, so there is"
  echo "nowhere to forward a message to. Configure the Gateway, model"
  echo "provider, and channel, then rerun:"
  echo "  $SETUP_CMD"
  echo "  $WIZARD_CMD"
else
  echo "Engine store ready; live chat is not ready yet, so there is"
  echo "nowhere to forward a message to. Install OpenClaw, configure"
  echo "Gateway, model provider, and channel, then rerun:"
  echo "  $SETUP_CMD"
  echo "  $WIZARD_CMD"
fi
echo "Backup any time with:"
echo "  python3 $ENGINE_SHOWN --store $STORE_SHOWN backup"
