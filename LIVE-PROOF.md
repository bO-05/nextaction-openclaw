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
