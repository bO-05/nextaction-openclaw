# Pro seller journey, Lane C, 2026-12-22

Persona: veteran solo seller switching from HubSpot, also familiar with
Breakcold and Dench, no patience for a CRM that loses money or lies in
the morning digest. No model calls, spend $0. Extraction events were
written by hand as the model would emit them; everything else ran the
real CLI against a throwaway store. Reproduce with
`python3 benchmark/journey-pro-seller-run.py` using
`benchmark/journey-hubspot-export.csv` (14 rows). Machine time is CLI
wall time under parallel-lane CPU load, so read it as an upper bound,
not a benchmark. Human steps are the decisions the owner makes in chat.

## Verdict first

Before the fix, switching in from HubSpot lost the pipeline: 8 of 14
rows imported, open USD read $27,800 against $85,800 in the file, and
the digest led with an invoice while an $18,500 promise sat 3 days
overdue unread in the file. After the fix, 12 of 14 rows import, open
USD reads $76,300 (the rest is one ambiguous slash date the owner can
rerun with `--date-format mdy`, plus one row with no person named),
and Start here is the overdue $18,500. That is the difference between
a pro closing the tab and a pro giving the morning digest a week.

## Step timings, after fix (38 CLI calls, 34.6s machine total)

| Step | Owner action | Machine |
|---|---|---|
| 1a import dry-run | attach HubSpot CSV, read report | 0.41s |
| 1b import real | confirm | 0.44s |
| 1c/1d totals + digest | check money, check Start here | 1.85s |
| 1e re-import same file | fat-finger repeat, must be no-op | 1.98s |
| 2a hedged amount forward | forward Lena, finance-approval hedge | 0.94s |
| 2b uncertain due date | forward Yusuf, rejected whole (bark) | 0.87s |
| 2b retry full quote | agent retries once per SKILL.md | 1.31s |
| 2c/2d two more forwards | Grace typo amount, Marco negotiation | 1.61s |
| 2e-2i questions + answers | answer Lena $9,500, Yusuf Thu 24 Dec | 2.92s |
| 3a/3b morning digest + queue | read one screen, 23 Dec | 0.82s |
| 4a-4e correct/reschedule/snooze/done + digest | four plain corrections | 8.66s incl. searches |
| 5a/5b draft approval gate | read draft, approve, owner sends | 0.67s export |
| 6a-6j backup/corrupt/verify/restore/undo | recovery drill | 10.51s |

Median CLI call about 0.9s under load. In chat the owner never sees
these calls; the felt cost is one forward, one answer, one read.

## Step by step, barks

### 1. HubSpot import, dry-run then real

File: Record ID, Deal Name, Deal Stage, Amount, Close Date, Associated
Contact/Company, Deal owner, Pipeline, Create/Last Activity/Next
Activity dates, Closed Lost Reason, Weighted amount. Messy on purpose:
duplicate titles for one contact, custom stages (Proposal Sent,
Discovery Call Booked), missing amounts, EUR amount, `12.5k`, an
ambiguous `01/05/2027` close date, one row with no person.

Before: 8 created, 1 skipped as already there, 5 not imported.
Record ID and Next Activity Date were listed as ignored columns.
Sarah Lim's second Website Rebuild ($4,200, qualified) was skipped as
a duplicate of her $18,500 proposal because identity fell back to
person plus title. Maya ($6,800) and David ($25,000) were dropped
whole for custom stage words. Chris (`12.5k`) dropped. Every imported
deal landed undated, so the digest said "Nothing overdue on you,
nothing due today, nothing due in the next 7 days, no deals gone
quiet, every open deal has a due date" directly under six undated
deals, and Start here was Priya's uninvoiced $12,000 while Sarah's
next activity was 3 days overdue in the file. A HubSpot pro reads
that once and leaves. This was the highest trust gap in the journey.

Fixed, generally, as one HubSpot-export dialect: Record ID is deal
identity, Next Activity Date is the due date, Last Activity Date is
last touch (stated by the file, never faked fresh), common custom
stages map (proposal sent, discovery call booked and kin), `k`/`m`
amount suffixes parse, and undated recently-imported deals count in
Needs you and block the dated all-clear. Regression test
`test_hubspot_export_dialect_keeps_deals_and_promises`.

After: dry-run and real agree, 12 created (11 contacts), 0 skipped,
2 not imported with plain reasons (ambiguous date with the exact
rerun flag; no person named). Ignored columns are now only Deal
owner, Pipeline, Create Date, Weighted amount, each named in the
report. Re-import is a no-op. Digest after import: Needs you 11,
Start here Sarah Lim $18,500, overdue on you $18,500, open USD
$76,300 plus EUR 9,400, won $12,000 uninvoiced, lost $3,000. The
clear line is now true.

Open barks: every imported row says "no next action set" because a
HubSpot deal export carries the next activity date but not its title;
the owner must forward or state each next step, where HubSpot and
Breakcold already hold the task text. Re-importing an updated export
never overwrites stored values, it fills empty fields and reports
conflicts, so NextAction is a switch-in, not a sync; a pro expecting
HubSpot to stay source of truth will bark. First-name-only Ravi
imports with no surname question, unlike chat intake. Weighted
amount and pipeline are dropped by design and named, fine for one
pipeline, a loss for multi-pipeline sellers.

### 2. Forward-equivalent applies, hedged and uncertain

Lena Fischer, budget $10,100 if finance approves: amount held, one
question queued, nothing guessed. Bark: the question bundles amount,
due date, next action and stage, and answering only `--amount 9500`
silently stored the other three held values the owner never
confirmed. The note says the held update is stored, but a pro
answering a money question should not also be approving a stage.

Yusuf Ali, quote $5,500, call Thursday maybe, not sure which week:
rejected whole, nothing stored, because "not sure" in the source made
the amount conditional and the evidence quote left the hedge out.
The uncertainty was about the date, not the money, and the whole deal
paid for it. Retry with the full quote stored it behind one question;
answering the due date again stored amount, stage and next action
with it. Recovery works, first-touch trust does not.

Grace Okafor $140,000 typo and Marco Rossi $9,600 negotiation with
champion named both stored clean with source ids in the relay line.

### 3. Morning digest, 23 Dec

Start here: Sarah Lim $18,500, most days overdue, same ranking as the
queue top. Money at stake is explicit: overdue EUR 9,400 and $165,300
(the Grace typo inflates USD until corrected), closing in 14 days
$16,900 open and $12,675 weighted, open USD $240,900, won $12,000
uninvoiced. A pro would argue Grace's $140,000 should outrank a
smaller older promise; the rule is most-days-overdue with amount
tiebreak, stated and consistent, but money-first ranking is a real
preference split HubSpot boards let the owner choose by sorting.
Bark: clear line says "No deals gone quiet" beside Chris Evans
"no touch in 15d" in the due-soon section. Partition logic, human
reading: contradiction.

### 4. Plain corrections

Correct Grace $140,000 to $14,000, reschedule Marco 23 to 28 Dec,
snooze Lena to 5 Jan, done Yusuf with no invented date. All four
landed in one call each with a plain note naming old and new values,
and the digest after shows overdue $39,300, Yusuf under No due date,
Lena under Snoozed. This is the strongest surface in the journey;
HubSpot makes each of these a record open, a field edit and a save.

### 5. Follow-up draft approval gate

Draft built from export facts for Grace at the corrected $14,000,
shown to the owner, approved, owner sends. Store byte-identical
before and after draft plus approval; there is no send path in the
engine. Bark: there is also no draft record. Approval is not stored,
the draft text lives only in chat, and nothing marks Grace as
drafted or sent until the owner reports back and a follow-up event
is applied. Breakcold and Dench keep the draft on the record in the
inbox it will be sent from. Safety wins, audit trail loses.

### 6. Backup, corrupt, verify, restore, undo

Backup returned its path with counts, 15 people and 16 deals, and
verify on the backup passed. A corrupted copy failed plainly, exit
2, nothing changed, restore-or-move-aside wording. Restore after a
post-backup correction brought back the backup state with counts and
the undo note; undo preview named the restore; undo brought the
corrected store back; final verify passed with undo depth 12.
Recovery is trustworthy end to end.

Other surfaces a pro touches: totals and queue default to JSON with
null money fields under mixed currencies, which reads broken to
anyone not told to ask for markdown. Export markdown puts "closes
15 Jan" under the Next action column for unscheduled deals.

## Where incumbents still win, honestly

HubSpot free still wins email-led sellers outright: mailbox sync,
tracking, meeting links, quotes, a second seat, and the task titles
this import cannot carry. Breakcold wins the exact chat-led seller
who will pay $49: it reads WhatsApp, Telegram, LinkedIn and email
itself and replies in channel, while NextAction sees only what the
owner forwards and, today, only after owner-gated channel setup.
Dench wins prospecting, enrichment and meeting notes. NextAction
wins this journey on switch-in cost after the fix, one-screen money
truth, plain corrections, per-fact source ids, refusal to guess, and
a local file with no seat fee. That is a narrow win, stated narrowly.

## Grades

Q2 noob end to end: PARTIAL, unchanged. Import friction dropped
hard, live channel and OpenClaw setup still owner-gated.
Q8 daily usefulness: PASS, strengthened. Start here and overdue
money are now right on an imported pipeline, not only on chat intake.
Q9 ease of correction: PASS, unchanged. Four corrections clean;
answer bundling is the remaining bark.
Q10 depth versus incumbents: PARTIAL, strengthened, not moved.
Switching from HubSpot is now credible; email, LinkedIn, second
seat and in-channel replies still lose.

Remaining lowest gap: live channel proof and first-run setup (Q5/Q2),
then imported next-action text and a stored draft record. Spend $0.
