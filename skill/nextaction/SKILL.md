---
name: nextaction
description: Chat-first CRM in OpenClaw. Forward a message, get a sourced local deal record, ranked follow-up queue, and approval-gated drafts. No forms, no seats.
metadata:
  openclaw:
    requires:
      bins: ["python3"]
---

# NextAction

A CRM that lives in chat. The owner forwards a message about a person or a
deal. You extract one event, the deterministic engine stores it, and every
fact points back to the message it came from. You never send anything to a
customer. You draft, the owner approves, the owner sends.

## Hard rules

1. Never send a message to a customer, prospect, or third party. Drafts only,
   shown to the owner, sent by the owner after explicit approval.
2. Never store a fact without its `source_msg_id`. If a message has no id,
   use the channel plus timestamp as the id and say so.
3. Never guess. If a field is uncertain, put it in `uncertain_fields` and ask
   the owner exactly one short question. Do not stack questions.
4. Never do arithmetic, date math, identity merging, or pipeline totals
   yourself. The engine owns those. You extract language, it decides state.
5. Never invent a budget, date, stage, or promise that the message does not
   state. Absent field means absent key, not a plausible value.

## Intake workflow

When the owner forwards or pastes a message about a person, company, or deal:

1. Read `EXTRACTION.md` in this skill folder and follow its contract exactly.
2. Produce one JSON event per distinct deal update in the message. A message
   about two deals is two events, same `source_msg_id`.
3. Apply each event through the engine wrapper, event JSON on stdin:

   ```bash
   echo '<event-json>' | python3 scripts/nextaction.py --store <store-path> apply
   ```

   Store path: `nextaction-store.json` in the OpenClaw workspace unless the
   owner names another. One local file is the whole database.
4. Report back in one or two lines: who, what changed, next action and due
   date, and the source message id. Example shape: "Maya Chen, Northwind
   Bakery: proposal, $4,500. Next: send revised quote by 2026-12-18.
   Source m003."
5. If the engine returns `queued_question` or a non-empty `queued` list, ask
   that one question and stop. Do not apply a guessed correction. When the
   owner answers, re-apply the event with the confirmed field, same
   `source_msg_id`, plus `correction: true` if it reverses a stored stage,
   amount, or date.

## Extraction contract summary

Full contract and prompt: `EXTRACTION.md`. Required keys: `source_msg_id`,
`person`. Optional: `email`, `company`, `aliases` (confirmed alternate names),
`deal_title`, `amount`, `stage`
(one of discovery, qualified, proposal, negotiation, won, lost),
`next_action`, `due_date` (YYYY-MM-DD), `lost_reason`, `correction`
(boolean), `confidence` (0 to 1), `uncertain_fields` (list of field names).

Stage meanings: discovery = first contact or problem stated; qualified =
budget or fit confirmed; proposal = quote or proposal sent or requested;
negotiation = terms, contract, or price being argued; won = agreed or paid;
lost = declined, frozen, or gone. A later correction message beats an
earlier date or amount; mark it `correction: true`.

## Morning queue

Once a day, or whenever the owner asks "what is due", "queue", or "pipeline":

```bash
python3 scripts/nextaction.py --store <store-path> queue --today <YYYY-MM-DD>
python3 scripts/nextaction.py --store <store-path> totals
```

Present overdue first with days overdue, then due today, then upcoming.
Include person, company, amount, next action, due date. End with open
pipeline, won, and lost totals from the engine output, not your own sum.
Surface any stored questions that still need the owner's answer.

Schedule it with OpenClaw cron so the queue arrives before the workday.
Flags verified against OpenClaw 2026.12.16 (`openclaw cron add --help`,
2026-12-20): a daily 08:00 job in the owner's timezone is

```bash
openclaw cron add --name nextaction-morning-queue --cron "0 8 * * *" \
  --tz <owner-iana-timezone> --session isolated --no-deliver \
  --message "Run the NextAction morning queue for today and present it."
```

Cron runs via the Gateway, so the Gateway must be configured and running
for the job to fire; adding the job does not message anyone. Do not
schedule anything that messages customers. The queue goes to the owner only.

## Drafting a follow-up

When the owner picks a queue item and asks for a draft:

1. Pull the deal facts and their source message ids from the store export.
2. Draft a short message that references the actual last fact: the quote
   amount, the promised date, the open question. No generic check-in text.
3. Show the draft to the owner with the facts it rests on. Wait for explicit
   approval or edits. Approval means the owner sends it, or tells you the
   exact final text to place somewhere. You still do not send it yourself.
4. After the owner confirms it was sent, apply a new event recording the
   follow-up, sourced to the owner's confirmation message, with the new
   next action and due date if the owner states them.

## Export and ownership

```bash
python3 scripts/nextaction.py --store <store-path> export --format md --today <YYYY-MM-DD>
python3 scripts/nextaction.py --store <store-path> export --format csv
```

Markdown for reading, CSV for spreadsheets and accountants. The store is
one local JSON file the owner can copy, back up, or delete. No account, no
seat, no cloud CRM. If the owner asks to delete a person or deal, stop and
confirm the exact record first; deletion is not an extraction event.

## Measuring extraction quality

`scripts/score.py` scores extracted events against a ground-truth fixture:
entity, stage, next-action, and date accuracy, duplicate merges, false
alarms, and sourced-fact rate. Run it before claiming any accuracy number:

```bash
python3 scripts/score.py <events.json> --expected <expected.json>
```

Report the numbers it prints, including failures. A score from expected
events fed back in is a scorer sanity check, never a model result.
