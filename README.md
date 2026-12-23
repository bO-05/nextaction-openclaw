# NextAction

Maya Chen's $4,500 revised quote is three days late and buried in chat. You forwarded that chat when it arrived. Next morning, before you open any CRM form, OpenClaw hands you this (simulated sample; every line below is printed verbatim by `python3 demo.py`):

```text
Start here: Send revised quote — Maya Chen ($4,500).
Overdue on you: $4,500.
Open: $32,300 across 4 deals. Won: $6,000 (collected $0, outstanding $6,000). Lost: $3,000.
Weighted pipeline: $13,450. Weighted by stage odds (discovery 10%, qualified 25%, proposal 50%, negotiation 75%).
```

One person, one promise, one amount, first. The full digest also names what is due today, stale, stuck, won but unpaid, and the one question it refused to guess on.

**Try it:** `python3 demo.py` — no OpenClaw, no account, no key, nothing sends. **Live proof:** Telegram intake and morning-digest delivery proven 2026-12-22 ([LIVE-PROOF.md](LIVE-PROOF.md)); WhatsApp intake remains unproven. **Measured:** engine tests 382 of 382, failures and limits in [BENCHMARK.md](BENCHMARK.md).

A chat-first CRM that runs inside [OpenClaw](https://openclaw.ai). Forward a messy message about a person or a deal. The model extracts one event. A small deterministic Python engine stores it in one local JSON file. Every stored fact carries the id of the message it came from.

Each morning, OpenClaw cron runs a digest with pipeline totals, overdue items, items due today, stale open deals, unscheduled open deals, and questions waiting. When you pick an item, the engine hands the agent a grounded draft packet for that one deal (`draft --deal-id <id>`: stage, amount, next action owed, last sourced facts with evidence quotes, and no-invention guards), the agent drafts from those facts only, and shows it to you with the facts it rests on. You approve or edit it. You send it yourself. The agent never sends a message to a customer.

Uncertainty gets one short question. If the engine cannot tell whether two similar names are the same person, it queues a question and stores nothing guessed. A wrong merge mixes two customers into one record, so the engine refuses silent fuzzy merges. When a champion moves to a new company and starts the same project there, confirming it is the same person opens a second deal at the new account; the old account's deal keeps its company, stage, and amount in the digest, search, and export instead of being overwritten. When a second stakeholder at the same company forwards about the same titled deal at the same amount, the update holds behind one question, same deal or separate deal, instead of silently doubling the pipeline; same deal lands on the existing deal and keeps the new contact, separate deal opens its own.

Built for the Workshop Wonders track of the OpenClaw Challenge Round 2, starting 2026-12-20.

**See it in one minute, no OpenClaw, no account, no key:**

```bash
python3 demo.py
```

That builds a sample pipeline in its own file and prints the morning digest: overdue on you, waiting on them past their date, due today, stale, weighted pipeline by stage odds, won follow-through, recently lost, one waiting question. Copy-paste lines after the digest let you search, read a timeline, and undo. `python3 demo.py --reset` rebuilds the sample, `python3 demo.py --remove` deletes it, and both refuse to touch any file that is not the marked sample store. Or open [mockup/index.html](mockup/index.html) in a browser for the visual version. Simulated data either way, labelled. Nothing sends.

**Measured, failures included:** three mock fixtures with ground truth written before extraction. Best batch core accuracy 97.92%, fresh-fixture compact prompt 97.73% at $0.001749, held-out single-message with roster intake 90.91% and claim gate pass, generic-prompt baseline 75%. A deterministic identity resolver lane then reached 93.75% core on fixture one and 100% on the held-out fixture in fresh single-message runs, duplicate people zero and claim gate pass on both, one run per fixture on mock data. Full tables, misses, and limits in [BENCHMARK.md](BENCHMARK.md). Engine tests 382 of 382, scorer tests 10 of 10. Current intake under the mandatory evidence gate, fresh same-prompt repeats on 2026-12-22 after accuracy-recovery and amount-certainty lanes: core and amount accuracy 100% in all six repeats (two per fixture), claim gate 6 of 6, duplicates zero, questions zero, totals exact on every fixture, legacy replay zero. Mock fixtures written by the contract author, one model, temperature 0; perfect mock scores close the measured failure classes, they do not prove real threads extract perfectly. An independently generated unseen fixture then broke the streak (core 75.00% to 92.50% before fixes); after general fixes, three fresh repeats scored core and amount 100% with totals exact, claim gate failing only on the chatter sender stored as a person; the duplicate decision lane then made name-only chatter store nothing and taught the scorer that a deal-less lead is an extra contact, not a duplicate, and a fresh repeat scored core and amount 100%, gate pass, duplicates and extra contacts zero (see BENCHMARK.md). A second, messier unseen fixture (46 messages, colleague senders, conditional amounts, an injection) scored core 90.91% with gate pass in both final repeats; engine stage/email/amount guards then replay those published events at core 100%, and two fresh extraction repeats after the guards (pass@2) each scored core and all-field 100%, gate pass, totals exact, duplicates and extra contacts zero, 4 queued questions, at $0.019671 and $0.020064 (see BENCHMARK.md).

## Why

A CRM has one first-principle job. Remember who someone is, what they want, what happened last, what the next action is, and when it is due.

Large CRMs answer those questions after you fill in forms and keep the records current. Solo sellers quit at the upkeep, the record goes stale, and the tool stops being trusted. NextAction takes the update where it already arrives, in chat, and keeps the record current from the message itself. No forms, no seat price, one local file you can copy, back up, or delete.

Prices checked on official pages on 2026-12-20 and 2026-12-21, as a price bar for the job rather than a feature match. Salesforce lists Starter Suite at $25 per user per month and Pro Suite at $100. Breakcold lists $49 per seat per month on X1. Dench lists $75 per seat per month, or $63 billed yearly. HubSpot's own pages disagree with each other on Starter: one official page read $20 per seat per month on 2026-12-20, another official guide read $9 billed annually or $15 monthly on 2026-12-21, while the free tier and the $100 Professional monthly Sales Seat agree across both. Treat any single HubSpot Starter number, including earlier versions of this page, as disputed until re-read on the live pricing page the day you quote it. NextAction costs whatever your model provider charges per extraction. The measured cost is in [BENCHMARK.md](BENCHMARK.md).

## How it works

The model reads messy language and returns a JSON event. The event can carry the person, company, amount, stage, next action, due date, and confirmed alternate names. The compact model-facing prompt is `skill/nextaction/INTAKE-PROMPT.md`; the full contract reference is `skill/nextaction/EXTRACTION.md`.

The deterministic engine owns the state decisions:

- Identity merge by exact email, exact name or confirmed alias, first name plus surname initial, or a unique first name. Ambiguous names queue a question.
- Stage rules. Won needs signed or paid stated; a quote accepted with the contract still to send or sign is stored as negotiation. A deal cannot move backward or reopen after won or lost unless the event is marked as a correction.
- Amount history. A changed budget is kept as history, not overwritten silently.
- Due-date validation and overdue queue ranking.
- Pipeline totals: open, won, lost.
- Rejection of any event without a source message id, and a mandatory evidence gate at intake: the exact supporting words are checked against the forwarded text and a claimed amount must be stated inside the quote, so an invented quote or amount stores nothing. Omitting the evidence is not a bypass: a forwarded amount, won stage, paid status, or named champion/economic buyer without both `evidence` and `source_text` stores nothing, and a conditional amount's quote must keep the hedge words. A deposit or partial payment claimed as paid is refused the same way, because collected must mean the whole amount; a balance paid in full still collects. Only the owner's own words applied with `--owner-channel` bypass the gate. The full text is discarded, only the quote stays on the facts and shows on the timeline.
- Uncertain or low-confidence fields queue one question and are not stored as fact. An uncertain person or a low-confidence event is held whole, with its payload, until the owner confirms.

OpenClaw does the parts that need language and timing: chat intake, the extraction workflow in `SKILL.md`, persistent state in the workspace, the cron morning queue, and approval-gated drafting.

## Your data, your bot, your machine

NextAction is not a shared service and there is no NextAction account. Each owner runs their own copy: your OpenClaw, your model provider, your chat channel, and one local JSON store (`nextaction-store.json`) in your OpenClaw workspace. A fresh install starts empty, zero people and zero deals. Your pipeline fills only from messages you forward, answers you give, and CSV files you import.

Telegram works the same way. You create your own bot with @BotFather (`/newbot`), connect it to your own OpenClaw with `openclaw channels add --channel telegram`, approve your own pairing, and forward customer chats to your bot. The bot named in our live proof is our proof bot only; it is not a public service and nobody else's data goes through it.

Sample people exist in exactly two labelled places: `python3 demo.py`, which builds them in a separate marked sample file (`nextaction-demo-store.json`, removable with `python3 demo.py --remove`), and `mockup/index.html`, labelled simulated on the page. Neither writes to your real store. If your first digest names a person you never forwarded or imported, that is a bug, not sample data.

## Setup

One command, from the repo root:

```bash
bash setup.sh
```

It checks python3, installs the skill into OpenClaw when the `openclaw` CLI is on PATH (and prints the exact install command when it is not), creates and verifies the local store file, prints the first digest, and prints the morning-digest cron command with your timezone (from `--timezone Area/City`, `NEXTACTION_TZ`, or `TZ` when set, else the host's; the zone and its source are named in the output so a UTC VPS never silently schedules a Jakarta owner's digest for 15:00). Timed first-timer simulation on 2026-12-21: 7.3 seconds with OpenClaw 2026.12.16 already present in an isolated profile, 0.3 seconds without OpenClaw on PATH (`benchmark/setup-timing-summary.json`). That is the script, not the whole setup. Excluded, because they are the owner's accounts and keys: installing OpenClaw itself, configuring the Gateway, entering model-provider credentials, connecting a chat channel, and confirming the first cron digest arrived. A non-technical owner with OpenClaw already configured is under five minutes; a non-technical owner starting from no OpenClaw is not, and this page does not claim otherwise.

To check live-chat readiness end to end, run the wizard:

```bash
python3 wizard.py            # or bash setup.sh --wizard
python3 wizard.py --profile <name> --timezone Asia/Jakarta --add-cron
```

It detects OpenClaw, installs and verifies the workspace skill copy matches this tree, checks Gateway, model provider, chat channel, and morning-digest cron state through the OpenClaw CLI, writes the NextAction routing block into the workspace `AGENTS.md` (idempotent, previous file backed up once, so fresh sessions read the skill instead of generic task or memory tools), creates and verifies the store, and runs a self-test message through the installed skill engine in a throwaway store. It never asks for, reads, or prints a credential. The verdict is honest: engine ready is not live ready, and the exact owner steps remaining print in plain words (configure Gateway, add model provider, connect a channel, schedule cron and confirm first delivery). `--json` gives a machine-readable report, `--strict` exits 2 unless fully live-ready. Measured 2026-12-21 in a fresh isolated OpenClaw 2026.12.16 profile with nothing configured: 63.75 seconds, most of it OpenClaw CLI calls waiting on the unconfigured Gateway, skill ready and self-test passing, live intake correctly reported not ready (`benchmark/wizard-timing-summary.json`, wizard tests 25 of 25 with a fake CLI).

You need OpenClaw, Python 3, and a model provider configured in OpenClaw. The engine uses the Python standard library only. There is nothing extra to install for the engine. The skill folder is self-contained; it carries its own copy of the engine, so it works after installation without the rest of the repo. Manual equivalent of the install step:

```bash
openclaw skills install ./skill/nextaction
```

Then forward a message about a deal to your OpenClaw chat and ask for the queue. Live proof, 2026-12-22, isolated OpenClaw 2026.12.16 profile, mock customer data, no owner credential used: Gateway live on loopback, model provider through a capped local proxy, skill eligible and model-visible, a real agent turn forwarded a mock chat into sourced store facts, the digest presented in session, and the morning cron job created and run on demand producing the digest in its isolated session. That day's cron delivery was not-delivered because no chat channel was connected yet. Same evening the owner connected a real Telegram bot: first mock forward routed wrong and stored nothing (published in LIVE-PROOF.md), resend stored through the engine with confirm ok, and the morning digest cron delivered into that Telegram chat, delivered true. WhatsApp intake remains unproven. Routing rerun the same day after the wizard routing block and the engine `confirm` verify-after-claim command landed: two fresh sessions, both forwards stored through the engine (2/2, was 0/2), timeline and digest relayed verbatim live, about $0.057 of an $0.08 cap, forwards still slow at 87-107 seconds under load. Full evidence and the barks it found: [LIVE-PROOF.md](LIVE-PROOF.md).

Schedule the morning queue with cron. Flags verified against OpenClaw 2026.12.16.

```bash
openclaw cron add --name nextaction-morning-digest --cron "0 8 * * *" \
  --tz <owner-iana-timezone> --session isolated --announce \
  --delivery-target owner \
  --message "Use the nextaction skill. Run the NextAction morning digest for today with NEXTACTION_TZ=<owner-iana-timezone> set for the engine command, digest --format relay, and reply with the relay field exactly, nothing before or after it."
```

Cron runs via the Gateway, so the Gateway must be configured and stay running for the job to fire. A foreground Gateway dies with its terminal; install it as a persistent service with one command, `openclaw gateway install`, and restart it after config changes with `openclaw gateway restart`. Do not add `--no-deliver` to this job; that suppresses delivery of the queue. Confirm the delivery route and that the first run arrived.

If OpenClaw runs on a machine in a different timezone than you (a UTC VPS is the common case), set `NEXTACTION_TZ` to your IANA zone, for example `NEXTACTION_TZ=Asia/Jakarta`, in the environment the engine runs in. Every command then reads "today" in your zone instead of the host's, so due-today and overdue never sit a day off in the evening. An unknown zone name is a plain error, never a silent fallback to host time. Passing `--today YYYY-MM-DD` still overrides it per command.

## Switching from HubSpot, Salesforce, Pipedrive, Zoho, or a spreadsheet

Export your deals to CSV from the old tool, then import the file. Start with a dry run. It writes nothing and reports what would be created, filled in, skipped, and refused, row by row.

```bash
python3 skill/nextaction/scripts/nextaction.py --store nextaction-store.json import deals.csv --dry-run
python3 skill/nextaction/scripts/nextaction.py --store nextaction-store.json import deals.csv
python3 skill/nextaction/scripts/nextaction.py --store nextaction-store.json digest --today <YYYY-MM-DD>
```

NextAction's own CSV export imports back into a fresh store with the same totals, so an export is also a restore file. Header names match case-insensitively. Columns the engine reads, with the names it accepts for each:

| Field | Accepted headers |
| --- | --- |
| Deal ID | `deal_id`, `Deal ID` (identity from a NextAction export; the deal restores under this id) |
| Person ID | `person_id`, `Person ID`, `Contact ID` (identity from a NextAction export; same-name contacts stay apart) |
| Person | `person`, `Name`, `Contact`, `Contact Name`, `Associated Contact`, `Primary Contact`, `Person - Name` (Pipedrive), `Customer`, `Client`, or `First Name` plus `Last Name` |
| Company | `company`, `Company Name`, `Associated Company`, `Account Name`, `Organization` |
| Deal title | `title`, `Deal Name`, `Opportunity Name`, `Deal Title` |
| Stage | `stage`, `Deal Stage`, `Pipeline Stage`; Pipedrive's separate `Deal - Status` (open, won, lost) wins over the stage reached, so a lost deal never reopens as pipeline |
| Amount | `amount`, `Deal Amount`, `Deal Value`, `Value`, `Price` |
| Currency | `currency`, `Currency Code`, `Currency ISO Code` (Salesforce) |
| Next action | `next_action`, `Next Step`, `Follow Up` |
| Due date | `due_date`, `Follow Up Date`, `Deadline`, `Next Step Date` |
| Close date | `close_date`, `Close Date`, `Expected Close Date`, `Closing Date` |
| Payment status | `payment_status`, `Payment Status`, `Invoice Status` (uninvoiced, invoiced, paid) |
| Invoice due date | `invoice_due_date`, `Invoice Due Date`, `Payment Due Date` |
| Champion | `champion`, `Internal Champion` |
| Economic buyer | `economic_buyer`, `Economic Buyer`, `Decision Maker`, `Budget Owner` |
| Email | `email`, `Email Address`, `Contact Email` |
| Lost reason | `lost_reason`, `Closed Lost Reason` |

Stage words map once, in the open. HubSpot's Appointment Scheduled lands in discovery, Qualified to Buy in qualified, Presentation Scheduled in proposal, Decision Maker Bought-In and Contract Sent in negotiation, Closed Won and Closed Lost as themselves. Salesforce's Prospecting lands in discovery, Qualification and Needs Analysis in qualified, Proposal/Price Quote in proposal, Negotiation/Review in negotiation. Pipedrive's entity-prefixed headers (`Deal - Title`, `Person - Name`, `Organization - Name`, `Deal - Value`, `Deal - Currency`) read as themselves, and its Lead In, Contact Made, Proposal Made, and Negotiations Started land in discovery, discovery, proposal, and negotiation. Zoho's Qualification, Proposal/Price Quote, and Negotiation/Review land in qualified, proposal, and negotiation, and its default Closed-Lost to Competition reads as lost, as does any renamed closed-won or closed-lost tail. A stage word outside the table refuses that row and names the word. Columns the engine does not read, such as Deal owner or Create Date, are ignored and listed in the report.

The safety rules are the point. A bad row (no person, a date that does not read, a negative or non-numeric amount, an unknown stage) is reported by spreadsheet row number in plain words and skipped. Good rows still import. A row carrying a `deal_id` is that deal: it restores under its own id, so two deals with the same title, including merged untitled deals, both survive with totals intact, and re-importing the export creates nothing new. A `deal_id` that already belongs to a different person or title is skipped and reported, never merged into the wrong record; remove the column to import it as a new deal. A row without ids whose person and deal title already exist fills empty fields only, unless that person has more than one deal with the title, in which case the row is skipped and reported rather than merged into an arbitrary one. By default it never overwrites a stored amount, stage, date, or next action; a difference is reported, the stored value stays, and the report names the sync path. When the file is the fresher record (you re-exported from the old tool a week later and a deal has since closed), re-run the same import with `--update`: matched deals take the file's amount, stage, dates, and next action, every change is named row by row, a deal the file marks won or lost drops its pre-close promise, and one undo reverses the whole sync. A sync never reopens or flips a deal already won or lost on file, duplicate rows in one file that disagree on stage or amount change nothing past the first row, and a contact whose email changed between exports still matches their own deal by name and title, with the email change named in the report. Re-running the same import without `--update` creates nothing new. Amounts with commas and currency symbols parse, including `Rp1.500.000`. An empty amount stays unset, never $0. A slash date like 01/05/2027 could be January 5 or 1 May, so the import refuses to guess and asks for `--date-format mdy` or `--date-format dmy`. Every imported fact carries a source id naming the file and row, such as `import:deals.csv:row2`. The whole import is one change, so one undo restores the store from before it. Imported deals carry no last-touched stamp, because importing an old pipeline does not make it fresh. Their stale clock runs from the import date: they show as recently imported first and turn stale only after the stale window with no message touch. A row that matches a chat-created untitled deal on person, amount, currency, and compatible date and stage merges into it and retitles it, so forwarding one message and then importing the same pipeline does not double-count.

Import is CSV only. There is no live HubSpot, Salesforce, Pipedrive, or Zoho API connection, and no email history, notes, or attachments come across. A deal with no contact person in the file cannot import, because the record is built around a person. The CSV export carries twenty-two columns (`deal_id` and `person_id` first, then email, close date, payment status with invoice due date, champion, economic buyer, lost reason, snoozed-until, and last-touched, each kept distinct from the next-step due date; won is signed, collected is paid, and totals split won money into collected and outstanding), so restoring from it keeps every deal distinct even when titles repeat and brings back contact emails, lost reasons, parked snoozes, and last-touched dates, and a contact with no deal yet rides as their own row and restores without an invented deal, and the original source message ids survive the round trip, so `confirm` still verifies them and re-forwarding an already-processed message stays a duplicate instead of resurrecting finished work; it does not bring back aliases, amount history, the sales target, or waiting questions. When any of those would be lost, the export says so by name; the store JSON backup is the full restore. Exports written before the identity columns existed still import. Those stay in the store JSON, which is the full backup.

## Engine CLI

The agent applies each extracted event through the engine CLI (`skill/nextaction/scripts/nextaction.py` is a full copy of the engine, not a thin wrapper, so the installed skill works alone). You can run the same commands by hand. An event needs `source_msg_id` and `person`; every other field is optional, and an absent field is left unset rather than guessed. An amount, won stage, paid status, or named signer/champion also needs `evidence` (the exact supporting words) and `source_text` (the full forwarded message), or the engine stores nothing; the example below carries both, so it runs as written.

```bash
python3 skill/nextaction/scripts/nextaction.py --store nextaction-store.json apply <<'NEXTACTION_EVENT'
{"source_msg_id": "m001", "person": "Maya Chen", "company": "Northwind Bakery",
 "amount": 4500, "stage": "proposal", "next_action": "Send revised quote",
 "due_date": "2026-12-22",
 "evidence": "budget is $4,500, send the revised quote by 22 Dec",
 "source_text": "Maya Chen at Northwind Bakery: budget is $4,500, send the revised quote by 22 Dec."}
NEXTACTION_EVENT
python3 skill/nextaction/scripts/nextaction.py --store nextaction-store.json digest
python3 skill/nextaction/scripts/nextaction.py --store nextaction-store.json search --format md -- 'Maya'
python3 skill/nextaction/scripts/nextaction.py --store nextaction-store.json undo
python3 skill/nextaction/scripts/nextaction.py --store nextaction-store.json roster
python3 skill/nextaction/scripts/nextaction.py --store nextaction-store.json queue --today <YYYY-MM-DD> --format md
python3 skill/nextaction/scripts/nextaction.py --store nextaction-store.json totals
python3 skill/nextaction/scripts/nextaction.py --store nextaction-store.json export --format md --today <YYYY-MM-DD>
python3 skill/nextaction/scripts/nextaction.py --store nextaction-store.json export --format csv
python3 skill/nextaction/scripts/nextaction.py --store nextaction-store.json import deals.csv --dry-run
python3 skill/nextaction/scripts/nextaction.py --store nextaction-store.json import deals.csv
python3 skill/nextaction/scripts/nextaction.py --store nextaction-store.json verify
python3 skill/nextaction/scripts/nextaction.py --store nextaction-store.json backup
python3 skill/nextaction/scripts/nextaction.py --store nextaction-store.json restore --from <backup-file> --confirm RESTORE
python3 skill/nextaction/scripts/nextaction.py --store nextaction-store.json review --today <YYYY-MM-DD>
python3 skill/nextaction/scripts/nextaction.py --store nextaction-store.json undo --preview
python3 skill/nextaction/scripts/nextaction.py --store nextaction-store.json snooze --deal-id <id> --days 7
python3 skill/nextaction/scripts/nextaction.py --store nextaction-store.json reschedule --deal-id <id> --due-date <YYYY-MM-DD>
python3 skill/nextaction/scripts/nextaction.py --store nextaction-store.json correct --deal-id <id> --amount <digits>  # won/lost deals also need --confirm <id>
python3 skill/nextaction/scripts/nextaction.py --store nextaction-store.json rename --person-id <id> --name '<correct name>'  # or --company '<correct company>' / --email <correct email>
python3 skill/nextaction/scripts/nextaction.py --store nextaction-store.json merge --from <duplicate-id> --into <kept-id>
python3 skill/nextaction/scripts/nextaction.py --store nextaction-store.json target --amount 50000 --period quarter
python3 skill/nextaction/scripts/nextaction.py --store nextaction-store.json answer --question <n> --yes
python3 skill/nextaction/scripts/nextaction.py --store nextaction-store.json done --deal-id <id>
python3 skill/nextaction/scripts/nextaction.py --store nextaction-store.json draft --deal-id <id>  # grounded packet for one follow-up draft
python3 skill/nextaction/scripts/nextaction.py --store nextaction-store.json timeline -- '<partial-name>'
```

Markdown export is for reading, includes won and lost deals with deal titles and source ids, and says on its face that it is not a restore file. CSV export is for spreadsheets. Digest, queue, and search default to chat-readable text or offer `--format md`; JSON stays available for structured use. Owner-facing questions and errors are plain language, with no internal field codes. Questions are numbered and name the actual candidates (with person ids) and the uncertain value; `answer --question <n> --yes` confirms the held values (on a reopen question that reopens the closed deal; `--new-deal` instead opens a renewal or repeat order as its own deal and keeps the won/lost record whole), a corrected value (`--amount`, `--name`, `--deal-id`, `--person-id`, `--new-person`, and friends) replaces one, and `--dismiss` stores nothing held, so answering restores the held update instead of discarding it, with one undo for the whole answer and no hand-crafted JSON. Totals JSON never mixes currencies: with more than one currency the top-level fields are null and `by_currency` carries the real numbers. Read commands warn when the store file does not exist yet, so a wrong path never looks like an empty pipeline. `verify` checks the store shape and reports counts; `backup` writes a timestamped copy and never overwrites; `restore` validates a backup before replacing the store and snapshots the current store first, so one undo brings it back; `review` is the weekly owner view: won and lost this week with lost reasons, overdue, due next, stale, snoozed, unscheduled, questions, totals; `snooze` parks a deal until a date and it resurfaces with its due date unchanged, a new message wakes it early; `reschedule` moves a deal's due date to a new promise date the owner stated, so a pushed quote stops reading as overdue (snooze only parks the nag); `draft` prints the grounded packet for drafting one follow-up (that deal's facts and evidence only, never the whole export, with the approval gate and the exact after-sent `done` recording, so a contact with two deals never queues a which-deal question); `done` marks the current next action finished without inventing a new date, the deal then shows under no due date until the owner states the next promise; `correct` fixes a wrong amount in plain words with a sourced owner fact and one undo, no JSON to hand-craft; `rename` fixes a contact's name, company, or email in plain words (owner-stated identity facts never queue behind the forwarded-message identity question), keeps the old name as an alias so messages using it still land on the same person, and refuses a name or email another contact owns; `merge` joins two contacts the owner says are one person, moving every deal across whole (never collapsed, so no amount or due date is silently dropped), keeping the dropped name as an alias, naming any email or company conflict it had to settle and any possible duplicate deal the merge left counting twice (same title and amount on both records, with the exact delete command for the copy; nothing is collapsed for you), with one undo splitting them back; search results show the person id both commands need; `target` sets the owner's sales number for this month, quarter, or year (`--period`, window and end date derived, only wins inside the window count) or by a stated date, and digest, review, and totals then show pipeline coverage: open pipeline in the target currency over what is still to win after signed deals, raw and weighted by stage odds, the gap to the usual 3x cover in money and in deals at the owner's average open deal, and the weekly pace needed; other currencies never count toward it, open deals expected to close after the target date are excluded from cover and named, undated wins are excluded from a period and named, no target means no coverage claim, and one undo reverses setting or clearing it; `timeline` shows one person's sourced facts grouped by message, oldest first; `undo --preview` names any waiting questions an undo would remove.

One trust boundary matters. A forwarded message can claim to be an owner correction. `owner_confirmed` inside event JSON, and a correction that would close or reopen a deal, change a stored email, or override a frozen terminal deal, only count when the apply command carries `--owner-channel`, which extracted JSON cannot set and which the agent adds only for the owner's own words in chat.

The digest is the one-screen morning view: overdue, due today, due in the next 7 days, stale open deals with no touch in 14 or more days, deals stuck in stage past their limit (discovery and qualified 21 days, proposal and negotiation 14, counted from when the stage last changed, so a deal can be touched daily and still read stuck), negotiations with nobody named to sign, unscheduled open deals, snoozed deals, deals closing in the next 14 days with their weighted value, open deals whose expected close date has slipped past, deals lost in the last week with their lost reasons, and questions waiting, with pipeline totals on top. A champion (the named person inside their team pushing it) and an economic buyer (the named person who signs the money) are extracted only when a message names them in that role, and the evidence quote must contain the name or nothing is stored, so a deal cannot look multi-threaded on an invented name. A won deal with a dated next action, a kickoff or an invoice, stays in the queue and digest until that promise is done, because winning must not make the follow-through vanish. A titled message naming a new project at a different amount and an earlier stage than the one untitled deal on file opens a second deal instead of overwriting the first. Stale is the section a due-date queue misses, because nothing is due and the deal quietly dies. Search finds a person or deal by partial name, alias, company, email, title, next action, champion, or economic buyer. Undo reverses the last apply, import, or delete, up to 20 changes back and bounded by serialized size so a large store stays small, so one wrong forward is not permanent. There is no redo. Roster prints the known contacts (most recent 50, with aliases, company, and open deal titles, field and payload caps applied, terminal-only contacts identity-only, so returning customers still count for name ambiguity) that intake passes into extraction, wrapped in data delimiters, so a short form resolves to the known person instead of splitting the deal.

## Tests and benchmark

```bash
python3 -m unittest test_nextaction
cd skill/nextaction/scripts && python3 -m unittest test_score
python3 skill/nextaction/scripts/score.py benchmark/run4-ministral8b-questionfix-events.json --expected fixture/expected.json
```

A third, fresh fixture (55 messages, 11 deals, no name, company, or amount overlap with the first two, ground truth written before extraction) validated the compact intake prompt against the full contract on data neither was tuned to: compact prompt core 97.73% at $0.001749, full contract core 97.73% at $0.003690 after rescoring its saved events under the current engine (first published as 90.91% before two general engine fixes; see BENCHMARK.md), batches of 10, totals exact under both. The compact prompt is therefore the documented intake prompt: same accuracy on this fixture at about half the cost. One fresh fixture is still a small sample, and batch numbers remain an upper bound.

Engine tests: 382 of 382 passing. Scorer tests: 10 of 10 passing. Eighteen of the engine tests are regression tests from a bounded adversarial review on 2026-12-20, twenty-one more from a second review on 2026-12-21, and seventeen more from owner-journey and backend bark rounds the same day (see BENCHMARK.md); the first review falsified the claim as first shipped, the second confirmed 15 further findings, and the bark rounds confirmed held-deal loss on the documented answer path, currency mixing in totals JSON, import double-counting against untitled chat deals, a forgeable owner-confirmation flag, and a roster delimiter that nesting could rebuild. The fixes for all of them are in this tree. The scorer command above reproduces the run 4 numbers in [BENCHMARK.md](BENCHMARK.md) from the published events, with no model call.

`mockup/index.html` is a self-contained interactive mockup with simulated data, labelled as simulated on the page. Open it in a browser. No model runs in it and nothing on the page is a measured result.

## Limits

- Three mock fixtures, 60, 55, and 55 messages, written by the same author as the extraction contract. Real customer threads will be messier.
- Batch-of-10 accuracy leaks context: in run 4, 19 of 56 events carry a full person name the individual message does not contain, expanded from neighbouring messages in the batch. Single-message accuracy is measured in [BENCHMARK.md](BENCHMARK.md). It started at 79.17% and 79.55% core on the first two fixtures, reached 90.91% on the held-out fixture with roster intake and the full contract, and scored 87.50% and 88.64% with roster plus the compact prompt. Identity fragmentation was the main weakness; the deterministic context resolver in BENCHMARK.md now handles person-as-email, person-as-company, placeholder, and surname-only shapes with unique-candidate corroboration, measured fresh at 93.75% and 100% core with zero duplicates, one run per fixture.
- Registered alias merges were 1 of 6 in the best run. The model used canonical names, so duplicates stayed at zero, but an unregistered short form in a later message can split a person into two records until the owner confirms the alias. The engine now queues a same-person question when a full name arrives after a short-form contact, and a yes answer merges the records, but the split still exists until answered.
- The scorer judges next actions by token overlap. A correct paraphrase can lose points.
- Live integration: Telegram end to end proven 2026-12-22 with mock data (real bot, pairing, forward stored with sourced facts, digest cron delivered into the chat; first forward routing failure published in [LIVE-PROOF.md](LIVE-PROOF.md)). WhatsApp intake unproven, setup from zero still depends on owner Gateway/model/channel steps. The agent harness around extraction is also heavy, about 14.6k prompt tokens per model call in that run; the skill load path was trimmed after it, and the extraction itself stays cheap.
- CSV import reads one file of deals. It does not connect to HubSpot or Salesforce, and it does not bring email history, notes, or attachments. A row with no person, or a person the engine cannot tell apart from another contact, is refused and reported instead of guessed.
- One pipeline, one owner. No team permissions, no email sync, no reporting suite. That is the point, and it is also the boundary.

## Disclosure

AI assistance was used in building this project. The benchmark model was ministral-8b-2512, served by Mistral, run on existing platform credit under a stated $0.50 cap. All benchmark, baseline, latency, single-message, prompt-validation, and roster-intake runs cost about $0.387 in total at list price, including the 2026-12-21 deal-context lane at $0.134 and identity-resolver lane at $0.035 under their own caps. The actual billed amount was not retrieved.

The engine is Python standard library only, with no third-party code and no pre-existing project code. All fixture, benchmark, and mockup data is mock data with invented people and deals. No real customer data appears anywhere in this repo.

No paid service is required to try it. You bring your own OpenClaw setup and model provider, and model usage is billed by that provider.

## Licence

MIT. See [LICENSE](LICENSE).
