# NextAction

For a solo seller whose deals live in chat. Forward a customer message to your own OpenClaw bot. NextAction remembers the person, amount, promise, and due date, then puts the next follow-up in your morning list.

**Channel status:** Telegram intake and the morning list are proven with mock customer data on a real bot. WhatsApp intake is not proven yet. If your deals live only in WhatsApp, NextAction is not ready for your daily workflow today.

**Real system, mock customers:** forward stored and confirmed on the real Telegram bot 2026-12-22 and 2026-12-23; morning list delivered there, owner-confirmed 16:46 WIB 2026-12-23; names and amounts invented. Record: [LIVE-PROOF.md](LIVE-PROOF.md). Nothing sends without you.

Sample morning list, invented people, `python3 demo.py`. Maya Chen's $4,500 revised quote is three days late. You forwarded it. Next morning:

```text
Start here: Send revised quote — Maya Chen ($4,500).
Overdue on you: $4,500.
Open: $32,300 across 4 deals. Won: $6,000 (collected $0, outstanding $6,000). Lost: $3,000.
Likely value: $13,450 of $32,300 open, by stage odds.
```

One person, one promise, one amount, first. “Likely value” discounts open deals by stage. Nothing sends without you.

**Live:** Telegram intake + 8am list proven on a real bot, mock data ([LIVE-PROOF.md](LIVE-PROOF.md)). **Try the sample:** no terminal, tap **Code → Download ZIP**, unzip, open `mockup/index.html` (labelled preview, invented people). With a terminal, clone and run `python3 demo.py`. No account or key; nothing sends. **Measured:** Engine tests 465 of 465, failures and limits in [BENCHMARK.md](BENCHMARK.md).

A chat-first CRM that runs inside [OpenClaw](https://openclaw.ai). Forward a messy message about a person or a deal. NextAction pulls out who, how much, what you promised, and when it is due, checks important claims against the exact words in the message, and stores clear facts in one local file on your machine.

Each morning you get one list: what needs you first, what is overdue, what is due today, and any question waiting. When you pick a deal, NextAction gives the agent only that deal’s stored facts and the quotes behind them. The agent drafts the follow-up from those facts and shows you the draft before anything is sent. You edit or approve it, then send it yourself.
If NextAction is unsure, it asks one short question instead of guessing. Similar names do not merge silently. If your champion moves to a new company, the old deal stays at the old company and the new opportunity opens separately after you confirm it is the same person.

**Try the sample in one minute:**

```bash
python3 demo.py
```

That builds a sample pipeline in its own file and prints the sample morning list. `python3 demo.py --reset` rebuilds the sample, `python3 demo.py --remove` deletes it, and both refuse to touch any file that is not the marked sample store. Nothing sends. The preview page is `mockup/index.html` in the downloaded folder; open that downloaded file in your browser (the same path on GitHub shows the page's code, not the preview). It is a preview only, not the product, and nothing you type there leaves your browser.

**Show one seller:** ask your bot to share, or run `python3 nextaction.py share`, and copy the card it prints. It carries counts only, never your customer names or amounts, plus the one-minute sample lines: invented people, no account, `python3 demo.py` with a terminal, or Download ZIP and open `mockup/index.html` without one. Ready-to-send invite and community copy, with the WhatsApp boundary stated plainly, lives in [LAUNCH-COPY.md](LAUNCH-COPY.md).

**Tell us where it breaks:** tried the sample or setup? One line in [GitHub issues](https://github.com/bO-05/nextaction-openclaw/issues) helps more than a star: did the morning list make sense in five seconds, where did setup stop you, and what would your first real forward be?

**Measured on mock data:** extraction reached 100% core accuracy in six fresh repeats across three fixtures, and in two fresh repeats on a messier adversarial fixture after earlier 75% to 90.91% failures. Earlier failures, sample limits, costs, and full tables are in [BENCHMARK.md](BENCHMARK.md). These were invented messages, not real customer threads.

## Why

A CRM should remember who someone is, what they want, what happened last, what you promised next, and when it is due.

Large CRMs answer those questions after you fill in forms and keep the records current. Solo sellers quit at the upkeep, the record goes stale, and the tool stops being trusted. NextAction takes the update where it already arrives, in chat, and keeps the record current from the message itself. No forms, no seat price, one local file you can copy, back up, or delete.

NextAction has no seat fee. You pay only your model provider for extraction, under that provider’s pricing. Competitor prices change often, so check the vendor’s current pricing page before comparing.

## How it works

1. You forward a customer message.
2. The model picks out the person, company, amount, stage, next step, and date.
3. NextAction checks important claims against the exact words in the message.
4. Clear facts are stored. Unclear facts become one question.
5. Each morning, you get the follow-ups that need you first.

Builder detail: the compact model-facing prompt is `skill/nextaction/INTAKE-PROMPT.md`; the full contract reference is `skill/nextaction/EXTRACTION.md`.

Rules the engine enforces the same way every time:

- Identity merge by exact email, exact name or confirmed alias, first name plus surname initial, or a unique first name. Ambiguous names queue a question.
- Stage rules. Won needs signed or paid stated; a quote accepted with the contract still to send or sign is stored as negotiation. A deal cannot move backward or reopen after won or lost unless the event is marked as a correction.
- Amount history. A changed budget is kept as history, not overwritten silently.
- Due-date validation and overdue queue ranking.
- Pipeline totals: open, won, lost.
- Rejection of any event without a source message id, and a mandatory evidence gate at intake: the exact supporting words are checked against the forwarded text and a claimed amount must be stated inside the quote, so an invented quote or amount stores nothing. Omitting the evidence is not a bypass: a forwarded amount, won stage, paid status, or named champion/economic buyer without both `evidence` and `source_text` stores nothing, and a conditional amount's quote must keep the hedge words. A deposit or partial payment claimed as paid is refused the same way, because collected must mean the whole amount; a balance paid in full still collects. Only the owner's own words applied with `--owner-channel` bypass the gate. Your deal record stays in one local file. To read a forwarded message, OpenClaw sends that message to the model provider you configured. NextAction keeps the checked quote needed to support stored facts, not the full forwarded text in its store. Check your model provider’s data rules before forwarding sensitive customer messages.
- Uncertain or low-confidence fields queue one question and are not stored as fact. An uncertain person or a low-confidence event is held whole, with its payload, until the owner confirms.

OpenClaw handles chat, language, and timing. NextAction handles the record, the ranking, and the morning list.

## Your data, your bot, your machine

NextAction is not a shared service and there is no NextAction account. Each owner runs their own copy: your OpenClaw, your model provider, your chat channel, and one local JSON store (`nextaction-store.json`) in your OpenClaw workspace. A fresh install starts empty, zero people and zero deals. Your pipeline fills only from messages you forward, answers you give, and CSV files you import.

Telegram works the same way, with your own bot. The bot named in our live proof is our proof bot only; it is not a public service and nobody else's data goes through it.

Sample people live only in the separate demo file and the labelled preview page. Neither writes to your real store. If your first morning list names a person you never forwarded or imported, that is a bug, not sample data.

## Setup

**Before you start, you need:**

- Python 3
- OpenClaw installed
- A model provider connected in OpenClaw
- Telegram connected to OpenClaw, if you want chat intake and the morning list

If OpenClaw is not set up yet, finish that first. NextAction does not install OpenClaw or create your model or Telegram accounts.

Then, from the repo folder, run:

```bash
bash setup.sh
```

Setup checks Python, installs NextAction into OpenClaw when it can, creates your empty store, and prints your first morning list. The setup script itself took 7.3 seconds in a prepared test profile. That does not include installing OpenClaw, connecting a model, connecting Telegram, or confirming the first morning list. If those are already working, setup should take a few minutes. If you are starting from zero, allow more time.

**Connect Telegram**

1. In Telegram, open @BotFather and send `/newbot`.
2. Follow BotFather’s prompts and keep the bot token private.
3. In a terminal, run `openclaw channels add --channel telegram` and follow OpenClaw’s prompts.
4. Open your new bot in Telegram and send it a message.
5. Approve the pairing when OpenClaw asks.
6. Forward one mock customer message to the bot. You should get a reply naming what was stored, or one question if something was unclear.

Do not paste your bot token into this repo or into a public chat.

Then run the wizard to check everything:

```bash
python3 wizard.py            # or bash setup.sh --wizard
python3 wizard.py --profile <name> --timezone Asia/Jakarta --add-cron
```

Run the wizard after setup. It checks whether OpenClaw, your model, Telegram, and the morning list are ready. It also runs a safe test message in a separate test store. If something is missing, it prints the next step in plain words. It never asks for or prints your credentials. Engine ready is not the same as live chat ready, and the wizard says which one you have (wizard tests 29 of 29 with a fake CLI).

The engine uses Python’s standard library only. There is nothing extra to install for the engine. Manual install, if you prefer:

```bash
openclaw skills install ./skill/nextaction
```

Forward one mock deal message and ask for the queue. The reply should name what was stored. Real: Gateway, Telegram bot, pairing, and morning-list delivery into chat, proven 2026-12-22 and again 2026-12-23. Mock: customer names, amounts, and messages. First forward routed wrong and stored nothing; resend stored and confirmed. Full evidence: [LIVE-PROOF.md](LIVE-PROOF.md).

**Schedule the 8 a.m. morning list**

Replace both `Asia/Jakarta` values below with your own timezone, such as `Asia/Singapore` or `Europe/London`. Keep the rest unchanged.

```bash
openclaw cron add --name nextaction-morning-digest --cron "0 8 * * *" \
  --tz Asia/Jakarta --session isolated --announce \
  --delivery-target owner \
  --message "Use the nextaction skill. Run the NextAction morning digest for today with NEXTACTION_TZ=Asia/Jakarta set for the engine command, digest --format relay, and reply with the relay field exactly, nothing before or after it."
```

The morning list only arrives while the OpenClaw Gateway is running. After the first scheduled run, check that the message reached your Telegram chat. Do not add `--no-deliver`; that suppresses delivery.

If OpenClaw runs in a different timezone than you, set `NEXTACTION_TZ` to your zone, for example `NEXTACTION_TZ=Asia/Jakarta`. “Today” then means your today, not the server’s. An unknown zone name is a plain error, never a silent fallback.

## Switching from HubSpot, Salesforce, Pipedrive, Zoho, or a spreadsheet

Import uses a CSV file. It does not connect live to HubSpot, Salesforce, Pipedrive, or Zoho. Email history, notes, and attachments do not come across. Each deal needs a contact person.

**Before importing**

1. Export your deals as CSV.
2. Run the import with `--dry-run`.
3. Read the refused rows. Nothing has been written yet.
4. Fix the file, or accept the skipped rows.
5. Run the import without `--dry-run`.
6. Run `digest` and check the totals against your old tool.

Bad rows are skipped and named by spreadsheet row. Good rows still import. Re-running the same import does not create duplicates. One `undo` reverses the whole import.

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

**Import rules in detail.** A bad row is reported by spreadsheet row number and skipped. A row carrying a `deal_id` restores under its own id. By default import never overwrites a stored amount, stage, date, or next action; a difference is reported and the stored value stays. When the file is the fresher record, re-run with `--update`: matched deals take the file’s values, every change is named, and one undo reverses the sync. A sync never reopens a deal already won or lost. An empty amount stays unset, never $0. A slash date that could read two ways is refused until you pass `--date-format mdy` or `--date-format dmy`.

The CSV export can restore deals, contact emails, lost reasons, parked snoozes, and last-touched dates. It does not bring back aliases, amount history, the sourced quotes and timeline behind your deals, the sales target, or waiting questions; the export names those losses, and the store JSON backup is the full restore.

## Engine CLI

Most owners should not need these commands. Forward messages and ask for the queue in chat. Use this section only to inspect or repair the store by hand.

Start with `digest`, `queue`, `search`, and `verify`. Commands that change records are `apply`, `import`, `undo`, `restore`, `snooze`, `reschedule`, `correct`, `rename`, `merge`, `target`, `answer`, and `done`. Run `backup` before `restore` or `merge`.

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
python3 skill/nextaction/scripts/nextaction.py --store nextaction-store.json draft --deal-id <id>  # facts for one follow-up draft
python3 skill/nextaction/scripts/nextaction.py --store nextaction-store.json timeline -- '<partial-name>'
```

### Common repairs

**Wrong amount:** use `correct`. It records your correction and can be undone.

**Wrong name, company, or email:** use `rename`. The old name stays as an alias.

**Same person twice:** use `merge`. Deals move across whole. Nothing is collapsed automatically.

**Park a deal:** use `snooze` when you do not want the reminder yet. Use `reschedule` when the customer agreed to a new date.

**Check the store:** use `verify`. **Back up:** use `backup` before restore or merge.

Questions are numbered and name the actual candidates. Answering restores the held update instead of discarding it, with one undo for the whole answer.

One trust boundary matters. A forwarded message can claim to be an owner correction. `owner_confirmed` inside event JSON, and a correction that would close or reopen a deal, change a stored email, or override a frozen terminal deal, only count when the apply command carries `--owner-channel`, which extracted JSON cannot set and which the agent adds only for the owner's own words in chat.

The morning list is one screen: overdue, due today, due this week, gone quiet, no signer named yet, no due date, parked deals, closing soon, recently lost, and questions waiting, with totals on top. Search finds a person or deal by name, company, email, title, next action, or amount. Undo reverses recent changes, so one wrong forward is not permanent.

## Tests and benchmark

```bash
python3 -m unittest test_nextaction
cd skill/nextaction/scripts && python3 -m unittest test_score
python3 skill/nextaction/scripts/score.py benchmark/run4-ministral8b-questionfix-events.json --expected fixture/expected.json
```

A third, fresh fixture (55 messages, 11 deals, no name, company, or amount overlap with the first two, ground truth written before extraction) validated the compact intake prompt against the full contract on data neither was tuned to: compact prompt core 97.73% at $0.001749, full contract core 97.73% at $0.003690 after rescoring its saved events under the current engine (first published as 90.91% before two general engine fixes; see BENCHMARK.md), batches of 10, totals exact under both. The compact prompt is therefore the documented intake prompt: same accuracy on this fixture at about half the cost. One fresh fixture is still a small sample, and batch numbers remain an upper bound.

Engine tests: 465 of 465 passing. Scorer tests: 12 of 12 passing. Eighteen of the engine tests are regression tests from a bounded adversarial review on 2026-12-20, twenty-one more from a second review on 2026-12-21, and seventeen more from owner-journey and backend bark rounds the same day (see BENCHMARK.md); the first review falsified the claim as first shipped, the second confirmed 15 further findings, and the bark rounds confirmed held-deal loss on the documented answer path, currency mixing in totals JSON, import double-counting against untitled chat deals, a forgeable owner-confirmation flag, and a roster delimiter that nesting could rebuild. The fixes for all of them are in this tree. The scorer command above reproduces the run 4 numbers in [BENCHMARK.md](BENCHMARK.md) from the published events, with no model call.

`mockup/index.html` is a clickable preview with sample data. It is not the product. No model runs in it, nothing you type leaves your browser, and nothing on the page is a measured result.

## Limits

**Read this before relying on it daily**

- Telegram is proven with mock data. WhatsApp intake is not proven.
- One owner and one pipeline. No team seats or permissions.
- No email sync, calendar sync, notes import, or attachment import.
- A short name can create a second contact until you answer the same-person question.
- Accuracy was measured on invented messages. Real customer threads will be messier.
- Setup still needs your OpenClaw, model provider, Telegram bot, and running Gateway.

- Five mock fixtures, 60, 55, 55, 46, and 46 messages; the first three were written by the same author as the extraction contract, the fourth by an independent generator, the fifth a messier adversarial pass. Real customer threads will be messier.
- Batch-of-10 accuracy leaks context: in run 4, 19 of 56 events carry a full person name the individual message does not contain, expanded from neighbouring messages in the batch. Single-message accuracy is measured in [BENCHMARK.md](BENCHMARK.md). It started at 79.17% and 79.55% core on the first two fixtures, reached 90.91% on the held-out fixture with roster intake and the full contract, and scored 87.50% and 88.64% with roster plus the compact prompt. Identity fragmentation was the main weakness; the deterministic context resolver in BENCHMARK.md now handles person-as-email, person-as-company, placeholder, and surname-only shapes with unique-candidate corroboration, measured fresh at 93.75% and 100% core with zero duplicates, one run per fixture.
- Registered alias merges were 1 of 6 in the best run. The model used canonical names, so duplicates stayed at zero, but an unregistered short form in a later message can split a person into two records until the owner confirms the alias. The engine now queues a same-person question when a full name arrives after a short-form contact, and a yes answer merges the records, but the split still exists until answered.
- The scorer judges next actions by token overlap. A correct paraphrase can lose points.
- Live integration: Telegram end to end proven 2026-12-22 with mock data (real bot, pairing, forward stored with sourced facts, digest cron delivered into the chat; first forward routing failure published in [LIVE-PROOF.md](LIVE-PROOF.md)). WhatsApp intake unproven, setup from zero still depends on owner Gateway/model/channel steps. The agent harness around extraction is also heavy, about 14.6k prompt tokens per model call in that run; the skill load path was trimmed after it, and the extraction itself stays cheap.
- CSV import reads one file of deals. It does not connect to HubSpot or Salesforce, and it does not bring email history, notes, or attachments. A row with no person, or a person the engine cannot tell apart from another contact, is refused and reported instead of guessed.
- One pipeline and one owner. No team permissions, email sync, or reporting suite.

## Disclosure

Built for the Workshop Wonders track of the OpenClaw Challenge Round 2, starting 2026-12-20. AI assistance was used in building this project. The benchmark model was ministral-8b-2512, served by Mistral, run on existing platform credit under a stated $0.50 cap. All benchmark, baseline, latency, single-message, prompt-validation, and roster-intake runs cost about $0.387 in total at list price, including the 2026-12-21 deal-context lane at $0.134 and identity-resolver lane at $0.035 under their own caps. The actual billed amount was not retrieved.

The engine is Python standard library only, with no third-party code and no pre-existing project code. All fixture, benchmark, and mockup data is mock data with invented people and deals. No real customer data appears anywhere in this repo.

No paid service is required to try it. You bring your own OpenClaw setup and model provider, and model usage is billed by that provider.

## License

MIT. See [LICENSE](LICENSE).
