# NextAction

A chat-first CRM that runs inside [OpenClaw](https://openclaw.ai). Forward a messy message about a person or a deal. The model extracts one event. A small deterministic Python engine stores it in one local JSON file. Every stored fact carries the id of the message it came from.

Each morning, OpenClaw cron runs the queue. Overdue items come first, then items due today, then upcoming items. When you pick an item, the agent drafts a follow-up from the stored facts and shows it to you. You approve or edit it. You send it yourself. The agent never sends a message to a customer.

Uncertainty gets one short question. If the engine cannot tell whether two similar names are the same person, it queues a question and stores nothing guessed. A wrong merge mixes two customers into one record, so the engine refuses silent fuzzy merges.

Built for the Workshop Wonders track of the OpenClaw Challenge Round 2, starting 2026-12-20.

## Why

A CRM has one first-principle job. Remember who someone is, what they want, what happened last, what the next action is, and when it is due.

Large CRMs answer those questions after you fill in forms and keep the records current. Solo sellers quit at the upkeep, the record goes stale, and the tool stops being trusted. NextAction takes the update where it already arrives, in chat, and keeps the record current from the message itself. No forms, no seat price, one local file you can copy, back up, or delete.

Prices checked on official pages on 2026-12-20, as a price bar for the job rather than a feature match. Salesforce lists Starter Suite at $25 per user per month and Pro Suite at $100. HubSpot lists a Starter Core Seat at $20 per seat per month and a Sales Seat at $100 on Professional. Breakcold lists $49 per seat per month on X1. Dench lists $75 per seat per month, or $63 billed yearly. NextAction costs whatever your model provider charges per extraction. The measured cost is in [BENCHMARK.md](BENCHMARK.md).

## How it works

The model reads messy language and returns a JSON event. The event can carry the person, company, amount, stage, next action, due date, and confirmed alternate names. The contract is in `skill/nextaction/EXTRACTION.md`.

The deterministic engine owns the state decisions:

- Identity merge by exact email, exact name or confirmed alias, first name plus surname initial, or a unique first name. Ambiguous names queue a question.
- Stage rules. A deal cannot move backward or reopen after won or lost unless the event is marked as a correction.
- Amount history. A changed budget is kept as history, not overwritten silently.
- Due-date validation and overdue queue ranking.
- Pipeline totals: open, won, lost.
- Rejection of any event without a source message id.
- Uncertain or low-confidence fields queue one question and are not stored as fact.

OpenClaw does the parts that need language and timing: chat intake, the extraction workflow in `SKILL.md`, persistent state in the workspace, the cron morning queue, and approval-gated drafting.

## Setup

You need OpenClaw, Python 3, and a model provider configured in OpenClaw. The engine uses the Python standard library only. There is nothing extra to install for the engine.

Install the skill from this repo. The skill folder is self-contained; it carries its own copy of the engine, so it works after installation without the rest of the repo.

```bash
openclaw skills install ./skill/nextaction
```

Then forward a message about a deal to your OpenClaw chat and ask for the queue. A full setup needs the owner to configure the OpenClaw Gateway, a model provider, and a channel. The skill load was tested on OpenClaw 2026.12.16 in an isolated profile, where it listed as ready, visible to the model, and available as a command, with its one required binary, `python3`, satisfied. No gateway credentials were entered and no channel account was connected during that test.

Schedule the morning queue with cron. Flags verified against OpenClaw 2026.12.16.

```bash
openclaw cron add --name nextaction-morning-queue --cron "0 8 * * *" \
  --tz <owner-iana-timezone> --session isolated --no-deliver \
  --message "Run the NextAction morning queue for today and present it."
```

Cron runs via the Gateway, so the Gateway must be configured and running for the job to fire.

## Engine CLI

The agent applies each extracted event through the wrapper. You can run the same commands by hand.

```bash
echo '<event-json>' | python3 skill/nextaction/scripts/nextaction.py --store nextaction-store.json apply
python3 skill/nextaction/scripts/nextaction.py --store nextaction-store.json queue --today <YYYY-MM-DD>
python3 skill/nextaction/scripts/nextaction.py --store nextaction-store.json totals
python3 skill/nextaction/scripts/nextaction.py --store nextaction-store.json export --format md --today <YYYY-MM-DD>
python3 skill/nextaction/scripts/nextaction.py --store nextaction-store.json export --format csv
```

Markdown export is for reading. CSV export is for spreadsheets.

## Tests and benchmark

```bash
python3 -m unittest test_nextaction
cd skill/nextaction/scripts && python3 -m unittest test_score
python3 skill/nextaction/scripts/score.py benchmark/run4-ministral8b-questionfix-events.json --expected fixture/expected.json
```

Engine tests: 26 of 26 passing. Scorer tests: 2 of 2 passing. The scorer command above reproduces the run 4 numbers in [BENCHMARK.md](BENCHMARK.md) from the published events, with no model call.

`mockup/index.html` is a self-contained interactive mockup with simulated data, labelled as simulated on the page. Open it in a browser. No model runs in it and nothing on the page is a measured result.

## Limits

- One 60-message mock fixture, written by the same author as the extraction contract. Real customer threads will be messier.
- Extraction was benchmarked in batches of 10 messages. Single-message latency was measured separately on five messages.
- Registered alias merges were 1 of 6 in the best run. The model used canonical names, so duplicates stayed at zero, but an unregistered short form in a later message can split a person into two records until the owner confirms the alias.
- The scorer judges next actions by token overlap. A correct paraphrase can lose points.
- No live channel was connected during development. Intake was tested through the skill contract, the engine CLI, and the mockup, not through a real WhatsApp or Telegram account.
- One pipeline, one owner. No team permissions, no email sync, no reporting suite. That is the point, and it is also the boundary.

## Disclosure

AI assistance was used in building this project. Muse was the lead builder. The benchmark model was ministral-8b-2512, served by Mistral, run on existing platform credit under a stated $0.50 cap. All benchmark, baseline, and latency runs cost about $0.0144 in total at list price. The actual billed amount was not retrieved.

The engine is Python standard library only, with no third-party code and no pre-existing project code. All fixture, benchmark, and mockup data is mock data with invented people and deals. No real customer data appears anywhere in this repo.

No paid service is required to try it. You bring your own OpenClaw setup and model provider, and model usage is billed by that provider.

## Licence

MIT. See [LICENSE](LICENSE).
