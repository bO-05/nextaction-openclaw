# Live end-to-end proof, 2026-12-22

Run on this machine, isolated OpenClaw profile `nextaction-live`,
OpenClaw 2026.12.16, mock customer data only. Model spend cap $0.10
stated before the run; measured spend about $0.073 at Mistral list
price (477,288 prompt tokens, 1,726 completion tokens,
mistral-small-2603 at $0.15/$0.60 per 1M, prices checked 2026-12-20).
No new key, no cash, no owner credential used.

## What actually ran

1. Gateway configured locally (loopback port 18798, token auth with a
   locally generated token) and started. Health answered: agents main,
   session store live.
2. Model provider registered as a custom OpenAI-compatible provider
   pointing at `live_proxy.py` on 127.0.0.1, which forwards to Mistral
   through the already-approved connector route and enforces a hard
   request cap. An owner with their own key skips the proxy:
   `openclaw onboard --auth-choice mistral-api-key`.
3. Skill installed into the profile workspace; `skills check --json`
   lists nextaction eligible and model-visible.
4. Real agent turn through the Gateway (session
   agent:main:nextaction-live-proof, 19.2s agent time): owner forwarded
   mock chat wa-2026-12-22-001, Maya Chen, Northwind Bakery, $4,500,
   send contract by 2026-12-25. The agent extracted, applied through
   the engine, and reported who, change, next action, due date, source
   id. The store holds sourced facts for person, company, amount,
   stage, next action, and due date, each pointing at
   wa-2026-12-22-001.
5. Second turn in the same session presented the morning digest from
   the engine: Start here send contract, Maya Chen ($4,500), due 25 Dec.
6. Cron job `nextaction-morning-digest` created through the Gateway
   (0 8 * * *, Asia/Jakarta, isolated session) and run on demand. The
   isolated run produced the digest text in its session. Delivery
   status: not-delivered, because no chat channel is connected.

## The exact remaining boundary

One owner step, proven by the wizard against the live profile
(53.4s): every check passes except chat channel. Owner step verbatim:
connect the chat account you will forward from, `openclaw channels
add` guided, Telegram or WhatsApp, then rerun `python3 wizard.py`.
Channel account login is the owner's credential; nothing else is.
Until then, intake through a real WhatsApp or Telegram account and
digest delivery into that chat are unproven. Everything upstream of
the channel is proven live, not simulated.

## Barks found by dogfooding the live run

- Stage called "won" when the quote was accepted but the contract was
  not signed yet. Extraction judgement, published here, not hidden.
- OpenClaw agent context is heavy: about 14.6k prompt tokens per model
  call, 25 calls across intake, digest, and cron turns. The engine
  extraction itself is cheap; the agent harness around it is not.
- Gateway and proxy died when their parent shell exited; both need a
  tracked background process or a service, which the wizard owner
  steps should say plainly.
- Wizard misread live state three ways, all fixed with tests: human
  cron table truncates job names (now `--json`), four parallel CLI
  probes starved each other past timeout on a small machine (now
  sequential), and the 60s CLI timeout was under real 27-32s calls
  (now 180s).
- First cron run failed provider preflight while the proxy was down;
  OpenClaw reported it plainly in run history and retried cleanly.

## Evidence files (local run folder, not all published)

agent-turn1.json, agent-turn2-digest.json, cron-add.txt,
cron-runs2.txt, wizard-live2.json, proxy-usage*.jsonl, and the
workspace store with sourced facts. Gateway token and config patch
stay local and are never published.

## Barks fixed after the live run, 2026-12-22

- Won before signing: extraction prompt, contract, and skill now say
  won only when signed or paid is explicitly stated; quote accepted
  or contract still to send or sign is negotiation. Engine guard
  enforces it from the evidence, source text, and next action, so a
  claimed won with pending contract wording and no signed or paid
  proof stores as negotiation. Owner's own words bypass. Dogfood of
  the live message shape: Negotiation, open $4,500, won $0, digest
  Start here send contract due 25 Dec. Published events rescored:
  fixture one 97.92%, held-out 97.73%, fresh 97.73%, variance means
  95.14% and 97.73%, duplicates 0, totals exact, no claim change.
- Agent context: SKILL.md load path trimmed 18,236 to 12,976 chars,
  about 1,315 fewer approximate tokens per call if the full skill
  loads, same commands and safety rules. Intake prompt grew slightly
  for the won rule. The 14.6k harness figure stands as measured;
  no new live call was spent to re-measure it.
- Persistence: wizard, setup, README, and skill now say one command,
  `openclaw gateway install`, installs the Gateway as a persistent
  service, `openclaw gateway restart` after config changes. The
  local proxy was proof harness only; an owner with their own model
  key skips it, and anyone running a local proxy must keep it in a
  tracked background process or service the same way.

## Lived week, 2026-12-22 (pro-level lane B)

Multi-message, multi-day trajectory through real agent turns in the
same isolated profile, mock customers only, fresh store, world-state
assertion after every turn. Cap $0.15 stated first; proxy hard cap
56 requests. Measured: 56 requests, 769,049 prompt and 7,623
completion tokens, about $0.120 at list price. Gateway startup took
about 2.5 minutes under parallel load; turns ran 17-46s after the
first (173s, cold session plus load).

Run 1, 6 of 7 assertions pass: forward Maya (negotiation, not won,
$4,500 due 25 Dec), forward Jon ($12,000 proposal due 24 Dec),
owner correction $4,500 to $4,800, snooze Jon to 29 Dec with digest
as of 26 Dec (Maya overdue $4,800, Jon snoozed), signed-and-paid
Maya won, cron digest produced in its isolated session with
delivery not-delivered, no channel connected. The failure: a hedged
forward, "budget might stretch to $15,000, not sure yet, checking
with my partner", silently replaced Jon's confirmed $12,000 with no
question. Also barked: won Maya still read Start here send contract.

Fixes, each with regression tests: conditional amount wording
(might, not sure, checking with, pending approval) no longer
replaces a confirmed amount; it queues one owner question and
answer --yes stores it. A first conditional budget still stores as
a pipeline estimate. Won with no stated follow-through clears the
stale pre-close promise; won re-emitting a contract/signing next
action after signed-or-paid evidence drops it; a stated kickoff
survives. Intake prompt now separates approximate amounts (store)
from conditional amounts (uncertain).

Runs 2-3 barked on routing: the agent claimed stored while writing
a memory note, then ran the engine from the skill folder so the
store landed there, a second wrong database. Skill now says storage
means the engine CLI writing the workspace-root store, never claim
stored without an ok engine result, and run commands from the
workspace root.

Run 4, fresh session and store: T1-T6 assertions all pass live,
including the hedged $15,000 held behind a question with $12,000
intact, owner answer storing $15,000, correction, snooze, and the
26 Dec digest. T7 signed-and-paid applied won $4,800 to the store;
the turn then hit the 56-request proxy cap during retries and was
stopped, so its reply and timeline presentation are unproven in
run 4. Timeline presentation was proven in run 1, thinly: one
summary line, not the sourced fact list. That stays a bark.

Channel boundary unchanged and honest: intake from a real
WhatsApp or Telegram account and digest delivery into that chat
remain unproven until the owner connects a channel. Everything
upstream ran live, repeatedly, with failures published above.

## Live efficiency lane, 2026-12-22

Cap $0.08 stated first; measured about $0.040 at list price across
three bounded trajectories (258,787 prompt and 2,612 completion
tokens, mistral-small-2603). Honest result: routing, not context
size, is the live bottleneck.

Offline cuts shipped: SKILL.md 15,193 to 7,036 chars (rare surfaces
moved to REFERENCE.md, read only on demand; about 2,000 fewer
approximate tokens every call once loaded). New `prep` command
prints extraction prompt plus delimited roster in one tool call, so
intake is prep then apply. Apply returns an engine-written one-line
`relay` the agent copies verbatim. Digest, queue, timeline, review,
and search markdown are relay-verbatim by contract; timeline
specifically never becomes a one-line summary. Timeline same-day
facts keep recorded order (an owner correction no longer sorts
before the message it corrected), placeholder next_action "None"
from the agent means absent and never stores, and an already-won
deal re-confirmed signed/paid drops a leftover pre-close promise.

Live barks, published not hidden: in two fresh sessions the agent
never read the skill and used generic task/cron/memory tools
instead; the store stayed empty while replies claimed stored.
Skill was eligible and model-visible; routing is model choice
among 26 visible skills and mistral-small chose wrong. The skill
description now says always read this skill first and never use
generic task/reminder/cron/memory for a customer message. After a
gateway restart (skill list is cached at startup) the forward did
route to the engine: Maya Chen negotiation, $4,500, due 25 Dec,
sourced wa-eff-001. That turn still took 8 model calls, prompt
growing 9,206 to 14,434 tokens, and the gateway tick timed out
before the reply; then the proxy hard cap returned 429 and the
remaining turns burned retries. Timeline verbatim presentation
remains unproven live; the contract and engine output are tested
offline. Gateway startup under parallel load took about 155s,
then about 135s on restart. Channel boundary unchanged.

## Routing reliability lane, 2026-12-22

Fix for the efficiency-lane bark (fresh sessions never read the
skill, generic task/cron/memory tools, empty store, replies
claiming stored). Two general changes, no prompt begging:

- The wizard now writes a delimited NextAction routing block
  into the OpenClaw workspace `AGENTS.md`, the file the agent
  reads every session: customer messages always read
  `skills/nextaction/SKILL.md` first, never generic tools,
  storage means the engine writing the workspace-root store.
  Idempotent (a current block is untouched, a stale block is
  replaced in place, owner text kept), previous file backed up
  once to `AGENTS.md.nextaction-backup`. `setup.sh` points at
  the wizard for this step. The routing check is part of
  live-ready.
- Verify-after-claim contract: new engine command `confirm
  --source-msg-id <id>` returns ok only when sourced facts or a
  waiting question for that message are really in this store,
  and plainly refuses a false stored claim otherwise. SKILL.md
  intake now runs confirm after apply and relays the stored
  line only on ok.

Live rerun, same isolated profile, fresh store, mock data, cap
$0.08 stated first. Measured about $0.057 at list price: 28
model calls, 367,537 prompt and 3,091 completion tokens,
mistral-small-2603. Two fresh sessions, five turns, routing
2/2 forwards stored through the engine (before: 0/2 fresh
sessions in the efficiency lane):

- Session 1 forward (106.5s): Maya Chen negotiation $4,500 due
  25 Dec, relay line verbatim, store 1 person 1 deal.
- Session 1 timeline (25.0s): engine timeline relayed verbatim,
  sourced fact line with evidence quote. Timeline verbatim is
  now proven live, not only offline.
- Session 1 digest as of 26 Dec (96.5s): verbatim digest,
  overdue $4,500, Start here send contract.
- Session 2 forward (86.8s), no skill named in the message:
  Jon Park proposal $12,000 due 24 Dec stored, store 2/2.
- Session 2 digest as of 23 Dec (17.5s): verbatim, open
  $16,500 across 2 deals, weighted $9,375.

`confirm` after the run: wa-route-001 ok, 8 facts, d001;
tg-route-002 ok, 8 facts, d002. Barks, published: latency is
still the weak point (forwards 87-107s under parallel machine
load, gateway startup about 60-100s; a runtime restart killed
gateway, proxy, and runner mid-digest and the lane resumed
from the store checkpoint, which held). Context stays heavy
at roughly 13k prompt tokens per call. Channel boundary
unchanged: real WhatsApp/Telegram intake and digest delivery
remain unproven until the owner connects a channel.

## Lane A fresh-profile and routing rerun, 2026-12-22

Cap $0.08 stated first; measured about $0.0754 at list price
across two proxy logs (38 calls, 485,682 prompt and 4,229
completion tokens, mistral-small-2603). Genuinely fresh
profile wizard: 128.68s, engine ready, four owner steps left
(Gateway, model, channel, cron); OpenClaw install itself and
owner credential steps excluded, stated plainly. Reused live
profile, fresh store, three fresh sessions with no skill
named: routing 3/3 forwards stored, confirm ok 8 facts each,
forwards 26.1-37.4s at 9-10 model calls and about 117k prompt
tokens each, timeline 7.5s with sourced quote, digest correct
near-verbatim (headers dropped; its 121.8s wall time includes
my proxy cap restart mid-turn, not a clean latency measure).
Cron run on demand produced the digest in its isolated
session, delivery not-delivered, channel required. Boundary
unchanged and exact: one owner step, connect the chat
account, then rerun the wizard.

Bark fixed: wizard owner steps dropped `--profile`, so
literal following configured the default profile and rechecked
the wrong one; the store default also pointed at the current
folder instead of the workspace root the agent reads. Printed
commands now carry the exact binary, profile, and rerun
arguments, and the store defaults to the workspace root.
Regression tests added, dogfooded against the live profile:
only the channel check fails and the single owner step is now
exact. SKILL.md intake tightened to exactly three tool calls
after 9-10 call forwards; not re-measured live, remaining cap
was too small for another forward without risking it.

## Real Telegram channel, 2026-12-22 evening WIB

Owner created a new Telegram bot for NextAction and entered its
token through secure entry; the token value never entered chat
or this repo. Bot verified live, added to the isolated
nextaction-live profile polling, pairing approved for the owner
only. First mock forward at 16:50 WIB routed wrong and stored
nothing: store mtime unchanged, no sourced fact. Published as
the bark it is; channel connected is not intake proven.

Resend at 17:58 WIB stored through the engine: source
telegram message 4 on Maya Chen, confirm ok true, 2 sourced
facts on deal d001, negotiation $4,500, next send contract,
due 25 Dec 2026, evidence quote checked against the forwarded
text. Bot replied the stored relay. Bark in that relay: the
date printed twice ("by 25 Dec by 25 Dec") because the model
kept the date inside next_action and the engine relay appended
the due date again. Fixed at the relay root with a regression
test; stored next_action wording itself is unchanged.

Morning digest cron then ran on demand with delivery targeted
explicitly at Telegram: run status ok, delivered true,
deliveryStatus delivered, duration 14.8s, digest contains
Maya Chen $4,500 due 25 Dec among 3 open deals $23,700.
Earlier same-day cron runs were not-delivered, channel
required; that boundary is now closed for Telegram. WhatsApp
intake remains unproven. Spend this lane about $0.036 at list
price (12 model calls resend+cron, mistral-small-2603) of the
$0.08 cap. Latency and context stay heavy: 8 model calls for
the resend turn, about 166k prompt tokens.

## Telegram bark QA, 2026-12-23

Full ledger: benchmark/telegram-qa-2026-12-23.md. Cap $0.08
stated first; measured about $0.0332 at list price, 11 model
calls, 217,045 prompt and 1,071 completion tokens,
mistral-small-2603. Mock data only.

Barks fixed: wizard claimed a stale installed skill current and
self-tested the stale engine; configured channel read connected
while Gateway was dead; morning cron validated by name only with
a stale prompt and no explicit announce route; wizard self-test
evidence stated no date after the date gate landed. Wizard now
syncs and byte-verifies the workspace skill copy, requires
runtime running/connected/polling status, validates and repairs
cron schedule/timezone/session/prompt/delivery, and self-tests
with dated evidence. Wizard tests 24/24, full root 441 ran OK
with 1 skipped after the lane.

Live re-dogfood: missed digest caught up and arrived in Telegram
at 16:46 WIB, owner-confirmed by screenshot. Inbound mock Sari
Wulandari, Kopi Senja, $2,750, revised invoice by 29 Dec 2026
sent 17:32 WIB stored proposal with due 2026-12-29, confirm ok
with 8 facts and 0 questions, bot reply matched the store, and
the digest then showed open $26,450 across 4 deals. Inbound took
about 41s, 4 model calls, 110,545 prompt tokens. Open barks stay
plain: queued updates burn about 24k prompt tokens each with no
reply or store change, wizard took 87.98s on the final pre-inbound
run, stored title is Untitled deal for a named catering package
so search catering finds nobody, person/company evidence quote
does not contain the name or company, and WhatsApp intake plus
in-channel draft-approve-send remain unproven.

## Production re-dogfood, 2026-12-23 evening WIB

Current skill synced byte-equal, Gateway and capped proxy restarted,
wizard live_ready true all 12 checks, Telegram running/connected/
polling, 8am cron enabled with last delivery delivered. One agent
turn stored new mock customer Dewi Lestari $3,150 due 30 Dec,
confirm 7 facts, digest and draft packet verified. 51.7s, 10 calls,
170,271 prompt tokens, about $0.026 list price inside $0.08 cap.
Boundary: agent turn via Gateway profile, not new owner inbound
Telegram; that proof remains Sari 17:32 WIB. WhatsApp unproven.
