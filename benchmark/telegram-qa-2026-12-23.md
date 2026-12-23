# Telegram bark QA, 2026-12-23

Mock data only. Bot @my_nextaction_bot, isolated OpenClaw profile
nextaction-live, model mistral-small-2603 through the capped local
proxy. Cap $0.08 stated before any model call. No token, pairing
code, or Telegram user ID is recorded here.

## Barks found and fixed

1. Stale installed skill claimed current. The live workspace skill
   differed from the stacked source in every checked file, while
   the wizard reported skill installed, skill ready, and a passing
   self-test through the stale engine. Fix: wizard syncs the eight
   named skill files into the workspace copy, verifies byte
   equality, adds a Skill copy current check to live-ready, fails
   --skip-install on a stale copy, and refuses live-ready until a
   Gateway restart loads an update made under a running Gateway.
2. Configured channel reported connected while Gateway was dead.
   Fix: configured/enabled is only a candidate. The channel check
   requires Gateway answering plus runtime status running,
   connected, and polling, with dead or negated markers overriding.
3. Morning cron validated by name only. The live job prompt had no
   owner timezone and no relay-exact instruction, and wizard cron
   creation lacked explicit announce delivery. Fix: wizard
   validates schedule, timezone, isolated session, exact canonical
   prompt, and explicit announce route, and repairs a stale job in
   place with --add-cron. Setup, README, and REFERENCE now print
   the same canonical cron command.
4. Wizard self-test evidence stated no date after the date evidence
   gate landed, failing six wizard tests in the full root run.
   Fix: self-test evidence and source text state the claimed due
   date. Wizard tests 24/24 after.

## Live re-dogfood

Gateway and model proxy were down at QA start, so Telegram was
configured but not polling. After restart, two queued updates
consumed 2 model calls and 48,721 prompt tokens, produced no
visible reply, and stored nothing. That stays an open bark.

The missed 08:00 Asia/Jakarta digest caught up at 16:46 WIB.
Cron state: delivered true, duration 23.874s, 5 model calls,
57,779 prompt tokens, 621 completion tokens. Owner screenshot
confirms the digest arrived in Telegram at 16:46 with Priya Nair
$7,200 due that day, Jon Park $12,000 due 24 Dec, and Maya Chen
$4,500 negotiation due 25 Dec.

Wizard after repair and restart: live_ready true, all 12 checks
green, owner steps empty. Later engine units made the installed
skill stale again twice; each time it was resynced and Gateway
restarted before inbound QA. Final pre-inbound wizard run took
87.98s, which is too slow for a first-run owner and stays listed.

Inbound mock forward sent by the owner at 17:32 WIB:

Hi, this is Sari Wulandari from Kopi Senja. We agreed the catering
package is $2,750. Please send the revised invoice by 29 Dec 2026.

Bot reply at 17:33 WIB: Stored: Sari Wulandari (Kopi Senja),
proposal, $2,750. Next: Send revised invoice by 29 Dec.

Store verification after: 4 people, 4 deals, 0 questions. Sari
Wulandari, Kopi Senja, proposal, $2,750, next action Send revised
invoice, due 2026-12-29. Confirm by source message: ok true,
stored true, 8 facts, one deal, 0 questions waiting. Digest now
shows Sari in due in the next 7 days, open $26,450 across 4
deals, weighted $14,350.

Inbound cost and latency: ingress 17:32:33 WIB, last model call
ended about 17:33:14 WIB, about 41s end to end. Four model calls,
110,545 prompt tokens, 440 completion tokens, about $0.0168 at
list price. Whole QA lane: 11 model calls, 217,045 prompt tokens,
1,071 completion tokens, about $0.0332 of the $0.08 cap.

## Open barks, plain

- Queued updates on Gateway restart burn about 24k prompt tokens
  per call with no visible reply and no store change.
- Live intake context stays heavy: about 110k prompt tokens and
  about 41s for one short forward.
- Stored deal title is Untitled deal even though the message names
  the catering package. Search for catering finds nobody. The
  reply and digest hide the title, so the owner only meets this
  bark in search or export.
- Person and company facts carry an evidence quote that starts at
  We agreed and does not contain the name or company. The full
  source text supports them, the quoted clause alone does not.
- Timeline shows stage Discovery then Proposal from the same
  message, noise from the apply path.
- WhatsApp intake and in-channel draft-approve-send remain
  unproven live.

## Expert bark two answers

Persona: solo seller who sells in chat for a living, and the judge
rerunning the live path. (1) Impressed? The stored reply, digest
arrival, and confirm check now tell the truth end to end, and the
wizard can no longer call a stale skill or dead channel live.
Not impressed by 41s, 110k prompt tokens, an 88s wizard, or an
Untitled deal for a named catering package. (2) Exact bark:
Telegram works, but it is slow, token-heavy, and search cannot
find the catering deal I just forwarded.

Bark count: 4 fixed classes before/after in this lane, 6 open
barks listed above. Grade PARTIAL Q2/Q3/Q10/Q13 unchanged,
unchanged count 3+ rising. Q5 Telegram PASS strengthened.
Tests after lane: full root 441 ran OK, 1 skipped, wizard 24/24,
engine 379. Stacked locally for the 18:00 WIB batch, not pushed
by this lane.
