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
#        bash setup.sh --demo [demo.py options]   sample pipeline, no OpenClaw
#        bash setup.sh --wizard [wizard.py options]
# (bash setup.sh, not ./setup.sh: the file may arrive without its
# executable bit, and the first run restores it for later runs.)
# --wizard runs the readiness wizard instead: detects OpenClaw,
# installs the skill, checks Gateway/model/channel/cron state,
# self-tests through the installed skill, and prints the exact
# owner steps remaining. See wizard.py --help.
set -euo pipefail
cd "$(dirname "$0")"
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
SKIP_OPENCLAW=0
while [ $# -gt 0 ]; do
  case "$1" in
    --store) STORE="$2"; shift 2 ;;
    --skip-openclaw) SKIP_OPENCLAW=1; shift ;;
    -h|--help) sed -n '2,22p' "$0"; exit 0 ;;
    *) echo "Unknown option: $1 (try --help)"; exit 2 ;;
  esac
done

echo "NextAction setup"
echo "================"

if ! command -v python3 >/dev/null 2>&1; then
  echo "python3 was not found. Install Python 3 first, then rerun bash setup.sh."
  exit 1
fi
echo "1. python3 found: $(python3 --version 2>&1). Engine needs nothing else."

ENGINE="skill/nextaction/scripts/nextaction.py"
if [ "$SKIP_OPENCLAW" = "1" ]; then
  echo "2. Skipping OpenClaw skill install (--skip-openclaw)."
elif command -v openclaw >/dev/null 2>&1; then
  echo "2. Installing the skill into OpenClaw..."
  if openclaw skills install ./skill/nextaction; then
    echo "   Skill installed. Keep the Gateway alive as a service:"
    echo "     openclaw gateway install   (once; restart: openclaw gateway restart)"
  else
    echo "   Skill install did not complete. The usual cause is an"
    echo "   unconfigured Gateway. Configure the Gateway, then run:"
    echo "     openclaw skills install ./skill/nextaction"
  fi
else
  echo "2. OpenClaw CLI not found on PATH, so the skill is not installed yet."
  echo "   Install OpenClaw and configure its Gateway, model provider, and"
  echo "   channel (your accounts, your keys), then run exactly:"
  echo "     openclaw skills install ./skill/nextaction"
  echo "   The engine setup below still runs, so the store is ready."
fi

echo "3. Store file: $STORE"
if [ -f "$STORE" ]; then
  python3 "$ENGINE" --store "$STORE" verify
  echo "   Existing store verified, left untouched."
else
  # First apply-free creation: import an empty-but-valid header set
  # would create a deal, so instead let the engine create the store
  # through a dry-run-free no-op: verify reports missing, then the
  # first real message creates it. To leave a ready file behind,
  # write the empty store shape the engine itself writes.
  python3 - "$STORE" <<'PYEOF'
import json, sys
store = {"people": [], "deals": [], "questions": [], "seq": 0,
         "seq_p": 0, "seq_d": 0, "applied_events": [], "undo_stack": []}
with open(sys.argv[1], "w") as f:
    json.dump(store, f, indent=1)
PYEOF
  python3 "$ENGINE" --store "$STORE" verify
  echo "   Empty store created and verified."
fi

echo
echo "First digest (empty until your first forwarded message):"
python3 "$ENGINE" --store "$STORE" digest

TZ_NAME="$(python3 -c 'import time; print(time.tzname[0])' 2>/dev/null || echo UTC)"
IANA="$(cat /etc/timezone 2>/dev/null || echo "")"
if [ -z "$IANA" ]; then
  IANA="$(readlink /etc/localtime 2>/dev/null | sed 's|.*/zoneinfo/||' || true)"
fi
echo
echo "4. Morning digest cron (run once the Gateway is configured):"
echo "   openclaw cron add --name nextaction-morning-digest --cron \"0 8 * * *\" \\"
echo "     --tz ${IANA:-<your-iana-timezone>} --session isolated \\"
echo "     --message \"Run the NextAction morning digest for today and present it.\""
echo "   The Gateway must stay running for cron to fire. One command"
 echo "   installs it as a persistent service: openclaw gateway install"
 echo "   Restart after config changes: openclaw gateway restart"
 echo "   Confirm the first digest actually arrives in your chat."
echo
echo "Routing: run python3 wizard.py once; it writes the NextAction"
echo "routing block into your OpenClaw workspace AGENTS.md (idempotent,"
echo "with a backup), so fresh sessions read the skill instead of"
echo "generic task or memory tools."
echo
echo "Done. Forward a message about a deal to your OpenClaw chat and ask"
echo "for the queue. Backup any time with:"
echo "  python3 $ENGINE --store $STORE backup"
