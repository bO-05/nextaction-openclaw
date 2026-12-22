# Lane A live reliability / first-run, 2026-12-22 15:28 WIB

Cap $0.08 stated in LOOP-CHECKPOINT before any model call. Mock
customers only, existing Mistral route via live_proxy.py. Spend
measured from proxy usage logs at conservative list price
$0.15/$0.60 per 1M tokens: log 1, 30 calls, 380,698 prompt,
3,421 completion, $0.0592; log 2 (proxy restarted for cron),
8 calls, 104,984 prompt, 808 completion, $0.0162. Total about
$0.0754 of $0.08 cap. No new key, cash, or owner credential.

## Genuinely fresh profile (first-run timing)

Profile `nextaction-fresh-a`, never existed before. Wizard one
command: 128.68s, engine_ready true, live_ready false. Skill
installed, eligible, model-visible, routing block written,
store created and verified, self-test passed. Four owner steps
remained: configure Gateway and pair device, add model
provider, connect chat channel, schedule morning cron.
Exclusions plain: OpenClaw binary already installed on this
machine (passed via --openclaw, not on PATH), no owner
credential steps timed, parallel lanes loading the machine.

## Reused live profile (routing, digest, timeline, cron)

Profile `nextaction-live`, fresh store (backup kept), gateway
listening after about 111s wall, proxy restarted first.
Wizard against it: 111.27s, every check passes except chat
channel; after the fix below, 28.43s warm, same single failure.

Three fresh sessions, no skill named in any message, routing
3/3 forwards stored through the engine, confirm ok with 8
sourced facts each (wa-lanea-001, tg-lanea-002, wa-lanea-003):

- s1 forward Maya Chen: 37.4s, 9 model calls, 116,479 prompt
  tokens, negotiation $4,500 due 25 Dec, relay line verbatim.
- s2 forward Jon Park: 31.9s, 10 calls, 116,802 prompt,
  proposal $12,000 due 24 Dec, relay line present with a
  preamble sentence before it.
- s3 forward Priya Nair: 26.1s, 9 calls, 117,422 prompt,
  proposal $7,200 due 23 Dec, relay line present after a
  "Done / Relay:" preamble.
- s1 timeline: 7.5s, 2 calls, 29,995 prompt, sourced fact
  line with evidence quote; `#` header and one bullet marker
  dropped, otherwise verbatim.
- s2 digest as of 26 Dec: reply correct and near-verbatim
  (weighted $12,975, overdue $23,700, headers dropped), but
  wall time 121.8s is not a clean measure: my 30-request proxy
  cap was exhausted and I restarted the proxy mid-turn, so
  the turn retried through that gap. Digest and cron model
  calls share the second proxy log (8 calls); per-turn token
  split for those two is not cleanly separable. Stated, not
  smoothed over.
- Cron `nextaction-morning-digest` run on demand: produced
  the 22 Dec digest in its isolated session (weighted
  $12,975, open $23,700), duration 13.0s, deliveryStatus
  not-delivered, delivery error verbatim: channel required,
  no configured channels detected. That is the exact Q5
  boundary. Intake from a real WhatsApp or Telegram account
  and digest delivery into that chat remain owner-gated and
  unproven. Never faked.

Prompt context stays about 13k tokens per model call; forwards
cost 9-10 calls where the skill prescribes prep, apply,
confirm. SKILL.md now says exactly three tool calls, no extra
file reads or post-apply checks, and relay character for
character including headers. Not re-dogfooded live: remaining
cap after cron was about $0.005, too small for a forward turn
without risking the cap. Next live lane measures it.

## Top failure reproduced and fixed: wizard owner steps

Both wizard runs printed owner steps that dropped the profile:
bare `openclaw channels add` and `rerun python3 wizard.py`
even when run with `--profile`. An owner following them
literally configures the default profile and rechecks the
wrong one, so the one remaining Q5 step could never flip the
checked profile ready. The store default had the same shape:
always the current folder, so a wizard run from a repo clone
verified a store the chat agent never reads.

Fix in wizard.py: every printed command carries the exact
binary and `--profile` the wizard used, the rerun command
preserves profile/openclaw/store/timezone, and the store
defaults to the OpenClaw workspace root (explicit --store
still wins). Regression tests in test_wizard.py (11/11;
wizard + live_proxy 15/15). Dogfood after fix against the
live profile: single owner step now reads
`openclaw --profile nextaction-live channels add ... rerun
python3 wizard.py --profile nextaction-live ...`, only the
channel check fails. Copies synced to repo/.

Engine patch spec, not edited (Lane C claimed engine 15:29
WIB): digest/timeline relay headers dropped by the model;
an engine `relay` field for digest/timeline like apply has,
or a confirm-style verbatim check, would make relay fidelity
mechanical instead of prompt-dependent. See lane-a-manifest.

Grades: Q2 PARTIAL unchanged, Q3 PARTIAL unchanged, Q5
PARTIAL unchanged, Q13 PARTIAL unchanged. Remaining lowest
gap: Q5 channel intake/delivery, one owner step, now printed
exactly; then Q2 first-run owner credential steps and
forward latency/calls.
