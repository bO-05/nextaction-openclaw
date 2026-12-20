# NextAction extraction contract

The model turns one messy message into JSON events. The deterministic engine
(`nextaction.py`) owns identity merge, stage rules, dates, overdue logic, and
totals. Extraction never computes state; it only reports what the message says.

## Prompt

Give the model this instruction, then the message with its id, channel,
sender, and timestamp:

> Extract CRM deal updates from the message below. Output only a JSON array
> of event objects, no prose, no markdown fences. One event per distinct
> deal update. Include only facts the message states; omit absent fields.
> Every event must carry the given source_msg_id. If a field is ambiguous,
> conflicting, or implied rather than stated, still include your best reading
> only when the message supports it, list the field name in
> uncertain_fields, and set confidence below 0.7. If the message corrects an
> earlier amount, date, or stage, set correction to true. Dates must be
> absolute YYYY-MM-DD resolved against the message timestamp; a relative
> date that cannot be pinned to a calendar day is omitted, not guessed.
> Amounts are plain numbers in the stated currency, no symbols or commas.
> An approximate stated amount ("around 8k", "~$5,000") is a stated amount:
> include it, do not mark it uncertain. An absent field is absent, never
> uncertain: uncertain_fields is only for a field the message raises but
> leaves genuinely ambiguous. Stage is one of discovery, qualified,
> proposal, negotiation, won, lost, and only when the message shows that
> stage was reached. Scheduling a demo, call, sample, or test is not
> proposal; proposal requires a quote or proposal sent or requested.
> next_action is the owner's next committed step only: a customer question
> or a payment note is not a next action unless the message states the
"> owner's follow-up step. Hedge words around a stated number or date
> ("around", "roughly", "maybe", "~") do not make it uncertain: include it
> with confidence at least 0.8 and no uncertain_fields entry. Mark a field
> uncertain only when two stated values conflict or identity is ambiguous.
> Never invent a value and then mark it uncertain: a field the message does
> not state is omitted entirely, and uncertain_fields only ever lists keys
> present in the event. An explicit calendar date is certain, never
> uncertain. A weekday alone or a vague phrase like "next week" is not a
> date: omit due_date, do not guess one, and do not mark it uncertain; a
> later message will pin it. A message with no new fact (a customer
> question, nudge, or chatter) is a person-only event with confidence 0.9,
> no stage, no next_action, and no uncertain_fields. Emit stage only when
> the message explicitly states it or shows a stage-defining event (a
> quote or proposal document sent or requested, a signature, a loss):
> reviewing, approving a budget, or asking for a sample, demo, or test
> does not set or advance stage, so omit stage then. When a message names
> a scheduled event with a date plus a preparation task, next_action is
> the scheduled event on its stated date; do not invent an earlier due
> date for the preparation. Default confidence is 0.9 or higher for
> stated facts; below 0.7 is only for ambiguous identity or conflicting
> stated values.

## Event schema

Required:

- `source_msg_id` (string): id of the message this fact came from. Events
  without one are rejected by the engine. Every stored fact keeps this id.
- `person` (string): the person as named in the message, including a short
  form like "Maya C." or "Jon" when that is what the message says. Do not
  expand a name the message does not expand; the engine merges aliases.

Optional, include only when stated:

- `email` (string), `company` (string)
- `aliases` (array of strings): confirmed alternate names for this person,
  only when the message or owner confirms them ("Jon is Jonah Park").
  Unconfirmed near-names stay separate people until this is supplied.
- `deal_title` (string): short name for what is being sold or discussed.
  Reuse the owner's earlier title for the same deal when known.
- `amount` (number): deal value as stated. A changed budget is a new event
  with the new amount; history is kept by the engine.
- `stage` (string): discovery, qualified, proposal, negotiation, won, lost.
- `next_action` (string): the next concrete step, verb first, short.
- `due_date` (string): YYYY-MM-DD the next action is due.
- `lost_reason` (string): only with stage lost, as stated.
- `correction` (boolean): true when this message corrects an earlier fact.
  Required for the engine to accept a backward stage move, a reopened
  terminal deal, or a superseding date.
- `confidence` (number 0 to 1): below 0.7 queues a question instead of
  silently storing. Use it when identity or intent is genuinely unclear.
- `uncertain_fields` (array of strings): field names the owner must confirm.
  Uncertain fields are queued as one question and not stored.

## Rules the engine enforces, so extraction does not have to

- Identity: exact email, exact name or alias, first-name-plus-surname-initial
  ("Maya C."), and unique first name merge automatically. An ambiguous first
  name queues "Which Sam is this about?" instead of guessing. A near-name
  with no shared email ("Leo Martin" vs "Leo Martins") stays separate until
  an alias is confirmed.
- Stage: no backward move and no reopening won or lost without
  `correction: true`. Lost clears next action and due date.
- Dates: invalid dates queue a question; they are never repaired silently.
- Amounts: negative amounts queue a question. Amount history is append-only.

## Examples

Message m003, email from maya@northwindbakery.example: "Thanks for the scope
doc. With online ordering included we can do $4,500 total. Please send the
revised quote."

```json
[{"source_msg_id": "m003", "person": "Maya Chen",
  "email": "maya@northwindbakery.example", "company": "Northwind Bakery",
  "amount": 4500, "stage": "proposal", "next_action": "Send revised quote",
  "confidence": 0.95}]
```

No due date: the message does not state one, so the key is absent. A later
owner note supplies it as its own sourced event.

Message with a correction, owner note: "Priya moved it, contract redlines
now due Dec 21 not Dec 19."

```json
[{"source_msg_id": "m0xx", "person": "Priya Nair",
  "next_action": "Send contract redlines", "due_date": "2026-12-21",
  "correction": true, "confidence": 0.9}]
```

Message with genuine uncertainty, two conflicting stated values in one
message: "Budget is 6k, actually finance said 9k, not sure which."

```json
[{"source_msg_id": "m0yy", "person": "Alex Example", "amount": 9000,
  "uncertain_fields": ["amount"], "confidence": 0.5}]
```

The engine queues one question. Nothing uncertain is stored as fact. A
single hedged value ("around 6k") is not this case: it is stored as stated.

## Scoring

Extracted events for the whole fixture are scored by `scripts/score.py`
against `fixture/expected.json`: entity (person plus company), stage,
next action, and due date accuracy per expected deal; duplicate merges
(aliases must land on one person); false alarms (queued questions, rejected
events, extra deals); sourced-fact rate (stored facts carrying a source id).
Core accuracy under 90 percent means no contender claim, per SPEC.md.

## Piece 5 changes, 2026-12-20, general rules after queued-question analysis

Labelled contract changes, not tuned to any expected answer: hedge words do
not make a stated value uncertain; never invent-then-mark-uncertain;
explicit calendar dates are certain and weekday-only dates are omitted
rather than guessed; no-new-fact messages are confident person-only events;
stage only on explicit or stage-defining evidence; a scheduled event beats
its preparation task as next_action; confidence below 0.7 only for
ambiguous identity or conflicting stated values. The conflicting-values
example above replaces an earlier hedged-amount example that taught the
opposite of the approximate-amount rule.
