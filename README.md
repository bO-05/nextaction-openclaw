# NextAction

A chat-first CRM that runs inside [OpenClaw](https://openclaw.ai). Forward a messy message about a person or a deal. The model extracts one event. A small deterministic Python engine stores it in one local JSON file. Every stored fact carries the id of the message it came from.

Each morning, OpenClaw cron runs a digest with pipeline totals, overdue items, items due today, stale open deals, unscheduled open deals, and questions waiting. When you pick an item, the agent drafts a follow-up from the stored facts and shows it to you. You approve or edit it. You send it yourself. The agent never sends a message to a customer.

Uncertainty gets one short question. If the engine cannot tell whether two similar names are the same person, it queues a question and stores nothing guessed. A wrong merge mixes two customers into one record, so the engine refuses silent fuzzy merges.

Built for the Workshop Wonders track of the OpenClaw Challenge Round 2, starting 2026-12-20.

**See it in one minute:** open [mockup/index.html](mockup/index.html) in a browser. Simulated data, labelled on the page. Forward a preset message, answer the one question, read the morning digest, search, undo, approve a draft. Nothing sends.

**Measured, failures included:** three mock fixtures with ground truth written before extraction. Best batch core accuracy 97.92%, fresh-fixture compact prompt 97.73% at $0.001749, held-out single-message with roster intake 90.91% and claim gate pass, generic-prompt baseline 75%. Full tables, misses, and limits in [BENCHMARK.md](BENCHMARK.md). Engine tests 107 of 107, scorer tests 4 of 4.

## Why

A CRM has one first-principle job. Remember who someone is, what they want, what happened last, what the next action is, and when it is due.

Large CRMs answer those questions after you fill in forms and keep the records current. Solo sellers quit at the upkeep, the record goes stale, and the tool stops being trusted. NextAction takes the update where it already arrives, in chat, and keeps the record current from the message itself. No forms, no seat price, one local file you can copy, back up, or delete.

Prices checked on official pages on 2026-12-20, as a price bar for the job rather than a feature match. Salesforce lists Starter Suite at $25 per user per month and Pro Suite at $100. HubSpot lists a Starter Core Seat at $20 per seat per month and a Sales Seat at $100 on Professional. Breakcold lists $49 per seat per month on X1. Dench lists $75 per seat per month, or $63 billed yearly. NextAction costs whatever your model provider charges per extraction. The measured cost is in [BENCHMARK.md](BENCHMARK.md).

## How it works

The model reads messy language and returns a JSON event. The event can carry the person, company, amount, stage, next action, due date, and confirmed alternate names. The compact model-facing prompt is `skill/nextaction/INTAKE-PROMPT.md`; the full contract reference is `skill/nextaction/EXTRACTION.md`.

The deterministic engine owns the state decisions:

- Identity merge by exact email, exact name or confirmed alias, first name plus surname initial, or a unique first name. Ambiguous names queue a question.
- Stage rules. A deal cannot move backward or reopen after won or lost unless the event is marked as a correction.
- Amount history. A changed budget is kept as history, not overwritten silently.
- Due-date validation and overdue queue ranking.
- Pipeline totals: open, won, lost.
- Rejection of any event without a source message id.
- Uncertain or low-confidence fields queue one question and are not stored as fact. An uncertain person or a low-confidence event is held whole, with its payload, until the owner confirms.

OpenClaw does the parts that need language and timing: chat intake, the extraction workflow in `SKILL.md`, persistent state in the workspace, the cron morning queue, and approval-gated drafting.

## Setup

You need OpenClaw, Python 3, and a model provider configured in OpenClaw. The engine uses the Python standard library only. There is nothing extra to install for the engine.

Install the skill from this repo. The skill folder is self-contained; it carries its own copy of the engine, so it works after installation without the rest of the repo.

```bash
openclaw skills install ./skill/nextaction
```

Configure the Gateway and model provider before installing if you can. In our cold-setup timing, 92 of 93.5 seconds was two OpenClaw CLI calls waiting on an unconfigured Gateway; the engine steps together took 1.4 seconds. You do not need a separate `openclaw skills list` check: the install output confirms the skill landed, and your first queue request verifies it end to end.

Then forward a message about a deal to your OpenClaw chat and ask for the queue. A full setup needs the owner to configure the OpenClaw Gateway, a model provider, and a channel. The skill load was tested on OpenClaw 2026.12.16 in an isolated profile, where it listed as ready, visible to the model, and available as a command, with its one required binary, `python3`, satisfied. No gateway credentials were entered and no channel account was connected during that test.

Schedule the morning queue with cron. Flags verified against OpenClaw 2026.12.16.

```bash
openclaw cron add --name nextaction-morning-digest --cron "0 8 * * *" \
  --tz <owner-iana-timezone> --session isolated \
  --message "Run the NextAction morning digest for today and present it."
```

Cron runs via the Gateway, so the Gateway must be configured and running for the job to fire. Do not add `--no-deliver` to this job; that suppresses delivery of the queue. Confirm the delivery route and that the first run arrived.

## Switching from HubSpot, Salesforce, or a spreadsheet

Export your deals to CSV from the old tool, then import the file. Start with a dry run. It writes nothing and reports what would be created, filled in, skipped, and refused, row by row.

```bash
python3 skill/nextaction/scripts/nextaction.py --store nextaction-store.json import deals.csv --dry-run
python3 skill/nextaction/scripts/nextaction.py --store nextaction-store.json import deals.csv
python3 skill/nextaction/scripts/nextaction.py --store nextaction-store.json digest --today <YYYY-MM-DD>
```

NextAction's own CSV export imports back into a fresh store with the same totals, so an export is also a restore file. Header names match case-insensitively. Columns the engine reads, with the names it accepts for each:

| Field | Accepted headers |
| --- | --- |
| Person | `person`, `Name`, `Contact`, `Contact Name`, `Associated Contact`, `Primary Contact`, `Customer`, `Client`, or `First Name` plus `Last Name` |
| Company | `company`, `Company Name`, `Associated Company`, `Account Name`, `Organization` |
| Deal title | `title`, `Deal Name`, `Opportunity Name`, `Deal Title` |
| Stage | `stage`, `Deal Stage`, `Pipeline Stage`, `Status` |
| Amount | `amount`, `Deal Amount`, `Deal Value`, `Value`, `Price` |
| Currency | `currency`, `Currency Code` |
| Next action | `next_action`, `Next Step`, `Follow Up` |
| Due date | `due_date`, `Close Date`, `Expected Close Date`, `Follow Up Date`, `Deadline` |
| Email | `email`, `Email Address`, `Contact Email` |
| Lost reason | `lost_reason`, `Closed Lost Reason` |

Stage words map once, in the open. HubSpot's Appointment Scheduled lands in discovery, Qualified to Buy in qualified, Presentation Scheduled in proposal, Decision Maker Bought-In and Contract Sent in negotiation, Closed Won and Closed Lost as themselves. Salesforce's Prospecting lands in discovery, Qualification and Needs Analysis in qualified, Proposal/Price Quote in proposal, Negotiation/Review in negotiation. A stage word outside the table refuses that row and names the word. Columns the engine does not read, such as Deal owner or Create Date, are ignored and listed in the report.

The safety rules are the point. A bad row (no person, a date that does not read, a negative or non-numeric amount, an unknown stage) is reported by spreadsheet row number in plain words and skipped. Good rows still import. A row whose person and deal title already exist fills empty fields only. It never overwrites a stored amount, stage, date, or next action; a difference is reported and the stored value stays, so re-running the same import creates nothing new. Amounts with commas and currency symbols parse, including `Rp1.500.000`. An empty amount stays unset, never $0. A slash date like 01/05/2027 could be January 5 or 1 May, so the import refuses to guess and asks for `--date-format mdy` or `--date-format dmy`. Every imported fact carries a source id naming the file and row, such as `import:deals.csv:row2`. The whole import is one change, so one undo restores the store from before it. Imported deals carry no last-touched stamp, because importing an old pipeline does not make it fresh. The digest shows them stale until a real message touches them.

Import is CSV only. There is no live HubSpot or Salesforce API connection, and no email history, notes, or attachments come across. A deal with no contact person in the file cannot import, because the record is built around a person. The CSV export carries nine columns, so restoring from it does not bring back email addresses, aliases, lost reasons, amount history, or last-touched dates. Those stay in the store JSON, which is the full backup.

## Engine CLI

The agent applies each extracted event through the wrapper. You can run the same commands by hand. An event needs `source_msg_id` and `person`; every other field is optional, and an absent field is left unset rather than guessed.

```bash
python3 skill/nextaction/scripts/nextaction.py --store nextaction-store.json apply <<'NEXTACTION_EVENT'
{"source_msg_id": "m001", "person": "Maya Chen", "company": "Northwind Bakery",
 "amount": 4500, "stage": "proposal", "next_action": "Send revised quote",
 "due_date": "2026-12-22"}
NEXTACTION_EVENT
python3 skill/nextaction/scripts/nextaction.py --store nextaction-store.json digest --today <YYYY-MM-DD>
python3 skill/nextaction/scripts/nextaction.py --store nextaction-store.json search --format md -- '<partial-name>'
python3 skill/nextaction/scripts/nextaction.py --store nextaction-store.json undo
python3 skill/nextaction/scripts/nextaction.py --store nextaction-store.json roster
python3 skill/nextaction/scripts/nextaction.py --store nextaction-store.json queue --today <YYYY-MM-DD> --format md
python3 skill/nextaction/scripts/nextaction.py --store nextaction-store.json totals
python3 skill/nextaction/scripts/nextaction.py --store nextaction-store.json export --format md --today <YYYY-MM-DD>
python3 skill/nextaction/scripts/nextaction.py --store nextaction-store.json export --format csv
python3 skill/nextaction/scripts/nextaction.py --store nextaction-store.json import deals.csv --dry-run
python3 skill/nextaction/scripts/nextaction.py --store nextaction-store.json import deals.csv
```

Markdown export is for reading. CSV export is for spreadsheets. Digest, queue, and search default to chat-readable text or offer `--format md`; JSON stays available for structured use. Owner-facing questions and errors are plain language, with no internal field codes.

The digest is the one-screen morning view: overdue, due today, stale open deals with no touch in 14 or more days, unscheduled open deals, and questions waiting, with pipeline totals on top. Stale is the section a due-date queue misses, because nothing is due and the deal quietly dies. Search finds a person or deal by partial name, alias, company, email, title, or next action. Undo reverses the last apply, import, or delete, up to 20 changes back and bounded by serialized size so a large store stays small, so one wrong forward is not permanent. There is no redo. Roster prints the known contacts (most recent 50, with aliases, company, and open deal titles, field and payload caps applied, terminal-only contacts excluded) that intake passes into extraction, wrapped in data delimiters, so a short form resolves to the known person instead of splitting the deal.

## Tests and benchmark

```bash
python3 -m unittest test_nextaction
cd skill/nextaction/scripts && python3 -m unittest test_score
python3 skill/nextaction/scripts/score.py benchmark/run4-ministral8b-questionfix-events.json --expected fixture/expected.json
```

A third, fresh fixture (55 messages, 11 deals, no name, company, or amount overlap with the first two, ground truth written before extraction) validated the compact intake prompt against the full contract on data neither was tuned to: compact prompt core 97.73% at $0.001749, full contract core 90.91% at $0.003690, batches of 10, totals exact under both. The compact prompt is therefore the documented intake prompt. One fresh fixture is still a small sample, and batch numbers remain an upper bound.

Engine tests: 107 of 107 passing. Scorer tests: 4 of 4 passing. Eighteen of the engine tests are regression tests from a bounded adversarial review on 2026-12-20 and twenty-one more from a second review on 2026-12-21 (see BENCHMARK.md); the first review falsified the claim as first shipped, the second confirmed 15 further findings, and the fixes for both are in this tree. The scorer command above reproduces the run 4 numbers in [BENCHMARK.md](BENCHMARK.md) from the published events, with no model call.

`mockup/index.html` is a self-contained interactive mockup with simulated data, labelled as simulated on the page. Open it in a browser. No model runs in it and nothing on the page is a measured result.

## Limits

- Three mock fixtures, 60, 55, and 55 messages, written by the same author as the extraction contract. Real customer threads will be messier.
- Batch-of-10 accuracy leaks context: in run 4, 19 of 56 events carry a full person name the individual message does not contain, expanded from neighbouring messages in the batch. Single-message accuracy is measured in [BENCHMARK.md](BENCHMARK.md). It started at 79.17% and 79.55% core on the first two fixtures, reached 90.91% on the held-out fixture with roster intake and the full contract, and scored 87.50% and 88.64% with roster plus the compact prompt. Identity fragmentation across short-form names is the main weakness.
- Registered alias merges were 1 of 6 in the best run. The model used canonical names, so duplicates stayed at zero, but an unregistered short form in a later message can split a person into two records until the owner confirms the alias.
- The scorer judges next actions by token overlap. A correct paraphrase can lose points.
- No live channel was connected during development. Intake was tested through the skill contract, the engine CLI, and the mockup, not through a real WhatsApp or Telegram account.
- CSV import reads one file of deals. It does not connect to HubSpot or Salesforce, and it does not bring email history, notes, or attachments. A row with no person, or a person the engine cannot tell apart from another contact, is refused and reported instead of guessed.
- One pipeline, one owner. No team permissions, no email sync, no reporting suite. That is the point, and it is also the boundary.

## Disclosure

AI assistance was used in building this project. The benchmark model was ministral-8b-2512, served by Mistral, run on existing platform credit under a stated $0.50 cap. All benchmark, baseline, latency, single-message, prompt-validation, and roster-intake runs cost about $0.213 in total at list price. The actual billed amount was not retrieved.

The engine is Python standard library only, with no third-party code and no pre-existing project code. All fixture, benchmark, and mockup data is mock data with invented people and deals. No real customer data appears anywhere in this repo.

No paid service is required to try it. You bring your own OpenClaw setup and model provider, and model usage is billed by that provider.

## Licence

MIT. See [LICENSE](LICENSE).
