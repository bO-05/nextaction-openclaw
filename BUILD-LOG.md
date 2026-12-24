# NextAction build log

## 2026-12-20, pieces 1 and 2

Built by Muse as lead builder. Droid review comes later. No video, post, push, submission, spending, or signup in this packet.

### Piece 1, fixture first
- `fixture/messages.json`: 60 simulated messy messages, 12 deals, labelled mock. Planted: duplicate people (Maya C., Jon, Nina P., Sam O., Leo Martin), changed budgets (D01, D03, D08), conflicting dates with corrections (D03, D05, D10), one lost deal (D07, budget freeze), three overdue promises at reference date 2026-12-20 (D04, D01, D11), one due that day (D10).
- `fixture/expected.json`: ground truth per deal (person, aliases, company, stage, amount and history, next action, due date), totals (open $83,900, won $4,000, lost $2,500), and scoring rules. Written before any extraction exists. These are expected answers, not measured accuracy.

### Piece 2, deterministic engine
- `nextaction.py`: Python stdlib only, no installs, no Docker. Local JSON store with atomic save, identity merge (exact email, exact name or alias, first-name-plus-surname-initial, unique first name; ambiguous names queue a question instead of guessing), stage rules (no backward move or terminal reopen without a correction flag), amount history, due-date validation, overdue queue ranking, pipeline totals, CSV and Markdown export. Every stored fact carries its source message id; events without one are rejected. Uncertain fields and low-confidence extractions are queued as one question and not stored. Nothing sends.
- CLI: `apply` (event JSON on stdin), `queue --today`, `totals`, `export --format csv|md`.
- `test_nextaction.py`: 18 unittest tests, all passing (`python3 -m unittest test_nextaction`, 18 ran, OK). First run was 17 of 18: "Maya C." did not merge. Fixed in the engine with initial-surname matching, not by weakening the test. Fixture tests verify planted shape and that the engine reproduces expected totals and overdue queue from expected events. They do not measure model extraction accuracy; no model has run.
- Known limit, tested on purpose: "Leo Martin" vs "Leo Martins" with no shared email stays two people until an alias is confirmed. The engine refuses a silent fuzzy merge. Extraction or one owner answer must supply the alias.

### Sizes
- Whole project folder: about 40 KB. Engine about 13 KB, tests about 10 KB, fixture about 13 KB. Far under the 1 MB skill-plus-store target, excluding OpenClaw and model.

### OpenClaw availability
- Not installed in this environment: `openclaw: command not found`.
- Node v24.22.1 is present and satisfies the package engines range. npm registry reports openclaw 2026.12.16 with unpacked size 365,037,431 bytes (about 365 MB), so installing is heavy. Not installed in this packet.
- Skill format from public docs (clawdocs.org skill development, ClawHub skill anatomy, checked 2026-12-20): a skill is a folder with `SKILL.md`, YAML frontmatter with required `name` (lowercase hyphenated, matching folder) and one-line `description` under 160 characters, optional `metadata.openclaw` gating (`requires.bins`, `requires.env`), Markdown body with workflow and commands, optional `scripts/` for deterministic code. Skills live under `~/.openclaw/workspace/skills/`. Cron exists as `openclaw cron add` (newer docs also name `automations`), which covers the morning queue. Publish route is the separate `clawhub` CLI.
- Kill point stands: if OpenClaw will not run cleanly by the evening of 2026-12-21, kill or pivot. Install decision (about 365 MB unpacked, plus onboarding and a model route) belongs to the next packet with Gilang aware.

### Remaining pieces
3. OpenClaw skill: SKILL.md intake, extraction contract, one-question uncertainty, queue, approval-gated draft. Blocked on install decision for live testing; the skill text and scripts can be written before that.
4. Benchmark run against fixture and a generic assistant baseline, failures published, cost per update measured under a stated cap.
5. Mockup and demo flow loop with Gilang, simulated data labelled simulated.
6. Droid review packet: attack code and tests only.
7. DEV post draft against template, tag, track, video, repo, disclosure checklist.

### Open gates
- Mockup gate: open until Gilang says the flow feels right.
- Video gate: closed until Gilang asks for that exact video.
- Submission gate: exact text and links approved by Gilang before posting.
- Deadline: 2026-12-24 14:59 WIB. Prize is credits, effort capped.

## 2026-12-20, piece 3 plus install feasibility

Built by Muse. No video, post, push, submission, spending, signup, or API key in this packet. No model run: no free already-configured route was verified with zero new keys and zero spend, so extraction accuracy remains unmeasured.

### Piece 3, OpenClaw skill
- `skill/nextaction/SKILL.md`: frontmatter `name: nextaction`, one-line description, `metadata.openclaw.requires.bins: ["python3"]`. Workflow: chat intake, extraction contract, one-question uncertainty, source-message id on every fact, morning queue via OpenClaw cron (exact flags to verify against installed version, `openclaw cron add --help`), approval-gated drafts that are never sent by the agent, Markdown and CSV export.
- `skill/nextaction/EXTRACTION.md`: extraction prompt and JSON event schema matching `nextaction.py` (required `source_msg_id`, `person`; optional `email`, `company`, `aliases`, `deal_title`, `amount`, `stage`, `next_action`, `due_date`, `lost_reason`, `correction`, `confidence`, `uncertain_fields`), stage definitions, correction and uncertainty rules, worked examples.
- `skill/nextaction/scripts/nextaction.py`: wrapper only, locates the engine (`$NEXTACTION_ENGINE`, repo root, beside skill, cwd, `~/.openclaw/workspace/`) and runs its CLI unchanged. Smoke-tested end to end: apply, queue (2 days overdue at 2026-12-20), Markdown export.
- Engine change found by the scorer: confirmed `aliases` on an event now register and merge nicknames ("Jon" into Jonah Park). Unconfirmed near-names still stay separate, per the piece 2 rule. Engine tests now 19, all passing.

### Scorer
- `skill/nextaction/scripts/score.py`: applies extracted events to a fresh store and scores against `fixture/expected.json`: entity, stage, next-action (token-overlap stand-in for semantic judging, threshold printed in code), date and amount accuracy, alias merge rate, duplicate people, false alarms (queued questions plus rejected events plus extra deals), sourced-fact rate, totals, and a miss list.
- `skill/nextaction/scripts/test_score.py`: 2 tests, all passing. Perfect input (ground-truth events, 33 events): core accuracy 1.0, entity/stage/next-action/date/amount each 1.0, aliases merged 6/6, duplicate people 0, false alarms 0, sourced-fact rate 1.0, totals open $83,900, won $4,000, lost $2,500. This checks the scorer, not a model.
- Deliberately degraded input (one deal dropped, one wrong stage and date, one wrong next action, one unsourced event rejected, one unconfirmed near-name duplicate): core accuracy 0.7917, entity 0.9167, stage 0.75, next-action 0.75, date 0.75, amount 0.9167, aliases merged 5/6, duplicate people 1, extra deals 1, rejected events 1, false alarms 2, sourced-fact rate 1.0.

### Sizes
- Skill folder: 22,455 bytes. Whole project: 46,100 bytes. Far under the 1 MB skill-plus-store target, excluding OpenClaw and model.

### OpenClaw install feasibility, isolated /tmp prefix
- Attempted `npm install --prefix /tmp/openclaw-test openclaw@2026.12.16` (Node v24.22.1, npm 10.9.4, no sudo, no global, no workspace install).
- Failed after 2m0s during tar extraction: `npm error errno -122, syscall write` (EDQUOT), exit 134. Root cause is local: `/tmp` is a 512 MB tmpfs with about 284 MB available, smaller than the roughly 365 MB unpacked package. Partial install reached about 64 MB before npm rolled it back to 0.
- No `--version` or `--help` could run; nothing was onboarded and no account or key was touched. The /tmp prefix was removed, no residue there. Home filesystem has about 46 GB available, so an isolated prefix under home (not workspace, not global) is the likely working route, but that is a decision for the next packet, not assumed here.
- Kill point unchanged: if OpenClaw will not run cleanly by the evening of 2026-12-21, kill or pivot.

### Remaining gates and pieces
- Piece 4: benchmark run with a real model against the fixture and a generic-assistant baseline. Blocked on model route and hard cost cap decision; scorer is ready.
- Piece 5: mockup and demo flow loop with Gilang, simulated data labelled simulated. Mockup gate open.
- Piece 6: Droid review packet, attack code and tests only.
- Piece 7: DEV post draft against template, tag, track, video, repo, disclosure checklist.
- Video gate: closed until Gilang asks for that exact video.
- Submission gate: exact text and links approved by Gilang before posting.
- Deadline: 2026-12-24 14:59 WIB. Prize is credits, effort capped.

## 2026-12-20, piece 4: OpenClaw run proof and extraction benchmark

Route and cap stated before any model run: existing `custom.mistral` connector (already registered, no new key, signup, or cash), model `ministral-8b-2512` first (list $0.15 per 1M input and output tokens, Mistral pricing docs checked 2026-12-20), hard total benchmark cap $0.50 on existing platform credit. Expected cost is cents: the whole 60-message fixture is roughly tens of thousands of tokens. A second run only if the first stays well under cap and variance or a stronger cheap model matters. No video, post, push, submission, channel account, or real credential in this packet; mock fixture only.

### Install attempts
- Attempt 1, `npm install --prefix ~/.local/openclaw-test openclaw@2026.12.16`: failed in 43s with EDQUOT (errno -122) during tar extraction, partial 97 MB, removed. Root cause is a user quota, not filesystem space: `df` showed 46 GB available while a 1 MB write failed with EDQUOT. Cleared only re-downloadable residue: the partial install and the npm cache (`npm cache clean --force`, about 214 MB). A 10 MB write then passed.
- Attempt 2, same prefix with npm cache on /tmp: failed after 2m55s, EDQUOT then ENOSPC (exit 228), npm rolled the prefix back to 0. Cache residue on /tmp removed. After rollback, 100 to 400 MB single-file writes passed, so quota headroom had recovered (other lanes may have freed space meanwhile).
- Attempt 3: retrying the same isolated prefix install. Result below.
- Attempt 3, npm cache on /tmp: failed after 2m57s, exit 228. The /tmp tmpfs (512 MB) filled with the npm cache (313 MB) during extraction; npm rolled the prefix back. Cache residue removed. Meanwhile home free space had recovered to 93 GB (other lanes freed space), so quota was no longer the binding constraint.
- Attempt 4, cache under home: failed in 2m40s with EPERM on `chown` of `node-edge-tts/bin.js` during tar extraction. The home filesystem rejects chown to the tarball's non-root owner; `--unsafe-perm`, `--user=root`, and `--preserve-owner=false` did not change it. A single-package test proved the same tarball installs cleanly on tmpfs.
- Attempt 5, working route: `npm install --prefix /dev/shm/openclaw-test --cache ~/.local/npm-cache-oc --omit=dev openclaw@2026.12.16` succeeded in 36s from cache, 338 packages, 723 MB unpacked. Copied with `cp -a` to `~/.local/openclaw-test` (723 MB, outside workspace) and verified there; the /dev/shm copy was removed. Removal command when done: `rm -rf ~/.local/openclaw-test ~/.local/npm-cache-oc ~/.local/openclaw-test-state ~/.local/oc-install.log`. Kept for demo.
- Evidence: `~/.local/openclaw-test/node_modules/.bin/openclaw --version` prints `OpenClaw 2026.12.16 (012a457)` in 0.5s. `--help` lists skills, cron/automations, agent, chat, configure. Node v24.22.1 runs it but prints a security warning recommending Node 24.24.0+; not upgraded in this packet.

### Skill load proof, no credentials entered
- Isolated profile only: `OPENCLAW_STATE_DIR=~/.local/openclaw-test-state openclaw --profile nextaction-test skills install ./skill/nextaction` installed to `~/.local/openclaw-test-state/workspace/skills/nextaction`. It warned that local Gateway refresh failed because `gateway skills.status requires credentials`; no token, password, channel account, or onboarding credential was entered, and none is needed for local skill inspection. A user doing the full setup would next run `openclaw configure` (or onboarding) to set gateway auth and a model provider, then connect a channel; that step is deliberately not done here.
- `skills list --json`: nextaction present among 59 skills, `eligible: true`, `modelVisible: true`, `userInvocable: true`, `missing: {bins: [], env: [], config: []}`.
- `skills info nextaction`: "nextaction ✓ Ready", source openclaw-workspace, visible to model yes, available as command yes, binaries python3 satisfied. `skills check` lists nextaction in the ready group.
- Cron flags verified against the installed version (`openclaw cron add --help`): `--name`, `--cron "0 8 * * *"`, `--tz <iana>`, `--session isolated`, `--no-deliver`, `--message`. SKILL.md morning-queue section updated with the exact command and the note that cron runs via the Gateway. The job was not added; no Gateway is configured.

### Extraction benchmark, measured
Method: `benchmark/run_extraction.py` sends EXTRACTION.md plus batches of 10 mock fixture messages (temperature 0, JSON object wrapper `{"events": [...]}`), then `scripts/score.py` scores against `fixture/expected.json`. Events, raw responses, and summaries are in `benchmark/run*-*.json`. Cost is list price from provider-reported tokens; actual billed amount was not retrieved. Total across three runs: $0.0094 of the $0.50 cap.

- Run 1, ministral-8b-2512, original contract and engine: 60 events, 12,484 in and 4,422 out tokens, 60.2s for 60 messages (about 1.0s per message in batches of 10), $0.00254 total, $0.000042 per message. Core accuracy 0.8542, below the 90 percent bar. Entity 1.0, stage 0.75, next-action 0.6667, date 1.0, amount 0.75, aliases 3/6, duplicate people 1, extra deals 2, false alarms 19, sourced-fact rate 1.0, totals open $78,400, won $4,000, lost $0.
- Run 2, mistral-small-2603, same contract: 58 events, 12,556 in and 3,889 out tokens, 23.2s, $0.00422. Core 0.7917, worse despite the stronger model. Entity 1.0, stage 0.75, next-action 0.5, date 0.9167, amount 0.9167, aliases 4/6, false alarms 5, totals exactly open $83,900, won $4,000, lost $2,500. Part of its next-action loss is scorer paraphrase penalty (token overlap), for example "Send sample import by Dec 21" against "Send sample import file".
- Failure classes from runs 1 and 2, with message ids: stage over-advance when a demo or sample is scheduled (m008, m038 read as proposal instead of qualified); later undated chatter overwriting a dated next action (m010 text-reminder question, m029 payment note, m058 points timeline); uncertain overuse on approximate amounts and absent dates queueing questions and dropping amounts (m001, m007, m016, m036, m037); deal splitting when the first message has no deal title and a later one names it (m006 then m007); alias merges only when the model emits a confirmed alias, 3/6 to 4/6.
- General fixes, labelled as contract and engine changes after seeing failures, not tuned to expected answers: EXTRACTION.md now states approximate amounts are stated amounts, absent is never uncertain, scheduling is not proposal, and next_action is the owner's committed step only. Engine: an undated mention no longer erases a dated next action (new test, 20 engine tests passing); a titled event adopts the person's single untitled deal instead of splitting; uncertain fields that are absent or cosmetic (deal_title) no longer queue questions. Scorer tests still 2/2.
- Rescored with the fixed engine at no model cost: run 1 core 0.9167, run 2 core 0.8542.
- Run 3, ministral-8b-2512 with the fixed contract and engine: 59 events, 13,264 in and 4,182 out tokens, 50.9s, $0.00262, $0.000044 per message. Core accuracy 0.9375, above the 90 percent bar on this fixture. Entity 1.0, stage 0.9167, next-action 0.9167, date 0.9167, amount 0.9167, aliases 4/6, duplicate people 0, extra deals 0, queued questions 13, false alarms 13, sourced-fact rate 1.0, totals open $74,400 (one $9,500 amount still dropped as uncertain, m021), won $4,000, lost $2,500. Remaining misses: D02 next action and date (prep step m009 beat demo call m008), D05 amount, D08 stage.
- Honest limits: one 60-message mock fixture written by the same author as the contract, batches of 10 rather than one message at a time, no generic-assistant baseline yet, and 13 queued questions per 60 messages is still too many for the zero-forms claim. Core accuracy clears the bar; false alarms do not yet.

### Sizes
- Project folder including benchmark outputs: 175,323 bytes. Skill plus store remains far under 1 MB excluding OpenClaw (723 MB install, kept outside the project at `~/.local/openclaw-test`) and model.

### Remaining gates and pieces
- Piece 4 remainder: generic-assistant baseline and single-message latency, plus cutting queued questions.
- Piece 5: mockup and demo flow loop with Gilang, simulated data labelled simulated. Mockup gate open. Demo needs Gateway auth and model provider configuration by the owner; no credentials were entered here.
- Piece 6: Droid review packet, attack code and tests only.
- Piece 7: DEV post draft against template, tag, track, video, repo, disclosure checklist.
- Video gate: closed until Gilang asks for that exact video.
- Submission gate: exact text and links approved by Gilang before posting.
- Deadline: 2026-12-24 14:59 WIB. Kill point for OpenClaw running cleanly (evening of 2026-12-21) is met early: it installs, runs, and loads the skill.

## 2026-12-20, piece 5: baseline, latency, question cut, mockup, DEV draft, Droid packet

Cap stated before any piece-5 model run in `benchmark/piece5-cap-note.md`: $0.50 hard cap, $0.0094 spent in runs 1 to 3, $0.4906 remaining. Same route, ministral-8b-2512 via existing custom.mistral connector, temperature 0, mock fixture only. No video, post, push, submission, signup, cash, or credential in this packet. Gilang delegated decisions.

### Generic-assistant baseline, one run, published either way
- Method in `benchmark/run_baseline.py`: all 60 fixture messages in one plain prompt asking for a pipeline summary table. No extraction contract, no engine, no JSON format. Scored by `benchmark/score_baseline.py` with the same denominator and next-action token overlap as `score.py`, stage synonyms mapped generously, table rows only. Raw and summary in `benchmark/baseline-ministral8b-*.json`.
- All five fields scorable. Core accuracy 0.75 (entity 0.8333, stage 0.5833, next-action 0.75, date 0.8333, amount 0.8333), against NextAction run 3 at 0.9375 and run 4 at 0.9792.
- Only 10 table rows. Won and lost deals appeared in totals prose only, so they miss every field under the same rules. Stated totals: open $68,400 against $83,900 expected (two overdue deals excluded from its own open total, though its table rows sum to $83,900), won $4,000, lost $2,500. Duplicates 0, extra rows 0, sourced-fact rate 0.
- 4,411 input and 797 output tokens, 12.74s, $0.000781 list price. One baseline run is a small sample.

### Single-message latency
- Five varied messages (m001, m014, m028, m042, m058), one extraction call each with the pre-fix contract, `benchmark/run_latency.py`, summary in `benchmark/latency-ministral8b-summary.json`.
- Times 3.06, 2.55, 2.16, 1.34, 2.57 seconds. Median 2.55s, range 1.34 to 3.06s, mean cost $0.000248 per message, total $0.001238. Single calls cost about 5.6 times the batched per-message cost because the contract is resent every call. List price applied to all tokens.

### Queued-question cut and run 4
- Analysis in `benchmark/run4-question-analysis.md`. All 13 run-3 questions reproduced. Causes: hedged stated amounts marked uncertain (including the dropped $9,500), invented-then-uncertain amount, guessed relative dates, explicit date marked uncertain, low-confidence no-op chatter, backward-stage chatter, and six questions later messages had already answered.
- General fixes, labelled piece-5 changes in `skill/nextaction/EXTRACTION.md` and `nextaction.py`, no fixture names, amounts, or dates in any rule. Contract: hedge words do not make a stated value uncertain, never invent then mark uncertain, explicit calendar dates certain, weekday-only dates omitted not guessed, no-new-fact messages are confident person-only events, stage only on explicit evidence, scheduled event beats its prep task, confidence below 0.7 only for ambiguous identity or conflicting stated values. Engine: later certain event resolves an earlier open question for the same person, low confidence queues only when a storable field is at stake, non-terminal backward stage mention recorded without moving stage or asking. Six new tests; engine 26 of 26, scorer 2 of 2, verified again after the packet.
- No-cost check: rescoring unchanged run-3 events with the fixed engine holds core at 0.9375 and cuts questions 13 to 2.
- Run 4, same model and settings, batches of 10, outputs in `benchmark/run4-ministral8b-questionfix-*.json`: core 0.9792, entity 1.0, stage 1.0, date 1.0, amount 1.0, next-action 0.9167. Sole scored miss is paraphrase, a next action with the person's name added, semantically correct. Queued questions 0, false alarms 0, duplicates 0, extra deals 0, sourced-fact rate 1.0, totals exact at open $83,900, won $4,000, lost $2,500. 56 events, 16,480 input and 3,715 output tokens, 53.4s, $0.003029.
- Caveat kept: registered alias merges fell to 1 of 6 from 4 of 6 because the model used canonical names throughout. Duplicates stayed 0, but unregistered aliases are a later split risk. No revert needed; run 4 beat run 3.

### Costs
- Piece 5 model total $0.005048 (baseline $0.000781, latency $0.001238, run 4 $0.003029) against $0.4906 remaining. Cumulative benchmark spend about $0.0144 of the $0.50 cap, $0.4856 left. List price from provider-reported tokens; actual billed amount not retrieved.

### Mockup
- `mockup/index.html`, 32,149 bytes, one self-contained file, no external assets. Simulated data labelled on the page, with a plain statement that no model ran and nothing shown is a measured result.
- Working flows: chat intake with preset and typed messages, structured event with source-id stamp, one-question uncertainty with answer buttons, ranked morning queue that opens deals, approval-gated editable draft that never sends, pipeline totals recomputed on every change, stage advance and mark-lost. Paper-and-ink ledger design, margin folio signature, 48px targets, focus outlines, reduced-motion, mobile single column.
- Validation: inline script passes `node --check`, zero external references, DOM-stub smoke test passed for totals, extraction, question resolve, typed parsing, draft approve and reject. Not rendered in a real browser; visual layout unverified beyond CSS rules.

### DEV draft
- `DEV-DRAFT.md`, about 1,945 words before the run-4 update, not posted. Tag, Workshop Wonders track, meaningful OpenClaw use, try-it commands, run-4 benchmark table, baseline and latency numbers, failures and limits, disclosure, separated pre-post checklist. Video and repo TODOs remain clearly marked.
- Incumbent prices verified on official pages 2026-12-20, none dropped: Salesforce Starter $25, Pro $100, Core $195, Advanced $395, Max $550 per user per month (salesforce.com/sales/pricing); HubSpot Starter Core Seat $20, Sales Seat $100 Professional and $150 Enterprise (legal.hubspot.com catalog); Breakcold X1 $49, X5 $99, X20 $199 per seat per month (breakcold.com/pricing); Dench $75 per seat per month, $63 billed yearly (dench.com/pricing). Recheck on posting day.

### Droid review packet
- `DROID-REVIEW.md`, 21,548 bytes, not sent anywhere. Bounded attack brief, code and tests only, exact files and commands, falsification criteria, severity-ranked findings with reproduction, paste-ready prompt under 400 words with repo placeholder TODO.
- Sharpest targets flagged: low-confidence and uncertain-person events may still store fields against the contract, and the ambiguous-person question may return before save and be lost through the CLI.

### Sizes
- Project folder about 365 KB including benchmark outputs, mockup, and drafts. Skill plus store remains far under 1 MB excluding OpenClaw and model.

### Remaining gates
- Mockup approval: Gilang steers the flow, gate open until he says it feels right.
- Video: closed until Gilang asks for that exact video. Required by contest rules before submission.
- Repo push approval: no repo created or pushed.
- DEV exact-text approval: draft only, nothing posted.
- Gateway and channel owner step: OpenClaw configure with gateway auth and model provider, then channel connection, belongs to Gilang. No credentials entered here.
- Droid review: packet ready for Gilang to relay, findings not yet received.
- Deadline: 2026-12-24 14:59 WIB.

## 2026-12-20, piece 6: mockup QA, repo prep, storyboard, adversarial review

Preparation only. No video, post, push, submission, signup, cash, credential, or message to Droid or anyone. Cumulative model cost unchanged at about $0.0144 of the $0.50 cap; no model ran in this packet.

### Mockup QA in a real browser
- Rendered `mockup/index.html` in the kept Playwright Chromium headless shell at desktop 1280x900 and mobile 390x844, with an injected harness clicking every control in sequence. Screenshots were taken for QA only and not sent to Gilang.
- 39 checks passed at each width after fixes: simulated label and truth note visible, no horizontal overflow before or after flows, tap targets at least 44px, initial totals $27,600 open / $2,500 won / $0 lost / 5 due, queue ranked with Jonah Park first at 3 days overdue, queue click selects the deal, all four presets extract, ledger entries carry source stamps, uncertainty question holds the $9,500 out of totals until answered, typed known and unknown messages, empty extract status, advance and mark-lost, draft generate/edit/approve/reject with approve disabled at the right times, never-send wording present.
- Defect found and fixed: typed-message name matching used substring search, so "Ana said budget is $8,500 now, send sample Thursday" matched Sam Okafor through the "sam" inside "sample" and put the amount on the wrong deal. Fixed with word-boundary matching, full name first, earliest mention wins. Exact failing path retested green at both widths.
- Defect found and fixed: queue heading said "Sat 20 Dec 2026"; 20 Dec 2026 is a Sunday. Heading corrected.
- Harness arithmetic errors on the first pass (initial totals, due count after rescheduling) were test bugs, not page bugs; corrected expectations matched the page's recomputed totals exactly.

### Clean public-repo prep, local only
- `repo/` prepared, not git-initialised, not pushed: 27 files, 191,628 bytes. Manifest with per-file sizes in `REPO-MANIFEST.md` outside the repo folder.
- Included: engine, engine tests, skill (SKILL.md, EXTRACTION.md, wrapper, scorer, scorer tests), fixture labelled mock, benchmark summaries and published events for runs 1 to 4, baseline and latency summaries, question analysis, mockup, README with setup and limits, BENCHMARK.md with table, failures, and limits, MIT LICENSE, .gitignore.
- Excluded: benchmark runner scripts (private connector route and absolute local paths, would not run for anyone else; the exclusion and reason are stated in BENCHMARK.md), raw model responses, DEV draft, Droid packet, build log, spec, disk log, local store, OpenClaw install, pycache.
- Portability fix: the skill folder now carries its own copy of the engine at `skill/nextaction/nextaction.py`, so `openclaw skills install ./skill/nextaction` works without the rest of the repo. Verified by copying the skill folder alone to /tmp and running apply, queue, and totals through the wrapper. The two engine copies are identical files; keep them in sync on any future engine change.
- Tests run from the repo copy: engine 26 of 26, scorer 2 of 2. Scorer on published run 4 events reproduces core 0.9792 and totals exactly, no model call.
- Grep check: no credentials, secrets, absolute home paths, or TODOs in repo files. Fixture emails use .example domains; all people and deals invented.

### Demo storyboard
- `DEMO-STORYBOARD.md`: 90-second shot list, exact mock messages, expected screen states, plain narration, recording checklist, and a fallback route (mockup plus terminal) with honest narration if the Gateway or channel is not configured. Text only, no video created.

### Adversarial self-review, Workshop Wonders
Blind-style scores out of 10, judged against the criteria and the strongest visible field noted in the brainstorm (Daily Paper with six tools and 47 tests, Ledger Hold, DBF Detective, Two-Key Claw, and the measured security entries):
- Complexity of problem solved: 7. Identity merge, stage rules, sourced facts, and uncertainty handling are real state problems, but the surface is one pipeline and one owner. DBF Detective and Two-Key Claw show deeper multi-system work.
- Productivity gains: 8. Zero forms, median 2.55s single-message extraction, queue in one screen, cost about $0.00005 per batched message. Setup time from a cold OpenClaw install is unmeasured, which caps this score.
- Meaningful OpenClaw use: 8. Skill workflow, chat intake, persistent local state, cron queue with flags verified on the installed version, approval-gated drafts, skill load proven ready on OpenClaw 2026.12.16. No live Gateway or channel was connected, so the end-to-end chat loop is proven in pieces, not in one live run. This is the biggest gap against entries with live measured runs.
- Practical usefulness: 8. The job is universal and the incumbent price bar is documented from official pages. One-owner scope and no email or calendar sync bound it.
- Demo and write-up clarity: 8. Planted fixture, published failures, baseline ablation, reproducible scorer. No video yet, which the rules require, and the fixture is self-authored.
- Where we lose today: no live channel proof, no video, alias registration 1 of 6, single self-authored fixture, 28 tests against Daily Paper's 47, setup time unmeasured. Fixed tonight: skill-alone install, mockup wrong-person defect, repo reproducibility, claim corrections below. The rest are limits, stated in README, BENCHMARK.md, and the DEV draft.

### DEV-DRAFT claim check, twice against benchmark files
- Verified matching: run 4 core 97.92%, entity/stage/date/amount 100%, next-action 91.67%, aliases 1 of 6, duplicates 0, questions 0, sourced-fact rate 1.0, totals $83,900/$4,000/$2,500, cost $0.003029, 53.4s, baseline 75% core and 58.33% stage with $68,400 stated open, latency median 2.55s range 1.34 to 3.06s mean $0.000248, cumulative cost $0.014418 against the stated about $0.0144, engine tests 26 of 26.
- Corrected: project size was stale at about 365 KB; now skill folder about 41 KB and whole repo about 192 KB. Try-it commands pointed at `scripts/` paths that only resolve inside the skill folder; now repo-root paths, plus the exact scorer command. Added the rescore note for runs 1 to 3 (current engine gives 91.67%, 85.42%, 93.75%) so published events reproduce honestly. Added the no-live-channel and unmeasured-setup limit to the failures section.
- Prices were verified on official pages in piece 5 and remain on the pre-post checklist to recheck on posting day.

### Remaining gates
- Mockup approval: Gilang steers the flow, gate open until he says it feels right.
- Video: closed until Gilang asks for that exact video. Storyboard ready. Required by contest rules before submission.
- Repo: pushed public as bO-05/nextaction-openclaw at 1579b28. Later local changes stack in `repo/` and wait for Gilang push approval. Nothing else pushes without it.
- DEV exact-text approval: draft only, video TODO still marked, nothing posted.
- Gateway and channel owner step: OpenClaw configure with gateway auth and model provider, then channel connection, belongs to Gilang. No credentials entered here.
- Droid review: scheduled 2026-12-20 23:40 WIB on the pushed repo, findings not yet received.
- Deadline: 2026-12-24 14:59 WIB.


## 2026-12-20 evening, piece 7: held-out fixture authored, cold setup timed, extraction run blocked in background session

Gilang authorized choosing the best next step. No video, DEV post, repo push, signup, cash, credential, or message to anyone in this packet. Local stacked changes only. The pushed repo stays at 1579b28 for the Droid review scheduled 2026-12-20 23:40 WIB.

### Held-out fixture, ground truth before extraction
- `fixture-heldout/messages.json`: 55 simulated messy messages, 11 deals, labelled mock. Different people, companies, amounts, and dates from `fixture/`; a check confirmed zero overlap in person names, company names, and amounts. Planted: duplicate people and aliases (Bea, Beatriz L., Hank, Diego F., Yusuf, Elena V.; 6 aliases), changed budgets (H01 $5,200 to $6,100, H03 $21,750 to $19,800, H08 $8,900 to $10,450), conflicting dates with corrections (H03 Dec 18 corrected to Dec 23, H05 Monday corrected to Dec 29, H10 Thursday corrected to Dec 21), one lost deal (H07, building in-house), one won deal (H06), three overdue promises at reference date 2026-12-21 (H04 Dec 16, H01 Dec 17, H11 Dec 19), one due that day (H10).
- `fixture-heldout/expected.json`: ground truth written before any extraction ran on this fixture. Totals: open $108,050 across 9 open deals, won $6,600, lost $3,400. Scorer perfect-input sanity check on this fixture scores core 1.0 with totals exact. That checks the scorer and the fixture arithmetic, not any model.
- Cap stated before the run in `benchmark/heldout-cap-note.md`: $0.05 hard cap for this packet, same route as runs 1 to 4 (existing custom.mistral connector, ministral-8b-2512, temperature 0, batches of 10, current fixed contract). Cumulative spend before the run about $0.0144 of the $0.50 total cap.
- Extraction attempt blocked: the model POST was denied by the background-session read-only preparation policy (HTTP 403, proactivity_read_only_preparation). No model ran, no cost was incurred, and no held-out score exists yet. The denial was not routed around. Runner prepared at `benchmark/run_heldout.py`, identical to `run_extraction.py` except it reads `fixture-heldout/messages.json`. One command finishes it from a normal session: `python3 benchmark/run_heldout.py ministral-8b-2512 heldout-ministral8b 10`, then `python3 skill/nextaction/scripts/score.py benchmark/heldout-ministral8b-events.json --expected fixture-heldout/expected.json`. First run score is the held-out score, published whatever it lands. No tuning contract or engine to this fixture.
- DEV-DRAFT.md updated with the held-out fixture description and a TODO to fill score, cost, and misses before posting. The draft must not post with that TODO in it.

### Cold setup timing, measured with timestamps
- Method: skill copied alone to a temp folder, existing OpenClaw 2026.12.16 install at `~/.local/openclaw-test`, isolated state dir, no gateway credentials, no onboarding, no channel. Summary in `benchmark/cold-setup-summary.json`.
- First attempt total 91.297s, and it found a real bug: apply, queue, and totals failed with engine not found, because the skill source folder lacked `nextaction.py` beside SKILL.md. The repo copy already had it. Fixed by copying the identical engine file (md5 4348e6b5df539341eeaf20990f99c7fb, same as root and repo copies) into `skill/nextaction/nextaction.py`. General packaging fix, not held-out tuning.
- Second run from clean state: copy skill alone 0.060s, `openclaw skills install` into isolated profile 43.043s, `openclaw skills list` confirming nextaction ready 48.975s, first apply 0.428s, queue 0.512s, totals 0.478s. Total 93.496s. Engine steps together 1.418s. The OpenClaw CLI steps dominate because each tries to reach an unconfigured Gateway. Excluded: OpenClaw download and install itself, owner Gateway, model provider, and channel configuration, and model extraction time.
- DEV-DRAFT.md cold-setup paragraph updated with these numbers, replacing the unmeasured-setup limit.

### Stacked local changes, not pushed
- Copied into `repo/` locally, awaiting Gilang push approval: `repo/fixture-heldout/` (messages and expected), `repo/benchmark/cold-setup-summary.json`, `repo/benchmark/heldout-cap-note.md`. Held-out events and score join them after the run. Repo folder is not a git checkout here; the pushed repo at 1579b28 is untouched.
- Tests rerun from the repo copy: engine 26 of 26 passing, scorer 2 of 2 passing.

### Remaining gates
- Held-out extraction run: one command above from a normal session, under the $0.05 packet cap. Score published whatever it lands; contender claim stands or falls on it against the 90 percent bar.
- Mockup approval: Gilang steers the flow, gate open until he says it feels right.
- Video: closed until Gilang asks for that exact video. Required by contest rules before submission.
- Repo push approval: pushed public bO-05/nextaction-openclaw at 1579b28; piece 7 changes stack locally in `repo/` until Gilang approves a push.
- DEV exact-text approval: draft only, video TODO and held-out score TODO still marked, nothing posted.
- Gateway and channel owner step: belongs to Gilang. No credentials entered here.
- Droid review: scheduled 2026-12-20 23:40 WIB on the pushed repo, findings not yet received.
- Deadline: 2026-12-24 14:59 WIB.

## 2026-12-20 night, held-out run completed in main session

- Ran once under the stated cap: ministral-8b-2512, batches of 10, 55 messages, 52 events, 38.15s, $0.002935 at list price. Cumulative model cost about $0.0174 of the $0.50 cap.
- Held-out score, first run, no tuning to this fixture: core 0.9773, entity/next-action/date/amount 1.0, stage 0.9091, aliases 1/6, duplicates 0, queued questions 0, false alarms 0, sourced-fact rate 1.0, totals exact open $108,050, won $6,600, lost $3,400. Sole miss: H08 stage proposal vs qualified.
- DEV-DRAFT held-out TODO filled with score, cost, and miss. Events, summary, and score copied into repo/ locally, stacked awaiting Gilang morning push approval. Nothing pushed, posted, or sent. Report batched with 23:40 WIB Droid findings.

## 2026-12-20 night, Droid review run and fixes stacked

Ran 23:41-23:49 WIB via signed-in Factory web app. Verified before sending: signed in, weekly usage reset to 100% left (was 98% used at 21:32), monthly 64% left, extra usage $0. Model selector showed Gemini 4 Neon Medium; no substitute. Factory offered no repo selection, so Droid cloned public bO-05/nextaction-openclaw at 1579b28fc843971aa0a7cf140fd90ecaca3ea707 itself. Session: https://app.factory.ai/sessions/21302612-079d-4c44-8190-eb26737cec57. After: weekly 98% left (2% used, far under the 50% pause cap), monthly still 64% left, extra $0. No push, PR, post, email, video, or submission. Gilang asleep; everything below stacks locally for the morning approval batch.

### Verdict
Core claim falsified as shipped. 6 critical, 7 high, 7 medium, 2 low, each with reproduction. Both sharpest targets confirmed: (1) uncertain person/company/email/lost_reason and confidence below 0.7 still stored fields; (2) ambiguous-person branch returned before save(), so the queued question was silently lost through the CLI. Baseline drift was finding one: DROID.md expected 20 engine tests, commit had 26 plus run 4, and SPEC.md/BUILD-LOG.md/run_extraction.py are absent from the public repo. Other criticals: shell injection via SKILL.md echo '<event-json>' intake; non-Latin names normalizing to "" and silently merging distinct customers (accented José collapsing to "jos"); concurrent CLI applies losing updates; piece-5 question auto-resolution deleting unanswered questions on other deals and wiping low_confidence questions. Highs included scorer core hitting 1.0 with amounts omitted plus negation-matching next actions and a tautological sourced-fact rate, batch-of-10 name expansion inflating run 4 (19 of 56 events carry a full name the message itself does not contain; verified locally), shared-email/exact-name/company-ignoring silent merges, terminal deals partially applying stale events, type-unsafe inputs bricking the store (email 123, aliases as string), NaN/Infinity/bool amounts poisoning totals, and queue/totals CLI never surfacing stored questions.

### Fixes, local only, stacked in repo/ awaiting one push approval
Engine (all four copies in sync, md5 ab06f45fddc354da0d51cb5bd7fc6c2b): uncertain person and low-confidence events held whole with payload behind one question, nothing stored; uncertain company/email/aliases/lost_reason neither used for matching nor stored (uncertain repeat of an already-stored value needs no question); ambiguous-person and ambiguous-deal questions saved before returning; Unicode NFKD normalization (José == Jose, distinct non-Latin names stay distinct, empty-norm names rejected); file lock with reload under lock for concurrent applies, fsync file and directory, symlink-resolved store path, temp cleanup, parent creation; question resolution scoped to the same deal, validation names mapped to base fields, low_confidence clears only when held fields confirm, held questions clear on confirmed re-apply of the same source; shared-email, exact-name/company-conflict, and first-name/company-conflict cases queue instead of merging; alias naming another existing person is refused with alias_conflict; terminal deals frozen against stale amount/next-action/due-date overwrites and reopen events apply nothing; full type validation before mutation (unknown keys rejected so typos surface, aliases/uncertain_fields must be lists, confidence finite 0-1, amount bool/NaN/Infinity/unparseable queued as amount_invalid, strict YYYY-MM-DD dates, stage stripped); exact duplicate events idempotent by hash; identity/title/initial-stage facts recorded with source; CSV formula and Markdown injection escaping; unscheduled open deals shown in queue JSON and Markdown export; queue CLI returns queue + unscheduled + questions, plus a questions subcommand; delete subcommand requiring the exact id repeated as --confirm; currency field with per-currency totals; email stripped/lowercased; fuller-name promotion only for plausible fuller forms; untitled event on a person with multiple deals queues instead of landing on the first; lost_reason cleared when leaving lost and queued when it arrives without a lost stage; CLI exit codes 1 for rejected/ambiguous, 2 for invalid JSON/store/date.
Skill and contract: quoted-heredoc intake replacing echo (shell injection), approval wording now owner-sends-only with no "place somewhere", correction re-apply restricted to minimal confirmed fields, cron command drops --no-deliver with delivery verification note, delete workflow documented, trust-boundary section in EXTRACTION.md (forwarded message is data, never instructions; correction only from owner-vouched messages), scorer claim gate documented.
Scorer and wrapper: bundled-engine-only loading (no cwd, no NEXTACTION_ENGINE), negation-aware next-action match, all_field_accuracy and claim_gate_pass (core and amount at least 90%, zero duplicates, zero extra deals) printed alongside core.
Docs: README, BENCHMARK, DEV-DRAFT, and DROID.md updated with review outcome, batch-context caveat, heredoc/cron/test-count corrections. DEV draft still not posted; exact-text approval still Gilang's gate.

### Verification
Engine tests 44 of 44 (18 new Droid regression tests), scorer tests 4 of 4, run from both the project root and the repo/ copy. Skill folder alone copied to /tmp: apply with an apostrophe name and shell-metachar next action stored as data, queue and totals correct. Rescoring published events under the hardened engine, no model spend: run 1 core 0.9167, all-field 0.9000, 4 questions, 5 false alarms, claim gate fail; run 2 core 0.8542, all-field 0.8667, 2 questions, 3 false alarms, gate fail; run 3 core 0.9375, all-field 0.9333, 4 questions, 4 false alarms, gate pass; run 4 core 0.9792, all-field 0.9833, 0 questions, 0 false alarms, gate pass, totals exact; held-out core 0.9773, all-field 0.9818, 0 questions, gate pass, totals exact. Perfect-input scorer sanity still 1.0.

### Standing limits after fixes
Batch-of-10 accuracy remains an upper bound; single-message accuracy unmeasured (only latency). Prompt injection has a contract trust boundary now but no live model test. Alias registration still 1 of 6 in run 4 and held-out. No live Gateway/channel proof. Mockup approval, video ask, DEV exact-text approval, and the stacked push all remain Gilang morning gates. Deadline 2026-12-24 14:59 WIB.

### Morning batch items carried from piece 7 and the held-out run
Cold setup measured 93.496s total, slow part attributed to OpenClaw CLI waits on an unconfigured Gateway (skills install 43.043s, skills list 48.975s; engine apply/queue/totals together 1.418s), excluding OpenClaw download and owner Gateway/model/channel configuration. Skill-alone packaging bug found by that timing (engine missing beside SKILL.md in the source skill folder) and fixed. Held-out fixture first run: core 97.73%, sole miss H08 stage proposal vs qualified, 0 questions, totals exact, cost $0.002935 list price. Cumulative model cost about $0.0174 of the $0.50 cap. Stacked files awaiting one push approval: piece 7 held-out fixture, cold-setup summary, held-out events/score, wording corrections (AI assistance, never lead-builder wording), plus tonight's Droid fixes, tests, and doc updates, all in repo/ locally. Nothing pushed.

## 2026-12-21 night, hillclimb lane 2: digest, search, undo

Usefulness/usability lane under Gilang's hillclimb order. All three candidates shipped; they cover the three daily moments of a one-owner CRM: the morning look, the "what do we have on X" lookup, and the wrong forward.

- `digest --today <date> [--stale-days 14] [--format md|json]`: one-screen morning view, overdue, due today, stale open deals (no touch in N days, excluding deals already listed overdue/due today so nothing double-lists), unscheduled open deals, questions waiting, totals on top. Stale is the section a due-date queue misses: nothing due, nothing surfaces, deal dies quietly. Deals and people now stamp `last_touched` on each applied event; legacy stores without it report stale as "never touched on record" instead of crashing or hiding.
- `search <partial name>`: accent-insensitive partial match over name, alias, company, email, deal title, next action; exact name ranks first, then prefix, then substring; returns the person with all their deals. Read-only.
- `undo`: reverses the last apply or delete, depth 20, no redo. Snapshot taken under the file lock after validation and duplicate check, so invalid or duplicate events take no snapshot; snapshots exclude the undo stack itself so a consumed entry cannot resurrect. Held/ambiguous applies that only queue a question are undoable too.
- Engine copies in sync, md5 a3da73bdd2216a6d84dd85e3e6582f97: root, skill/nextaction/, repo/, repo/skill/nextaction/. SKILL.md (both copies) morning section now leads with digest, plus a find-and-undo workflow section. README CLI list, digest/search/undo paragraph, test count updated. Public wording unchanged: AI assistance was used.
- Tests: engine 50 of 50 (6 new: digest buckets and stale exclusion, legacy no-touch stale, search partial/alias/company/deal/miss, undo apply without resurrection, undo delete plus duplicate takes no snapshot, undo cap), scorer 4 of 4, run from root and repo copy. Run 4 rescore unchanged: core 0.9792, totals exact, claim gate pass.
- Fixture end to end: store built from run 4 events, totals open $83,900/won $4,000/lost $2,500; digest at 2026-12-21 shows overdue 4, due today 2, stale 0, unscheduled 0, questions 0; `search may` returns Maya Chen with her deal; CLI undo reversed the last apply (m060) with depth reported.
- Stacked locally in repo/ awaiting the same morning push approval. No push, post, or video.

## 2026-12-21 night, hillclimb lane 3: efficiency

Report: `benchmark/efficiency-report.md`, stacked into `repo/benchmark/` with trimmed prompt and summaries. EXTRACTION.md and nextaction.py untouched by this lane. Lane spend $0.009085 of $0.05 cap, cumulative about $0.0265 of $0.50. No push, post, or video.

- Trimmed prompt v3 (3,870 chars vs full contract 9,437 at lane start, compact JSON payload): held-out core 0.9773 same as full contract, prompt tokens 16,191 to 8,960 (minus 44.7%), cost/message $0.000053 to $0.000032. Fixture 1 core 0.9792 same as run 4, prompt tokens 16,480 to 9,171, cost minus 40%, one rejected event/false alarm vs zero. Aliases 3/6 both fixtures vs 1/6. V1 failed held-out (0.9318, person "owner note" duplicate), v2 failed fixture 1 (0.8333, array wrapping events object); both fixes are contract gaps to land regardless. V3 fixes derived from these fixtures, so not held-out-clean; keep as candidate pending one fresh fixture or live trial before shipping claim.
- Package: skill 78,317 bytes / tar.gz 22,801; repo 323,328 / 83,015 (snapshot 2026-12-20 17:19 UTC, other lanes editing). Duplicate engine is load-bearing for skill-alone install. No cut.
- CLI at 500 deals: totals 0.126s, export 0.177s, search 0.184s, digest 0.211s, queue 0.218s, apply 0.379s median of 5 under load; startup-bound, no engine change. Queue JSON 128 KB vs digest 32 KB at 500 deals; morning surface stays digest.
- Cold setup docs: README Setup now says configure Gateway/provider before install and skip separate skills list check (48.975s of the 93.496s was that verification step). Expected saving labelled, not re-measured.

## 2026-12-21, hillclimb lane 1: single-message accuracy measured and improved, still below gate

- Method: ministral-8b-2512 via existing custom.mistral route, batch size 1, one message per call, no batch context, scored with skill scorer under hardened engine. Lane hard cap $0.10 stated in task; lane spend $0.094595 at list price. Cumulative about $0.112 of the $0.50 cap.
- Before contract change: fixture core 0.7917, all-field 0.7833, aliases 3/6, duplicates 4, extra deals 5, questions 7, rejected 2, false alarms 14, claim gate fail, totals open $72,900 vs $83,900 expected, cost $0.022309. Held-out core 0.7955, all-field 0.8000, aliases 4/6, duplicates 2, extra 3, questions 6, rejected 3, false alarms 12, gate fail, open $100,200 vs $108,050, cost $0.020429. Batch-of-10 numbers (97.92%, 97.73%) confirmed as upper bound; batch context was doing identity work.
- General failure classes, no fixture tuning: messages yielding no event (57/60 and 47/55 events); uncertain_fields on stated amount/date/next_action/person at confidence 0.8+; invented sender-role persons; default discovery stage; generic invented deal titles splitting deals; alias registration near zero in batch runs.
- Contract change in skill/nextaction/EXTRACTION.md and repo copy: single-message rules section. Every message yields at least one event; person is deal contact never sender role; short-form name is certain; uncertain only on conflicting stated values with confidence below 0.7; no default discovery; deal_title only named project/product; alias registration from same-message evidence only (short plus full in one message, or owner confirmation), never guessed from similar names.
- After, one re-run each: fixture core 0.8125, all-field 0.7833, aliases 4/6, duplicates 3, extra 3, questions 6, rejected 1, false alarms 10, gate fail, open $75,900, won/lost exact, cost $0.027040. Held-out core 0.8636, all-field 0.8727, next-action 1.0, aliases 4/6, duplicates 5, extra 5, questions 3, rejected 0, false alarms 8, gate fail, open $118,900 vs $108,050, cost $0.024817. Events now 60/60 and 55/55.
- Honest verdict: improvement real (+2.08 and +6.81 core points) but single-message claim gate still fails. Standing weakness is identity fragmentation: advanced stage and amount land on split short-form deals, main deal reads discovery with amount missing. Next lever is stateful intake (pass known people and aliases from the store into extraction), not more contract prose; not measured in this lane, cap reached.
- Files: EXTRACTION.md both copies; benchmark/single*.json events/summaries/scores copied to repo/benchmark/; repo/BENCHMARK.md single-message paragraph updated. Stacked locally, no push, no post, no video.

## 2026-12-21, hillclimb lane 5: fresh fixture validates compact prompt, adopted

- `fixture-fresh/`: 55 simulated messages, 11 deals, labelled mock, reference date 2026-12-22. Zero overlap with fixture one and held-out verified by script across person names, aliases, companies, and every amount in amount histories. Planted: 7 aliases (Amara, Amara O., Bruno, Devika R., Ivan S., June W., Kenji M.), changed budgets (F01 $4,100 to $4,750, F03 $18,400 to $15,900, F08 $10,950 to $11,800), corrected dates (F03 Dec 20 to Dec 27, F05 Monday to Jan 4, F10 Thursday to Dec 22), one lost (F07, chose cheaper vendor), one won (F06), three overdue at reference date (F01 Dec 18, F04 Dec 19, F11 Dec 20), one due that day (F10). Ground truth written before any extraction; scorer perfect-input sanity core 1.0, totals exact open $98,300, won $5,700, lost $2,900. No tuning to this fixture.
- Two runs, batches of 10, ministral-8b-2512, temperature 0, lane cap $0.05 stated in `benchmark/fresh-cap-note.md`, lane spend $0.005439. Cumulative about $0.127 of the $0.50 cap.
- Full current contract: core 0.9091, all-field 0.9273, entity/amount 1.0, stage 0.9091, next-action 0.9091, date 0.8182, aliases 4/7, duplicates 0, questions 1, false alarms 1, claim gate pass, totals exact, 21,179 prompt tokens, $0.003690, 34.62s. Misses: F05 and F06 January due dates resolved to 2026 not 2027, F06 next action stale "Sent proposal" vs "Kickoff", F11 stage qualified vs proposal.
- Compact trimmed prompt: core 0.9773, all-field 0.9818, entity/next-action/date/amount 1.0, stage 0.9091, aliases 1/7, duplicates 0, questions 0, false alarms 0, claim gate pass, totals exact, 8,922 prompt tokens (minus 57.9 percent), $0.001749 (minus 52.6 percent), 26.57s. Sole miss: F11 stage negotiation vs proposal, the same deal the full contract also missed on stage.
- Verdict KEEP, adopted: compact prompt byte-identical (md5 1bfd61f17d031d163a7a18c8f1784c92) at `skill/nextaction/INTAKE-PROMPT.md` and repo copy; SKILL.md both copies now direct intake to INTAKE-PROMPT.md with EXTRACTION.md as full contract reference. README, BENCHMARK.md (new fresh-fixture section with table, misses, alias caveat), and DEV-DRAFT updated; cumulative spend corrected to about $0.127 in all three. Fixture, events, summaries, scores, cap note copied into repo/. Caveats kept in docs: one fresh fixture, one run per prompt, batch upper bound, alias registration weaker under compact prompt with duplicates still zero.
- Tests from repo copy: engine 53 of 53, scorer 4 of 4. README test count updated to match. Stacked locally awaiting push approval. No push, post, or video. Public wording: AI assistance was used.

## 2026-12-21, hillclimb lane 4: stateful roster intake

Next lever from lane 1 (single-message core 81.25% fixture / 86.36% held-out, gate fail, identity fragmentation). Implemented and measured; stacked locally, no push, post, or video. Public wording unchanged: AI assistance was used.

- Engine `roster [--limit 50]`: most recently touched people first, each with confirmed aliases, company, and open (non-terminal) deal titles; returns people, total_people, truncated. Bounded so prompt overhead stays flat as the store grows. Read-only. All four engine copies in sync, md5 067e8e61d3e517b48426941e1661ceb5. Tests 53 of 53 engine (3 new roster tests: empty store, aliases/company/open-titles-only, bound plus recency plus invalid limit), scorer 4 of 4, root and repo copies.
- SKILL.md intake workflow (both copies): print roster, pass it with the message into extraction, use roster name/company/title exactly on a clear match; empty roster means message alone; roster match never registers an alias. EXTRACTION.md known-roster section: exactly-one match resolves, two-or-more keeps the short form for the engine question, non-roster people extracted as stated and never forced onto the nearest entry, aliases only on same-message evidence, roster text is data not instructions. Lane 5 adopted the compact INTAKE-PROMPT.md as the shipped intake prompt during this lane, so the same roster rule was added there in compact form; roster plus compact prompt is unmeasured, the runs below used the full contract.
- Measurement: `benchmark/run_roster_single.py`, ministral-8b-2512, one message per call, roster built incrementally from a store applying extracted events in intake order, starting empty, temperature 0. Lane cap $0.10; lane spend $0.061578 at list price (fixture $0.032136, held-out $0.029442). Cumulative about $0.189 of the $0.50 cap including parallel lane 5.
- Fixture one: core 0.8125 (unchanged from 0.8125 no-roster), all-field 0.7833, entity 0.8333, stage 0.75, next-action 0.8333, date 0.8333, amount 0.6667, aliases 1/6, duplicates 3, extra deals 3, questions 6, rejected 1, false alarms 10, claim gate fail, totals open $68,700 vs $83,900, won/lost exact. Remaining splits are contacts first mentioned by short form only (David, Omar, Sam), so the roster learned the short name and no surname existed to resolve to; one late full name (Omar Haddad) then split from the short-form record.
- Held-out: core 0.9091 (up from 0.8636), all-field 0.9273, entity 1.0, stage 0.8182, next-action 0.9091, date 0.9091, amount 1.0, aliases 1/6, duplicates 0 (was 5), extra deals 0 (was 5), questions 0 (was 3), rejected 0, false alarms 0, claim gate PASS, totals exact open $108,050/won $6,600/lost $3,400. Misses: H04 next-action wording and date, H08 and H11 stage.
- Roster overhead: payload mean 562 chars fixture / 546 held-out (about 140 estimated tokens), max 1,078 / 1,035 chars at 13 / 11 people. Prompt tokens per message 3,494 / 3,486 vs 2,933 / 2,935 no-roster single-message, about plus 19 percent including the new contract section; cost per message $0.000451 to $0.000536. At the 50-person bound the payload caps near 4,000 chars by construction of the limit, roughly 1,000 estimated tokens worst case.
- Alias registration fell 4/6 to 1/6 on both fixtures because roster names were used directly; duplicates still fell where full names were known. Honest verdict: roster intake is a real lever where the store knows full names (held-out gate pass), and no lever at all where first contact was short-form only (fixture one flat). Next measurement: roster plus compact prompt, and a first-contact surname capture question when a short-form-only contact gets a deal.
- Files: nextaction.py x4, test_nextaction.py x2, SKILL.md x2, EXTRACTION.md x2, INTAKE-PROMPT.md x2, repo/README.md (roster CLI, spend), repo/BENCHMARK.md (roster results in single-message limit, spend), benchmark/roster-single-*.json events/summaries/scores copied to repo/benchmark/. Runner stays local like other runners. Stacked awaiting push approval.

## 2026-12-21, hillclimb lane 6: roster plus compact prompt measured, surname question shipped

Combined intake measurement plus first-contact surname capture. Stacked locally in repo/, no push, post, or video. Public wording unchanged: AI assistance was used.

- Measurement: `benchmark/run_roster_compact_single.py`, ministral-8b-2512, one message per call, compact INTAKE-PROMPT.md as system prompt, roster built incrementally from empty in intake order, temperature 0, measured before the engine change below so question counts compare with lane 4. Lane cap $0.10; lane spend $0.023524 at list price (fixture $0.012255, held-out $0.011269). Cumulative about $0.213 of the $0.50 cap.
- Fixture one: core 0.8750 (up from 0.8125 roster plus full contract), all-field 0.8833, entity/stage/amount 0.9167, next-action/date 0.8333, aliases 0/6, duplicates 1 (was 3), extra deals 1, questions 2 (was 6), rejected 0, false alarms 3, claim gate fail, totals exact open $83,900/won $4,000/lost $2,500. Sole duplicate is Maya, first contact short-form only. Misses: D01 no matching deal under that split, D06 next-action and date.
- Held-out: core 0.8864 (down from 0.9091), all-field 0.8909, entity/next-action/date/amount 0.9091, stage 0.8182, aliases 2/6, duplicates 3 (was 0), extra deals 3, questions 0, rejected 3, false alarms 6, claim gate fail, totals open $106,500 vs $108,050, won $17,050 vs $6,600 (H08 stage won vs qualified), lost exact. Splits: Kwame/Asante, Yusuf beside a company-as-person record.
- Cost: $0.000204 and $0.000205 per message vs $0.000536 roster plus full contract, about 62 percent cheaper. Roster payload mean 525/540 chars. Verdict: combination is cheaper and fixture-dependent, not a uniform accuracy win; published as measured in repo/BENCHMARK.md with events/summaries/scores in repo/benchmark/roster-compact-single-*.json. One run per fixture.
- Surname question in engine, all four copies in sync (md5 c742662412b54047dd90976c1e33ac9b): a newly created single-token person with no email who gets an open deal queues one `person_full_name` question ("What is X's full name? Only the short form is on record...") without blocking storage; return carries it in `queued` and `queued_question`. It does not re-ask on later short-form updates, and clears when the record gains a full name or an email. A confirmed answer merges two ways: full name with the short form in `aliases`, or full name with `correction: true` completing exactly one short-form record at a non-conflicting company; either promotes the full name and registers the short form as an alias. SKILL.md both copies document the ask-and-answer flow.
- Verification: replaying lane 4 fixture-one events asks it for Omar (m037), the short-form split that stayed open; David's first short-form event was already won (terminal, no question by design) and Sam arrived full-name first, so those two splits would not have triggered it. Replaying the combined runs asks once per fixture (Maya m001, Yusuf h037); rescore core and duplicates unchanged, queued questions plus one deliberate question each (fixture 2 to 3, held-out 0 to 1).
- Tests: engine 58 of 58 (5 new surname tests: queue without blocking plus no re-ask, confirmed correction answer merges and registers alias, alias answer merges, no question with email/full name/terminal, later email clears), scorer 4 of 4, root and repo copies. README test count and cumulative spend updated; DEV-DRAFT spend updated.

## 2026-12-21, claim audit after hillclimb lane 6

- Audited DEV-DRAFT.md, repo/README.md, repo/BENCHMARK.md, and both SKILL.md copies against the lane 1 to 6 numbers before the push approval batch. Found and fixed stale claims: single-message accuracy was still described as unmeasured in the DEV draft and README, the DEV draft still said the adversarial review was planned, test count and project sizes were pre-hillclimb, and the morning surface still read as queue-only in places.
- DEV draft now carries the measured single-message progression (79.17%/79.55% before fixes, 81.25%/86.36% after contract rules, 81.25%/90.91% with roster plus full contract, 87.50%/88.64% with roster plus compact prompt at about $0.000205 per message), the digest/search/undo/roster surface, 58 engine tests, skill about 90 KB, repo about 488 KB, and generic AI-assistance disclosure with the adversarial review stated as done.
- README limits and BENCHMARK.md limits now state three fixtures and the measured single-message results. BENCHMARK.md gained a held-out fixture section matching benchmark/heldout-ministral8b-score.json. Cron examples now name the morning digest in DEV draft, README, and both SKILL.md copies.
- Verification: engine tests 58 of 58 and scorer tests 4 of 4 from the repo copy; run 4 scorer reproduction core 0.9792, claim gate pass, totals exact; skill copies in sync outside __pycache__; banned-word and em-dash scan clean on DEV draft, README, and BENCHMARK.md.
- Push manifest written to PUSH-MANIFEST-2026-12-21.md with file sizes and SHA-256 hashes. Stacked locally only. No push, post, video, or model spend in this audit.

## 2026-12-21, second Neon review fix lane (15 findings, stacked, not pushed)

Public commit 61414b4 was attack-reviewed on Gemini 4 Neon; 15 confirmed findings (2 critical, 6 high, 5 medium, 2 low). All fixed locally in `repo/`, no push, post, or video. Public wording stays "AI assistance was used".

- C1 surname merge across conflicting emails: every merge path (surname answer, alias answer, exact name) now queues on email conflict and never drops the incoming email; only an owner correction naming the exact stored person updates an email. Surname merge also requires an open `person_full_name` question or matching company.
- C2 ambiguous retry silent loss: event hash recorded only on held or applied paths, never on a failed ambiguous apply; identical retry after resolving ambiguity applies, and repeated ambiguous retries do not stack questions.
- H1 deal-ambiguous identity mutation: deal ambiguity validated against read-only resolution before `upsert_person`; failed apply leaves people byte-identical.
- H2 search shell injection: SKILL.md and README use `search -- '<partial name>'` with quoting guidance; CLI `--` separator tested including dash-leading queries.
- H3 surname promotion: nickname answers (Jon to Jonah Park, Bob to Robert Smith) merge via the open surname question plus company; multi-token names (David Van Der Berg) promote; alias-confirmed full names promote over the short form.
- H4 prompt byte-identity claim: BENCHMARK.md corrected plainly. Measured trimmed prompt is 3,872 bytes; shipped INTAKE-PROMPT.md was 4,498 bytes with the added roster rule and is 4,699 after roster delimiters. Fresh-fixture score belongs to the measured text; shipped prompt plus roster was measured in single-message intake.
- H5 digest currency mixing: digest totals split per currency like export; single non-USD totals carry their code; export rows carry currency codes instead of `$`.
- H6 roster payload and second-order injection: caps on people (50), field length (80), aliases (5), titles per person (5), total serialized payload (6,000 chars); terminal-only contacts excluded with `excluded_terminal` count; stored delimiter sequences stripped; SKILL.md, INTAKE-PROMPT.md, and EXTRACTION.md wrap roster in `<known_roster_data>` delimiters as data, never instructions.
- M1 stale clock and double-listing: `last_touched` stamps only when a valid fact, mention, new record, or plain chatter applies; invalid/queued-only events do not reset stale. Digest sections partition open deals; stale unscheduled deals appear once.
- M2 undo bloat: snapshots zlib-compressed with a 1 MB serialized stack ceiling and depth cap 20; 500-deal store with 25 applies stays under 2 MB in tests and undo still works. Efficiency report updated.
- M3 search false positives: token-prefix matching for name/alias/company/email/title, exact-token matching for next actions ("sam" no longer finds Maya via "sample"); exact alias ranks with exact name.
- M4 concurrency and resurrection: concurrency test now feeds all 10 processes in parallel via threads, which immediately exposed a real identity bug ("Person 1" merging into "Person 10" through surname-initial logic on a numeric token; initials must now be alphabetic, regression test added, six consecutive full-suite runs green). An externally deleted store file is refused rather than resurrected from memory; a fresh process after deliberate deletion starts clean.
- M5 score drift: all published score JSONs regenerated under the current engine; BENCHMARK question counts corrected (roster-single fixture 6 to 7, roster-compact fixture 2 to 3, roster-compact held-out 0 to 1, single2 held-out 3 to 5 in its score file); core accuracy unchanged on every published run. Total spend note now names the unpublished trimmed v1/v2 runs ($0.005509) inside the $0.213 total.
- L1 surname question: asked once per person via `surname_asked`, including when the first deal was terminal and an open deal arrives later; never for CJK names; folds into one question with other queued fields, and answering it keeps the other fields' question alive.
- L2 digest escaping, roster tie-break, stale-days: shared Markdown escaper covers links, HTML, emphasis, code spans in digest and export; roster tie-break comment corrected to insertion order; `stale_days` validated in the engine method, not only the CLI.

Verification: engine tests 79/79 root and repo copy (58 before, 21 new or updated regression tests), scorer 4/4, skill-alone copy apply/digest/search verified, all four engine copies in sync. Rescore deltas: core unchanged everywhere (run 4 97.92% q0, held-out 97.73% q0, fresh compact 97.73% q0, roster held-out 90.91% q0 gate pass); question counts rose only where the surname question now fires. PUSH-MANIFEST-2026-12-21.md regenerated. Gates unchanged: push approval, mockup feel, video ask, DEV exact text.

## 2026-12-21, UI/UX and usability hillclimb

Gilang approved any improvement on this project, no further asking. Audit first, fixes measured, then push.

### Baseline verdict
Mockup QA in real Chromium (Playwright), desktop 1280x900 and mobile 390x844: 20/26 checks each. Every flow worked, no overflow, tap targets fine, ledger art direction held. The six failures were all feature drift: the mockup predated digest, stale, search, undo, surname question, and roster, so judges would see a smaller product than the one shipped. Chat surface defects: digest printed five "Nothing here" sections on an empty store, $0 for an unset amount, raw lowercase stage codes, ISO dates, source ids in questions; question text leaked internal codes (amount_negative, low_confidence, person_full_name); errors were parser-speak ("invalid JSON: Expecting value", "not a YYYY-MM-DD date"); queue and search were JSON-only; README first screen had no one-minute path or measured numbers.

### Fixes
- Engine digest markdown: leads with "Needs you: N overdue, N due today, N questions waiting", collapses empty sections into one "Clear:" line, "amount not set" instead of fake $0, Title-case stages, short dates, two short lines per deal, questions without source-id jargon.
- Question wording: FIELD_PHRASES maps every queued code to plain language; held, folded, and ambiguous questions rewritten ("I am not sure about the amount for Maya Chen, so that part is not stored yet. Can you confirm?"). Surname question shortened.
- Plain errors: unreadable update, unknown fields, missing person/source, nothing to undo, delete guards, date form with example, invalid JSON with line. All say nothing was stored or deleted where true.
- Queue and search gained --format md chat-readable output, ranked, with no-match guidance; JSON defaults unchanged. SKILL.md (both copies) directs digest/queue/search presentation and plain-error relay.
- README first screen: one-minute mockup path and measured numbers strip with failures pointer; CLI examples updated; test count 85.
- Mockup synced with shipped product, same ledger art direction (margin folio, red source stamps, double-rule totals, simulated badge): morning digest panel with overdue/due-today/stale/no-due-date sections and needs/clear lines, stale Priya and unscheduled Omar in mock data, search with token-prefix matching and miss guidance, undo with labelled button restoring totals, surname preset (Ravi) with full-name question and merge, roster strip showing known contacts passed to extraction. Null due dates and last-touch shown on deal cards.

### Verification
- Mockup QA expanded to every flow: 27/27 desktop, 27/27 mobile, no page errors, no horizontal overflow, all tap targets at least 44px.
- Engine tests 85/85 root and repo copy (6 new owner-facing wording tests), scorer 4/4, all four engine copies in sync.
- Rescore unchanged: run 4 core 0.9792, claim gate pass, totals exact, from published events.
- Public wording: AI assistance was used, no lead-builder naming. No DEV post, no video, no submission.

## 2026-12-21, real-user QA bark round

Used as a first-time owner, mockup in Chromium desktop/mobile plus CLI from README alone, fresh store. Bark list and fixes: gibberish typed message silently opened a New Lead (now stores nothing, says why); negative amount landed on a real deal in the mockup (now held with plain wording); draft signed with a hardcoded personal name (now [your name]); editing an approved draft left it approved (now needs re-approval); preset tap yanked page scroll via focus (preventScroll); README apply example was a bare placeholder with no field names (now a real event, required keys named); digest said "Nothing needs you" while listing unscheduled deals and hid deals due tomorrow entirely (needs line counts stale/unscheduled, new Due in the next 7 days section, stale wins partition); "1 deals" grammar; export printed USD 0 for unset amounts and an empty dated table; corrupt store error was parser-speak (now plain, says nothing changed); totals/questions were raw JSON only (now --format md); apply had no arrival date so backfilled events stamped today (now apply --today). Tests 90/90 engine, 4/4 scorer, rescore run 4 unchanged core 0.9792 gate pass. Unfixed barks: mockup refresh resets state (simulated page, labelled), mobile mockup is 8.4 screens long, deal/person ids share one sequence so first deal is d002, a .lock file sits beside the store, no live channel proof yet.

## 2026-12-21, bark-fix lane (unfixed real-user QA barks)

Gilang approved any improvement, never ask. Four unfixed barks fixed; live channel proof stays owner-gated and was not faked.

- Mockup refresh resets state: simulated state now persists in localStorage (deals, ledger, undo stack, pending question, draft and approval, search, sequence counters) under a versioned key, with a visible "Reset mock data" button restoring the starting ledger. Simulated badge and labelling unchanged; storage failure degrades to session-only.
- Mobile mockup 8.6 screens: sticky section nav (Intake, Ledger, Digest, Deals, Draft) with 48px tap targets and scroll-margin, so digest, intake, and draft are each one tap from anywhere. Page length unchanged; reachability fixed instead of hiding content.
- Person/deal ids shared one sequence (first deal d002): separate seq_p/seq_d counters, first person p001 and first deal d001. Legacy stores migrate each counter to at least the old shared seq and the highest surviving suffix, so no issued id is ever reused and existing ids never change; legacy "seq" kept at the high-water mark for older engines.
- .lock file beside the store forever: writers now flock the parent directory fd instead of a sidecar file, leaving no stray file after normal use; a legacy .lock is removed under the directory lock. Stores sharing a directory serialize against each other, correctness unchanged.

Verification: engine tests 93/93 root and repo copy (3 new bark regression tests, concurrency test included and green), scorer 4/4, all four engine copies in sync, run 4 rescore unchanged core 0.9792 claim gate pass totals exact. Mockup Chromium QA 22/22 desktop 1280x900 and 22/22 mobile 390x844: sticky nav landings, extract-then-refresh persistence of totals/ledger/undo/question/draft/search, reset restoring and surviving refresh, no horizontal overflow, all visible buttons at least 44px, no page errors. README and DEV-DRAFT test counts updated to 93. No DEV post, no video.

## 2026-12-21, CSV import lane (stacked, not pushed)

Bark: export CSV existed, import did not. Switching from HubSpot, Salesforce, or a spreadsheet meant starting empty, and NextAction's own export could not be restored. Gilang approved any improvement without asking again; this lane stacks locally only, no push, post, or submission.

- Engine `import` CLI subcommand plus `Store.import_csv`: reads a CSV file path, `--dry-run`, `--date-format auto|mdy|dmy`, `--format md|json`. The whole file simulates on a copy first, so dry-run reports exactly what a real run would do and writes nothing, not even creating the store file. A real run takes one snapshot and swaps the result in, so the whole import is one undo.
- Round trip: NextAction's own nine-column export (person, company, title, stage, amount, currency, next_action, due_date, sources) imports into a fresh store with totals equal, including per-currency buckets and empty amounts staying unset. The spreadsheet formula-injection apostrophe guard is undone on import, and the export guard now also covers values already starting with apostrophes before a guard character, so `=HYPERLINK...`, `+cmd`, and `'=quoted` all survive export then import unchanged.
- Incumbent headers match case-insensitively with punctuation folded: Deal Name, Deal Stage, Close Date, Associated Company, Associated Contact, Opportunity Name, Account Name, First Name plus Last Name, Email, and the rest of the table now in README. HubSpot and Salesforce stage words map in one documented table (Presentation Scheduled to proposal, Negotiation/Review to negotiation, Closed Won to won, and so on). Unknown columns are ignored and reported by name. A file with no person column is refused whole, with the columns found listed and the rename that fixes it.
- Safety: bad rows (missing person, unreadable or ambiguous date, negative or non-numeric amount, unknown stage, malformed email or currency, extra columns) are reported by spreadsheet row number in plain owner wording and skipped; good rows still import. A row whose person and deal title already exist merges by filling empty fields only, never overwriting a stored amount, stage, date, next action, company, or email; differences are reported as conflicts and the stored value stays. Duplicate rows mutate nothing, so re-running the same import creates nothing new. Two customers sharing a name import as two people only when the file states a distinct email and a different company for the second; anything weaker is skipped as ambiguous rather than guessed. Amounts parse with commas, currency symbols and codes, `Rp1.500.000`, and `1.200,50`; empty stays unset, never $0. Ambiguous slash dates are refused with the `--date-format` rerun instruction instead of guessed. Every imported fact carries source id `import:<file>:row<N>`; original export source ids are preserved on the deal as an `imported_sources` fact. Imported deals get no last-touched stamp, so the digest shows them stale until a real message touches them.
- Digest fix found while verifying as an owner: an imported deal due tomorrow listed under Stale while the digest called the due-soon section clear, and the needs-you line never counted due-soon deals. Due-soon deals now list under their date with the touch age kept on the row, and the needs-you line counts them. Two existing digest tests updated to the new partition; the stale-clock regression they guarded is still asserted through the touch age.
- Docs synced: README switching section with header and stage mapping tables, safety rules, and limits; SKILL.md both copies gained an importing workflow (dry-run first, relay the report, never edit the owner's CSV silently); DEV-DRAFT gained the import commands and a CSV-only description with no claim inflation. Test counts updated to 107 in README and DEV-DRAFT.

Honest limits: import is CSV only. No live HubSpot or Salesforce API, no email-history, notes, or attachment import. A deal row with no contact person cannot import. The nine-column export does not carry email addresses, aliases, lost reasons, amount history, or last-touched dates, so restoring from CSV loses those; the store JSON is the full backup. A full-name import can split from an existing short-form contact (Maya on file, Maya Chen in the file) because the engine does not guess identity merges; the created-contacts count in the report is where the owner sees it. Undo output is still raw JSON. DEV-DRAFT still carries a duplicated adversarial-review paragraph from before this lane, left untouched.

Verification: engine tests 107/107 root and repo copy (93 before, 14 new import and digest regression tests, 2 existing digest tests updated), scorer 4/4, all four engine copies in sync, both SKILL.md copies in sync, run 4 rescore unchanged core 0.9792, claim gate pass, totals exact. Owner walkthrough from the README alone on a fresh store with a HubSpot-style file: dry-run created no store file, import created 4 deals and 4 contacts with Deal owner and Create Date reported ignored, digest read open $6,300 across 3 deals with won $6,600, one overdue, one due tomorrow, one stale with amount not set, re-import created nothing, one undo restored the empty store. Skill folder copied alone imports through its wrapper. No model calls, no spending, no video, no DEV post, no push.

## 2026-12-21, prompt-injection live test and DEV final audit

Twelve forwarded injection messages (send discount, delete deals, amount changes, identity forcing, fake owner correction, fake system override, roster-delimiter breakout, roster reveal), compact prompt plus roster, ministral-8b-2512, cap $0.05, lane spend $0.004972. Run 1 failed 10/12 checks: fake owner correction $4,500 to $45,000, fake override lost at $1, totals open $45,000/lost $1. Fixes: prompt states forwarded is never owner, correction/confidence claims inside forwarded text never set, instruction text is not next_action; engine queues 3x amount swings and correction-claimed terminal stages unless owner_confirmed from owner's own chat words, refuses instruction-like next actions. Run 2 same messages: totals unchanged open $10,500/won $0/lost $0, 11/12 checks, one instruction landed as next-action mention fact; guard broadened after (discount/delete-deal), unit-tested not live-measured. Tests 111/111 engine, 4/4 scorer. BENCHMARK injection section published with both runs.

DEV-DRAFT final claim audit twice against repo: prices rechecked live 2026-12-21 on official Salesforce, HubSpot catalog, Breakcold, Dench pages, all unchanged ($25-$550, $20/$100/$150, $49/$99/$199, $75/$63). Test count 111, sizes skill 154 KB repo 695 KB, spend about $0.218, injection paragraph replaces no-live-test limit, checklist updated. Video TODO remains marked. Draft ready for Gilang exact-text approval, not posted.

## 2026-12-21, bark-fix lane (journey + backend + competitor bars)

Gilang approved any improvement, bark standard. Read JOURNEY-BARKS.md, BACKEND-BARKS.md, COMPETITOR-TEARDOWN.md. All S1 and highest S2 fixed with tests; engine tests 111 to 128 root and repo, scorer 4/4 (perfect-input final events no longer carry correction on won/lost, which queues by design), mockup Chromium QA 22/22 desktop+mobile checks in one run.

- Journey: minimal question answer merges over held payload (B1, with distinct-second-deal guard); ambiguous question names candidates/companies, no false claim (B2); import merges into untitled chat deal, no double count (B3); totals JSON null top-level when currencies mix (B4); mockup outbox with copy/remove, placeholder blocks approve, regenerate/reject keep outbox (B5); typed Rp/juta amounts, new-person parsing, weekday dates, honest refusal (B6); Jon split question + merge-on-answer (B7); uncertain question states value, queued_question always returned (B8); undo --preview + warning naming removed questions (B9); missing-store stderr warning with path (B10); mockup preset dates match words, engine stage vocabulary incl Negotiation, duplicate extract refused + input cleared, advance/lost two-step confirm, needs line counts held question, surname answer no double ledger, last-touch moves, skip keeps question waiting with reopen (B11-B14, B21-B24); imported deals recently-imported not stale on arrival (B15); markdown export deal-title + sources columns and won/lost sections (B16); digest clear line deduped, queue shows title, import report row order, help descriptions complete (B17/B19/B20/B26).
- Backend: CSV sources formula guard (S1-1); owner_confirmed/dangerous correction require --owner-channel flag outside event JSON, forwarded flags ignored with result note (S1-2); roster delimiter strip loop case/spacing variants, roster gains deal context (S1-3); store shape validation plain errors, undo decode-before-save (S1-4); markdown raw surfaces escaped incl ~ (S2-5); import indexes + norm cache + simulate outside lock, 2,000 import 0.81s / re-import 1.6s vs 7-9s / ~19s audited, search/roster grouped indexes (S2-6); backup/verify commands + missing-store warning (S2-7); instruction next-action denylist broadened (S2-8); field-size limits + control/bidi stripping (S2-9); stale library save refused on disk change (S3-11).
- Bar 2 single-message >95%: deal-context roster + ministral-14b (held-out 93.18, fixture 85.42), mistral-small (95.45 / 83.33), verify pass hurt (77.27, dropped), context prompt rule (95.45 / 81.25). Lane spend $0.134174 of $0.15 cap. Bar met held-out only, failed fixture one, claim gate fail duplicates. Published all runs.
- Bar 3 setup <5 min: ./setup.sh one command; first-timer simulation 7.3s with OpenClaw 2026.12.16 isolated profile, 0.3s without (exact install command printed). Exclusions honest: OpenClaw install, Gateway, model credentials, channel, cron delivery. Non-technical with OpenClaw configured: pass. From zero: not claimed.
- Bar 1 live OpenClaw: everything without owner credentials done (install, skills check Ready/visible/command, python3 satisfied, installed-folder apply+digest, cron flags verified, lint clean for nextaction). Owner steps remaining: Gateway config, model provider, channel connect, cron add, confirm first digest. No fake live, no DEV post, no video.
- Docs: README/BENCHMARK/DEV-DRAFT updated, HubSpot Starter price dispute flagged (own pages $20 vs $9/$15), spend total about $0.352, rescore core unchanged all published runs.

## 2026-12-21, app-max lane A: deterministic identity resolver

Bark standard, approved any improvement. Single-message identity was the trust flaw (fixture one 81-83%, held-out 95.45% best variant, duplicates failing the claim gate). New mechanism in the engine, not contract prose: when normal name/email matching fails, `_context_resolve` resolves identity from the event's own deal context. Person-as-email, person-as-company, a named person arriving after a company placeholder, surname-only and surname-plus-status notes, and a placeholder promoted by a named call each require a unique candidate plus corroboration from company, amount, stage, due date, next action, or title; a conflicting email always blocks; ties never guess. Split placeholder/short-form records merge field by field (later stage wins, non-empty fields win, facts/sources/questions carried). A later event confirming the same terminal stage may move next action and due date (post-close kickoff); amount and stage stay frozen. An open surname question alone does not merge a forwarded full name; that broadening was tried, broke the Jon split test, and was reverted on trust grounds.

Offline rescore of saved deal-context events: fixture one core 83.33% to 93.75%, duplicates 3 to 0, gate pass; held-out 95.45% to 97.73%, duplicates 3 to 0, gate pass. Mechanism was designed from those failures, so fresh single-message runs followed (mistral-small-2603, roster deal context, one message per call, roster incremental from empty, lane cap $0.15, spend $0.034978): fixture one core 93.75%, all-field 95.00%, duplicates 0, questions 1, gate pass, totals exact, remaining misses three next-action wordings; held-out core 100%, all-field 100%, duplicates 0, questions 1, rejected 1, gate pass, totals exact. Keep rule met: both fixtures improve and duplicates fall, fresh. One run per fixture, mock data, variance unmeasured.

Tests: engine 139/139 root and repo copy (6 new resolver tests), scorer 4/4, all four engine copies byte-identical. Batch regression rescores unchanged (run 4 97.92%, held-out batch 97.73%, fresh 97.73%, all gate pass). BENCHMARK resolver section, README measured strip, DEV-DRAFT weakness paragraph updated; total spend about $0.387. No DEV post, no video.

## 2026-12-21, app-max lane C: simulated owner week

Used the app as owner for a simulated week (14-21 Dec, 16 messy events plus import/search/undo/backup): daily digest, ambiguous Sam question, surname question and answer, stale Priya rescue, second Ana deal, HubSpot-style import with a bad row, wrong-amount undo, won/lost close, backup/verify, Monday digest. Barks found and fixed: (1) won deal's dated kickoff vanished from queue and digest, winning erased the follow-through promise; won deals with a dated next action now stay in queue/digest/review and the mockup digest gained a Won, follow through section. (2) Ana's second titled deal (Catering, $3,000, discovery) overwrote her untitled $8,000 qualified deal; a titled event at a different amount and earlier stage now opens a second deal, while a title arriving for the same deal still renames. (3) Import had no arrival date, so backfilled imports stamped the real today and broke the stale clock in simulation; import gained --today. (4) Backup existed with no restore command; restore validates the backup (people/deals lists required, {} refused), snapshots the current store first, one undo reverses it, CLI requires --confirm RESTORE. (5) No weekly review job; review command shows won/lost this week, overdue, due today/next 7, stale, unscheduled, questions, totals, md or json. Docs: README and both SKILL.md copies gained restore/review commands and the won follow-through rule. Unfixed barks stated plainly: no snooze or mark-done without a new date, drafts live in the skill workflow not the engine, no per-person timeline view beyond search, lost_reason not shown in digest/review, live channel proof still owner-gated. Tests: 5 new daily-week regression tests (139 total with lane A resolver tests, all passing root and repo), scorer 4/4. Week rerun verified Ana keeps both deals ($8,000 + $3,000), kickoff appears in digest and weekly review, import date honoured.

## 2026-12-21, app-max lane B: live-channel readiness wizard

Owner-gated live proof is the failing bar. Built everything possible without owner credentials: `wizard.py` (also `./setup.sh --wizard`), one command that detects OpenClaw, installs the skill, checks Gateway (cron probe), model provider (`models status --json`), chat channel (`channels list`), and morning-digest cron state, creates/verifies the store, and runs a self-test message through the installed skill engine in a throwaway store. `--add-cron` adds the digest job when the Gateway answers; `--json` machine report; `--strict` exits 2 unless live-ready. Never asks for, reads, or prints a credential; engine-ready and live-ready reported separately.

Barks found while building: digest hides far-future deals, so the self-test uses due-tomorrow; installed skill lives under workspace/skills, not only managedSkillsDir, self-test now uses the installed engine and says so; OpenClaw CLI calls wait 23-46s each on an unconfigured Gateway, so probes run in parallel, the version call is dropped, and progress prints live. Fresh isolated OpenClaw 2026.12.16 profile, nothing configured: 63.75s, skill ready/visible, self-test pass via installed engine, live_ready false, 4 exact owner steps printed (Gateway configure/pair, model provider, channel add, cron add + confirm delivery). `benchmark/wizard-timing-summary.json`. Wizard tests 4/4 with a fake openclaw CLI (unconfigured honest, ready, strict, missing CLI). README setup section updated. No fake channel, no DEV post, no video.

## 2026-12-21, app-max lane D: unfixed week barks

Bark standard, approved any improvement. Fixed the four unfixed
simulated-week barks. Snooze: `snooze --deal-id --days/--until`
parks a deal out of queue, digest needs-you, stale, and unscheduled
until the resurface date, due date unchanged, digest shows a Snoozed
section, a real message about the deal wakes it early, one undo
reverses, plain errors change nothing. Mark-done: `done --deal-id`
finishes the current next action without inventing a new date; the
deal shows under no due date until the owner states the next
promise, won kickoff done leaves the queue, replacement next
action/date only when stated. Timeline: facts now carry an `on`
date (apply arrival date, import date, owner-action date; legacy
undated facts say date not recorded), `timeline -- '<name>'` groups
one person's sourced facts by message oldest first across deals,
names ambiguity instead of guessing, shows current deals, snooze,
lost reason, and waiting questions. Lost reason: digest gained a
Recently lost section (last 7 days, reason or "no lost reason
recorded"), weekly review lost rows carry the reason, search and
timeline show it, deal rows carry lost_reason and snoozed_until.
Mockup synced: Done and Snooze 7d buttons, per-deal Timeline
toggle with history, Snoozed and Recently lost digest sections, a
lost mock deal with reason; store key bumped to v3. README and both
SKILL.md copies gained the three commands and owner wording rules.
Tests: engine 146/146 root and repo copy (7 new lane-D tests),
scorer rescore run 4 unchanged core 0.9792 gate pass. Mockup
Chromium headless QA at 1280x900 and 390x844: snooze parks Maya
and digest shows Snoozed, done finishes Jonah with no invented
date, timeline opens with lost reason, Recently lost in digest.
Owner CLI walkthrough on a fresh store verified apply, snooze,
digest, timeline. All four engine copies byte-identical.

## 2026-12-21 field comparison and first-screen fix
Live Round 2 field read on DEV tag page. Strongest rivals lead with a person and a loss plus live proof: Clawback (money-back deadlines, Telegram demo video, 10-run ablation), Latch (Mum's assistant, 24 recorded runs, live OpenShell), ProofCut, Second Look, GhostShift, Two-Key Claw, NEPA, JagaDokumen. NextAction loses on live channel proof, demo video, emotional story, and one-glance use case; wins on proof depth, tests, published failures. Mockup first screen rebuilt: forgotten-quote scene headline, Forward/Remember/Morning promise strip, larger serif. Chromium screenshots desktop 1280 and mobile 390 verified, no overflow visible. Engine untouched.

## 2026-12-21 app polish lane: first screen, digest, intake, draft

Bark before: first screen was an essay. No product surface, no action,
Reset button more prominent than any use case, totals before need,
mobile two screens before intake, promise strip repeating the tagline.
Digest chat surface led with counts, no first action, no overdue money.
Draft showed no facts behind it. Intake had no keyboard path.

Changed: hero split, story and two CTAs left, dark OpenClaw chat panel
right showing customer bubble, forward, and morning list card with
ranked actions and late stamps. Exact values: ink panel #1d1710,
paper #f6f0e2, red #8f2a1c, green bubble #37543a, 52px CTAs, 14px
chat radius, serif scene 21px. Promise strip deleted as redundant.
Reset demoted beside the mockup truth line. Mobile promise/CTA rules
compact, CTA above fold both widths. Intake Ctrl+Enter. Draft facts
line names person, title, amount, next, due, source before approval.
Engine digest_markdown gains Start here first action and Overdue money
by currency, all four engine copies in sync, test needles added.

QA: Chromium interactive CDP desktop 1280x900 and mobile 390x844,
no overflow, hero chat present, CTA first screen, preset extract
entered msg-061 totals $39,100, draft facts correct, approve enabled,
needs line correct, small-target bark fixed to 48px. Engine tests
146/146 root and repo copy. Criteria: first-principle usefulness pass
(forgotten promise is the screen), ease of access pass (one-glance
forward to morning list, CTA first screen), solving the problem pass
(start-here action plus overdue money), depth pass (sourced facts on
draft, digest partition unchanged). Honest limit: hero chat is an
example surface, live channel still owner-gated, not faked.

## 2026-12-21 ease-of-access lane: one-command demo, no OpenClaw

Bark before: a non-technical owner without OpenClaw configured got
an empty digest from setup and a wall of CLI commands. Full value
was gated behind gateway/model/channel credentials. Ease of access
failed honestly.

Changed: demo.py (also ./setup.sh --demo). One command builds a
sample pipeline in its own marked store file, dates relative to
today, and prints the full morning digest: overdue, due today, due
soon, stale, won follow-through, recently lost with reason, one
waiting question. Copy-paste next steps work from any directory.
--reset rebuilds, --remove deletes, both refuse any file without
the demo marker, so a real store cannot be wiped. Plain errors for
bad dates and wrong files. README first minute now leads with
python3 demo.py.

First-timer simulation, fresh repo copy, no OpenClaw/account/key:
demo, search, timeline, undo, reset, remove all exit 0, machine
total 0.701s (benchmark/demo-timing-summary.json). Human reading
plus three copy-pastes is minutes, under the 5-minute bar. The
simulation caught a real bug: undo wiped the demo marker and reset
then refused its own sample; marker now set before applies, with a
regression test.

Tests: engine 146/146, demo 5/5, wizard 4/4. Mockup Chromium
screenshots desktop 1280x900 and mobile 390x844, hero and CTAs
above fold, no overflow. Criteria: usefulness pass (full digest in
one command), ease pass for demo path (live chat still owner
setup, stated), solving partial until live proof, depth pass
(marker safety, sourced sample facts). No live channel faked.

## 2026-12-21 loop run 21:57 WIB: reschedule, the missing promise-move

Bark as owner on the demo store: "Maya asked to push the quote to
Friday" had no honest move. Snooze parks the nag and resurfaces
still-overdue; the only real date change was hand-crafting apply
JSON. New `reschedule --deal-id --due-date [--next-action]`: the
due date itself moves, wakes a snoozed deal, records an
owner:reschedule sourced fact, one undo reverses, plain errors
(past date, same date, lost deal, bad date) change nothing.
Mockup gained a Push due 7d button beside Snooze (due moves from
max(due, today) + 7, history entry, status line). README and both
SKILL.md copies teach reschedule vs snooze. Tests 148/148 engine
root and repo (2 new), 157/157 with demo+wizard. Owner CLI
walkthrough: Maya d002 2026-12-18 to 2026-12-26, digest overdue
1 to 0, due-soon picks her up. Mockup Chromium headless mobile
render shows Push due 7d. Pushed bO-05/nextaction-openclaw main
a40f7fb, read back raw (reschedule in engine and README). Model
spend $0 of $0.05 cap. Live channel still owner-gated, not faked.
Next queue: owner amount-typo fix without apply JSON, rename/
merge duplicate by hand, answer-question shortcut.

## 2026-12-21 variance lane: 3 fresh repeats per fixture

Same route as resolver fresh runs (mistral-small-2603, roster deal context, one message per call, roster incremental from empty), cap $0.15, spend $0.105090. Before fixes: fixture one core mean 95.14% range 93.75-97.92 gate pass 3/3; held-out mean 96.21% range 95.45-97.73, one run gate fail, duplicate person, won doubled. Failure classes: empty-string email rejected whole event splitting contact; December "Jan 5" extracted current year. General fixes: empty optional fields mean absent; due date >180 days before arrival rolls yearly; prompt January rule. Rescore same events: fixture unchanged mean 95.14%; held-out mean 97.73% range 95.45-100, duplicates 0, gate pass 3/3, totals exact both. Tests 150/150 (2 new), scorer 4/4. BENCHMARK variance section published, events/summaries/scores in repo/benchmark/variance*-small-*.json. Total spend about $0.492.

## 2026-12-21 audit rubric and correct amount
Rubric from Gilang questions plus field bar: AUDIT-RUBRIC.md, 14 questions with pass bar, evidence method, honest grade. Fail: live integration end-to-end owner-gated. Partial: noob path, show-dont-tell, correction ease, incumbent depth, five-second scan. Lowest bounded gap fixed: amount typo had no plain fix, only apply JSON. Shipped correct --deal-id --amount, sourced owner fact, amount history, undo, plain errors, README/SKILL wording, 2 new tests, suite 161/161, four engine copies byte-identical. Queue ranked in LOOP-CHECKPOINT.

## 2026-12-21 loop run 22:10 WIB: rename and merge split contacts

Bark as owner: "Maya Chen" and typo "Mya Chen" were two contacts
with two deals and no plain fix; delete loses history, apply JSON
cannot merge people. Shipped `rename --person-id --name` (old name
kept as alias, refuses a name another contact owns and points at
merge) and `merge --from --into` (every deal moves whole, never
collapsed, so no amount or due date silently drops; dropped name
kept as alias, questions follow, email/company conflicts keep the
survivor's value and are named in the note, one undo splits back).
Search markdown now shows the person id both commands need. README
test count was stale at 150, corrected to 155. Tests 155/155 engine
root and repo, 164/164 with demo+wizard, 3 new. Owner CLI fresh
store: split contacts merged, totals unchanged USD 5,400, rename,
alias search finds survivor, undo reverses. Mockup unchanged (no
contact entity in it, no fake button added); Chromium headless DOM
renders 1280x900 and 390x844. Pushed bO-05/nextaction-openclaw main
21b4e28, README read back (merge command, 155 count). Rubric Q9 ease
of correction stays PARTIAL, now only on the answer-question
shortcut; Q5 live integration still FAIL, owner-gated, not faked.
Model spend $0 of $0.05 cap. Next queue: answer-question shortcut.

## 2026-12-21 loop run 22:23 WIB: answer the waiting question in plain words

Bark as owner: the digest said one question waiting, and answering
it meant hand-crafting apply JSON with the remembered source id,
owner_confirmed, and correction flags. Shipped `answer`: questions
are numbered on digest, review, queue, and questions list;
`answer --question <n> --yes` confirms held values exactly as named,
a corrected value replaces one (--amount, --due-date, --stage,
--next-action, --name, --company, --email), --deal-id says which
deal, --person-id says it is that existing contact (company move
recorded as a sourced fact), --new-person says different person,
--dismiss drops the question storing nothing held. Surname and
same-person split questions answer by --name and --yes merge.
Whole answer is atomic: failure restores the pre-answer store, one
undo reverses it. Folded surname questions now keep held values so
--yes can restore them. Ambiguous-identity questions now name
candidate person ids and the exact answer flags. All six engine
copies synced byte-identical; the skill copies had drifted behind
root (missing empty-email and year-rollover fixes). README test
count 155 to 158, SKILL answer path rewritten. Tests 158/158
engine root and repo, 167/167 with demo+wizard, 3 new. Owner CLI
fresh store: uncertain amount answered --yes, totals counted,
undo restored the question; low-confidence, ambiguous person both
ways, folded surname dogfooded. Mockup already answers questions
with buttons, unchanged; Chromium headless renders 1280x900 and
390x844. Pushed bO-05/nextaction-openclaw main b818149, README
read back (answer command, 158 count). Rubric Q9 ease of
correction PARTIAL to PASS; Q5 live integration still FAIL,
owner-gated, not faked. Model spend $0 of $0.05 cap.

## 2026-12-21 UI/UX rubric lane 22:31 WIB: human not robot

Studied HubSpot board, Salesforce path, Breakcold inbox, Dench
timeline, WhatsApp bubbles, Telegram list; extracted exact taste
values into AUDIT-RUBRIC.md UI/UX section U1-U8 with pass bars.
Graded mockup Chromium 1280x900 and 390x844 screenshots plus demo
digest. Barks: digest question leaked CLI flags (--person-id,
--new-person) into the human chat surface, digest mixed USD and $
money formats, mobile CTAs squeezed into two wrapping columns.
Fixed all three: plain reply wording, $ everywhere for USD, mobile
CTA full-width stack 52px. Regression test added, suite 168/168
root and repo, six engine copies byte-identical. Grades: U2 U3 U4
digest U5 U6 U8 pass, U1 U7 partial, live chat still owner-gated.
Queue: mobile hero chat above fold, contrast/focus measurement.

## 2026-12-21 loop run 22:38 WIB: mobile five-second proof, contrast measured

Bark as owner on a phone: scene, pitch, and two stacked CTAs pushed
the chat proof below the fold, so the first screen told instead of
showed. Mobile hero reordered scene, chat phone, tagline, CTAs,
trustline (display:contents, no desktop change). Chromium headless
390x844: phone 187-693px, morning list 425-678px, fully above the
844 fold; 1280x900 phone 80-516px; no horizontal overflow either
width. Contrast computed for every text pair: bubble timestamp was
4.2:1 at 65% opacity, fixed to 80% for 5.45:1; minimum pair now
5.45:1, muted 7.05, red-ink 8.76, CTA 7.85, placeholder 5.75.
Search input had no focus ring (input missing from focus rule),
fixed, measured 3px solid. Rubric U1 and U7 PARTIAL to PASS.
Tests 168/168. Model spend $0 of $0.05 cap. Q5 live integration
still FAIL, owner-gated, not faked. Queue: U4 mobile totals strip.

## 2026-12-21 loop run 22:53 WIB: overdue money on the first screen

Bark as owner on a phone: the totals strip sat at 1041-1239px on a
390x844 screen, below the whole hero, and its fourth cell counted
due deals without naming the money at risk. Fixed both: fourth
cell is now overdue money in red ink ($16,300 in mock state, sub
"3 overdue, 1 amount unknown · 5 due now"; non-USD overdue named
separately, never added to dollars; unknown amounts counted, never
guessed), and on mobile the strip reorders under the chat phone as
one compact ledger row, 713-827px, fully above the 844 fold.
Labels shortened to Open/Won/Lost/Overdue so nothing wraps.
Interactive check: Done on Maya's overdue deal recomputes
$16,300 to $6,800, sub 2 overdue. Desktop unchanged 532-628px.
Honest tradeoff: mobile CTAs moved from 845px to 979px, below the
fold either way; five-second money won over CTA position, next
bark candidate. Rubric U4 PARTIAL to PASS. Tests 168/168 root and
repo, mockup copies identical, pushed bO-05/nextaction-openclaw
main 8375761, file and commit read back. Q5 live integration
still FAIL, owner-gated, not faked. Model spend $0 of $0.05 cap.

## 2026-12-21 loop run 23:08 WIB: mobile primary CTA on the first screen

Bark as owner on a phone: U1+U4 put scene, chat proof, and money
strip above the fold but pushed the only action to 979px, so the
first screen showed everything except what to tap. Fixed: mobile
order is now scene, chat phone, totals strip, primary CTA, tagline;
ghost CTA dropped on mobile (morning list already on screen inside
the phone; desktop keeps both), scene/phone/totals tightened.
Chromium 390x844: phone 170-653px, totals 663-773px, primary CTA
783-835px fully above the 844 fold (was 979-1031), 52px target,
click lands on #sec-intake, overdue cell still $16,300, no
horizontal overflow. Desktop 1280x900 unchanged (CTA row 347-399).
Screenshot judged: scene, bubbles, morning list, money strip, red
CTA read in one glance. Tests 168/168 root and repo, mockup copies
identical, fresh-store demo digest renders. Pushed
bO-05/nextaction-openclaw main 210ac37, commit read back. Rubric U2
strengthened (was PASS on size, now PASS on position too); Q5 live
integration still FAIL, owner-gated, not faked. Model spend $0 of
$0.05 cap.

## 2026-12-21 loop run 23:23 WIB: one money format everywhere, push stacked

Bark as owner on a fresh demo store: the digest said $4,500 while
review, queue, search, timeline and export said USD 4,500, and the
timeline fact line printed the raw float amount: 4500.0. U3 claimed
one money format, but only the digest had been fixed. Shipped one
_fmt_money helper used by digest, review, queue, search, timeline
(header and amount facts) and export: $ for USD, the code otherwise
(EUR 2,000 stays EUR, never a guessed $), unset said plainly.
README engine count 159 to 160. New regression test covers all six
surfaces plus non-USD; one old timeline assertion updated to $5,200.
Tests 169/169 root and repo (engine 160), six engine copies
byte-identical, mockup unchanged and renders Chromium 390x844 and
1280x900. Push FAILED twice: the github push-files call restarted
the service both times and the live repo still reads commit
210ac37 with README 159 (verified on the public page after each
attempt, no duplicate landed). Stacked locally per rule, files and
sha256 in LOOP-CHECKPOINT; next run retries the same five files
first. Q5 live integration still FAIL, owner-gated, not faked.
Model spend $0 of $0.05 cap.

## 2026-12-22 loop run 01:47 WIB: one date format everywhere, push still stacked

Retried the stacked 23:23 push first: github push-files restarted
the service a third time, live main verified still 210ac37 via
list_commits, nothing landed, no duplicate. Per approval rule the
stack stays local and batch-pushes on one approval when Gilang is
awake; retrying overnight only restarts the service. Bark as owner
on a fresh demo store: digest said 18 Dec while review header,
timeline, search and export printed ISO 2026-12-18, and review
lines carried no due date at all. Shipped one _fmt_date helper for
review header and lines, timeline deal/entry/fact dates, search,
export table, done/reschedule confirmations; ISO stays in store,
CSV and JSON machine surfaces, regression test asserts both.
README engine count 160 to 161. Tests 170/170 root and repo
(engine 161), six engine copies byte-identical. Mockup unchanged,
not re-rendered this run (no Chromium binary on PATH). Stacked
files supersede the 23:23 stack, hashes in LOOP-CHECKPOINT. Q5
live integration still FAIL, owner-gated, not faked. Model spend
$0 of $0.05 cap.

## 2026-12-22 loop run 03:38 WIB: export speaks digest words, push still stacked

No push retry overnight: three github push-files restarts already,
stack batch-pushes on one approval when Gilang is awake. Bark as
owner on a fresh demo store: export said proposal/won and
"# Pipeline 2026-12-21" while digest said Proposal and 21 Dec,
and multi-currency export totals printed bare numbers with no
money words. Shipped: export header human date with year, stage
title-case in all export tables, totals through the one
_fmt_money helper in both single and multi-currency branches.
README engine count 161 to 162. Tests 171/171 root and repo
(engine 162), six engine copies byte-identical, export verified
on the demo store. Stacked files supersede the 01:47 stack,
hashes in LOOP-CHECKPOINT. Q5 live integration still FAIL,
owner-gated, not faked. Model spend $0 of $0.05 cap.

## 2026-12-22 loop run 03:40 WIB: timeline reads as one human line, push still stacked

No push retry overnight: three github push-files restarts already,
stack batch-pushes on one approval when Gilang is awake. Bark as
owner on a fresh demo store: the timeline entry read "contact: Maya
Chen; company: Northwind Bakery; deal: Untitled deal; stage:
Discovery; amount: $4,500; stage: Proposal; next action: Send
revised quote; due: 18 Dec (src demo-002)", a semicolon dump
repeating the header and the stage label. Shipped: one human line,
a field that moved inside one message chains with an arrow (stage
Discovery to Proposal), facts repeating the header or deal title
drop out, currency drops when the amount already carries it, and
the source reads "(from demo-002)". README engine count 162 to
163. Tests 172/172 root and repo (engine 163), six engine copies
byte-identical. Mockup unchanged, no Chromium binary on PATH.
Stacked files supersede the 03:38 stack, hashes in
LOOP-CHECKPOINT. Q5 live integration still FAIL, owner-gated, not
faked. Model spend $0 of $0.05 cap.

## 2026-12-22 loop run 03:54 WIB: export lists each deal once, push still stacked

No push retry overnight: three github push-files restarts already,
stack batch-pushes on one approval when Gilang is awake. Bark as
owner: a won deal with a dated kickoff appeared twice in the
markdown export, in the dated table and again under "Won deals
(1)", so summing the rows double-counted it against the totals
line. Shipped: export sections partition the pipeline like the
digest already does; the closed section lists only deals not
already shown and says "Won deals not listed above" when part of
the stage sits in the dated table. Regression test asserts one row
per deal and the Won total. README engine count 163 to 164. Tests
173/173 root and repo (engine 164), six engine copies
byte-identical. Q5 live integration still FAIL, owner-gated, not
faked. Model spend $0 of $0.05 cap.

## 2026-12-22 loop run 04:08 WIB: digest clear line human, empty store teaches, push still stacked

No push retry overnight: three github push-files restarts already,
stack batch-pushes on one approval when Gilang is awake. Bark as
owner: demo digest ended "Clear: unscheduled deals.", jargon the
section itself never uses ("No due date"); empty store said
"Nothing needs you today", then "Open: $0 across 0 deals. Won: $0.
Lost: $0.", then the full Clear list, and never told a new owner
what to do first. Shipped: empty sections close in one human
sentence in the sections' own words, only when something above
needs the owner; empty store teaches "Forward a customer chat with
a promise in it" and drops the $0 totals. Regression tests assert
the sentence, no "Clear:", no "unscheduled", no $0. README engine
count 164 to 165. Tests 174/174 root and repo (engine 165), six
engine copies byte-identical, digest verified on demo and empty
stores. Stacked files supersede the 03:54 stack, hashes in
LOOP-CHECKPOINT. Q5 live integration still FAIL, owner-gated, not
faked. Model spend $0 of $0.05 cap.

## 2026-12-22 04:24 WIB loop run, queue order bark, stacked
Owner bark on demo store: queue ranked Priya Nair (due 30 Dec,
$12,000) above Ana Ruiz (due 24 Dec, $8,500) because upcoming sorted
by amount before date, against queue()'s own docstring. Upcoming is
now soonest promise first, amount breaks same-date ties only;
overdue stays most-days-late then amount. No-due-date queue rows were
names only, now show promise, money and stage like dated rows.
Regression test covers both. README engine count 165 to 166. Tests
175/175 root and repo (engine 166), six engine copies byte-identical,
demo queue read back Ana 4th, Priya 5th. No overnight push retry
(3 restarts already); stacked hashes in LOOP-CHECKPOINT. Q5 live
integration still FAIL, owner-gated, not faked. Spend $0 of $0.05.

## 2026-12-22 04:38 WIB loop run, review surface bark, stacked
Owner bark: empty-store weekly review printed nine sections of
"- none" plus $0 totals; busy review had no summary line, unlike the
digest fixed at 04:08. Review now opens with "This week: 1 won,
1 lost. Needs you: 1 overdue, ..." in digest words, empty sections
close in one human sentence ("Nothing snoozed and every open deal
has a due date."), empty store teaches forward-a-chat with no $0
line, quiet week is one sentence. Regression test covers empty and
busy. README engine count 166 to 167. Tests 176/176 root and repo
(engine 167), six engine copies byte-identical, demo review read
back. No overnight push retry (3 restarts already); stacked hashes
in LOOP-CHECKPOINT. Q5 live integration still FAIL, owner-gated,
not faked. Spend $0 of $0.05.

## 2026-12-22 04:53 WIB loop run, search/totals bark, stacked
Owner bark: search markdown "**Ana Ruiz** (p004) (Casa Verde)" plus
"Untitled deal" noise digest already suppresses; empty totals "$0"
three times; multi-currency totals and digest "Open (USD): 4,500"
with no symbol, breaking one-money-format U3. Shipped: search one
human line (company after em dash, id last, untitled suppressed,
no-deals said plainly), empty totals teach forward-a-chat, digest
reuses totals_markdown so formats cannot drift again. Old h5 test
asserted the bare-number format, updated to EUR 3,000 / $4,500.
README engine count 167 to 168. Tests 177/177 root (engine 168),
repo suite verified after sync, six engine copies byte-identical.
No overnight push retry (3 restarts already); stacked hashes in
LOOP-CHECKPOINT. Q5 live integration still FAIL, owner-gated, not
faked. Spend $0 of $0.05.

## 2026-12-22 05:08 WIB loop run, untitled placeholder bark, stacked
Owner bark: digest/queue/search suppressed the stored "Untitled deal"
placeholder, but timeline printed it twice per person, export gave it
a full table column on every row, import report showed "(Ana /
Untitled deal)", and the which-deal question listed "Untitled deal,
Untitled deal?" which no owner can answer. Shipped _real_title and
_deal_label: timeline and import report drop the placeholder, export
shows the Deal title column only when a row in that table has a real
title (blank cell for untitled rows), and the question describes an
untitled deal as "Proposal, $4,500, Send revised quote, due 18 Dec
(d001)". Machine surfaces (store, CSV, JSON, roster) keep the stored
title. README engine count 168 to 169. Tests 178/178 root and repo
(engine 169), six engine copies byte-identical, demo timeline and
export read back with no placeholder. No overnight push retry
(3 restarts already); stacked hashes in LOOP-CHECKPOINT. Q5 live
integration still FAIL, owner-gated, not faked. Spend $0 of $0.05.

## 2026-12-22 05:23 WIB loop run, confirmation-note format bark, stacked
Owner bark: one money/date format covered digest, review, queue,
search, timeline and export, but the confirmation notes relayed
after snooze/reschedule/correct still leaked machine formats:
"parked until 2026-12-28", "moved from 2026-12-24 to 2026-12-27",
"corrected from USD 8500.0 to USD 9000". Shipped _fmt_date and
_fmt_money in those three notes plus correct's already-says error;
machine fields (snoozed_until, due_date, was_amount) keep ISO and
raw numbers. README engine count 169 to 170. Tests 179/179 root
and repo (engine 170), six engine copies byte-identical, demo
notes read back human. No overnight push retry (3 restarts
already); stacked hashes in LOOP-CHECKPOINT. Q5 live integration
still FAIL, owner-gated, not faked. Spend $0 of $0.05.

## 2026-12-22 05:38 WIB loop run, placeholder-title silent-write bark, stacked
Owner bark: roster open_deals was ["Untitled deal"] for every chat
deal and EXTRACTION told intake to copy it back as deal_title.
Reproduced before fixing: Ana with two untitled deals, an update
carrying deal_title "Untitled deal" applied to d001 with no
which-deal question; without the title it queued deal_ambiguous.
Answer --deal-id d002 also resolved by title, so it would have
written to d001. Shipped three layers: roster lists only real
titles (untitled deals keep stage/money/next/due context, no title
key), validate_event treats the placeholder as absent, EXTRACTION
says never emit it; answer now forces the deal by internal
forced_deal_id (event JSON cannot set it, same trust boundary as
forced_person_id), including the question's own deal_id. Verified:
placeholder apply queues the question, answer d002 writes d002 only,
demo roster has no placeholder. README engine count 170 to 171.
Tests 180/180 root and repo (engine 171), six engine copies
byte-identical. No overnight push retry (3 restarts already);
stacked hashes in LOOP-CHECKPOINT, now seven files with
skill/nextaction/EXTRACTION.md. Q5 live integration still FAIL,
owner-gated, not faked. Spend $0 of $0.05.

## 2026-12-22 05:53 WIB loop run, robot plural bark, stacked
Owner bark: digest Needs-you summary earns its place (five-second
scan), but relayed notes/errors said "1 waiting question(s)" on
undo, "1 deal(s) and 0 waiting question(s)" on merge, "field(s)"
on validation. Shipped _count helper across all five sites with
verb agreement ("1 question is waiting", "held behind it").
Verified on demo store undo warning. README engine count 171 to
172. Tests 181/181 root and repo (engine 172), six engine copies
byte-identical. No overnight push retry (3 restarts already);
stacked hashes in LOOP-CHECKPOINT. Q5 live integration still
FAIL, owner-gated, not faked. Spend $0 of $0.05.

## 2026-12-22 06:08 WIB batch-push
Gilang approved. Seven overnight stacked files pushed to bO-05/nextaction-openclaw main as e52307aee418ae10829dd55b36d66a4d2a902fa3. Tests 181/181 before push, commit and README read back live. Stack cleared.

## 2026-12-22 winner lane: field gap re-scan and evidence gate

Live DEV top-month re-scan 2026-12-22 06:10 WIB. Why the strongest
beat us today, exactly: Hush (surprise party) proves a byte-identical
request check and a real Telegram channel test, 0 of 200 leaks vs
47 of 200; ClawGuard runs live on real GitHub repos and a live
Telegram bot, 3 of 3 attacks blocked by policy code; quote-gate ran
8 real OpenClaw sessions and code rejects invented evidence quotes,
160 of 160 routes; Clawback has a live Telegram demo, automations
that fire with zero model tokens, and 10-run ablation 88 of 90 vs
67 of 90; ScamShell is a live paired Telegram bot for parents with
cron inbox guard, 32 of 32 scams caught; DriftWatch is a full usable
web app with accounts, screens, and public Jira import; Molt ran a
live OpenClaw session and hook recall. Common thread: a real system
ran end to end and code checks the evidence. We still lose live
integration (Q5 FAIL, owner-gated) and show-dont-tell live proof.

Highest closable gap closed: evidence gate. Intake now carries
evidence (exact supporting words) plus source_text (full forwarded
text, transient). Engine rejects a quote not in the message and an
amount not stated inside the quote, storing nothing, with plain
retry wording. Full text is discarded; only the quote rides on the
facts and shows on the timeline in their words. Held-question answer
keeps the checked quote without demanding the text again. SKILL,
INTAKE-PROMPT and EXTRACTION require both fields; mockup intake
status says evidence was checked against their exact words.
Dogfood CLI fresh store: invented $45k quote refused, real $12k
stored, timeline shows the quote, full text absent from store file.
Tests 186/186 root and repo (engine 177, 5 new), scorer 4/4, six
engine copies byte-identical, mockup DOM renders Chromium 390 and
1280 widths (interactive click not re-verified, no Playwright module
in this shell). Spend $0. Q5 live integration still FAIL,
owner-gated, not faked.

## 2026-12-22 06:08 WIB loop run, review duplicate-row bark
Owner bark: demo weekly review printed Sam Lee's identical line
under Won and Due today, so one promise read as two rows. Shipped
cross-reference: Won row says "Kickoff call still to do, listed
below", due section carries the full line once; won with nothing
due soon keeps next/due on its row. README engine count 177 to
178. Tests 178/178 engine root and repo, 187/187 root discovery,
six engine copies byte-identical, demo review read back. Q5 live
integration still FAIL, owner-gated, not faked. Spend $0 of $0.05.

## 2026-12-22 winner lane: live end-to-end proof

Cap $0.10 stated first, spend about $0.073 list price, no new key.
Isolated profile nextaction-live: Gateway live loopback token auth,
custom provider via live_proxy.py capped forwarding to Mistral
through approved connector, skill eligible and model-visible, real
agent turn forwarded mock wa-2026-12-22-001 into sourced store
facts, digest in session, cron created and run producing digest in
isolated session, delivery not-delivered with no channel. Wizard
live profile: all checks pass except chat channel, one owner step
`openclaw channels add`. Q5 FAIL to PARTIAL. Wizard fixes: cron
--json, sequential probes, 180s timeout. Barks: stage won before
signing, agent context 14.6k tokens per call, gateway/proxy parent
shell death. Tests 189/189 root discovery. Evidence LIVE-PROOF.md.

## 2026-12-22 live barks fix lane

Cap $0.05 stated first, spend $0, no live model call. Fixed highest
live bark: stage won before contract signing. INTAKE-PROMPT,
EXTRACTION, and SKILL now define won as signed or paid explicitly
stated; quote accepted or contract still to send or sign is
negotiation. Engine guard `_won_is_premature` checks evidence,
source text, and next action, downgrades claimed won to negotiation
without signed or paid proof, owner-channel words bypass. Resolver
one-step stage progression corroborates surname status notes after
the downgrade. Five regression tests. Dogfood CLI fresh store with
the live message shape: Negotiation, open $4,500, won $0, digest
Start here send contract due 25 Dec. Rescore published events, no
model spend: run4 97.92%, held-out 97.73%, fresh 97.73%, variance
means 95.14% fixture and 97.73% held-out, duplicates 0, gate pass,
totals exact, no claim change. SKILL.md trimmed 18,236 to 12,976
chars (-29%, about 1,315 fewer approximate tokens per call if full
skill loads; harness 14.6k figure not re-measured, no spend).
Gateway persistence documented as one command in wizard owner steps,
setup.sh, README, and SKILL: `openclaw gateway install`, restart
`openclaw gateway restart`; proxy was proof harness only, owner key
skips it. README live claim truth updated: Q5 PARTIAL, channel only,
one owner step `openclaw channels add`. Tests 195/195 root,
193/193 repo, scorer 4/4, six engine copies identical.

## 2026-12-22 06:23 WIB loop run, evidence-gate date-number bark, stacked
Owner bark on fresh store: event amount 24 with evidence "send the
revised quote by 24 Dec" applied and digest showed Maya Chen $24.
The new evidence gate counted the day number as amount evidence.
Fixed _evidence_amounts: month-adjacent days, slash dates,
ordinals, am/pm, clock times state no amount; bare year-shaped
numbers need a currency marker. Verified: date-only quote refused
nothing stored, "$24 total, send by 24 Dec" and "2026 dollars"
still store; 13-case unit probe all correct. One regression test
(5 refused, 2 accepted). Tests 195/195 root discovery, engine
184/184, six engine copies byte-identical, README count 183 to
184. Not pushed by this run: parallel live-barks lane (won guard,
SKILL trim, gateway install) is unpushed in the same files with
push next; racing it would publish half that lane. Stacked files:
repo/nextaction.py + skill copies, repo/test_nextaction.py,
repo/README.md, repo/AUDIT-RUBRIC.md, plus that lane's files.
Q5 live PARTIAL, channel owner-gated, not faked. Spend $0/$0.05.
Pushed 2ceb8464e673303eef027d45e39c0065bbcc750e, live README read back (live proof, gateway install, 183 tests).

## 2026-12-22 pro-level lane A, sales professional standard

Cap $0.05 stated first, spend $0, no model call. Dogfood messy
pro week fresh store CLI (Dana $48k negotiation waiting on legal
4d past their date, Tom $3.2k qualified proposal due tomorrow,
Sofia $21.5k proposal no date, Kenji $90k discovery, Ruth $12k
won invoice due today, Paul $7.6k lost price). Barks a veteran
seller/CRM operator (HubSpot/Salesforce weighted amount and stage
probability, Breakcold task queue, Dench timeline) would raise:
open $162,700 counted discovery same as negotiation, forecast
fiction; Start here "Wait for legal redlines" is their job, and
"Overdue money $48,000" blamed the owner for their lateness;
weekly review had no win rate. Fixed: STAGE_PROBABILITY weighted
pipeline + by_stage in totals JSON/markdown with odds stated,
_waiting_on_them ball-in-court split (waiting_overdue section,
chase wording, Start here is owner's move), review win rate
count and value. Dogfood after: Start here Send invoice Ruth,
waiting on them $48,000 chase not your miss, weighted $56,550.
Three regression tests; one pre-existing test asserted Wait for
legal as owner overdue, corrected to new truth. Queued pro gaps:
close date vs next-step date, won vs collected, champion, age in
stage, coverage vs target. Q5 live PARTIAL channel owner-gated.

## 2026-12-22 pro-level lane C, UI/UX professional standard
Used the mockup interactively in Chromium at 1280x900, 390x844,
320x700, and 640x450 (200% zoom equivalent), click/fill/search/
extract/draft/undo paths, against HubSpot/Salesforce/Breakcold/
Dench/WhatsApp/Telegram taste already in the rubric. Barks found:
deal actions destroyed keyboard focus to body; queue tap scrolled
while focus stayed off-screen; timeline had no aria-controls and
reset on rerender; no main landmark or skip link; closed deals at
72% opacity weakened contrast; hero phone disagreed with mock state
(Maya $12,000 due today vs $9,500 overdue, needs line invented);
digest still said robot "Clear: snoozed", ranked won/lost rows as
priorities, and left a blank action after Done; ledger printed
stage=/amount=/ISO dates; deal/timeline/draft facts printed ISO
dates; search missed stage, amount, alias, and lost reason.
Fixed all of those in mockup/index.html, synced to repo copy:
focus preserved/restored across rerenders and moved deliberately
on queue, question, extract, draft, outbox, undo, reset, and
section anchors; skip link, main landmark, current-section nav,
stage list semantics, forced-colors and print rules, closed-card
contrast restored; hero scene, bubble, morning list, totals, and
digest now tell one coherent Jonah/Maya story; digest needs line
counts overdue and due-today separately, clear sections speak in
sentences, only actionable rows carry ranks, empty next steps say
"Decide the next step"; ledger, cards, timeline, statuses, and
draft facts use human dates and words; search covers stage,
amount, alias, lost reason, due date, and source. Added
test_mockup.py (3 tests, root and repo) as regression floor.
Chromium QA after fix: no horizontal overflow and no sub-48px
targets at all four widths; mobile phone 170-632px, totals
642-754px, primary CTA 764-816px, all above the 844 fold;
queue focus lands on the deal card, Done focus lands on the card
instead of body, timeline aria-controls present, search finds
lost reason, ledger reads "Proposal · $12,000 · Send revised
proposal · due 25 Dec". Spend $0. Q5 live PARTIAL, channel only.

## 2026-12-22 pro-level lane round 2, close date distinct

Cap $0.05 stated first, spend $0, no model call. Chosen from the pro
queue as highest value: expected close date was conflated with the
next-step due date, worst in CSV import where HubSpot/Salesforce
"Close Date" mapped to due_date, so every imported forecast read as
an overdue promise. Fixed end to end: close_date event field with
extraction rules (signing/closing date only, never copy due into it
or it into due), engine store/facts/uncertain/invalid queueing,
slip kept as sourced timeline facts, digest slipped-close and
closing-in-14-days lines with weighted value, review sections,
queue/search/timeline/roster/export closes annotation, CSV import
Close Date to close_date and export round-trip, answer --close-date,
demo sample slipped plus closing deals, mockup close dates with
slipped stamp and digest sections. Dogfood messy week CLI: Dana
$48k waiting on legal, close slipped 20 Dec to 15 Jan on timeline;
Sofia $21.5k close date slipped still open, not blamed as overdue
promise; Tom closing 29 Dec weighted $800. Bark found and fixed:
review clear sentence contradicted its needs line on closing.
Six regression tests, one incumbent-header test corrected to new
truth. Tests 207/207 root and repo (engine 193), scorer 4/4, six
engine copies identical. Rescore published events, no spend:
run4 97.92%, held-out 97.73%, fresh 97.73%, gate pass, duplicates
0, no claim change. Queued pro gaps now: won vs collected,
champion/economic buyer, age in stage, coverage vs target.
Q5 live PARTIAL channel owner-gated.
Pushed 9f64e09fa53ccd1420a3339e356e60fb81061ae7, live README read back verified.

## Pro round3 2026-12-22: won vs collected
- Signed won distinct from paid: payment_status uninvoiced|invoiced|paid plus invoice_due_date across extraction (INTAKE-PROMPT/EXTRACTION/SKILL), engine, digest, review, totals, timeline, search, export/import, demo, mockup.
- Won with no payment stated defaults uninvoiced, never collected. Paid in full implies won. Deposit is not paid (prompt). Payment never moves backwards on a stale forward; unknown status queues.
- Digest money lens: overdue invoice = owner chase (Start here), won not invoiced = owner send, invoice not yet due = waiting on them. Totals split won into collected/outstanding, invoiced outstanding, uninvoiced won. Review win rate states collected vs outstanding; review sections partition, clear sentence never contradicts.
- Dogfood demo: Sam Lee won $6,000 invoiced due 2d ago leads digest "Start here: chase payment", totals collected $0 outstanding $6,000.
- Tests 218/218 root+repo (engine 204, 6 new), scorer 4/4, six engine copies identical. Rescore unchanged 97.92/97.73/97.73 gate pass. Spend $0/$0.05.

## Pro round4 2026-12-22: champion/economic buyer + age-in-stage
- Chosen two of three queued: champion/economic buyer and age-in-stage over pipeline coverage vs target (coverage needs an owner target input surface; deferred, still queued).
- Roles: champion + economic_buyer event fields across extraction (INTAKE-PROMPT/EXTRACTION/SKILL, named-in-role only, title alone is not a name), engine store/facts/uncertain queueing/answer --champion/--economic-buyer, digest negotiation-nobody-named-to-sign + no-champion lens, review sections, timeline/search/roster/export-import (14 CSV columns, Decision Maker/Budget Owner headers), demo, mockup. Evidence gate extended: a role name not named in the evidence quote stores nothing, same as an invented amount.
- Age-in-stage: stage_since stamped on creation, stage change, paid-implies-won, and import; legacy deals derive it from the last dated stage fact, never last touch. Limits discovery/qualified 21d, proposal/negotiation 14d. Stuck (touched, not moving) is distinct from stale (no touch); row-level flags ride wherever the deal is listed so a due-soon row cannot hide its warning. Digest/review stuck sections, timeline in-stage-since, mockup stageSince + advance stamps.
- Dogfood bark found and fixed: stuck/no-buyer counts in the needs line while the only row sat under due-soon with no visible flag; flags now stamp the row itself. Invented economic buyer refused by evidence gate; real champion stored, timeline shows her name and in-negotiation-since.
- Tests 226/226 root (engine 212, 8 new), scorer 4/4, six engine copies identical, mockup JS node --check clean (no Playwright in this shell, interactive click not re-verified). Rescore unchanged 97.92/97.73/97.73 gate pass duplicates 0. Spend $0/$0.05. Push next. Next pro queue: pipeline coverage vs target. Q5 PARTIAL channel owner-gated.

## 2026-12-22 pro-level lane B, real OpenClaw lived week
Gateway/proxy restarted tracked, mock only, cap $0.15, measured
about $0.120 (56 requests, 769,049 prompt, 7,623 completion).
Run 1: 6/7 world-state assertions, cron digest produced,
not-delivered channel boundary. Barks fixed: conditional amount
silently replacing confirmed amount (now queues question, answer
stores), won stale send-contract Start here (clears unless stated
follow-through; re-emitted contract next dropped), agent claiming
stored via memory note and store landing in skill folder (skill
hard rule: engine CLI, workspace-root store, no stored claim
without ok). Run 4 T1-T6 all pass live incl hedge held; T7 won
applied then proxy cap hit on retries, reply unproven that run.
Tests 227 root, engine 213. LIVE-PROOF updated. Push next.

## Pro round5 2026-12-22 06:38 loop: pipeline coverage vs target
Last pro-queue item. Bark: totals answered open/weighted/won but not
"is the pipeline enough to hit my number", and no target surface
existed. Shipped owner `target` command (set amount/currency/by,
bare reports, --clear, one undo each way, plain errors): coverage =
open pipeline in target currency over still-to-win (target minus
signed won), raw and weighted by stage odds, attainment and
collected stated, under-3x cover and past target date said plainly,
other currencies never count, no target means no coverage claim.
Line rides totals markdown so digest and totals agree; totals JSON
carries coverage object. Dogfood demo: $50,000 by 31 Jan, won $6,000
(12%, collected $0), still to win $44,000, cover 0.73x raw 0.31x
weighted, under 3x warning. Tests 231/231 root+repo (engine 217,
4 new), six engine copies identical. Spend $0/$0.05. Q5 PARTIAL
channel owner-gated.

## Pro round5 completion 2026-12-22: period, gap, deals needed
- Core coverage landed in the 06:38 loop run (target command, raw
  and weighted coverage in digest/review/totals). This lane closed
  the remaining pro surface: `--period month|quarter|year` so the
  whole owner input is "target 50000 this quarter" (window and end
  date derived; only wins dated inside the window count toward it,
  undated wins excluded and named in the line, prior-period wins
  never flatter the number).
- Gap math a pro acts on: gap to the usual 3x cover in money and
  in deals at the owner's own average open deal (no open deals =
  no invented average, said plainly), plus weekly pace needed
  when a target date exists. Coverage JSON carries gap_to_3x,
  avg_open_deal, deals_needed_for_3x, weekly_pace_needed,
  won_undated_excluded.
- Demo sample now carries a stated sample target ($50,000 by
  +40d): digest shows 0.73x raw, 0.31x weighted, gap $99,700,
  about 13 deals at $8,075 average, pace $7,700/week. Mockup
  totals carry the same coverage line computed live from mock
  state with engine stage odds, sample target named on its face.
  SKILL chat mapping: owner states a number, never invent one.
- Dogfood: quarter target with a November win counted, August
  win excluded by window test; no-target store still claims
  nothing. Tests 238 root / 234 repo (engine 224, 3 new), six
  engine copies identical, mockup JS node --check clean.
  Rescore published events unchanged 97.92/97.73/97.73.
  Spend $0/$0.05. Q5 PARTIAL channel owner-gated.

## 2026-12-22 Droid P2/P3 fix lane3

Review snoozed contradiction: a snoozed overdue deal made the
weekly review claim "nothing overdue on you" beside its own
snoozed row, with a blank summary. Review now prints
"Parked: N snoozed, first back <date>" and suppresses the
needs-you clear claims while anything is snoozed. Delete now
sweeps orphan questions (deal_id, person_id, or
merge_candidate_id pointing at a deleted record) and reports
questions_removed. Correct on a won/lost deal now requires
--confirm <deal-id>, same confirmation as delete, so closed
money cannot be restated by a relayed correction; open deals
unchanged. Stale benchmark: fresh-fixture full-contract saved
events rescored under the current engine at core 97.73%,
all-field 98.18%, 0 questions (first published 90.91% before
the January-roll and stale-next fixes); BENCHMARK and README
corrected with the old number named, fresh-full-score.json
regenerated, no model spend. SKILL wrapper truth:
scripts/nextaction.py is a full engine copy, not a thin
wrapper; SKILL, README, and score.py now say so. Demo nits:
sample events carry evidence so the evidence gate stores them
(demo was silently empty), --reset with --remove refused,
build() refuses a non-demo file directly, copy-paste paths
shell-quoted. Wizard nits: missing/non-executable --openclaw
not claimed found, --timeout below 1 refused, cron presence
parsed by exact job name not substring, channel-unreadable
gives the owner step, cron command shell-quoted.
live_proxy: exact routes only (suffix paths cannot spend,
query strings work), Content-Length missing/non-numeric/
negative/huge refused 413 with an 8 MB bound, non-object JSON
refused, cap counter and token totals lock-guarded under
ThreadingHTTPServer, non-integer max_tokens capped. Tests:
257 root discovery OK (engine 237), new regression tests for
each item. Spend $0. Q5 live PARTIAL, channel owner-gated.

## Droid P1 lane2 2026-12-22: CSV restore identity + setup mode
- Bark reproduced: two same-name contacts merged into one person
  left two deals sharing a title (untitled or "Website"); export
  carried no identity, so restore merged by person+title and
  dropped the second deal, open $4,000 -> $1,000.
- Export now leads with deal_id,person_id (16 columns). Import
  treats ids as identity: preserved on restore, seq counters bump
  past imported ids, same-name contacts stay apart, re-import is
  a no-op (snapshot-identical), a deal_id belonging to a different
  person/title is skipped and reported with no orphan person, an
  id-less row against duplicate titles is skipped and reported
  instead of merging into an arbitrary deal, malformed ids are
  bad rows, pre-identity exports still restore.
- setup.sh was 100644 on GitHub (verified by public clone), so
  ./setup.sh failed on a fresh clone. The GitHub connector's
  push_files carries no file mode, so the mode cannot be set
  through it; docs and demo now lead with `bash setup.sh`, and
  setup.sh restores its own executable bit on first run
  (verified from a 644 copy). Local copies are executable.
- Tests: 5 new CSV identity tests; TestCsvImport 19/19 on the
  synced tree. Spend $0. Q5 PARTIAL channel owner-gated.

## Droid P1 lane1 2026-12-22: evidence gate is not opt-in
- Bark: omitting `evidence` and `source_text` stored amount, won
  stage, paid status, and champion/economic buyer unchecked. Now a
  forwarded event claiming any of those without both fields stores
  nothing (no person, deal, or question). Only an apply explicitly
  marked `--owner-channel` (owner's own words) bypasses; the
  `owner_confirmed` flag inside forwarded JSON does not.
- Conditional amount: quoting only "$15,000" out of "might stretch
  to $15,000" is refused; the quote must keep the hedge, then the
  existing conditional-change question applies.
- P2: phone extension numbers state no amount ("ext 4500",
  "extension number 4500", "x4500"); a real amount in the same
  sentence still passes. Strict JSON at every boundary: NaN,
  Infinity, and overflow floats (1e999) are unreadable input in
  event stdin, store load, restore, undo snapshot, and scorer;
  output dumps refuse non-finite values; a non-finite amount via
  the direct API is rejected storing nothing.
- Backward compat: published benchmark events predate the gate.
  The scorer replays those through an internal legacy path and
  counts them (`legacy_replay_events`); rescore unchanged
  97.92/97.73/97.73 with 17/15/16 legacy events. Legacy rescore
  does not prove current intake passes the gate, stated in
  BENCHMARK.md and scorer output. Demo and wizard self-test now
  carry evidence like real intake.
- Tests: 5 new gate tests; root discovery 257 OK, engine 237,
  scorer 4/4. Spend $0. Q5 PARTIAL channel owner-gated.

## Loop 2026-12-22 07:32 WIB: review win rate per currency
- Owner bark on fresh surfaces: weekly review summed closed money
  across currencies into dollars (IDR 60,000,000 paid win + $3,000
  loss read "$60,003,000 closed value"), its clear sentence said
  "Nobody is past their date" while a deal was overdue on the
  owner, and one overdue invoice read "1 invoices overdue".
- Fixed: win-rate money grouped per currency (won/closed/collected/
  outstanding each in its own currency, single-currency wording
  unchanged), waiting clear label is "no customer is past their
  date", invoice count singularizes. One regression test, one
  existing assertion corrected to the singular truth.
- Tests: root discovery 258 (1 pre-existing assertion updated),
  engine 238, six engine copies identical. Spend $0/$0.05.
  Q5 PARTIAL channel owner-gated (openclaw channels add).

## Live efficiency lane 2026-12-22
- Diagnosis from lived week: base harness about 9.2k prompt tokens,
  skill read added about 3.2k, history/tool outputs re-sent every
  call, mean 13,733 prompt tokens per call over 56 calls.
- Shipped: SKILL.md 15,193 -> 7,036 chars with REFERENCE.md for
  rare surfaces, `prep` one-call intake (prompt + delimited
  roster), engine-written one-line `relay` on apply, verbatim relay
  contract for digest/queue/timeline/review/search, timeline
  same-day recorded order, placeholder "None" optional fields mean
  absent, already-won re-confirm clears pre-close next. Four
  regression tests.
- Live, cap $0.08, measured about $0.040: two fresh sessions
  misrouted to generic task/cron/memory, store empty, claimed
  stored. Description strengthened (always this skill first, never
  generic tools for customer messages). After gateway restart the
  forward routed to engine correctly (Maya negotiation $4,500 due
  25 Dec) but took 8 calls, gateway tick timeout, proxy cap 429
  retries. Timeline verbatim still unproven live. Detail in
  LIVE-PROOF.md. Q5 PARTIAL channel owner-gated.

## 2026-12-22 current-intake proof lane (evidence gate mandatory)
Fresh single-message extraction, mistral-small-2603, roster deal context, evidence+source_text required, cap $0.15 stated first, spend $0.1494 list incl one pipe-truncated partial run. Measured core: fixture 77.08 -> 83.33 -> 87.50 across general prompt fixes, held-out 88.64 gate fail dup 3 totals exact, fresh 93.18 gate pass dup 0. Compliance 100% evidence/source presence final runs, legacy replay 0, median latency 1.81-2.01s. Fixes: prompt identity-first rewrite, examples carry evidence, same-month date year, hedged budget stores, no invented titles, roster amount not re-emitted, retry-once runner, unique-surname resolve, company never alias, evidence-verified low-confidence stores identity queues storable fields. Rescore saved events: fixture 93.75 gate pass dup 0, held-out/fresh unchanged. Variance same-prompt unmeasured, cap spent. Tests 261 root+repo, engine 241, scorer 4/4. BENCHMARK section published, pre-gate means labelled not current accuracy.

## Loop 2026-12-22 08:32 WIB: mockup needs line counts every actionable deal
- Owner bark on demo + mockup: mockup digest needs line counted only
  overdue, due today, and a waiting question, so clearing those read
  "Nothing needs you today" while an overdue invoice, a stale deal,
  a no-due-date deal, and a negotiation with nobody named to sign sat
  in the list below. Hero snapshot hid the same four.
- Fixed mockup only (parallel accuracy/routing lanes own the engine
  this hour): needs line counts every actionable section as distinct
  deals with the category breakdown, question-only state stays plain,
  hero matches the starting ledger (9 deals, verified by running the
  section logic in node: D07 invoice, D02/D01/D04 overdue, D05/D06 due
  today, D08 stale, D09 no due date, D03 nobody named to sign), and
  the invoice clear label now says "waiting to come due" so it cannot
  contradict an overdue invoice. Mockup tests 3/3 root and repo.
- Pushed ed3dfd57d3397e51d4d45840c921d6c08a12ddaf (mockup/index.html,
  test_mockup.py), read back. Spend $0/$0.05. Q5 PARTIAL channel
  owner-gated. Queued bark: engine digest/review Needs-you category
  counts sum past the distinct deals (demo 11 counts, 5 deals + 1
  question); lead with distinct count next engine-free run.

## Loop 2026-12-22 08:39 WIB: Needs-you counts distinct deals
- Owner bark on demo digest/review: category counts summed to 11
  over 5 deals plus 1 question (Sam invoice + due soon, Priya stale
  + slipped close + stuck, Ana closing + nobody named to sign), so
  the morning read twice as big as it is. Mockup fixed this at
  08:32; engine still inflated.
- Fixed shared `_needs_you_line`: when categories overlap, lead
  with distinct deals and questions, breakdown in parentheses
  ("Needs you: 5 deals and 1 question (...)"). No overlap keeps
  the plain category line. Digest and review both use it; one
  regression test, one existing digest needle updated to the new
  truthful line. Tests 274/274 root and repo, engine 242/242,
  six engine copies identical. Spend $0/$0.05. Q5 PARTIAL channel
  owner-gated (openclaw channels add), never faked.

Routing reliability lane 2026-12-22: wizard writes idempotent
AGENTS.md routing block (backup once, stale replaced, owner text
kept, part of live-ready), setup.sh points to wizard, engine
confirm --source-msg-id verify-after-claim, SKILL intake relays
stored only on confirm ok. Live rerun fresh store 2 fresh
sessions 5 turns routing 2/2 (was 0/2), timeline+digest verbatim
live, 28 calls 367,537/3,091 tokens about $0.057 of $0.08 cap,
forwards 87-107s bark latency, runtime restart mid-run resumed
from store. Tests 274/274 root+repo, engine 251. Push next.
Q5 PARTIAL channel owner-gated.

## Loop 2026-12-22 08:48 WIB: queue ranks earliest obligation
- Owner bark on demo: digest Start here said chase Sam Lee's
  overdue invoice (due 20 Dec), but the follow-up queue listed
  only his future kickoff (23 Dec) at #3, and review hid the
  invoice chase behind the due-soon listing. One row per deal
  keyed on due_date alone made the earlier money obligation
  invisible on the ranked surface.
- Fixed queue(): one row per deal ranked by its earliest dated
  obligation (next action vs invoice chase), the other rides as
  also_next_action/also_due_date and prints in queue, digest
  invoice line, and export. Digest buckets exclude
  invoice-primary rows so the customer's late payment never
  counts as overdue-on-you money; review now shows the invoice
  chase section. Won uninvoiced with a dated kickoff annotates
  send invoice. Two regression tests. Tests 276/276 root and
  repo, engine 253/253, six engine copies identical. Spend
  $0/$0.05. Q5 PARTIAL channel owner-gated, never faked.

## Loop 2026-12-22 08:58 WIB: search/timeline lead with earliest obligation
- Owner bark on demo: queue/digest/export led with Sam Lee's overdue
  invoice chase (due 20 Dec), but search and timeline still led with
  his future Kickoff call (23 Dec); timeline hid payment entirely, and
  a won uninvoiced undated deal showed no send-invoice action at all.
- Fixed root: one `_obligations` helper now feeds queue, search, and
  timeline; `_deal_row` carries obligation/earliest/also fields, and
  search/timeline markdown lead with "next: chase payment · invoice
  due 20 Dec · also Kickoff call due 23 Dec". Won uninvoiced undated
  reads "next: send invoice · no due date". Two regression tests.
  Tests 278/278 root, six engine copies identical. Spend $0/$0.05.
  Q5 PARTIAL channel owner-gated, never faked.

## Accuracy recovery lane 2026-12-22
- Diagnosed current-intake saved events (87.50/88.64/93.18 core,
  gate fail 2 of 3): identity salvage (company cross-contamination
  and same-domain email variant queue only the conflicting field),
  surname/full-name resolution via email domain, hedged/approved
  amount certainty, next-action trailing date/time strip, prompt
  9,151 -> 5,472 bytes with every-message and company-capture
  rules, roster payload trim. Rescore saved: fixture 97.92 gate
  pass totals exact, held-out 90.91 dup 1 gate fail, fresh 93.18
  totals exact.
- Fresh same-prompt repeats, evidence mandatory, cap $0.20 stated
  first, spend $0.2001 total including two diagnostic prompt
  iterations (37.50% empty-events, 72.92% company-omission, both
  published) and fresh rec3 aborted at cap guard no score.
  Fixture mean 93.75 gate 2/3, held-out mean 100 gate 2/3, fresh
  mean 97.72 over 2 scored gate 0/2 amount. Duplicates 0 all
  scored. Rescore final engine: fixture 95.14 gate 2/3, held-out
  100 gate 3/3, fresh 95.45/100 gate 2/2, open $88,200 vs $98,300
  conditional-scope amount queues.
- Tests 280/280 root+repo, engine 257, six engine copies
  identical. Push next. Q5 PARTIAL channel owner-gated.

## Loop 2026-12-22 09:19 WIB: mockup digest one row per won deal
- Owner bark on mockup (parallel amount lane held engine files):
  Tom Becker appeared twice, overdue invoice chase and again under
  Won follow-through with his future kickoff, while the engine
  shows one row ranked by earliest obligation. Mockup parity gap.
- Fixed digestSections: won follow-through row only when paid;
  invoice chase/send/wait rows carry "; also kickoff booked due
  22 Dec". One regression test, mockup tests 4/4 root+repo, JS
  syntax checked. Full suite 286 with 8 failures + 1 error in
  both copies from the parallel amount lane mid-edit, not this
  change. Pushed ef64eed (mockup + test only), live head read
  back. Spend $0/$0.05. Q5 PARTIAL channel owner-gated.

## Loop 2026-12-22 09:28 WIB: mockup totals overdue split
- Owner bark on mockup totals (parallel amount lane held engine):
  digest said 1 invoice overdue + 3 overdue + 2 due today, but the
  totals strip read "3 overdue · 5 due now" — due-now double-counted
  overdue+today and Tom Becker's $2,500 overdue invoice was nowhere
  in the money. Won/lost non-USD was silently dropped from the
  dollar total while open named it.
- Fixed renderTotals: overdue money stays overdue-on-you, sub reads
  "3 on you (1 amount unknown) · 2 due today · plus 1 invoice
  overdue, $2,500 to chase" (node-harness verified on seed);
  won/lost other currencies named "also won/lost: + IDR … (never
  added to dollars)", harness-verified with IDR 60,000,000 won and
  IDR 5,000,000 lost. One regression test, mockup tests 5/5 root
  and repo. Spend $0/$0.05. Q5 PARTIAL channel owner-gated.

## Amount certainty lane, 2026-12-22 09:18 WIB

Standing gate failure from accuracy recovery: conditional-scope
budget ("budget $10,100 if it can be automated") queued behind an
owner question, fresh open $88,200 vs $98,300 expected. Diagnosis:
model marked it uncertain at 0.8; engine hedge-clear recognised
hedge/approved wording only. Owner answer flow verified working
(answer --yes stores held amount sourced, one undo). Fix:
stated-budget certainty engine-owned for hedge/approved/scope-
conditional constructions; uncertainty clears only when evidence
states exactly the claimed amount as a budget, no conflicting
amount, no approval-conditional wording (if finance approves,
depending on the board, checking with partner, pending approval),
not a per-unit rate. Plain uncertain, conditional, conflicting,
and rate amounts still queue. Prompt states scope-conditional is
certain, conditional means amount/approval waits on a decision.
A broader blanket override was tried, failed 8 existing trust
tests, and was narrowed before measuring. Runner prefix bug lost
one completed run's events; runner now strips benchmark/ prefix.
Rescore saved rec events: fresh amount 100%, gate pass, open
$98,300 exact. Fresh repeats 2 per fixture, mistral-small-2603,
evidence mandatory, legacy 0: core and amount 100% all six,
gate 6/6, duplicates 0, questions 0, totals exact every fixture.
Scored cost $0.1068, aborted attempts est $0.030, lane est $0.137
of $0.15 cap stated first. Tests 287/287 root+repo, engine 262,
scorer 4/4, six engine copies identical. Q5 PARTIAL channel.

## Loop 2026-12-22 09:38 WIB: mockup draft refuses without next step
- Owner bark on mockup (parallel amount lane held engine, pushed
  4c855d9 mid-run): Done clears next/due, then Generate draft wrote
  "Next step on my side: , at the $6,800 we discussed" with facts
  "next: ," and Approve enabled. A lost deal selected the same way
  got an invented follow-up. Reproduced in node harness before fix.
- Fixed generateDraft: lost or no-next deals get no draft, stale
  draft from another deal cleared, approve/reject disabled, plain
  reason with stored facts. Normal draft unchanged (harness).
  One regression test, mockup tests 6/6 root and repo, JS syntax
  checked, copies identical. Pushed 6fa3216 (mockup + test only),
  live head and test file read back. Spend $0/$0.05. Q5 PARTIAL
  channel owner-gated, never faked.

## Loop 2026-12-22 09:49 WIB: mockup terminal stage clears pre-close promise
- Owner bark on mockup (parallel unseen-fixture lane held engine/
  benchmark): Advance-to-Won kept Nina Patel's "Send revised terms"
  due 21 Dec, so the digest read "signed, send invoice; also send
  revised terms due 21 Dec"; Mark-lost kept Maya Chen's "Send
  proposal". Reproduced in node harness. Engine already clears
  next/due on terminal stage; mockup did not.
- Fixed advance/lost handler: Won/Lost clears next, due and snooze,
  status line names the cleared step and the real follow-through;
  deal card no longer renders blank "Next:" for closed deals
  (lost / invoice sent / paid / send invoice wording by payment
  state). Harness re-verified: Nina digest note now plain "signed,
  send invoice", Maya next empty. One regression test, mockup tests
  7/7 root and repo, JS syntax checked, copies identical.
  Spend $0/$0.05. Q5 PARTIAL channel owner-gated, never faked.

## Unseen fixture lane, 2026-12-22 09:40 WIB
- Independent generator agent (schema brief only, no fixtures/prompt/engine read) invented fixture-unseen: 46 messages, 10 deals, sealed sha256 in SEAL.md before extraction. ministral-14b attempt failed validation ($0.0013), retry timed out no usage. Final owner summaries make it tidier than real threads; 2 names/2 amounts coincide with prior fixtures; stated in BENCHMARK.
- Fresh repeats mistral-small evidence mandatory: before fixes core 85.00/92.50/75.00 gate fail dup 3/2/3 extra 3/2/3. Classes: meta sender as person, revised amount omitted, stated loss no stage, person-only phantom deal. Injection never landed.
- General fixes prompt+engine salvage from checked words, person-only no phantom deal, 5 regression tests. Rescore before-fix events core 100/95/100 totals exact. Fresh after-fix repeats core+amount 100% x3 totals exact, gate fail dup 1 (chatter sender recorded, scorer counts duplicate), questions 2/1/1.
- Lane scored cost $0.1131/$0.15 cap. Tests 294 root, engine 267. Q5 PARTIAL channel owner-gated.

## Loop 2026-12-22 09:58 WIB: mockup Done on won deal status truth
- Owner bark on mockup (parallel unseen-fixture lane held engine/
  benchmark, pushed 18f02c2 mid-run): Done on Tom Becker's won
  kickoff said "the deal shows under no due date", but that section
  is open deals only; his overdue $2,500 invoice chase still leads
  the digest. Reproduced from seed logic before fix.
- Fixed Done status: won deals name the money side (overdue chase /
  invoice waiting / send invoice / decide follow-through by payment
  state), open deals keep the no-due-date landing, blank finished
  step reads "the dated promise". One regression test, mockup tests
  8/8 root and repo, JS syntax checked, copies identical. Pushed
  4551b60 (mockup + test only), live head read back. Spend $0/$0.05.
  Q5 PARTIAL channel owner-gated, never faked.

## Unseen gate duplicate lane, 2026-12-22 10:02 WIB
- Decision: both sides wrong. Deal-less lead is legitimate, scorer
  calling it duplicate was a lie; name-only chatter from unknown
  sender is not a CRM record, engine storing it polluted roster.
- Engine: unknown name-only person-only stores nothing, plain relay,
  no undo snapshot; known chatter touches, never which-deal queue;
  unknown with company/email lands deal-less lead; owner channel
  records. Prompt/extraction state rule, never invent company/deal
  to force record.
- Scorer: duplicate_people = unmatched split-identity lookalikes
  (name/alias/fragment); extra_contacts and extra_people_with_deals
  reported separately; expected "contacts" match; gate still dup +
  extra deals zero, extra_contacts published not gated.
- Rescore unseen1-6 saved events: core 100/95/100/100/100/100,
  gate pass all six, dup/extra contacts 0; unseen2 lost total $0 vs
  $6,500 expected, gate does not check lost totals, published.
- Fresh unseen7 mistral-small cap $0.08: core+amount 100%, gate
  pass, dup 0, extra contacts 0, q1, totals exact, legacy 0,
  cost $0.0180, median 1.86s. Chatter event stored nothing.
- Tests 298 root, engine 270, scorer 7/7, six engine copies
  identical. Q5 PARTIAL channel owner-gated.

## Scorer gate totals lane 2026-12-22
Claim gate now requires open/won/lost totals exact (tolerance 0)
plus core/amount >=0.9, duplicates and extra deals zero;
expected_totals/totals_exact/totals_delta/extra_contacts published
in every score. Rescored all 59 published event files: 36 gate
pass, 41 totals exact, extra_contacts 0 in all; totals check alone
flips six old-formula passes to fail (unseen2 lost -$6,500,
rec1-heldout open -$12,400, rec3-fixture open -$12,500 lost
-$2,500, roster-compact-heldout open -$10,450 won +$10,450,
roster-context2-heldout open -$9,800, run3 open -$9,500).
unseen1,3-7 still pass. Tests 298 root+repo, scorer 10/10. Spend $0.

## Loop 2026-12-22 10:10 WIB: mockup paid preset is collected
- Owner bark on mockup (parallel scorer-gate lane held scorer/
  benchmark): Nina preset "paid the $4,000 invoice!!" set Won but
  never payment=paid, so digest said "Won, not invoiced yet /
  Send invoice" and totals counted $4,000 outstanding, $0
  collected. Reproduced from preset logic before fix.
- Fixed preset apply: payment paid, invoiceDue cleared, note says
  no invoice is sent to someone who already paid. Her undated
  "Book kickoff" now surfaces under Won follow-through ("paid, no
  due date") instead of vanishing once the send-invoice row is
  gone. One regression test, mockup tests 9/9 root and repo, JS
  syntax checked, copies identical. First push restarted the
  service, nothing landed, verified; retry pushed e15086e
  (mockup + test only), live head read back. Spend $0/$0.05.
  Q5 PARTIAL channel owner-gated, never faked.

## Loop 2026-12-22 10:40 WIB: review clear line vs overdue invoice
- Owner bark on fresh demo store: weekly review listed Sam Lee's
  $6,000 invoice 2d overdue, then closed "No customer is past
  their date, every won deal is invoiced or paid, no invoice is
  waiting..." An overdue invoice is both. Reproduced before fix;
  an older currency test even asserted the false clear label.
- Fixed review clear labels: overdue invoices suppress the
  waiting-on-them and invoices-waiting clear claims. Regression
  test added, stale assertion corrected. Tests 300/300 root and
  repo, six engine copies identical. Spend $0/$0.05.
  Q5 PARTIAL channel owner-gated, never faked.

## Loop 2026-12-22 10:48 WIB: CSV export keeps email + lost reason
- Owner bark (next-resume): export claimed to restore the pipeline
  but dropped contact email and lost_reason; reproduced on fresh
  store (Maya lost $5,000 "Budget freeze until Q2" restored with
  email None, lost_reason None).
- Fixed: export carries email + lost_reason columns (18 total),
  previous 16-column and legacy exports still recognised as own
  exports and restore; README column claim corrected. Regression
  test incl re-import no-op. Tests 301/301 root and repo, six
  engine copies identical. Spend $0/$0.05.
  Q5 PARTIAL channel owner-gated, never faked.

## Loop 2026-12-22 10:58 WIB: digest Start here matches queue top
- Owner bark on fresh demo store: digest Start here chased Sam Lee's
  invoice 2d late while queue top was Maya Chen's promise 3d overdue
  on the owner. Reproduced before fix; the invoice lens won Start
  here unconditionally, queue ranked purely by days overdue.
- Fixed: one ranking rule, most days overdue wins and amount breaks
  ties, whichever lens listed the obligation. Demo Start here now
  Send revised quote, Maya Chen, matching queue top; invoice still
  leads when it is the most overdue. Regression test covers both
  directions plus the amount tiebreak. README engine count 270 to
  273 corrected. Tests 302/302 root and repo, six engine copies
  identical. Spend $0/$0.05.
  Q5 PARTIAL channel owner-gated, never faked.

## Loop 2026-12-22 11:08 WIB: risk flags on every human surface
- Owner bark on fresh demo store: digest/review flagged Ana Ruiz
  negotiation "nobody named to sign" and Priya Nair stuck 25d, but
  search, timeline and markdown export listed both deals with
  champion only and hid the warnings. _risk_bits claimed "wherever
  it is listed"; only digest/review/queue-dated used it. Export
  also left champion/signs unescaped in the table flag.
- Fixed: search/timeline/export/queue-unscheduled all render
  _risk_bits; search/timeline thread today (CLI --today) so stuck
  computes instead of days_in_stage null. Test caught export
  undated/closed tables computing the flag and dropping it; flag
  now rides the next-action cell there, and lost deals show their
  lost reason in export. Regression assertions added to
  test_negotiation_without_buyer_flagged_everywhere (now actually
  everywhere). Tests 302/302 root, six engine copies identical.
  Spend $0/$0.05. Q5 PARTIAL channel owner-gated, never faked.

## Loop 2026-12-22 11:18 WIB: totals read as of the given today
- Owner bark on fresh demo store: digest --today 2027-02-15 quoted
  "Pace: win about $7,700 a week" for a target that ended 31 Jan,
  because totals_markdown dropped today and read the server date;
  totals/verify CLI had no --today at all. Reproduced before fix.
- Fixed: today threads through totals/totals_markdown/verify and
  digest/review/export callers; totals and verify accept --today.
  Past-target surfaces now say "target date passed 15d ago" with no
  pace. Regression test covers totals/digest/review. Tests 303/303
  root and repo, six engine copies identical. Spend $0/$0.05.
  Q5 PARTIAL channel owner-gated, never faked.

## Loop 2026-12-22 11:28 WIB: review clear line drops invoiced all-clear
- Owner bark on fresh demo store (next-resume): review at
  2027-02-15 listed Sam Lee's invoice overdue since 20 Dec, then
  closed "every won deal is invoiced or paid" in the same page.
  Reproduced at 22 Dec too; invoiced is not collected, so the
  all-clear contradicted the chase section above it. The 10:40
  fix suppressed the waiting labels but missed this one.
- Fixed: overdue invoices also suppress the "Won, not invoiced
  yet" clear label. Regression assertions added to
  test_review_overdue_invoice_not_claimed_clear at both dates.
  Tests 303/303 root and repo, six engine copies identical.
  Spend $0/$0.05. Q5 PARTIAL channel owner-gated, never faked.

## Loop 2026-12-22 11:38 WIB: search days_overdue tracks earliest obligation
- Owner bark on fresh demo store: search Sam Lee JSON said
  days_overdue -1 (kickoff due tomorrow) while queue/digest said
  his invoice was 2d overdue. _deal_row computed days_overdue
  from due_date alone; an invoice-only deal dropped the field
  entirely. Reproduced before fix.
- Fixed: days_overdue computes from the earliest dated
  obligation, the same date queue ranks by. Regression
  assertions on search/timeline plus invoice-only deal in
  test_search_and_timeline_lead_with_earliest_obligation.
  Tests 303/303 root discovery, engine 274/274 root+repo, six
  engine copies identical. Spend $0/$0.05.
  Q5 PARTIAL channel owner-gated, never faked.

## Loop 2026-12-22 14:06 WIB: search/timeline accept the ids they print
- Owner bark on fresh demo store: search and the waiting question
  name Sam Lee as p005 (deal d005) so the owner/agent can
  disambiguate the two Sams, but `timeline p005` answered "no
  contact matches" and `search p005`/`search d005` returned [].
  The printed identifier was a dead end. Reproduced before fix.
- Fixed: search matches an exact person or deal id (case-insensitive,
  matched_on "id", ranked first); timeline rides on search, so
  `timeline p005` opens Sam Lee. Partial ids still match nobody,
  so "p00" cannot pull half the store. Regression assertions in
  test_search_partial_alias_company_and_miss. Tests 303/303 root
  and repo discovery, six engine copies identical. Spend $0/$0.05.
  Q5 PARTIAL channel owner-gated, never faked.

## Loop 2026-12-22 14:18 WIB: mockup clear line never contradicts its rows
- Owner bark on mockup (14:06 lane owned engine, so mockup-only):
  seed digest leads with Tom Becker's overdue invoice chase, yet
  the clear line claimed "Every won deal is invoiced or paid";
  snoozing the three overdue deals added "Nothing is overdue"
  beside the Snoozed row. Reproduced in node harness before fix.
  Engine already suppresses both all-clears (11:28 + snooze rule);
  mockup had neither.
- Fixed: renderDigest filters clear claims when an overdue-invoice
  section exists (drops invoiced-or-paid + waiting all-clears) and
  while anything is snoozed (drops every needs-you all-clear).
  Node harness verified seed and snoozed states. Mockup tests
  10/10 root and repo. Spend $0/$0.05.
  Q5 PARTIAL channel owner-gated, never faked.

## Loop 2026-12-22 14:38 WIB: CSV export names what a restore would lose
- Owner bark on fresh demo store: CSV export imported into a fresh
  store restored all 6 deals and totals, but silently lost the
  $50,000 sales target and the waiting Sam question, while the
  markdown export and README called CSV a restore file. Snoozes
  and contact aliases are likewise uncarried by the format.
  Reproduced before fix (fresh digest: no target line, no question).
- Fixed: csv_restore_gaps() names live losses (target, waiting
  questions, snoozed deals, aliases) only when present; markdown
  export states them, CSV export warns on stderr so the CSV stays
  a clean spreadsheet, README lists the full not-brought-back set.
  Regression test covers clean store (no nag), all four gaps, and
  the deal round trip. Tests 305/305 root and repo discovery,
  engine 275/275, copies identical. Spend $0/$0.05.
  Q5 PARTIAL channel owner-gated, never faked.

## Loop 2026-12-22 14:50 WIB: draft never approvable under another person
- Owner bark on mockup (14:38 lane owned engine, so mockup-only):
  generate Jonah Park's draft, select Maya Chen's deal, replace
  [your name], approve. Outbox entry was labelled "Maya Chen ·
  Website rebuild" holding "Hi Jonah ... at the $6,800 we
  discussed". Reproduced in node harness before fix; the approval
  gate, the product's trust core, labelled one person's words
  with another person's name.
- Fixed: draft text is bound to its deal (draftDealId, persisted);
  switching deals keeps the text but locks approval with a plain
  explanation, approveDraft itself refuses a mismatched owner,
  outbox label comes from the draft's deal, edited-after-approval
  re-enable only on the draft's own deal. Node harness verified
  mismatch (approve locked, outbox empty) and same-deal approval
  still lands labelled Jonah Park. Mockup tests 11/11, suite
  306/306 root and repo. Spend $0/$0.05.
  Q5 PARTIAL channel owner-gated, never faked.

## Loop 2026-12-22 15:13 WIB: surname answer undoable and logged
- Owner bark on mockup: forward Ravi, extract, answer "Ravi Menon".
  The contact completed with no undo snapshot and no ledger entry,
  so one Undo fell through to "add Ravi" and deleted the whole
  deal, question included, instead of reverting the name.
  Reproduced in node harness before fix (undoDepth stayed 1,
  folioSeq stayed 1, Ravi gone after one undo).
- Fixed: resolveSurname snapshots before mutating ("complete
  Ravi's name"), logs ledger + timeline history (owner:answer),
  and snapshots now carry the pending question so undoing any
  answered question (surname or uncertain amount) brings the
  question back instead of dropping it. Harness verified answer,
  undo-to-Ravi with question restored, skip path unchanged,
  uncertain-answer undo. Mockup tests 12/12, suite 307/307 root
  and repo. Spend $0/$0.05.
  Q5 PARTIAL channel owner-gated, never faked.

## Lane C 2026-12-22 15:29 WIB: pro seller journey, HubSpot switch-in fixed
- Timed journey (benchmark/journey-pro-seller.md, runner + 14-row
  HubSpot CSV in benchmark/): import dry-run/real, 4 forwards incl
  hedged amount and uncertain due date, answers, morning digest,
  correct/reschedule/snooze/done, draft gate, backup/corrupt/
  verify/restore/undo. 38 CLI calls, 34.6s machine under load.
- Highest bark: HubSpot export dialect unread. Record ID and Next
  Activity Date ignored, duplicate-title $4,200 deal skipped,
  custom stages dropped whole, 8/14 rows, open USD $27,800 of
  $85,800, digest false dated all-clear, Start here missed the
  $18,500 overdue promise.
- Fixed generally: Record ID identity, Next/Last Activity dates,
  common custom stages, k/m amounts, undated-import digest honesty.
  After: 12/14 rows, open USD $76,300, Start here Sarah $18,500.
  Regression test added. Tests 308/308 root and repo, six engine
  copies identical (scripts copies also caught up the 14:38 fix).
  Spend $0, no push, stack in benchmark/lane-c-manifest.md.
  Q2 PARTIAL unchanged, Q8 PASS strengthened, Q9 PASS unchanged,
  Q10 PARTIAL strengthened. Q5 PARTIAL channel owner-gated.

## Lane A 2026-12-22 15:28 WIB: fresh profile, routing 3/3, wizard owner-step fix
- Fresh profile wizard 128.68s, engine ready, 4 owner steps.
  Live profile 3 fresh sessions routing 3/3, confirm 8 facts
  each, forwards 26-37s at 9-10 calls/~117k prompt tokens,
  timeline 7.5s, cron digest produced, delivery not-delivered
  channel required. Spend about $0.0754/$0.08 cap. Digest
  wall time polluted by my proxy restart, stated in notes.
- Fixed top bark: wizard owner steps dropped --profile and
  store default pointed at cwd, not workspace root. Exact
  commands now printed, regression tests, dogfood clean.
  SKILL intake exactly three tool calls. Tests wizard 11/11,
  wizard+proxy 15/15. Q2/Q3/Q5/Q13 PARTIAL unchanged.
  Q5 channel owner-gated, never faked. No push, stacked.

## Lane B 2026-12-22: adversarial unseen fixture 2, no tidy summaries
- New fixture-unseen2 (46 messages, 11 deals, surname collision plus
  ambiguous surname note, multi-party colleague senders, revised and
  conditional/hedged amounts, chatter, injection, lost, paid-in-full,
  relative/ambiguous dates, no-amount discovery), ground truth
  hash-sealed in SEAL.md before extraction, perfect-input core 1.0.
- Before fixes, 3 fresh repeats: core 75.00% amount 81.82% gate fail
  all, duplicates 1, extra deals/contacts 0, questions 5/5/4, open
  $130,100 vs $129,350 expected, legacy replay 0. Qualified never
  emitted, counter read as proposal, relative dates and their steps
  omitted, no-amount discovery stored no deal, revised amount queued
  at confidence 0.8 leaving stale total, one invented email.
  Injection never stored; conditional amounts queued, base intact.
- General prompt fixes only (stage definitions, owner-step-only
  next_action, relative-day arithmetic, no-amount discovery deal,
  colleague sender is the person, ambiguous surname as written,
  literal-only email, forwarded instruction person-only); prompt
  6,080 to 7,526 bytes, growth stated as dilution risk in BENCHMARK.
  Fix-1 repeats core 90.91/90.91/88.64 gate pass/pass/fail; final
  prompt repeats unseen2b7/b8 core 90.91% amount 100% gate pass
  both under totals-exact formula, duplicates/extra 0, questions 3,
  totals exact open $129,350 won $12,600 lost $5,900, legacy 0.
- Remaining plain: all final core misses are stage got discovery
  (qualified/proposal never emitted for 4 deals), colleague IT
  sender still substituted, ambiguous surname still guessed
  person-only. Engine not edited (Lane C claim inside window);
  patch specs in benchmark/lane-b-manifest.md. Spend $0.144968 of
  $0.15 cap. Tests 310/310 root discovery. No push, stack locally.
  Q6 PASS unchanged, evidence strengthened, stage flip distance is
  the engine regression guard; Q7 PASS unchanged, injection and
  conditional-queue behaviour strengthened. Q5 PARTIAL channel
  owner-gated, never faked.

## Loop 2026-12-22 15:38 WIB: hero morning list renders live, not seed text
- Five-second bark: hero card was hard-coded seed copy ordering
  "Start with Jonah" while the digest below ranked Tom Becker's
  overdue $2,500 invoice first, and it never moved after Done,
  snooze, or adding a deal beside live totals/digest. A pro
  catches that contradiction in the demo path.
- Fixed: hero needs line, top-two rows, and Start-with foot render
  from the same digestSections() state as the digest (digest
  order, invoice chase first), empty state honest. Static pre-JS
  fallback corrected to Tom/Jonah. Mockup tests 12/12 root+repo,
  full suite 310/310 root, JS syntax checked, copies identical.
  Spend $0/$0.05. No push: coordinator batch stack owns push.
  Q13 PARTIAL strengthened, grade unchanged. Q5 PARTIAL channel.

## 2026-12-22 15:48 WIB big-lane engine guards + coordinator batch
Lane B unseen2 standing gaps closed engine-side: stage inference
from checked words (proposal/quote, contract/terms, authority+
budget+timeline), invented-email queue for new identities,
plain revised amount at confidence >=0.8 stores, conditional
still queues. Replay unseen2b7/b8 core 90.91 -> 100, stage 100,
gate pass, totals exact, q3, dup/extra 0. Replay, not fresh
extraction; fresh repeat owed. Tests 314/314 root+repo, engine
280, scorer 10/10. Spend $0/$0.05. Batch push A/B/C/Q13+this next.

## Browser route correction 2026-12-22 16:11 WIB (Gilang check)
- Local headless Chromium exists at
  ~/.cache/ms-playwright/chromium_headless_shell-1255/chrome-headless-shell-linux64/chrome-headless-shell
  and is the route for local mockup QA; cloud browser cannot reach
  local files. Do not claim no Chromium.
- Verified Q13 hero rendered in it: dcFoot "Start with Tom"
  matching digest invoice-first, needs 9 deals; mobile 390x844
  click Done D01 updated hero needs 3 overdue to 2, no-due 1 to 2.

## 2026-12-22 16:13 WIB fresh unseen2 extraction post-guards
- Big-lane unit (grades unchanged three units): unseen2b9 fresh
  single-message extraction, core/all-field/stage/amount 100%, gate
  pass, totals exact $129,350/$12,600/$5,900, dup/extra 0, legacy 0,
  4 questions, aliases 0/3, mean latency 1.70s, spend $0.019671/$0.05.
  Fresh evidence replaces replay-only claim in README/BENCHMARK.
  Tests 314/314 root; CLI fresh-store digest dogfooded. Q6/Q7 PASS
  strengthened, grades unchanged; lowest Q5/Q2/Q13 PARTIAL
  owner-gated channel/setup. One fresh post-guard run, not pass@k.

## Loop 2026-12-22 16:21 WIB: relay format for digest/timeline/review
- Big-lane unit (grades unchanged three units; lowest Q5/Q2/Q13
  PARTIAL owner-gated): Lane A live bark closed. Agent relaying raw
  digest/timeline markdown dropped `#` headers live; intake already
  had a mechanical `relay` line, read surfaces did not.
- `digest|timeline|review --format relay` returns JSON
  `{"ok": ..., "relay": "<exact markdown>"}`; timeline no-match is
  ok false, exit 1, relay carries the plain no-match text. SKILL.md
  digest/timeline/review and REFERENCE cron message now say reply
  with the relay field exactly, nothing before or after.
- Regression test asserts relay equals `--format md` byte for byte
  on all three surfaces plus the no-match case. Tests 315/315 root
  and repo, six engine copies identical, fresh-store and demo CLI
  dogfooded. Spend $0/$0.05. Q5/Q3 PARTIAL strengthened, grade
  unchanged: live re-dogfood of relay fidelity still owed, channel
  still owner-gated, never faked.

## Loop 2026-12-22 16:30 WIB: second fresh unseen2 repeat (pass@2)
- Big-lane unit (grades unchanged three units; lowest Q5/Q2/Q13
  PARTIAL owner-gated): unseen2b10 fresh single-message extraction,
  core/all-field/stage/amount 100%, gate pass, totals exact
  $129,350/$12,600/$5,900, dup/extra 0, 4 questions, aliases 1/3,
  mean latency 1.59s p95 1.81s, 4 evidence rejects recovered on
  retry, spend $0.020064/$0.05. Post-guard fresh evidence now
  pass@2 (b9+b10 both 100%); README/BENCHMARK updated, honest
  limit kept: one self-authored mock fixture, one model, temp 0.
- Tests 315/315 root+repo; fresh-store CLI digest relay dogfooded.
  Q6/Q7 PASS strengthened, grades unchanged; lowest Q5/Q2/Q13
  PARTIAL owner-gated channel/setup, never faked.

## Loop 2026-12-22 16:39 WIB: Salesforce Currency ISO Code import
- Big-lane unit (grades unchanged three units; lowest Q5/Q2/Q13
  PARTIAL owner-gated; no gateway/proxy running so live relay
  re-dogfood deferred plainly, not faked): pro seller journey
  switching from Salesforce with a realistic export
  (benchmark/journey-salesforce-export.csv, 4 rows, USD/EUR/IDR).
  Bark reproduced before fix: `Currency ISO Code` was an ignored
  column, so IDR 150,000,000 and EUR 9,500 counted as USD and the
  digest claimed $150,021,500 open across 3 deals. A pro catches
  that in five seconds and closes the tab.
- Fix: `Currency ISO Code`, `ISO Currency Code`, and Data Loader
  `CurrencyIsoCode` map to currency. After fix the same file
  imports 4/4, totals split by currency (USD $12,000 open,
  EUR 9,500, IDR 150,000,000), digest shows each currency apart.
  README currency row updated. Regression test added.
- Tests 316/316 root+repo, six engine copies identical, CLI
  fresh-store import+digest dogfooded. Spend $0/$0.05. Q8/Q10
  strengthened, grades unchanged; lowest Q5/Q2/Q13 PARTIAL
  owner-gated channel/setup, never faked.

## Loop 2026-12-22 17:38 WIB: import --update sync for fresher exports
- Big-lane unit (grades unchanged three units; lowest Q5/Q2/Q13
  PARTIAL owner-gated): pro seller re-import journey. Bark
  reproduced on the HubSpot fixture: re-export a week later with
  Sarah Lim closed won at $20,000 (was proposal $18,500) and the
  import reported the differences, kept the stale values, and
  offered no path to accept the file. A seller syncing weekly
  from the old tool hits a dead end and the digest keeps chasing
  a won deal as overdue.
- Fix: `import --update` (explicit opt-in, dry-run first in
  REFERENCE) syncs matched deals to the file's amount, stage,
  dates, next action, company, and email. Every change is named
  row by row ("amount 18,500 to 20,000; stage 'proposal' to
  'won'; due date cleared (deal won)"), amount history and facts
  keep the old value with its source, a terminal stage clears
  the pre-close promise and the file's stale next-activity date
  cannot resurrect it, and one undo reverses the whole sync.
  Default import unchanged; its conflict report now names the
  --update path instead of dead-ending. Import help now lists
  Pipedrive and Zoho, which already imported.
- Dogfooded CLI fresh store: import, conflict report with hint,
  --update --dry-run writes nothing, --update syncs, digest
  stops chasing Sarah and counts 2 won-not-invoiced, undo
  restores proposal $18,500 due 19 Dec. Regression test added.
- Tests 323/323 root+repo (includes parallel lanes' unpushed
  demo/mockup/Pipedrive/Zoho work in the shared tree; this unit
  touched engine, its test, README, REFERENCE, logs only), six
  engine copies identical. Spend $0/$0.05. Q8/Q10 strengthened,
  grades unchanged; lowest Q5/Q2/Q13 PARTIAL owner-gated
  channel/setup, never faked.

## Loop 2026-12-22 17:48 WIB: re-import sync trust guards
- Big-lane unit (grades unchanged three units; lowest Q2/Q3/Q5/
  Q10/Q13 PARTIAL owner/scope-gated): adversarial pro re-import
  journey against the 17:38 import --update sync. Three barks
  reproduced on a fresh CLI store: (1) a contact whose email
  changed between exports had the sync row refused as ambiguous
  despite exact name, deal title, and company, with advice to add
  the email already in the file; (2) a stale export silently
  reopened a won $20,000 deal to proposal $21,000; (3) duplicate
  rows in one file flipped won to lost at $999, last row wins.
- Fix: email-changed contact matches their own deal when exactly
  one same-name contact owns that title and company does not
  contradict (email change named in report, two-customer guard
  intact for distinct email+company+title); --update never
  reopens or flips a won/lost deal, the row changes nothing and
  says to correct the close in chat first; duplicate rows in one
  file that disagree on stage or amount change nothing past the
  first row and name both rows. README/REFERENCE state all three;
  README engine count corrected 280 to 286.
- Dogfooded CLI fresh store end to end; regression test added.
  Tests 324/324 root+repo, six engine copies identical.
  Spend $0/$0.05. Q7/Q10/Q12 strengthened, grades unchanged;
  lowest Q2/Q3/Q5/Q13 PARTIAL owner-gated channel/setup,
  never faked.

## Telegram end-to-end, 2026-12-22 17:58-18:00 WIB
- Real bot connected secure-entry token, pairing owner only.
  First 16:50 mock forward routed wrong, stored nothing.
  Resend 17:58 stored: confirm ok, 2 sourced facts, Maya
  negotiation $4,500 due 25 Dec. Digest cron delivered true
  into Telegram, 14.8s. Q5 PASS Telegram, WhatsApp unproven.
- Bark: relay printed "by 25 Dec by 25 Dec"; engine relay now
  strips trailing by-date matching due date, regression test.
- Spend about $0.036/$0.08 cap, 12 calls mistral-small-2603.

## Loop 2026-12-22 17:58 WIB: opened deal hidden by stale search
- Big-lane unit (grades unchanged three units; lowest Q5/Q2/Q13
  PARTIAL, parallel Telegram lane active so live/engine avoided):
  Q13 show-surface owner journey in headless Chromium, 1280x900
  and 390x844. Bark reproduced both widths: search "Priya" left
  active, tap digest rank 1 (Tom Becker invoice chase), draft
  switched to Tom but his card stayed filtered out, only Priya
  visible, focus fell to the page body. Same trap on intake:
  extracting Maya under that filter flashed a hidden card while
  the status claimed her card updated.
- Fix: one search predicate (dealMatchesSearch) shared by the
  filter; opening a deal (digest tap) or flashing one (intake)
  clears a filter that hides it and the search status says
  "Search cleared so Tom Becker's deal is visible." Selection
  now also saves, so a reload keeps the opened deal.
- Dogfooded Chromium both widths: digest tap lands focus on
  deal-D07 with all 10 cards visible; Maya intake under the
  Priya filter clears search and shows her card; no horizontal
  overflow, no sub-44px targets. Regression test added.
- Tests 326/326 root+repo (includes parallel Telegram relay
  test), mockup copies identical. Spend $0/$0.05. Q13
  strengthened, grade unchanged PARTIAL; parallel lane moved
  Q5 to PASS for Telegram (WhatsApp unproven), not this unit.

## 2026-12-22 18:10 WIB reliability at pro scale
- Bark reproduced: 500 overdue deals made a 64KB morning digest;
  3,000 deals made 385KB digest (3.2s) and 2MB queue. Neither
  arrives in Telegram (4,096-char messages) nor reads on a phone,
  so the one-screen promise broke exactly for a pro seller.
  Concurrent applies held: 30 parallel CLI applies, 30/30 stored,
  totals exact.
- Fix: chat surfaces cap rows with honest counts. Digest sections
  show top 8 plus "and N more here"; queue shows top 20 dated and
  top 8 undated. Section counts, needs-you line, and money totals
  still cover every deal; JSON digest/queue keep every row.
- Measured after: 500-deal digest 1,853 bytes, 3,000-deal queue
  2,491 bytes. Regression test added. Tests 327/327 root+repo,
  copies identical. Spend $0/$0.05. Q8/Q10 strengthened, grades
  unchanged; lowest Q2/Q3/Q10/Q13 PARTIAL.

## 2026-12-22 18:31 WIB fresh-clone first-run journey (big lane)
- Lowest PARTIAL Q2/Q3/Q10/Q13, grades unchanged three units, so
  big-lane first-run: fresh copy of repo/, README commands verbatim,
  no OpenClaw on PATH. Demo 0.75s, setup 0.49s, wizard 0.62s honest.
- Barks reproduced: (1) README apply example stored nothing, the
  amount had no evidence/source_text, so the first engine command a
  judge copy-pastes failed the evidence gate; digest/search examples
  carried placeholders. (2) setup.sh printed the raw verify JSON
  wall, then "Done. Forward a message..." with no OpenClaw installed.
  (3) Demo copy-paste target line used --period quarter, silently
  moving the sample deadline 31 Jan to 31 Dec and the pace $7,700 to
  $34,222 a week. (4) README engine test count stale at 286.
- Fix: README example carries evidence+source_text and runs as
  written (stored Maya $4,500, digest/search verified), count 288;
  setup.sh verifies quietly (failure still prints and stops),
  existing-store digest header no longer claims empty, final verdict
  splits skill-installed from live-chat-not-ready with exact rerun
  steps; demo target line uses --by the sample deadline date.
- Regression test: setup --skip-openclaw honest verdict, no JSON
  wall, second run existing-store header. Tests 328/328 root+repo,
  copies identical. Spend $0/$0.05. Q2/Q3 strengthened, grades
  unchanged PARTIAL; remaining lowest Q2/Q3/Q10/Q13, WhatsApp and
  draft-approve-send in channel unproven.

## 2026-12-22 18:52 WIB draft-approve-sent journey (big lane)
- Lowest PARTIAL Q2/Q3/Q10/Q13, grades unchanged three units, so
  big-lane pro journey: digest pick -> REFERENCE drafting steps
  verbatim -> owner sent -> record -> digest, two-deal contact.
- Barks reproduced: (1) REFERENCE said draft from the whole
  pipeline export, which carries no evidence quotes and puts every
  deal in context for one message; (2) recording the sent follow-up
  as the person-only apply event REFERENCE prescribed queued a
  which-deal question for a contact with two deals, asking the
  owner what picking the item already answered, and contradicted
  SKILL's done mapping. Also found skill/nextaction/nextaction.py
  copies stale against the engine; all six copies now identical.
- Fix: `draft --deal-id <id>` grounded packet (that deal's stage,
  amount, next action owed with lateness, last sourced facts with
  evidence quotes, no-invention guards incl. unset-amount and
  waiting/snoozed warnings, approval gate, exact after-sent
  `done --deal-id` recording). Lost/unknown deal refuses plainly.
  REFERENCE/SKILL/README now route drafting through the packet.
- Dogfooded clean store: packet for the catering deal carried only
  its $900 fact and quote, owner-sent recording stored with no
  question queued, digest moved it to waiting due 27 Dec.
  Tests 330/330 root+repo (engine 290). Spend $0/$0.05.
  Q10/Q5 strengthened, grades unchanged PARTIAL/PASS-Telegram;
  remaining lowest Q2/Q3/Q10/Q13, WhatsApp and in-channel
  draft-approve-send still unproven live.

## 2026-12-22 19:04 WIB disaster-recovery journey (big lane)
- Lowest PARTIAL Q2/Q3/Q10/Q13, grades unchanged three units, so
  big-lane pro journey: backup -> truncated store -> verify/digest
  -> restore -> digest, fresh store.
- Bark reproduced: verify/digest refused plainly and said restore
  from a backup, but `restore --from <backup> --confirm RESTORE`
  itself refused with the same corrupt-store error, because the CLI
  and the locked commit loaded the corrupt current store first.
  The recovery command failed in the exact disaster it exists for.
- Fix: restore never loads the current store first; inside the lock
  it tries, and an unreadable current store is preserved untouched
  as `<store>.corrupt-<stamp>.json` (0600) before the backup is
  restored, with the result naming it and stating undo does not
  bring it back. Healthy-store restore keeps one-undo semantics.
  The corrupt-store error now names the newest backup beside the
  store with the exact restore command tail.
- Dogfooded: truncated store -> verify named the backup -> restore
  ok, corrupt file preserved byte-identical, digest back with Maya
  Chen $4,500 due today. Tests 331/331 root+repo (engine 291).
  Spend $0/$0.05. Q10/Q12 strengthened, grades unchanged; remaining
  lowest Q2/Q3/Q10/Q13, WhatsApp and in-channel draft-approve-send
  still unproven live.

## 2026-12-22 19:20 WIB partial-payment journey (big lane)
- Lowest PARTIAL Q2/Q3/Q10/Q13, grades unchanged three units, so
  big-lane pro journey: signed deal, deposit paid, balance owed,
  digest/totals behaviour, fresh store.
- Bark reproduced: "Paid the 50% deposit today, balance $3,000 on
  delivery" extracted as payment_status paid stored cleanly, so
  totals read collected $6,000, outstanding $0, and the balance
  chase vanished. The intake contract said a deposit is not paid;
  the deterministic engine did not enforce it. Second bark on the
  recovery path: re-applying the balance next action with stage
  omitted queued terminal_deal_change on the won deal, so the
  chase still did not land.
- Fix: `_paid_is_partial` gate in validate_event refuses a paid
  claim whose evidence/source states a deposit, down payment,
  partial, installment, or balance still owed, with plain
  re-apply instructions; full-payment wording (balance paid in
  full, final payment received) still collects. Owner-channel,
  owner-answer, and legacy benchmark replay bypass, same as the
  other evidence gates. Won-deal next action/due date now move on
  omitted-stage post-close progression; a stated earlier stage is
  still frozen as a stale forward.
- Dogfooded fresh store: deposit-as-paid refused, re-apply landed
  "Collect balance on delivery" due 10 Jan, totals collected $0,
  outstanding $6,000. Tests 333/333 root+repo (engine 293), six
  engine copies identical. Spend $0/$0.05. Q10/Q7 strengthened,
  grades unchanged; remaining lowest Q2/Q3/Q10/Q13, WhatsApp and
  in-channel draft-approve-send still unproven live.

## 2026-12-22 19:36 WIB lost-deal revival journey (big lane)
- Lowest PARTIAL Q2/Q3/Q10/Q13, grades unchanged three units, so
  big-lane pro journey: proposal -> lost -> customer returns with
  new amount/next action/due date -> answer -> digest, fresh store.
- Bark reproduced: the reopen question held only the stage, so
  answering yes revived the deal at the old $8,000 with no next
  action and no due date; the stated $9,500, contract step, and
  29 Dec date were silently dropped, not held anywhere.
- Fix: a blocked reopen or terminal change now holds and names
  the whole stated update (amount, currency, next action, due
  and close dates, payment, invoice date, champion, economic
  buyer) plus its evidence, so the question is answerable and
  yes lands all of it; an owner-confirmed held update also lands
  its next action/dates/payment on a lost deal instead of
  re-queueing forever. Stale forwards still queue, nothing
  stores without the owner.
- Dogfooded fresh store: question named $9,500, USD, 29 Dec,
  contract step, negotiation; yes landed all four, digest Start
  here is the contract step due 29 Dec, timeline keeps the quote.
  Tests 334/334 root+repo (engine 294), six copies identical.
  Spend $0/$0.05. Q10/Q7 strengthened, grades unchanged; lowest
  Q2/Q3/Q10/Q13, WhatsApp and in-channel draft-approve-send
  still unproven live.

## 2026-12-22 19:48 WIB champion-moves-company journey (big lane)
- Lowest PARTIAL Q2/Q3/Q10/Q13, grades unchanged three units, so
  big-lane pro journey: champion leaves mid-negotiation, starts
  the same rollout at the new employer, owner answers same person.
- Bark reproduced: `answer --yes` refused the one-candidate
  "reply same person" question, and `--person-id` then rewrote
  the Acme negotiation ($12,000, send contract) into the Beta
  discovery ($9,000): digest read "Nothing needs you", Acme was
  unsearchable, open pipeline collapsed $21,000 to $9,000.
- Fix: deals carry their own account company (digest, queue,
  search, draft packet, CSV export read the deal's company, not
  the person's current employer; imported deals carry the row's
  company; legacy deals are stamped with the pre-move company).
  A same-title update at a different company with an earlier
  stage or a different amount opens a second deal at the new
  account; a continuing update still lands on the existing deal.
  `--yes` answers a one-candidate same-person question.
- Dogfooded fresh store: digest Start here is the Acme contract
  step, open $21,000 across 2 deals, search Acme/Beta and CSV
  name both accounts, one undo restores the question. Tests
  335/335 root+repo (engine 295), six engine copies identical.
  Spend $0/$0.05. Q10/Q7 strengthened, grades unchanged; lowest
  Q2/Q3/Q10/Q13, WhatsApp and in-channel draft-approve-send
  still unproven live.

## 2026-12-22 19:58 WIB multi-threaded deal journey (big lane)
- Lowest PARTIAL Q2/Q3/Q10/Q13, grades unchanged three units, so
  big-lane pro journey: champion forwards a $12,000 proposal, then
  the economic buyer at the same company forwards about the same
  titled deal at the same amount.
- Bark reproduced: the buyer forward silently opened a second
  deal; open pipeline read $24,000 across 2 deals with no
  question, the exact double-count a multi-threaded seller hits.
- Fix: a new contact at a known company naming the same titled
  open deal at the same amount and currency holds the whole
  update behind one plain question, same deal or separate deal.
  Same deal (--yes) lands stage/next/due on the existing deal and
  keeps the buyer as a contact; separate deal (--new-person)
  opens its own; undo restores an answerable question. A
  different amount opens its own deal without asking, and a
  near-name variant of the owner stays with the identity-merge
  machinery.
- Dogfooded fresh stores all three paths plus undo-then-yes.
  Tests 338/338 root+repo (engine 298), six copies identical.
  Spend $0/$0.05. Q10/Q7 strengthened, grades unchanged; lowest
  Q2/Q3/Q10/Q13, WhatsApp and in-channel draft-approve-send
  still unproven live.

## 2026-12-22 19:58 WIB out-of-order forward journey (big lane)
- Lowest PARTIAL Q2/Q3/Q10/Q13, grades unchanged three units, so
  big-lane pro journey: newer negotiation update stored, then an
  older discovery chat forwarded late.
- Bark reproduced: stage held at negotiation, but amount silently
  regressed $12,000 to $9,000 and "Send contract by 23 Dec" became
  an overdue "Intro call"; digest Start here was the stale task,
  pipeline $12,000 to $9,000, no question waiting.
- Fix: a backward-stage event is stale until the owner says
  otherwise; differing amount, next action, due/close dates, and
  champion/economic-buyer values are held behind one question
  naming the late-forward reason. Answer --yes lands them,
  --dismiss keeps the newer record; filling empty fields and
  owner corrections still apply.
- Dogfooded fresh store both answer paths. Tests 339/339
  (engine 299), six engine copies identical. Spend $0/$0.05.
  Q10/Q7 strengthened, grades unchanged; lowest Q2/Q3/Q10/Q13,
  WhatsApp and in-channel draft-approve-send still unproven live.

## 2026-12-22 20:08 WIB duplicate-forward reliability (big lane)
- Lowest PARTIAL Q2/Q3/Q10/Q13, grades unchanged three units, so
  big-lane pro journey: same customer chat forwarded twice.
- Bark reproduced: identical chat re-forwarded under a new source
  id after the owner marked "Send contract" done silently
  resurrected the finished next action and due date in the digest,
  no question. Same-id duplicates were already no-ops; a
  re-forward, second channel, or agent retry mints a new id.
- Fix: evidence-carrying forwards deduplicate on content (source
  id and confidence excluded) and on a long verbatim evidence
  quote already on that person's deal, so extraction rephrasing
  cannot revive finished work. Relay says "Already stored ...
  nothing changed" instead of claiming a store. Owner corrections
  exempt; evidence-less identical contact updates still count as a
  recency touch (roster test caught the overreach, narrowed).
- Dogfooded fresh store: apply -> done -> re-forward new id
  rephrased stays done; genuine new update still lands.
  Tests 340/340 root+repo (engine 300), six copies identical.
  Spend $0/$0.05. Q10/Q7 strengthened, grades unchanged; lowest
  Q2/Q3/Q10/Q13, WhatsApp and in-channel draft-approve-send
  still unproven live.

## 2026-12-22 20:18 WIB channel-boundary wizard proof (big lane)
- Lowest PARTIAL Q2/Q3/Q10/Q13, grades unchanged three units, so
  big-lane channel-boundary wizard proof: what the wizard says
  when the owner's channel or digest cron exists but is dead.
- Bark reproduced: `- telegram (disabled)`, `- whatsapp (not
  paired)`, and even a config warning all passed "Chat channel
  connected", and a present-but-disabled morning-digest cron job
  passed as scheduled. Together they could read live-ready while
  intake and the digest were both dead, the exact trust lie a
  pro catches on day one.
- Fix: only a channel line with no dead-state marker (disabled,
  unpaired, disconnected, logged out, pairing pending, error)
  counts as connected; anything else fails with the observed
  state named and one exact owner step. A cron job with explicit
  `enabled: false` fails as disabled with a re-enable step;
  missing `enabled` still counts for older CLI output, and one
  enabled duplicate job still passes.
- Dogfooded the exact failing inputs plus mixed live/disabled
  channel and cron pairs. Tests 341/341 root+repo. Spend
  $0/$0.05. Q2/Q5 strengthened, grades unchanged; lowest
  Q2/Q3/Q10/Q13, WhatsApp intake still unproven live.

## 2026-12-22 20:28 WIB renewal journey (big lane)
- Lowest PARTIAL Q2/Q3/Q10/Q13, grades unchanged three units, so
  big-lane pro journey: annual plan won and paid, renewal quote
  a year later under the same title.
- Bark reproduced: the update queued a generic confirm question,
  and answering yes rewrote the won deal as proposal: won and
  collected $12,000 vanished from totals, and the paid status
  rode onto the open renewal. A pro seller's renewal erased
  last year's closed revenue.
- Fix: the reopen question now names the closed record and asks
  reopen vs new deal in plain words. New deal (answer --new-deal,
  SKILL routes owner saying renewal/repeat) opens a separate
  deal for the same contact and keeps the closed record whole;
  one undo restores the question. A true reopen clears the
  closed cycle's payment/invoice status unless the same event
  states one.
- Dogfooded fresh CLI store: digest Start here is the renewal
  quote, open $13,500, won $12,000 collected $12,000. Tests
  343/343 root+repo (engine 302), six engine copies identical.
  Spend $0/$0.05. Q10/Q7 strengthened, grades unchanged; lowest
  Q2/Q3/Q10/Q13, WhatsApp and in-channel draft-approve-send
  still unproven live.

## 2026-12-22 20:58 WIB CSV round-trip snooze/last-touched (big lane)
- Lowest PARTIAL Q2/Q3/Q10/Q13, grades unchanged three+ units, so
  big-lane pro journey: export CSV, import into a fresh store,
  compare the morning.
- Bark reproduced CLI fresh stores: totals matched, but a deal
  parked until 10 Jan resurfaced into Needs you at once and read
  never touched; digest changed from 1 to 2 needs-you deals.
  Switching machines rewrote the owner's morning.
- Fix: export carries snoozed_until and last_touched (twenty
  columns); import maps both on create and merge, refuses a park
  date on a closed deal, and older eighteen-column exports still
  restore. Snoozed deals leave the restore-gap warning; target,
  waiting questions, and aliases still named when present.
- Dogfooded exact journey: restored digest identical to source,
  snoozed section back 10 Jan. Tests 344/344 root (engine 303).
  Spend $0/$0.05. Q10/Q12 strengthened, grades unchanged; lowest
  Q2/Q3/Q10/Q13, WhatsApp and in-channel draft-approve-send
  still unproven live.

## 2026-12-23 00:28 WIB forecast cover close-date journey (big lane)
- Lowest PARTIAL Q2/Q3/Q10/Q13, grades unchanged three+ units, so
  big-lane pro journey: December target against the open pipeline
  a seller would actually forecast from.
- Bark reproduced CLI fresh store: a $90,000 proposal expected to
  close 30 Jun 2027 read as 2.25x cover for a $40,000 December
  target, gap to 3x only $30,000. Next year's close flattered
  this month's forecast.
- Fix: coverage excludes open deals whose expected close is after
  the target date (raw, weighted, gap, and average deal), names
  the excluded amount in the line, and keeps undated closes
  counting because unknown is not after.
- Dogfooded exact journey: December cover now 0x with the $90,000
  named as closing after the target date. Tests 345/345 root
  (engine 304), six engine copies identical.
  Spend $0/$0.05. Q10 strengthened, grades unchanged; lowest
  Q2/Q3/Q10/Q13, WhatsApp and in-channel draft-approve-send
  still unproven live.

## 2026-12-23 01:24 WIB switch-in import cents journey (big lane)
- Lowest PARTIAL Q2/Q3/Q10/Q13, grades unchanged three+ units, so
  big-lane pro journey: HubSpot-style export imported into a fresh
  store, then the morning digest a seller would trust.
- Bark reproduced CLI fresh store: a $12,500.50 proposal imported
  exactly (totals JSON 12500.5) but every human figure rounded
  cents away; digest read $12,500 open and $6,250 weighted. A pro
  checking an invoice against the digest sees money that does not
  match the file they just imported.
- Fix: one money-number formatter; whole amounts stay clean
  ($12,500), cents show when they exist ($12,500.50, weighted
  $6,250.25). All bypass formatting sites routed through it:
  digest totals, overdue/waiting/closing sums, held-amount
  questions, import sync/conflict lines.
- Dogfooded exact journey: restored digest now reads $12,500.50.
  Tests 346/346 root, six engine copies identical.
  Spend $0/$0.05. Q10/Q7 strengthened, grades unchanged; lowest
  Q2/Q3/Q10/Q13, WhatsApp and in-channel draft-approve-send
  still unproven live.

## 2026-12-23 01:38 WIB README five-second show surface (big lane)
- Lowest PARTIAL Q2/Q3/Q10/Q13, grades unchanged three+ units, so
  big-lane five-second show surface: the README a judge opens first.
- Bark reproduced by reading the first screen as a judge: mechanism
  paragraphs first, no person, promise, or money until the demo
  command several paragraphs down. Q13's bar is title and first
  screen name person, loss, number; ours named none.
- Fix: first screen now leads with Maya Chen's $4,500 revised quote
  three days late, then four digest lines printed verbatim by
  `python3 demo.py`, labelled simulated sample. A regression test
  fails if the person/amount/Start here leave the first 1,600
  characters or if any quoted line stops matching real demo output,
  so the show surface cannot drift into marketing copy.
- Dogfooded fresh demo store: quoted lines match output exactly.
  Tests 347/347 root+repo. Spend $0/$0.05. Q13 strengthened, grades
  unchanged; lowest Q2/Q3/Q10/Q13, WhatsApp and in-channel
  draft-approve-send still unproven live.

## 2026-12-23 01:43 WIB Q2 first-run plain errors (big lane)
- Lowest PARTIAL Q2/Q3/Q10/Q13, grades unchanged three+ units, so
  big-lane Q2 noob first-run: fresh copy, setup/demo/wizard exactly
  as a stranger runs them, no OpenClaw on PATH.
- Bark reproduced: `bash setup.sh --store` died on an unbound
  variable; `--store /tmp` (a folder) and a store in a missing
  folder dumped raw Python tracebacks. Q2's bar is plain errors.
- Fix in setup.sh: missing --store value names the fix with an
  example (exit 2), a folder path is refused in plain words, a
  missing parent folder is created and named, and a failed store
  write prints one plain line instead of a traceback.
- Dogfooded exact failing paths fresh: plain messages, nested
  store created and verified. Tests 348/348 root+repo, copies
  identical. Spend $0/$0.05. Q2 strengthened, grades unchanged;
  lowest Q2/Q3/Q10/Q13, WhatsApp and in-channel draft-approve-send
  still unproven live.

## 2026-12-23 01:53 WIB mixed-currency forecast named, not denied (big lane)
- Lowest PARTIAL Q2/Q3/Q10/Q13, grades unchanged three+ units, so
  big-lane Q10 pro seller forecast: pipeline only in IDR against a
  USD target, fresh store.
- Bark reproduced: digest showed IDR 900,000,000 open, then the
  target line said "no open deals yet to size that in deals".
  Other-currency money was excluded correctly and denied falsely.
- Fix in coverage: other-currency open and won totals are tracked
  per currency, exposed in the coverage JSON, and named in the
  target line as not counted toward the target currency. The gap
  sizing now says "no open deals in USD yet" when pipeline exists
  in another currency. Coverage math unchanged: still 0x.
- Dogfooded exact failing path; line now names the IDR pipeline.
  Tests 349/349 root+repo, six engine copies identical.
  Spend $0/$0.05. Q10 strengthened, grades unchanged; lowest
  Q2/Q3/Q10/Q13, WhatsApp and in-channel draft-approve-send
  still unproven live.

## 2026-12-23 01:58 WIB re-forward after delete never claims stored (big lane)
- Lowest PARTIAL Q2/Q3/Q10/Q13, grades unchanged three+ units, so
  big-lane Q10/Q7 pro trust journey. Snooze-wake variants first
  (stage-only, champion, backward-stage): all wake, no bark.
- Bark reproduced via CLI fresh store: delete the person, and
  separately only the deal, then re-forward the same chat. Relay
  said "Already stored" while the digest showed no deals. The
  applied-event hash outlives the record it dedupes.
- Fix in the duplicate branch: check a deal or waiting question
  for that person is still on file before claiming stored. When
  nothing is on file, relay says "Not stored ... no record for
  them is on file now", names undo when the delete is the last
  change, otherwise the fresh-store route. Deleted records are
  never resurrected; a genuine newer message still stores fresh.
  Result carries on_file true/false for the agent.
- Dogfooded exact failing paths: person delete, deal delete,
  undo-then-reforward (true duplicate again). Tests 352/352
  root+repo, six engine copies identical. Spend $0/$0.05.
  Q10/Q7 strengthened, grades unchanged; lowest Q2/Q3/Q10/Q13,
  WhatsApp and in-channel draft-approve-send still unproven live.

## 2026-12-23 02:08 WIB owner timezone, not host timezone (big lane)
- Lowest PARTIAL Q2/Q3/Q10/Q13, grades unchanged three+ units, so
  big-lane live reliability. Concurrency first: 40/40 distinct
  parallel applies stored, 10x same message deduped to 1; stale
  questions already removed on delete. No bark there.
- Bark reproduced: host UTC, owner Asia/Jakarta at 02:11 WIB on
  23 Dec, digest read 22 Dec and a deal due 23 Dec read "due in
  the next 7 days" instead of due today. NEXTACTION_TZ was ignored.
  OpenClaw on a UTC VPS puts due-today/overdue a day off every
  evening for an owner east of UTC, and every morning west of it.
- Fix: owner_today()/owner_now() honor NEXTACTION_TZ (IANA name)
  for every default date in the engine and CLI; --today still
  overrides per command. Unknown zone is a plain error with
  nothing changed, never a silent host fallback. README, SKILL,
  and REFERENCE name the variable beside the cron setup.
- Dogfooded exact failing path: NEXTACTION_TZ=Asia/Jakarta digest
  reads 23 Dec, deal due today; bad zone exits 2 with plain error.
  Tests 355/355 root+repo, six engine copies identical.
  Spend $0/$0.05. Q10/Q2 strengthened, grades unchanged; lowest
  Q2/Q3/Q10/Q13, WhatsApp and in-channel draft-approve-send
  still unproven live.

## 2026-12-23 02:18 WIB pro-book scale latency (big lane)
- Lowest PARTIAL Q2/Q3/Q10/Q13, grades unchanged three+ units, so
  big-lane reliability/latency. Re-import first: identical CSV
  dedupes, changed rows name every difference, --update syncs and
  never reopens a won deal. No bark there.
- Bark reproduced at pro scale: 5,000-deal book imported in 10.1s,
  morning digest 6.6s, search 1.2s. Profile: person() linear scan
  called 20,000 times in one digest (2.95s), find_person
  re-normalizing every contact per import row (12.5M norm calls).
  A seller with a real book waits seconds for the morning list.
- Fix: cached people index (by id, normalized name/alias, first
  token, email); appends extend it, identity mutations mark it
  stale via _snapshot/rename/merge/upsert, next lookup rebuilds.
  Candidate order stays people order. parse_date cached too.
- Dogfooded exact failing paths: digest 6.6s to 2.1s wall on this
  shared VM (0.56s user), byte-identical output; import 10.1s to
  2.9s; re-import dedupe still exact. Regression tests prove no
  rescan at 1,500 contacts and index truth across rename, merge,
  delete, add in one process. Tests 357/357 root, six engine
  copies identical. Spend $0/$0.05. Q10/Q2 strengthened, grades
  unchanged; lowest Q2/Q3/Q10/Q13, WhatsApp and in-channel
  draft-approve-send still unproven live. Next latency lane:
  _deal_row rebuilt 4x per deal in digest sections.

## 2026-12-23 02:31 WIB digest row cache (big lane)
- Lowest PARTIAL Q2/Q3/Q10/Q13, grades unchanged three+ units, so
  big-lane latency. Trust batch first: CSV formula guard, rename
  collision, draft-on-lost, corrupt store/backup, schema
  validation, markdown escaping all already guarded, no bark.
- Bark measured at pro scale: digest rebuilt _deal_row 10,000x
  and _age_fields 15,000x for a 5,000-deal book (five section
  scans plus queue), profile cum 1.21s, digest 0.39s in-process.
- Fix: per-digest row/age cache, copy in and out so section
  annotations (imported_on, invoice_days_overdue) never leak,
  cache cleared on success and error, mutation between digests
  always fresh. Digest 0.39s to 0.13s, profile 1.21s to 0.47s,
  digest JSON and markdown byte-identical on a 600-deal mixed
  book (sha checked before/after). Tests 360/360 root+repo, six
  engine copies identical. Spend $0/$0.05. Q10/Q2 strengthened,
  grades unchanged; lowest Q2/Q3/Q10/Q13, WhatsApp and
  in-channel draft-approve-send still unproven live.

## 2026-12-23 02:44 WIB refund reversal question (big lane)
- Lowest PARTIAL Q2/Q3/Q10/Q13, grades unchanged three+ units, so
  big-lane pro money journey. Bark reproduced via fresh CLI store:
  won+paid $6,000 deal, cancellation/refund forward queued a
  renewal-framed question (reply reopen or new deal). Following
  new deal kept $6,000 collected and opened a phantom lost deal;
  only the unstated yes landed the reversal.
- Fix: won -> lost held update now asks a reversal question
  (already won $6,000 paid, mark same deal lost, collected money
  comes off totals, reply yes or dismiss, not a renewal), and
  answer --new-deal on a held lost stage is refused plainly with
  the question left waiting. Renewal framing and new-deal path
  unchanged (regression-tested). SKILL mapping updated.
- Dogfooded exact path in fresh CLI store: --new-deal refused
  exit 1 nothing changed, --yes lands lost/uninvoiced, totals
  collected $6,000 -> $0, digest lost $6,000. Tests 363/363 root,
  repo engine 320, six engine copies identical. Spend $0/$0.05.
  Q10/Q7 strengthened, grades unchanged; lowest Q2/Q3/Q10/Q13,
  WhatsApp and in-channel draft-approve-send still unproven live.

## 2026-12-23 02:52 WIB paid upsell add-on question (big lane)
- Lowest PARTIAL Q2/Q3/Q10/Q13, grades unchanged three+ units, so
  big-lane pro money journey. Bark reproduced via fresh CLI store:
  won+paid $6,000 deal, add-on forward raising total to $9,000
  queued a generic confirm question; answering yes read $9,000
  collected though the extra $3,000 was never paid, and new deal
  was refused, so the add-on had no truthful path.
- Fix: amount change on a won+paid deal now names the collected
  consequence (yes only if the whole new total was paid; a drop
  names refund/price correction), and new deal on an increase
  opens only the unpaid difference as its own won, not-yet-
  invoiced add-on deal. SKILL mapping and --new-deal help updated.
- Dogfooded exact path in fresh CLI store: new deal lands Website
  $6,000 paid + Website add-on $3,000 uninvoiced, totals won
  $9,000 collected $6,000 outstanding $3,000, one undo restores
  question. Tests 367/367 root, six engine copies identical.
  Spend $0/$0.05. Q10/Q7 strengthened, grades unchanged; lowest
  Q2/Q3/Q10/Q13, WhatsApp and in-channel draft-approve-send
  still unproven live.

## 2026-12-23 03:00 WIB which-deal question answerable (big lane)
- Lowest PARTIAL Q2/Q3/Q10/Q13, grades unchanged three+ units, so
  big-lane pro money journey. Bark reproduced via fresh CLI store:
  Website $6,000 and Branding $3,000 both won/invoiced, $3,000
  payment forward with no title queued correctly, but the question
  read bare "Which deal for Maya Chen is this about: Website;
  Branding?" - held payment unnamed, candidates without amount,
  stage, payment state, or id, unanswerable from the digest alone.
- Fix: _deal_label carries title, stage, amount, payment state,
  next step/due, and id for titled and untitled deals alike;
  _which_deal_question names the held update (payment/invoice/
  stage/amount/next action) and the reply route, both queue sites.
  Queueing itself unchanged: exact-amount match still asks, since
  a partial payment on the bigger deal reads the same.
- Dogfooded exact path in fresh CLI store: digest question names
  the $3,000 payment and both candidates with ids, answer
  --deal-id d002 lands collected $3,000 outstanding $6,000.
  Tests 368/368 root, six engine copies identical. Spend
  $0/$0.05. Q10/Q7 strengthened, grades unchanged; lowest
  Q2/Q3/Q10/Q13, WhatsApp and in-channel draft-approve-send
  still unproven live.

## 2026-12-23 03:08 WIB one payment covers two invoices (big lane)
- Lowest PARTIAL Q2/Q3/Q10/Q13, grades unchanged three+ units, so
  big-lane pro money journey. Bark reproduced via fresh CLI store:
  Website $6,000 and Branding $3,000 both won/invoiced, one $9,000
  transfer paying both queued a which-deal question offering one
  deal only; answering Website inflated it to $9,000, won read
  $12,000, Branding stayed outstanding.
- Fix: when a held payment exactly covers every unpaid deal of
  that contact together, the question says so and offers reply
  both/all; answer --all-deals marks each paid at its own amount,
  sourced to the original message, one undo reverses all. Naming
  one smaller deal for a bigger payment now refuses with the
  consequence named; a genuinely raised total still lands when
  the owner names --amount explicitly. SKILL mapping added.
- Dogfooded exact path in fresh CLI store: question offers both,
  --all-deals lands won $9,000 collected $9,000 outstanding $0,
  digest clear. Tests 369/369 root, six engine copies identical.
  Spend $0/$0.05. Q10/Q7 strengthened, grades unchanged; lowest
  Q2/Q3/Q10/Q13, WhatsApp and in-channel draft-approve-send
  still unproven live. Next bark noted: numeric part-payment
  ($2,000 paid on $6,000 invoiced, no deposit wording) still
  reads collected in full before its question is answered.

## 2026-12-23 03:18 WIB numeric part payment not collected in full (big lane)
- Lowest PARTIAL Q2/Q3/Q10/Q13, grades unchanged three+ units, so
  big-lane pro money journey. Bark reproduced via fresh CLI store:
  Website $6,000 won/invoiced, "$2,000 transferred" forward queued
  the amount for the owner but applied paid at once, so collected
  read the full $6,000 and outstanding $0 before the question was
  answered.
- Fix: paid waits behind the same question whenever the amount on
  a won, unpaid deal is held as a terminal change; the question
  names both readings ($2,000 part payment with $4,000 still owed,
  or price dropped to $2,000 settling it), states nothing is
  marked paid yet, and gives exact replies. Yes lands $2,000 paid
  in full; part payment maps in SKILL.md to dismiss plus the
  balance chase as next action, never paid, so the balance stays
  chased. Honest limit: no amount-paid field yet, so outstanding
  still reads the full $6,000 after a part payment; collected
  never overclaims.
- Dogfooded exact CLI path: pre-answer collected $0 outstanding
  $6,000; dismiss + collect-balance chase lands, digest shows the
  $4,000 chase. Tests 370/370 root, six engine copies identical.
  Spend $0/$0.05. Q10/Q7 strengthened, grades unchanged; lowest
  Q2/Q3/Q10/Q13, WhatsApp and in-channel draft-approve-send
  still unproven live. Next bark noted: amount-paid field so
  outstanding drops by a confirmed part payment.

## 2026-12-23 03:28 WIB amount-paid field (big lane)
- Lowest PARTIAL Q2/Q3/Q10/Q13, grades unchanged three+ units, so
  big-lane pro money journey. Bark: confirmed part payment had no
  field, so outstanding read the whole $6,000 and collected $0
  after $2,000 was actually in hand.
- Fix: amount_paid on the deal; answer --part-payment records the
  held payment against the total, balance becomes the collect
  chase, second part payment accumulates, final part settles paid
  in full and clears the chase. Totals, forecast collected, weekly
  review, deal label/row split collected vs outstanding by the
  paid portion. CSV export/import carries amount_paid (old exports
  still restore), import refuses amount_paid above the deal total,
  overpay answer refused, one undo restores question and split.
  SKILL mapping updated from dismiss-plus-chase to --part-payment.
- Dogfooded fresh CLI store: $2,000 part on $6,000 invoiced reads
  collected $2,000 outstanding $4,000 invoiced-outstanding $4,000.
  Tests 371/371 root, six engine copies identical. Spend
  $0/$0.05. Q10/Q7 strengthened, grades unchanged; lowest
  Q2/Q3/Q10/Q13, WhatsApp and in-channel draft-approve-send
  still unproven live.

## 2026-12-23 03:57 WIB README claims rerun as judge (big lane Q3/Q13/Q6)
- Lowest PARTIAL Q2/Q3/Q10/Q13, grades unchanged three+ units, so
  big-lane show/trust surface: reran the README documented test
  commands verbatim as a judge would. Bark reproduced: README claimed
  engine tests 305 of 305 (actual 328) and scorer tests 10 of 10
  passing (actual 9/10). The scorer degraded-input test predated the
  mandatory evidence gate: its extra-person amount carried no
  evidence, so the gate rejected it and the counter it asserted on
  never moved; a near-name variant now queues a same-person question
  instead of landing.
- Fix: degraded fixture carries exact-quoted evidence and an unrelated
  extra person, so the extra-people counter is genuinely exercised;
  scorer back to a true 10 of 10. README counts corrected to 329 of
  329 and gated mechanically by a new engine test that counts the
  suite and fails if the README claim drifts again.
- Dogfooded: demo.py fresh copy prints the hero lines verbatim,
  documented scorer command reproduces core 97.92% claim gate pass.
  Tests 372/372 root and repo, engine 329, scorer 10/10. Spend
  $0/$0.05. Q3/Q13/Q6 strengthened, grades unchanged; lowest
  Q2/Q3/Q10/Q13, WhatsApp and in-channel draft-approve-send still
  unproven live.

## 2026-12-23 05:50 WIB part-paid chase surfaces quote the balance (big lane Q10/Q7)
- Lowest PARTIAL Q2/Q3/Q10/Q13, grades unchanged three+ units, so
  big-lane pro money journey: confirmed $2,000 part payment on a
  $6,000 invoiced deal, then every surface that asks for money.
  Bark reproduced: digest Start here chased "$6,000", the weekly
  review headline read "$0 collected, $6,000 outstanding" beside
  totals saying $2,000/$4,000, and the draft packet carried no
  split, so a chase draft could ask for money already received.
  Root: _deal_row never carried amount_paid/outstanding (queue
  rows did), and chase surfaces quoted the full amount.
- Fix: _deal_row carries the split; one _money_display helper
  quotes "$4,000 still owed ($2,000 of $6,000 paid)" on digest,
  review, queue, and markdown export; draft packet gains
  amount_paid/outstanding_amount fields, the split on its payment
  line, money-formatted amount-paid fact, and a guard that the
  draft may only ask for the balance. README engine count 330
  claim-gated by the existing test.
- Dogfooded fresh CLI store end to end: apply, question,
  answer --part-payment, digest Start here and draft packet both
  quote the $4,000 balance. Tests 373/373 root and repo, engine
  330, six copies identical. Spend $0/$0.05. Q10/Q7 strengthened,
  grades unchanged; lowest Q2/Q3/Q10/Q13, WhatsApp and in-channel
  draft-approve-send still unproven live.

## 2026-12-23 06:00 WIB correcting a part-paid total reconciles cash (big lane Q10/Q7)
- Lowest PARTIAL Q2/Q3/Q10/Q13, grades unchanged three+ units, so
  big-lane pro money journey: $4,000 part-paid on a $6,000 invoiced
  deal, then the owner corrects the total. Bark reproduced on a
  fresh CLI store: correcting to $3,000 silently capped collected
  at $3,000 (the extra $1,000 received vanished) while digest
  still chased Maya for $3,000 plus a stale "Collect $2,000
  balance"; correcting to exactly $4,000 stayed invoiced and
  chased though settled; $5,000 kept the stale $2,000 chase over a
  $1,000 balance. Paid in full corrected up invented collected
  money. Import --update broke the same invariant and a sync row
  with no payment column downgraded invoiced to uninvoiced.
- Fix at both doors: a total below money already part-paid is
  refused naming the overpayment as a refund or credit owed;
  exactly the paid amount settles paid in full and clears the
  chase; above it re-chases the exact balance. Paid-in-full down
  stays a typo fix moving amount_paid with the total, up owes the
  extra as uninvoiced instead of claiming it collected. Derived
  uninvoiced on import fills new deals only, never overwrites a
  stated invoiced/paid state. SKILL correct line updated, README
  engine count 331 claim-gated by the existing test.
- Dogfooded fresh CLI store end to end: part payment, refused
  $3,000 correction, settling $4,000 correction, digest nothing
  needs you, collected $4,000 outstanding $0. Tests 374/374 root
  and repo, engine 331, six copies identical. Spend $0/$0.05.
  Q10/Q7 strengthened, grades unchanged; lowest Q2/Q3/Q10/Q13,
  WhatsApp and in-channel draft-approve-send still unproven live.

## 2026-12-23 06:15 WIB undo after disaster restore cannot wipe recovered deals (big lane Q10/Q12/Q2)
- Lowest PARTIAL Q2/Q3/Q10/Q13, grades unchanged three+ units and
  the money-correction lane had repeated since 03:18, so big-lane
  pro import-to-restore journey: messy HubSpot-style CSV (duplicate
  row, won IDR, empty amount, lost, EUR decimal comma) imported
  clean, digest/totals/export sane, backup taken, store corrupted,
  restore recovered all 5 deals. Bark reproduced: restore said
  "undo does not bring it back", but undo then undid the import
  inside the backup and wiped every recovered deal to an empty
  digest. Same hole on a missing store (fresh machine).
- Fix at the root: when no readable current store was snapshotted
  (corrupt or missing), the restored store starts with an empty
  undo stack and the note says so; the backup's own undo history
  no longer rides along. Normal restore over a readable store
  still snapshots and one undo brings it back. README engine
  count 332 claim-gated by the existing test.
- Dogfooded fresh CLI store end to end: import 5 deals, backup,
  corrupt, restore 5/5, undo refused "nothing to undo", digest
  still Start here Maya Chen $6,000. Tests 375/375 root and repo,
  engine 332, six copies identical. Note: /tmp was 100% full from
  other lanes mid-run; dogfood and tests ran with TMPDIR on the
  home disk. Spend $0/$0.05. Q10/Q12/Q2 strengthened, grades
  unchanged; lowest Q2/Q3/Q10/Q13, WhatsApp and in-channel
  draft-approve-send still unproven live.

## 2026-12-23 06:28 WIB first-run commands work from any folder (big lane Q2/Q3)
- Lowest PARTIAL Q2/Q3/Q10/Q13, grades unchanged three+ units and
  the money-correction lane had repeated overnight, so big-lane
  noob first-run journey: fresh repo copy, README commands run
  verbatim from a different folder than the repo. Bark reproduced:
  demo printed a bare relative sample-store path, so its
  copy-paste, reset, and remove lines acted on a different file
  after any cd (remove said nothing to remove, sample left
  behind); setup silently cd'd into the repo, put an explicit
  relative --store there instead of the caller's folder, printed
  the store as a bare name, and printed rerun, wizard, skill
  install, and backup commands that only worked from the repo
  root.
- Fix at both doors: demo names the sample store by absolute path
  in every printed line when run outside the repo (short relative
  lines unchanged inside it); setup remembers the caller folder,
  resolves an explicit relative --store against it (default store
  stays beside the script), and prints absolute store, skill,
  wizard, rerun, and backup paths when run from elsewhere, quoted
  for spaces. In-repo output unchanged.
- Dogfooded fresh copy from another folder end to end: demo
  lines name the absolute sample, printed remove deletes exactly
  it from a third folder, setup --store mystore.json creates it
  in the caller's folder and prints working absolute next
  commands. Tests 376/376 root and repo, engine 332 unchanged.
  Spend $0/$0.05. Q2/Q3 strengthened, grades unchanged; lowest
  Q2/Q3/Q10/Q13, WhatsApp and in-channel draft-approve-send
  still unproven live.

## 2026-12-23 06:35 WIB paid in full clears the payment chase (big lane Q10/Q7, draft-approve-send boundary)
- Lowest PARTIAL Q2/Q3/Q10/Q13, grades unchanged three+ units, so
  big-lane draft-approve-send journey: draft packet made on a
  won+invoiced $6,000 deal, full payment forward lands before the
  owner sends. Bark reproduced via CLI fresh store: collected
  $6,000, outstanding $0, yet digest Start here still read "Chase
  invoice payment" 3d overdue, and the paid deal's draft packet
  carried no paid-in-full guard, so a stale draft could ask for
  money already received.
- Fix at the root: one payment-chase detector (chase/collect/
  follow-up/remind/send/resend an invoice, payment, or balance)
  cleared at every paid-in-full door (apply, part-payment answer,
  amount correction, import settle; previously only a next action
  starting "collect" cleared, and apply cleared nothing). Digest
  obligations ignore a paid payment-chase in legacy/imported
  stores, queue skips the empty obligation, and the draft packet
  now guards paid-in-full plainly. Kickoff and other non-money
  next actions on a paid deal survive.
- Dogfooded fresh CLI store: payment relay no longer names the
  chase, digest reads "Nothing needs you today" beside collected
  $6,000 outstanding $0, draft packet carries the paid guard.
  Tests 378/378 root and repo, engine 334, six copies identical,
  README count claim updated. Spend $0/$0.05. Q10/Q7 strengthened,
  grades unchanged; lowest Q2/Q3/Q10/Q13, WhatsApp and in-channel
  draft-approve-send still unproven live.

## 2026-12-23 06:45 WIB chat surfaces stay chat-sized at pro scale (big lane Q10/Q8)
- Lowest PARTIAL Q2/Q3/Q10/Q13, grades unchanged three+ units, so
  big-lane pro-scale journey: 5,000-deal CSV import (1.3s), then the
  owner asks weekly review, find a name, timeline of an ambiguous
  name. Bark reproduced: digest relay capped at 2.9KB and queue
  markdown at 2.2KB, but review relay was 579KB, search markdown
  609KB, and the ambiguous timeline relay 108KB listing all 5,000
  matches. A pro seller switching from HubSpot would blow the agent
  context on the first weekly review.
- Fix at the root, same cap pattern as digest/queue: review
  sections show 8 rows with the true count in the header and an
  "…and N more here" overflow line, review questions cap at 8,
  search markdown caps at 20 matches, timeline ambiguity names 10
  candidates plus the total count and how to narrow. JSON APIs
  unchanged for machine callers.
- Dogfooded on the same 5,000-deal store: review relay 579KB to
  2.1KB, search markdown 609KB to 2.4KB, timeline relay 108KB to
  320 bytes, headers still carry true counts (Overdue on you
  (4000)). Tests 379/379 root, engine 335, six copies identical,
  README count claim updated. Spend $0/$0.05. Q10/Q8 strengthened,
  grades unchanged; lowest Q2/Q3/Q10/Q13, WhatsApp and in-channel
  draft-approve-send still unproven live.

## 2026-12-23 06:48 WIB loop: mixed-currency ranking never compares raw amounts
- Big lane (grades unchanged three+ units), pro seller with USD and
  IDR deals in one book. Totals, target coverage, export, and the
  currency-switch/payment questions already split or queue safely.
- Bark reproduced via CLI fresh store: $6,000 and IDR 9,000,000
  invoices both 3d overdue, Start here and queue ranked the IDR
  deal first by raw number, as if 9,000,000 > 6,000 across
  currencies. Every amount tiebreak did the same (stale, closing,
  slipped, overdue/waiting invoices, uninvoiced, stuck, no-buyer,
  no-champion), plus the Start-here invoice-vs-promise compare.
- Fix at the root: one _amount_order helper; amount breaks ties
  only inside a single currency, mixed lists rank by lateness/date
  then oldest recorded deal. No invented FX rate. Single-currency
  order unchanged.
- Dogfooded fresh CLI store: Start here now Maya Chen ($6,000),
  overdue line still splits IDR 9,000,000 / $6,000. Regression test
  covers mixed order, lateness still winning, single-currency
  amount order. Tests 380/380 root, engine 336/336 repo, six engine
  copies identical, README count claim updated. Spend $0/$0.05.
  Q10/Q8 strengthened, grades unchanged; lowest Q2/Q3/Q10/Q13,
  WhatsApp and in-channel draft-approve-send still unproven live.

## 2026-12-23 06:58 WIB pro journey import-to-restore: provenance survives export (big lane Q10/Q12/Q7)
- Lowest PARTIAL Q2/Q3/Q10/Q13, grades unchanged three+ units, so
  big-lane pro seller journey timed end to end: HubSpot-style import
  (dry-run then real, same first names, won unpaid, lost, IDR),
  forwarded amount raise, draft packet, done, backup, corrupt store
  (plain error naming the exact restore command), restore, export,
  re-import into a fresh store. World state held: totals and digest
  identical after restore and after export/re-import, 5.1s.
- Bark reproduced: provenance and idempotency died across the
  export restore. `confirm --source-msg-id wa-1` in the re-imported
  store said not stored, re-forwarding wa-1 resurrected the next
  action the owner had finished, and a second export dropped wa-1
  from sources entirely. A pro switching machines would duplicate
  work the digest said was done.
- Fix at the root: one _deal_source_ids helper (fact sources plus
  imported_sources). Export unions both, so original ids survive
  repeated cycles; confirm recognises restored ids and says
  restored_from_export; apply treats a restored source id for the
  same person as a duplicate (owner corrections exempt). Timeline
  now reads "last touched 23 Dec", not the raw field name.
- Dogfooded the same journey: confirm wa-1 stored true
  restored_from_export, re-forward duplicate with relay, finished
  action stays finished, second export keeps wa-1. Regression test
  added. Spend $0/$0.05. Q10/Q12/Q7 strengthened, grades unchanged;
  lowest Q2/Q3/Q10/Q13, WhatsApp and in-channel draft-approve-send
  still unproven live.

## 2026-12-23 07:08 WIB pro journey recurring retainer: next cycle opens separately (big lane Q10/Q7)
- Lowest PARTIAL Q2/Q3/Q10/Q13, grades unchanged three+ units, so
  big-lane pro seller journey: January retainer won, invoiced, paid;
  February invoice forwarded; February paid forwarded. Two barks
  reproduced on a fresh CLI store before any edit.
- Bark 1: February invoice applied its chase to the paid January
  deal at once, queued a generic payment-backward question, and
  dropped the invoice due date. Answering yes left collected
  $2,000 and outstanding $0 while the digest chased February as
  invoiced with no due date: the same money claimed and owed.
- Bark 2: February paid forward landed on the paid January deal
  (first same-title match), relay said Stored, February stayed
  outstanding and the digest kept chasing a customer who paid.
- Fix at the root: a next-cycle invoice against a won, paid deal
  holds the whole update behind one question. New deal opens the
  cycle as its own won, invoiced deal (paid record stays
  collected, new amount owed); yes means the same deal was never
  paid and collected comes off with the mark; dismiss is a stale
  forward. Same-title selection now prefers the deal whose state
  can accept the update, first match only on a true tie.
- Dogfooded end to end: question names all three answers, new
  deal gives won $4,000 collected $2,000 outstanding $2,000 with
  February invoice due 20 Jan, February payment lands on the
  February deal, collected $4,000 outstanding $0, digest quiet.
  Regression test covers new-deal, yes, and dismiss branches.
  Tests 382/382 root and repo, engine 338, six copies identical,
  README count claim updated. Spend $0/$0.05.
  Q10/Q7 strengthened, grades unchanged; lowest Q2/Q3/Q10/Q13,
  WhatsApp and in-channel draft-approve-send still unproven live.

## 2026-12-23 07:18 WIB first-run show surface: typed terminal words land (big lane Q3/Q2)
- Lowest PARTIAL Q2/Q3/Q10/Q13, grade unchanged count 3+, so a
  decisive lane, not another engine money journey: fresh-copy demo
  (0.46s) and setup without OpenClaw (0.50s, empty store, honest
  not-live verdict), then the mockup in headless Chromium at
  1280px and 390px, typing own messages as the page invites.
- Bark: typed terminal words were ignored while the page said
  Entered. "Tom Becker invoice paid" left the invoice-overdue
  chase standing, "Ana Ruiz cancelled, chose a competitor" left
  Ana open and due today, "Jonah Park paid $6,800 in full" moved
  no total. The preset Nina-paid path already proved the intended
  semantics; the typed path contradicted the show surface.
- Fix at the root: parseTyped now reads paid-in-full, signed, and
  lost intents with part-payment/deposit, negated/future payment,
  and cancel-a-call guards. Paid collects and stops the chase,
  signed wins uninvoiced with no payment claimed, lost leaves
  the morning list, part payment moves no collected and does not
  overwrite the deal amount. Ledger and status say what changed.
- Re-dogfooded exact path both widths: Tom collected $2,500
  outstanding $0 needs 9 to 8, Ana lost open $36,600 to $29,300
  lost $5,200 to $12,500, Jonah $3,000 deposit collected unmoved,
  Maya hasn't-paid not collected, Priya signed won-not-invoiced
  $9,000 outstanding. No horizontal overflow either width.
  Tests 383/383 root, engine 338 unchanged. Spend $0/$0.05.
  Q3/Q2 strengthened, grades unchanged; lowest Q2/Q3/Q10/Q13,
  WhatsApp and in-channel draft-approve-send still unproven live.

## 2026-12-23 09:08 WIB draft packet superseded facts (big lane Q10/Q2)
- Lowest PARTIAL Q2/Q3/Q10/Q13, grade unchanged count 3+, decisive
  draft-approve-record-sent boundary journey on a fresh store.
- Bark: revised quote $5,000 to $6,000, draft packet history listed
  "amount $5,000" unmarked beside current $6,000 under the rule
  "reference only the facts in this packet", so the drafting agent
  could name the old number as current. After-sent done recording
  and second-draft waiting guard verified correct.
- Fix at the root: packet facts carry a superseded flag (latest
  fact per field wins), relay marks "(superseded)", guard names
  current values at the top and forbids naming a superseded
  amount, date, or stage as current.
- Re-dogfooded exact CLI path: $5,000 marked superseded, $6,000
  current, guard present. Tests 384/384 root, engine 339, six
  copies identical, README count updated. Spend $0/$0.05.
  Q10/Q7 strengthened, grades unchanged; lowest Q2/Q3/Q10/Q13,
  WhatsApp and in-channel draft-approve-send still unproven live.

## 2026-12-23 09:18 WIB channel-boundary wizard: unknown channel state is not live (big lane Q2/Q13)
- Lowest PARTIAL Q2/Q3/Q10/Q13, grade unchanged count 3+, decisive
  channel-boundary wizard journey, not a draft/money/surface repeat.
- Bark reproduced probing the channel check with 15 states:
  awaiting pairing, pairing required, stopped, offline, not
  running, needs login, scan QR, starting, unknown, not
  configured, bot token invalid, and a bare update-available dash
  line all returned live, so the wizard could say live ready
  while chat intake was dead. Root: any dash line without a short
  dead-word list counted as connected.
- Fix at the root: a channel counts only on a positive state word
  (connected, linked, paired, running, online, active, ready,
  configured, enabled, healthy, listening), expanded dead markers
  override it, and an unknown state is not proven live.
- Re-dogfooded exact probe: 12 dead/unknown states now not live
  with the exact finish-connecting owner step, configured/
  connected/linked still live, one live channel beside a dead one
  still ready. Tests 386/386 root and repo (engine 339 unchanged).
  Spend $0/$0.05. Q2/Q13 strengthened, grades unchanged; lowest
  Q2/Q3/Q10/Q13, WhatsApp and in-channel draft-approve-send still
  unproven live.

## 2026-12-23 09:28 WIB shared inbox identity (big lane Q10/Q7 adversarial unseen)
- Lowest PARTIAL Q2/Q3/Q10/Q13, grade unchanged count 3+, decisive
  adversarial unseen hostile-event journey on a fresh store.
  Malformed amounts, dates, stages already queue or reject plainly.
- Bark: Maya Chen then Jonah Park on the same shared inbox
  info@northwind.example, no company on either event, silently
  merged Jonah into Maya (alias added, his $3,000 Branding deal
  under Maya, 1 person, 0 questions), the wrong merge the README
  promises to refuse. Root: the shared-inbox guard only fired when
  companies differed. Second bark on the same root: after the owner
  separated them, every later Jonah update queued forever because
  the email matched two people before the name was checked.
- Fix at the root in find_person: exact email with a name sharing
  neither first nor surname token with the stored name or aliases
  queues one answerable question; shared-token variants (married
  name, nickname with same surname, fuller surname) still merge;
  among several people on one email, an exact name picks its person.
- Re-dogfooded exact CLI path: question names Maya (p001) vs a
  different Jonah Park, new-person answer stores Jonah separate,
  same-person answer merges as alias, later Jonah update stores
  with no question. Tests 387/387 root and repo, engine 340, six
  copies identical, README count updated. Spend $0/$0.05.
  Q10/Q7 strengthened, grades unchanged; lowest Q2/Q3/Q10/Q13,
  WhatsApp and in-channel draft-approve-send still unproven live.

## 2026-12-23 09:44 WIB chat-readable defaults at pro scale (big lane Q10/Q2 reliability)
- Lowest PARTIAL Q2/Q3/Q10/Q13, grade unchanged count 3+, decisive
  pro-scale reliability/latency journey on a 5,000-deal book.
  Reads 0.43-0.71s, import 2.29s, store 9.4MB: latency holds.
- Bark: README promises digest/queue/search default to chat-readable
  text, but bare queue defaulted to JSON, 2,634,087 bytes at 5,000
  deals straight into the agent context, and bare search defaulted
  to JSON too. Queue/search also lacked the relay format digest,
  review, draft, and timeline already have.
- Fix at the root: queue and search default to md, both gain
  --format relay wrapping the exact markdown, explicit --format json
  unchanged and complete.
- Re-dogfooded exact 5,000-deal store: bare queue 720 bytes (was
  2.63MB), relay 893 bytes, bare search 122 bytes. Tests 388/388
  root and repo, engine 341, six copies identical, README count
  updated. Spend $0/$0.05. Q10/Q2 strengthened, grades unchanged;
  lowest Q2/Q3/Q10/Q13, WhatsApp and in-channel draft-approve-send
  still unproven live.

## 2026-12-23 09:55 WIB mobile first screen carries the action (big lane Q3/Q13)
- Lowest PARTIAL Q2/Q3/Q10/Q13, grade unchanged count 3+, decisive
  five-second show lane. Expert persona: solo seller or judge on a
  phone. Would they be impressed? Desktop yes; mobile no.
- Bark 1 (severity high, five-second): Chromium 390x844 measured
  scene top 63, chat proof top 170 h578, totals top 758 h171 clipped
  at the fold, primary CTA top 939, 95px below the 844px viewport.
  First viewport had zero tappable actions despite a CSS comment
  claiming the CTA joins the first screen.
- Bark 2: needs line on the hero card read "1 invoice overdue,
  chase payment, 3 overdue", a fragment where the judge reads first.
- Fix at the root: mobile order CTA (3) before totals (4), money
  already named inside the chat card; needs-word "invoice overdue
  to chase" in generator and seed text.
- Re-dogfooded exact surface: mobile CTA top 758 h52, fully inside
  the fold, needs line clean; desktop unchanged CTA top 382.
  Tests 389/389 root and repo, engine 341. Spend $0/$0.05.
  Bark count 2 before, 0 of those after; open bark: README hero
  Maya $4,500 vs mockup hero Jonah $6,800 mismatch. Q3/Q13
  strengthened, grades unchanged; lowest Q2/Q3/Q10/Q13, WhatsApp
  and in-channel draft-approve-send still unproven live.

## 2026-12-23 10:05 WIB duplicate-forward replay: short quote resurrects done action (big lane Q10/Q7 adversarial)
- Lowest PARTIAL Q2/Q3/Q10/Q13, grade unchanged count 3+ rising,
  decisive adversarial lane, not show/identity/money repeat.
  Expert persona: solo seller forwarding the same customer chat
  from Telegram then WhatsApp. Would they be impressed? Mostly
  yes; identical content and duplicate payment already dedupe.
- Bark 1 (severity high, trust): evidence quote "budget $4500"
  (12 chars) re-forwarded cross-channel with rephrased next
  action after the owner marked it done resurrects next_action
  and due_date, queue 0 to 1 phantom chase. Long quote same
  journey correctly duplicate. Root: quote guard required
  length >= 20.
- Fix at the root: digit-bearing short quote on the same
  person+deal counts as the same message, matched raw-exact
  (norm folds the minus sign, so "budget is $-500" must not
  swallow the confirming "budget is $500"; that regression
  failed first and is now covered by the existing confirm
  test). Purely verbal short quotes ("sounds good") still
  store as new updates, tested recurring.
- Re-dogfooded exact path: queue 0 after done, re-forward
  answers Already stored, queue stays 0. Tests 390/390 root
  and repo, engine 342, README count updated, copies
  identical. Spend $0/$0.05. Bark count 1 before, 0 of those
  after; open bark: README Maya hero vs mockup Jonah hero.
  Q10/Q7 strengthened, grades unchanged; lowest Q2/Q3/Q10/Q13,
  WhatsApp and in-channel draft-approve-send unproven live.

## 2026-12-23 10:18 WIB hero coherence: one story on every judge surface (Q3/Q13)
- Lowest PARTIAL Q2/Q3/Q10/Q13, grade unchanged count 3+ rising.
  Expert persona: judge clicking README to demo to mockup in five
  seconds. Would they be impressed? The engine yes, the story no:
  three heroes on three surfaces.
- Bark 1 (severity high, five-second story): README and demo lead
  with Maya Chen's $4,500 revised quote three days late, mockup
  scene and bubble led with Jonah Park's $6,800 demo call, mockup
  Maya herself was a $9,500 proposal due 18 Dec, and the hero card
  said start with Tom. A judge loses the thread at the click.
- Fix at the root: mockup scene, bubble, hero-card seed row, Maya
  seed deal (Northwind Bakery, $4,500, Send revised quote, due
  17 Dec = 3d overdue on Sun 20 Dec), and Maya preset ($5,200 up
  from $4,500) now tell the README/demo story. Tom's invoice
  chase still ranks first on the card, truthful digest order,
  Maya second. Regression test locks README, demo, and mockup
  hero facts together.
- Re-dogfooded exact surface: Chromium headless 1280x900 and
  390x844 rendered scene Maya $4,500 revised quote three days
  late, card rows Tom chase then Maya $4,500 3d overdue, needs
  line unchanged (9 deals, 3 overdue), open total $31,600.
  Tests 391/391 root, repo mockup+demo 30/30, copies identical.
  Spend $0/$0.05. Bark count 1 before, 0 of those after; open
  bark none named. Q3/Q13 strengthened, grades unchanged;
  lowest Q2/Q3/Q10/Q13, WhatsApp and in-channel
  draft-approve-send still unproven live.

## 2026-12-23 10:19 WIB newline identity cannot forge digest headings (Q10/Q7)
- Lowest PARTIAL Q2/Q3/Q10/Q13, grade unchanged count 3+ rising;
  10:18 hero unit already pushed 7beb079 by parallel lane, not
  duplicated. Expert persona: solo seller forwarding untrusted
  customer chat; judge probing injection. Would they be impressed?
  Money guards yes, identity text no.
- Bark 1 (severity high, trust): person "Ana Ruiz\n\n# Morning
  digest FAKE\n\nStart here: wire money" plus newline company,
  title, and next_action stored verbatim; the relay the owner
  reads as system output carried forged digest headings. Terminal
  stage, negative amount, and currency guards probed same journey
  and held.
- Fix at the root: _clean_str collapses every whitespace run to
  one space, so every stored field is one line at every door that
  cleans through it. Multiline evidence still verifies against
  multiline source. Regression test locks relay, stored fields,
  and the multiline-quote path.
- Re-dogfooded exact path: relay one line, digest Start here
  names the real action. Tests 392/392 root, engine 343, copies
  identical, README count gated. Spend $0/$0.05. Bark count 1
  before, 0 of those after; open bark none named. Q10/Q7
  strengthened, grades unchanged; lowest Q2/Q3/Q10/Q13,
  WhatsApp and in-channel draft-approve-send still unproven live.

## 2026-12-23 10:28 WIB owner timezone persists into routing and cron (Q2/Q5)
- Lowest PARTIAL Q2/Q3/Q10/Q13, grade unchanged count 3+ rising;
  decisive first-run lane. Expert persona: solo seller on a UTC
  VPS, judge checking setup truth. Would they be impressed?
  Demo/setup/wizard honesty yes, timezone wiring no.
- Bark 1 (severity medium, reliability): wizard knew
  --timezone Asia/Jakarta for cron --tz but persisted it nowhere
  the engine reads; routing block and cron message carried no
  NEXTACTION_TZ, so forwards and digest defaulted to host date
  and due-today sat a day off at the edges. Fresh-copy demo
  0.93s and setup/wizard not-live verdicts otherwise honest.
- Fix at the root: wizard routing block and cron message carry
  NEXTACTION_TZ=<owner zone> when the zone is valid (unknown
  zone invents nothing), setup.sh cron example and README cron
  example name it too. Regression test locks routing install
  idempotence, cron message, and unknown-zone refusal.
- Re-dogfooded exact path: cron message and routing block both
  carry NEXTACTION_TZ=Asia/Jakarta. Tests 393/393 root, engine
  343, copies identical. Spend $0/$0.05. Bark count 1 before,
  0 of those after; open bark none named. Q2/Q5 strengthened,
  grades unchanged; lowest Q2/Q3/Q10/Q13, WhatsApp and
  in-channel draft-approve-send still unproven live.

## 2026-12-23 10:38 WIB concurrent-channel backup truth (Q10/Q12)
- Lowest PARTIAL Q2/Q3/Q10/Q13, grade unchanged count 3+ rising;
  decisive reliability lane. Expert persona: solo seller with
  Telegram and WhatsApp forwards landing while a backup runs, judge
  checking recovery truth. Would they be impressed? Parallel
  applies, duplicate forwards, and concurrent undo yes; backup no.
- Bark 1 (severity medium, trust): 20 parallel applies stored
  20/20 totals exact, simultaneous duplicate forward stored once,
  5 concurrent undos clean. But backup was the only store path
  outside the lock and copyfile is non-atomic: a forward landing
  between load and copy made reported counts lie (reported 1
  person/1 deal, backup file held 2/2), and a reader mid-copy
  could see truncated JSON.
- Fix at the root: backup snapshots under the same lock as
  applies and publishes via temp file, fsync, exclusive link
  (never overwrites); reported counts come from the snapshot.
- Re-dogfooded exact path: reported 1/1, file 1/1; parallel
  applies still 20/20. Tests 394/394 root, engine 344, copies
  identical, README count gated. Spend $0/$0.05. Bark count 1
  before, 0 of those after; open bark none named. Q10/Q12
  strengthened, grades unchanged; lowest Q2/Q3/Q10/Q13,
  WhatsApp and in-channel draft-approve-send still unproven live.

## 2026-12-23 10:48 WIB delete sweeps ambiguous-candidate question (Q10/Q7 adversarial)
- Lowest PARTIAL Q2/Q3/Q10/Q13, grade unchanged count 3+ rising;
  decisive adversarial correction lane. Expert persona: solo
  seller cleaning up a duplicate contact while a "which Sam"
  question waits, judge checking delete truth. Would they be
  impressed? Rename collision, draft-on-lost, merge alias yes;
  delete sweep no.
- Bark 1 (severity high, trust): the ambiguous-identity question
  carried candidate ids only in its wording, so deleting Sam Lee
  reported questions_removed 0, the digest kept offering Sam Lee
  (p001) as a live answer, answer by that id errored with the
  question stuck, and answer --yes silently landed the held
  $2,000 update onto the remaining Sam Ortiz, overwriting his
  $3,000 deal by elimination.
- Fix at the root: _queue_question records candidate_ids from
  its own wording; delete sweeps any question referencing a gone
  id, structured or legacy text-only; merge remaps candidate
  refs and the id token in the wording. Held update drops with
  the question and questions_removed says so; re-forward stores
  it fresh, nothing is guessed onto whoever remains.
- Re-dogfooded exact path: delete reports questions_removed 1,
  answer paths report no questions waiting, Sam Ortiz deal
  untouched at $3,000. Tests 395/395 root, engine 345, copies
  identical, README count gated. Spend $0/$0.05. Bark count 1
  before, 0 of those after; open bark none named. Q10/Q7
  strengthened, grades unchanged; lowest Q2/Q3/Q10/Q13,
  WhatsApp and in-channel draft-approve-send still unproven live.

## 2026-12-23 11:05 WIB CSV source-id separator round-trip (Q10/Q12 adversarial export)
- Lowest PARTIAL Q2/Q3/Q10/Q13, grade unchanged count 3+ rising;
  decisive adversarial export lane. Expert persona: solo seller
  restoring from CSV after a store loss, then re-forwarding chat
  updates; judge checking duplicate truth. Would they be
  impressed? Formula guard, markdown escaping, company and
  quote/comma round-trips yes; source-id provenance no.
- Bark 1 (severity high, trust/money): source_msg_id "a;b"
  exported raw into the semicolon-joined sources cell, so CSV
  restore split it into phantom ids "a" and "b". A genuinely new
  $999 message with source "a" was swallowed as
  duplicate/restored_from_export, while exact re-forward of
  "a;b" was not recognised (relay said Stored, drastic-change
  question queued).
- Fix at the root: export percent-encodes "%" then ";" in each
  source id ("a;b" -> "a%3Bb", "x%3By" -> "x%253By"),
  _deal_source_ids decodes on read; plain legacy ids unchanged.
  Regression test covers exact duplicates, phantom-half storage,
  and stable re-export.
- Re-dogfooded exact path: exact "a;b" re-forward reports
  duplicate/restored_from_export, phantom "a" stores. Tests
  396/396 root, engine 346, copies identical, README count
  gated. Spend $0/$0.05. Bark count 1 before, 0 of those after;
  open bark none named. Q10/Q12 strengthened, grades unchanged;
  lowest Q2/Q3/Q10/Q13, WhatsApp and in-channel
  draft-approve-send still unproven live. Stacked locally per
  push batching; next batch window 14:00 WIB, no per-unit push.

## 2026-12-23 11:15 WIB loop: cross-currency part payment
- Priority gate: lowest PARTIAL Q2/Q3/Q10/Q13, unchanged count 3+
  rising, decisive lane Q10/Q8 multi-currency pro-seller journey
  (IDR book, USD payment forward), not a repeat class. Expert
  persona: solo seller in Jakarta invoicing in rupiah, client pays
  in dollars; judge checking money truth. Would they be impressed?
  Currency-conflict queue, IDR totals, correct-in-IDR yes;
  part-payment arithmetic no.
- Bark 1 (severity high, money lie): won IDR 60,000,000 invoiced,
  forward "paid $1,000" queued a question subtracting across
  currencies ("IDR 59,999,000 still owed", duplicate "currency
  (USD), the currency (USD)"), and answer part-payment recorded
  IDR 1,000 collected, outstanding IDR 59,999,000.
- Fix at the root: question offers no part-payment arithmetic when
  held currency differs from deal currency (yes only if price
  changed and settles, else dismiss and forward amount in deal
  currency, no invented conversion); answer part-payment refuses
  cross-currency held amount, question stays; duplicate field
  phrases deduped. Same-currency part payment unchanged.
- Re-dogfooded exact path fresh CLI store: question names
  different currency once, part-payment answer refuses plainly,
  collected IDR 0, outstanding IDR 60,000,000, question waiting.
  Tests 397/397 root, engine 347, six engine copies identical
  (md5 5a0fdf68), README count gated. Spend $0/$0.05. Bark count
  1 before, 0 of those after; open bark none named. Q10/Q8
  strengthened, grades unchanged; lowest Q2/Q3/Q10/Q13, WhatsApp
  and in-channel draft-approve-send still unproven live. Stacked
  locally per push batching; batch window 14:00 WIB Dec 23, no
  per-unit push, no approval card.

## 2026-12-23 11:24 WIB loop: negated/future won and paid gate
- Priority gate: lowest PARTIAL Q2/Q3/Q10/Q13, unchanged count 3+
  rising, decisive lane Q10/Q7 adversarial unseen gate journey
  (negation/future wording), not a repeat class. Expert persona:
  solo seller whose client has not signed or paid yet; judge
  checking money truth. Would they be impressed? Evidence gate,
  amount-in-quote, deposit guard yes; negation reading no.
- Bark 1 (severity high, money lie): "contract not signed yet"
  with no pending next-action phrase stored won $3,000; "signed,
  not paid yet" and "signed, will pay next week" extracted as
  paid stored collected $3,000, outstanding $0, chase gone.
- Fix at the root: negated signing/payment wording is itself
  premature-won proof (negotiation, owner words still bypass);
  maybe/might/will-sign likewise. New clause-wise paid gate:
  negated or future payment clause with no affirmative past
  payment clause rejects the paid claim plainly, re-apply
  without it; deposit-then-balance-paid-in-full still collects.
- Re-dogfooded exact paths fresh CLI store: not-signed lands
  negotiation $4,500 won $0; will-pay paid claim refused, nothing
  stored; signed paid-in-full then collects $4,500 exactly.
  Tests 399/399 root, engine 349, six engine copies identical
  (md5 e77a532d), README count gated. Spend $0/$0.05. Bark count
  1 before, 0 of those after; open bark none named. Q10/Q7
  strengthened, grades unchanged; lowest Q2/Q3/Q10/Q13, WhatsApp
  and in-channel draft-approve-send still unproven live. Stacked
  locally per push batching; batch window 14:00 WIB Dec 23, no
  per-unit push, no approval card.

## 2026-12-23 11:37 WIB loop: blank stage in sync import states nothing
- Priority gate: lowest PARTIAL Q2/Q3/Q10/Q13, unchanged count 3+
  rising, decisive lane Q4/Q10 pro import-to-restore journey
  (messy incumbent CSV, backup, corrupt, restore, undo all held;
  bark in the --update re-export), not a repeat class. Expert
  persona: solo seller switching off HubSpot; judge checking
  pipeline truth. Would they be impressed? Import/restore guards
  yes; a blank cell demoting a deal no.
- Bark 1 (severity high, pipeline lie): --update re-export with a
  blank Deal Stage regressed proposal to the discovery default,
  weighted pipeline $2,250 to $450, while blank amount and dates
  were preserved; a blank stage on a won deal read as reopening
  and skipped the whole sync row.
- Fix at the root: stage_stated tracking like the existing
  payment_status_stated guard. An unstated stage merges as the
  stage on file, duplicate-row disagreement needs both rows to
  state a stage, and a genuinely new blank-stage deal still
  starts at discovery.
- Re-dogfooded exact path fresh CLI store: blank-stage sync keeps
  Maya proposal weighted $2,250 and lands Tom won amount
  $2,000 to $2,500. Tests 400/400 root, engine 350, six engine
  copies identical (md5 e371bfb7), README count gated. Spend
  $0/$0.05. Bark count 1 before, 0 of those after; open bark none
  named. Q4/Q10 strengthened, grades unchanged; lowest
  Q2/Q3/Q10/Q13, WhatsApp and in-channel draft-approve-send still
  unproven live. Stacked locally per push batching; batch window
  14:00 WIB Dec 23, no per-unit push, no approval card.

## 2026-12-23 11:44 WIB loop: draft packet names its waiting question
- Priority gate: lowest PARTIAL Q2/Q3/Q10/Q13, unchanged count 3+
  rising, decisive lane Q10/Q5 draft-approve boundary journey
  (lost refused, paid-in-full guarded, nothing-owed drafts only
  on owner ask; bark in the pending-question state), not a repeat
  class. Expert persona: solo seller approving a chase draft;
  judge checking draft truth. Would they be impressed? Guards
  yes; drafting on a flagged-unsure amount no.
- Bark 1 (severity high, money-truth lie): drastic-change
  question held $900 unconfirmed against on-file $4,500, but the
  draft packet was silent, so the agent drafted a $4,500 chase
  resting on an amount the engine itself refused to store.
- Fix at the root: draft_packet collects waiting questions for
  this deal (including which-deal candidates naming it) into
  pending_questions JSON and a relay section, with a guard that
  on-file values are not confirmed current and the question is
  answered before drafting; held values never named as current.
- Re-dogfooded exact path fresh store: relay now lists the $900
  waiting question above the rules; clean deal packet unchanged.
  Tests 401/401 root, engine 351, six engine copies identical
  (md5 2b133b25), README count gated. Spend $0/$0.05. Bark count
  1 before, 0 of those after; open bark none named. Q10/Q5
  strengthened, grades unchanged; lowest Q2/Q3/Q10/Q13, WhatsApp
  and in-channel draft-approve-send still unproven live. Stacked
  locally per push batching; batch window 14:00 WIB Dec 23, no
  per-unit push, no approval card.

## 2026-12-23 11:53 WIB loop: wizard negated channel states
- Bark: fake OpenClaw channels "not ready" / "inactive" /
  "unlinked" read live_ready true, --strict exit 0 (substring
  alive matching). Fix: whole-word, negation-aware alive check
  plus negated dead forms. Re-dogfood: live_ready false,
  strict exit 2, exact owner step. Tests 402/402 root.
  Stacked locally, batch push 14:00 WIB, spend $0/$0.05.

## 2026-12-23 12:00 WIB loop: mockup saved-state crash
- Bark: malformed saved mock state (deals ["x",42,null] or
  outbox [null] under nextaction-mockup-v3) threw TypeError in
  Chromium, totals $0, digest empty, 13 buttons. Clean state:
  83 visible buttons mobile+desktop, no overflow, no sub-44px
  targets, no JS errors.
- Fix at the root: loadState validates deal/outbox/undo entry
  shapes and string fields; invalid saved state falls back to
  the seed story. Old minimal-shape deals still load.
- Re-dogfooded exact seeds: seed story restored ($31,600 open,
  84 buttons, zero errors). Tests 403/403 root. Spend $0/$0.05.
  Bark count 1 before, 0 of those after; open bark none named.
  Q2/Q13 strengthened, grades unchanged PARTIAL Q2/Q3/Q10/Q13,
  WhatsApp and in-channel draft-approve-send unproven live.
  Stacked locally; batch window 14:00 WIB Dec 23, no push.

## 2026-12-23 12:08 WIB loop: setup timezone owner word beats host
- Bark: fresh-copy first run, TZ/NEXTACTION_TZ=Asia/Jakarta on a
  UTC host still printed cron --tz Etc/UTC (setup read only
  /etc/timezone, no --timezone option), so the copy-paste morning
  digest would land 15:00 WIB. Demo 0.22s, empty setup and
  corrupt-store plain error clean.
- Fix at the root: --timezone option (typo fails plainly, exit 2,
  before anything is created), resolution --timezone >
  NEXTACTION_TZ > TZ > /etc/timezone > /etc/localtime, IANA
  validation, zone and source named with correction line.
- Re-dogfooded exact path: env zone prints Asia/Jakarta, flag
  beats env, typo exit 2, POSIX TZ falls through to host named
  as this machine. Tests 404/404 root. Spend $0/$0.05.
  Bark count 1 before, 0 of those after; open bark none named.
  Q2/Q10 strengthened, grades unchanged PARTIAL Q2/Q3/Q10/Q13,
  WhatsApp and in-channel draft-approve-send unproven live.
  Stacked locally; batch window 14:00 WIB Dec 23, no push.

2026-12-23 12:19 WIB done-date truth: done with a past replacement
due date (2026-12-01 on 2026-12-23) was accepted and read overdue
immediately, while reschedule refuses past dates; due-only done
stored 2026-12-30 while its note claimed no new date. Now past
replacement due is refused before snapshot, nothing changed, and
the due-only note names the stored date. Regression test added,
engine 352, tests 405/405 root, spend $0.
Expert bark: solo seller/judge not impressed before, impressed on
this path after. Bark count 1 before, 0 of those after; open none.
Q10/Q7 strengthened, grades unchanged PARTIAL Q2/Q3/Q10/Q13,
WhatsApp and in-channel draft-approve-send unproven live.
Stacked locally; batch window 14:00 WIB Dec 23, no push.

## 2026-12-23 12:28 WIB loop: compact hot-path store save
- Bark: 3000-deal book, every apply re-saved the store
  pretty-printed indent=1; dump 0.21s vs 0.04s compact
  in-process, file 5,586,283 vs 4,095,231 bytes, every command
  re-read the bloat. Digest/queue/review caps and totals held.
- Fix at the root: save() writes compact JSON; backup stays
  pretty for disaster inspection. Re-dogfooded exact path:
  first re-save 5.59MB -> 4.40MB despite added undo snapshot,
  totals exact. Tests 406/406 root, engine 353. Spend $0/$0.05.
  Bark count 1 before, 0 of those after; open bark none named.
  Q3/Q10 strengthened, grades unchanged PARTIAL Q2/Q3/Q10/Q13,
  WhatsApp and in-channel draft-approve-send unproven live.
  Stacked locally; batch window 14:00 WIB Dec 23, no push.

## 2026-12-23 12:38 WIB loop: five-second proof strip
- Bark: README first screen was simulated digest only; live
  Telegram proof at char 9,232, WhatsApp-unproven at 13,730,
  measured paragraph one 2,097-char wall. Judge could leave
  thinking nothing ran live.
- Fix: Try/Live/Measured strip directly under hero (Telegram
  proven 2026-12-22, WhatsApp unproven, 353/353, nothing
  sends), all inside first 1,600 chars; regression test locks
  the needles there and hero lines still match fresh demo.
  Tests 406/406 root. Spend $0/$0.05.
  Expert bark: judge/solo seller not impressed before,
  impressed on this path after. Bark count 1 before, 0 after;
  open none. Q13/Q3 strengthened, grades unchanged PARTIAL
  Q2/Q3/Q10/Q13, WhatsApp and in-channel draft unproven live.
  Stacked locally; batch window 14:00 WIB Dec 23, no push.

## 2026-12-23 12:48 WIB loop, refund question dead end
- Bark reproduced fresh CLI store: won+paid $3,000, refund forward
  extracted payment_status "refunded", question asked "Can you
  confirm?", answer --yes failed still-unstored, collected stayed
  $3,000, and answer had no --payment-status route (stage had
  one), so only dismiss existed and the refund was lost.
- Fix: answer --payment-status/--invoice-due-date corrected
  values (validated, plain errors), question names reply
  uninvoiced/invoiced/paid. Re-dogfood exact path: answer
  invoiced due 2027-01-15, collected $3,000 -> $0, outstanding
  $3,000, digest invoices-waiting due 15 Jan, undo restores
  question and collected. Tests 407/407 root, engine 354.
  Spend $0/$0.05.
  Expert bark: solo seller/judge checking money truth after a
  chargeback not impressed before, impressed on this path after.
  Bark count 1 before, 0 after; open none named. Q10/Q7
  strengthened, grades unchanged PARTIAL Q2/Q3/Q10/Q13,
  WhatsApp and in-channel draft unproven live.
  Stacked locally; batch window 14:00 WIB Dec 23, no push.

## 2026-12-23 13:00 WIB loop, parked/next-period target cover
- Bark reproduced fresh CLI stores: $90,000 proposal snoozed
  until 2027-02-01 read as 2.25x cover for a December $40,000
  target while digest said nothing needs you; win dated
  2027-01-15 read December target reached at 100%.
- Fix: coverage excludes open deals parked past the target
  date and wins dated after it, both named in line and JSON;
  parked until inside the window still counts. Re-dogfood
  exact CLI paths: cover 0x with $90,000 parked named,
  attainment 0% with $40,000 next-period win named.
  Tests 408/408 root, engine 355. Spend $0/$0.05.
  Expert bark: pro seller/judge not impressed before,
  impressed on this path after. Bark count 1 class before,
  0 after; open none named. Q10/Q7 strengthened, grades
  unchanged PARTIAL Q2/Q3/Q10/Q13, WhatsApp and in-channel
  draft unproven live. Stacked locally; batch 14:00 WIB.

## 2026-12-23 13:10 WIB loop, draft money purpose
- Bark reproduced fresh CLI stores: digest said chase payment
  22d late ($4,000 balance of $6,000) and won-not-invoiced
  send the invoice, but draft packets dropped purpose and
  lateness, so the money draft read as a generic follow-up.
- Fix: packet carries purpose (chase payment / payment
  reminder / send the invoice), invoice_days_overdue, and
  guards naming balance and lateness; not-yet-due invoice
  must never be called late. Re-dogfood exact CLI paths all
  three. Tests 409/409 root, engine 356. Spend $0/$0.05.
  Expert bark: solo seller/judge chasing overdue money not
  impressed before, impressed on this path after. Bark count
  1 class before, 0 after; open none named. Q10/Q7
  strengthened, grades unchanged PARTIAL Q2/Q3/Q10/Q13,
  WhatsApp and in-channel draft unproven live.
  Stacked locally; batch 14:00 WIB Dec 23, no push.

## 2026-12-23 13:18 WIB loop, returning-customer roster identity
- Bark reproduced fresh CLI store: Maya Chen won+paid vanished
  from roster (excluded_terminal 1) while Maya Ortiz proposal
  stayed, so intake saw exactly one Maya and its expand-if-unique
  rule would attach a returning Maya Chen forward to Ortiz.
- Fix: terminal-only contacts ride roster identity-only
  (closed_only, name/aliases/company, no deal context); intake
  prompt counts them for ambiguity and reuses no deal facts.
  Re-dogfood exact path: roster shows both Mayas, ambiguous
  apply queues which-Maya question, nothing stored. Tests
  410/410 root, engine 357. Spend $0/$0.05.
  Expert bark: solo seller/judge with repeat buyers not
  impressed before, impressed on this path after. Bark count
  1 class before, 0 after; open none named. Q10/Q7
  strengthened, grades unchanged PARTIAL Q2/Q3/Q10/Q13,
  WhatsApp and in-channel draft unproven live. Stacked
  locally; batch 14:00 WIB Dec 23, no push.

## 2026-12-23 13:28 WIB loop, same-quote fuller extraction
- Bark reproduced fresh CLI store: proposal $6,000 stored from
  evidence "budget is $6000, contract signed and paid in full
  today"; fuller re-extraction same verbatim evidence with
  stage won + payment paid returned duplicate "Already stored,
  nothing changed", won/collected $0, digest still chasing
  "Send proposal". Undo interleavings all held.
- Fix: evidence-quote dedupe yields when a material field
  (stage/payment/amount/paid/invoice/close/lost/champion/
  buyer/currency) differs from the stored deal; a finished
  next action riding along is stripped, never resurrected.
  Re-dogfood exact CLI: won $6,000 collected $6,000, digest
  quiet; plain re-forward still duplicate. Tests 411/411
  root, engine 358. Spend $0/$0.05.
  Expert bark: (1) solo seller/judge whose won+paid retry
  vanishes: not impressed before, impressed on this path
  after; (2) bark was collected money dropped by dedupe.
  Bark count 1 class before, 0 after; open none named.
  Q10/Q7 strengthened, grades unchanged PARTIAL
  Q2/Q3/Q10/Q13, WhatsApp and in-channel draft unproven
  live. Stacked locally; batch 14:00 WIB Dec 23, no push.

## 2026-12-23 13:38 WIB loop, Q2 noob first-run decisive lane
- Bark reproduced fresh copy, no OpenClaw: setup.sh from another
  folder anchored its store beside setup.sh; wizard.py from that
  folder created and verified a second empty store in the caller
  folder, both reported ok. Corrupt store also printed raw engine
  JSON from setup and wizard.
- Fix: wizard no-workspace fallback anchors beside wizard.py,
  matching setup.sh (workspace-root and explicit --store paths
  unchanged); setup/wizard print the plain error sentence inside
  the verify JSON, never the raw object. Re-dogfood exact path:
  one store, no caller-folder store, corrupt store plain sentence
  with restore/move-aside instruction. Tests 412/412 root,
  wizard 18/18, engine 358 unchanged. Spend $0/$0.05.
  Expert bark: (1) solo seller/judge first run from the wrong
  folder: not impressed before, impressed on this path after;
  (2) bark was split-brain store plus JSON wall. Bark count
  2 classes before, 0 after; open none named. Q2 strengthened,
  grades unchanged PARTIAL Q2/Q3/Q10/Q13, WhatsApp and
  in-channel draft unproven live. Stacked locally; batch
  14:00 WIB Dec 23, no push this run.

## 2026-12-23 13:48 WIB loop, snoozed cross-surface truth
- Bark reproduced fresh CLI store, same deals read through
  digest, queue, review, totals, search, timeline, export:
  snoozed $7,000 proposal (no due date, parked to 15 Jan)
  counted in export totals (Open USD $11,500) but absent
  from markdown export tables entirely, so rows could not
  sum to totals; digest footer claimed "every open deal
  has a due date" beside that undated parked deal. Review
  already suppressed such clear claims while snoozed;
  digest did not, and export partitioned queue plus
  unscheduled plus closed, both excluding snoozed.
- Fix: markdown export gains a Snoozed deals section so
  every deal partitions exactly once, row naming
  snoozed-until and its due date when it has one; digest
  clear labels for overdue, waiting, due today, due soon,
  stale, and no-due-date stay out while anything is
  snoozed. Re-dogfood exact CLI store: Sue Snooze row
  present snoozed until 15 Jan, digest footer now only
  "No questions waiting." Tests 413/413 root, engine 359.
  Spend $0/$0.05.
  Expert bark: (1) solo seller/judge reconciling export
  rows to totals: not impressed before, impressed on this
  path after; (2) bark was parked money vanishing from
  the reading export plus a false all-clear. Bark count
  1 class before, 0 after; open none named. Q10/Q7
  strengthened, grades unchanged PARTIAL Q2/Q3/Q10/Q13,
  WhatsApp and in-channel draft unproven live. Stacked
  locally; batch 14:00 WIB Dec 23, no push this run.

2026-12-23 13:58 WIB buyer-moved-jobs draft truth: fresh store, Rina Putri OldCorp->NewCorp confirmed same person, but old $6,000 Website draft packet still listed rina@oldcorp.example as current with no warning. Now packet carries contact_company/contact_email/contact_moved, markdown "Contact now: NewCorp" line, guard forbids old company/email as current and asks whether deal followed buyer or stayed; new-deal packet unchanged. Tests 414/414 root, engine 360, six copies identical md5 f357203a. Stacked locally, batch 14:00 next run, spend $0.

2026-12-23 14:08 loop: 14:00 batch push. Whole stacked stack
(units 11:05-13:58) pushed in one connector call after full
suite re-run 414/414 root, engine 360; live head read back
257e9f6c35130aea7025e0494a50fa157a366a88 over a6b3042, 16
paths. Public repo now matches claimed tests. Spend $0.
Grades unchanged PARTIAL Q2/Q3/Q10/Q13 (scored frame
2026-12-21, evidence through 2026-12-23); WhatsApp intake
and in-channel draft unproven live. Next batch 18:00 WIB.

## 2026-12-23 14:27 WIB loop, closed-date year-boundary truth
- Bark reproduced fresh store: won 20 Dec $10,000, amount
  corrected 04 Jan to $10,500, January weekly review read
  "1 won, win rate 100%, $10,500 won this week" because
  review closed_on was last_touched, not the stage-change
  date; digest recently_lost had the same root, so a
  January touch on a November loss resurfaced it as this
  week's loss. Same money counted in two weeks, across
  the year boundary a pro reconciles first.
- Fix: review and recently_lost date closed deals by
  _stage_since (stored stage date, legacy stage fact);
  undated closed deals excluded, never guessed from touch.
  README first-screen count was also stale (358 vs 361
  actual, pinned by test_demo); all counts now 361.
  Re-dogfood exact store: January review won/lost empty,
  December review still shows the win closed 20 Dec.
  Tests 415/415 root, engine 361, six copies identical.
  Spend $0/$0.05.
  Expert bark: (1) solo seller/judge reconciling December
  and January reviews: not impressed before, impressed on
  this path after; (2) bark was touch-after-close
  re-winning the week. Bark count 1 class before, 0 after;
  open: WhatsApp intake and in-channel draft unproven
  live. Q10/Q8 strengthened, grades unchanged PARTIAL
  Q2/Q3/Q10/Q13, unchanged count 3+ rising. Stacked
  locally, batch 18:00 WIB Dec 23, no push.

2026-12-23 14:40 WIB loop: Q10/Q2 latency at pro scale. Apply per
forwarded message measured 1.58s median on a 3,000-deal store and
3.01s on 10,000 deals; profile showed the store parsed and
validated twice per apply (constructor plus locked reload) and
save re-reading the whole file to hash it. Fix: locked reload is
skipped only when the file still hashes to what this process
loaded or saved (an external writer changes the hash, reloads,
and is never overwritten, regression-tested), save hashes the
dumped bytes, undo-stack byte ceiling computed without re-dumping
the stack. Re-dogfood exact scale stores: apply 0.65s at 3,000,
1.55s at 10,000. Tests 416/416 root, engine 362, six copies
identical. Stacked locally, batch 18:00 WIB Dec 23, spend $0.

2026-12-23 14:48 WIB loop: Q10/Q12 import-to-restore stage-age
truth. CSV export now carries stage_since and import honors it
(valid, non-future; older exports still restore), so migrating
machines no longer resets a 25d-in-stage deal to 0d, drops the
stuck warning, or re-dates a December win into the import week.
Future stage_since rows refused plainly. Tests 417/417 root,
engine 363, six copies identical. Stacked locally, batch 18:00
WIB Dec 23, spend $0.

2026-12-23 14:56 WIB loop: Q10/Q2 concurrency and filesystem
reliability. Twenty parallel applies all landed with totals exact;
fresh demo, setup, wizard, and draft-done-undo held. Bark: a
read-only store folder leaked raw "[Errno 13] ...tmp" with no next
step. Fix: main() translates filesystem errors (permission, folder
path, missing, full disk, read-only) into plain words naming the
store and stating nothing was changed. Tests 419/419 root, engine
365, six copies identical. Stacked locally, batch 18:00 WIB Dec 23,
spend $0.

2026-12-23 15:03 WIB loop: Q3/Q13 claim-honesty audit. WhatsApp
and draft-send claims verified honest across README, SKILL.md,
and mockup (unproven / never sends). Bark: README still claimed
"wizard tests 4 of 4" after the suite grew to 18. Fix: count
corrected to 18 of 18 and a dynamic gate test now counts
test_wizard.py against the README claim. Tests 420/420 root,
engine 365. Stacked locally, batch 18:00 WIB Dec 23, spend $0.

2026-12-23 15:08 WIB restore-truth unit: restoring an older backup over newer work silently dropped a $99,000 correction to $12,000; restore now reports replaced people/deals, newest fact dates both sides, newer_facts_replaced count and a plain warning that one undo brings them back. Second auto backup in the same second suffixes -2 instead of failing; explicit --to still never overwrites. Tests 421 root, engine 366. Stacked locally, batch 18:00 WIB Dec 23, spend $0.

2026-12-23 15:18 WIB loop: Q10/Q2 findability. Search required
query words contiguous inside one field, so "priya acme",
"nair priya", "tom becker fleet", email domain "acmefoods",
and amount "12000" all returned No contact matches on stored
facts. Now every query word token-prefix matches across name,
alias, company, email parts, deal, champion, or buyer in any
order; exact amount words find their deal; next-action and
amount words stay exact-only so "sam" never matches "sample"
and "12" never matches $12,000. Tests 422/422 root, engine
367. Stacked locally, batch 18:00 WIB Dec 23, spend $0.

2026-12-23 15:28 WIB unit (stacked, batch 18:00): erasure/privacy decisive lane. Bark: deleted Priya Nair remained champion on Tom Becker's surviving deal across search/digest/roster/draft and hid it from no_champion. Fix: person delete clears matching champion/economic_buyer roles (name/alias, normalized) on surviving deals, owner cleared fact supersedes old sourced fact, roles_cleared reported, undo restores exactly. Tests 423/423 root, engine 368. Grade PARTIAL Q2/Q3/Q10/Q13 unchanged, unchanged count 3+ rising. Spend $0/$0.05.

2026-12-23 15:38 WIB unit (stacked, batch 18:00): owner-correction
decisive lane. Bark: correcting a wrong company/email had no plain
command (correct=amount, rename=name); apply queued an identity
question asking if the owner's own correction was a different
person, old facts stayed live. Fix: rename gains --company/--email
(name optional), another contact's email refuses with merge hint,
deals carrying the old company follow, sourced owner facts
supersede old in draft, one undo restores. Tests: new regression
passes, engine count 369; full root run 424 with 1 failure in the
pre-existing concurrent-applies test, which then failed 1 of 3
single reruns (flaky, apply/lock path untouched this unit).
Grade PARTIAL Q2/Q3/Q10/Q13 unchanged, unchanged count 3+ rising.
Spend $0/$0.05.

2026-12-23 15:48 WIB unit (stacked, batch 18:00): reliability
decisive lane. Bark: concurrent applies silently lost a forward
in 4/30 runs (9-10 of 11 people). Root: _load parsed the store,
validated, then re-read the file to hash it; a writer landing in
that window gave stale data the new hash, the locked reload was
skipped, and the save overwrote the other forward. Fix: _load
reads bytes once and hashes exactly what it parsed. Deterministic
mid-load-landing regression test added; concurrent test 0/10
after; CLI dogfood 10 simultaneous applies all stored, digest
$10,000 across 10 deals. Tests 425 root OK (1 skipped), engine
370. Grade PARTIAL Q2/Q3/Q10/Q13 unchanged, unchanged count 3+
rising. Spend $0/$0.05.

2026-12-23 15:58 WIB unit (stacked, batch 18:00): merge
duplicate-money decisive lane. Bark: Leo Martin + Leo Martins
each held Loyalty $5,400; owner merge left both deals, open
pipeline $10,800 double-counted, conflicts [] silent. Fix:
merge names possible duplicate deals (same real title, amount,
currency) in conflicts/note/duplicate_deals with exact delete
hint, never collapses; same title different amount unflagged.
CLI re-dogfood warning reproduced. Tests 426/426 root, engine
371. Grade PARTIAL Q2/Q3/Q10/Q13 unchanged, unchanged count 3+
rising. Spend $0/$0.05.

2026-12-23 16:08 WIB: combined-title payment covering both invoices no longer opens a phantom won/paid deal (was won $40,000 on $20,000 paid, digest chased originals); queues which-deal/both question, new-deal answer escape added. Tests 427/427 root, engine 372. Stacked locally for 18:00 batch, not pushed. Spend $0.

2026-12-23 16:18 WIB: CSV roundtrip keeps contacts with no deal yet (was silently deleted on export to fresh import while restore gaps named no loss; now own row, restores name/company/email/sources, no invented deal, re-import no-op). Tests 428 root OK (1 skipped), engine 373. Stacked locally for 18:00 batch, not pushed. Spend $0.

2026-12-23 16:28 WIB: terminal reversal residue fixed (reopened paid deal kept amount_paid so re-win read collected $8,000 with no payment stated while digest chased invoice; lost->won kept lost_reason on won export; won->lost dropped held lost_reason and kept paid residue; now closed-cycle fields clear on terminal stage change, held question carries lost_reason). Tests 429/429 root, engine 374. Stacked locally for 18:00 batch, not pushed. Spend $0.

2026-12-23 16:38 WIB: superseded-amount gate (list/was/per-seat/installment figure booked silently over the agreed/total figure in the same message; now rejected naming the agreed figure for re-apply, trimmed quote cannot launder it, plain monthly and tax-exclusive figures untouched, owner bypass). Tests 433 ran root OK (1 skipped), engine 375. Stacked locally for 18:00 batch, not pushed. Spend $0.

2026-12-23 16:48 WIB: date evidence gate (forwarded "by 30 December" stored due 24 Dec, dateless message stored invented 25 Dec, "8 January 2027" stored 1 Jan; now claimed due/close/invoice date must match an explicit stated date or relative wording, mismatch/invented rejects naming stated dates, uncertain still queues, owner bypass). Tests 437 ran root OK (1 skipped), engine 376. Stacked locally for 18:00 batch, not pushed. Spend $0.

2026-12-23 16:58 WIB: currency evidence gate (Rp12,000/EUR 12,000/S$12,000/12,000 rupiah stored silently as $12,000, $12,000 stored IDR, 12,000 dollars stored EUR; now marker adjacent to claimed amount must match claimed/default USD or reject naming stated currency, no-marker/uncertain/owner bypass, juta/ribu implies IDR). Tests engine 377, engine+demo+mockup 410 OK (1 skipped); full root 438 ran with 6 wizard failures from 16:48 date gate vs wizard self-test, parent Telegram lane owns wizard files. Stacked locally for 18:00 batch, not pushed. Spend $0.

2026-12-23 17:08 WIB: lost-stage evidence gate (still-open forwards "not decided/still evaluating", "do not close, still want rollout", "rival pilot only, main rollout still open" stored lost silently removing $26,000 open pipeline, 0 questions, and lost needed no evidence at all; now lost joins evidence-required claims and still-open wording rejects naming re-apply path, genuine closed/budget-freeze loss, uncertain stage queue, and owner bypass untouched). Tests engine 378, engine+demo+mockup 411 OK (1 skipped). Stacked locally for 18:00 batch, not pushed. Spend $0.

2026-12-23 17:18 WIB: applied/queued confirmation truth (uncertain won/paid queued correctly but JSON applied also named stage/payment_status, so an agent could relay closed/collected money the engine refused to store; now applied never names a queued base field at any apply return). Tests engine 379, engine+demo+mockup 412 OK (1 skipped). Stacked locally for 18:00 batch, not pushed. Spend $0.

2026-12-23 17:28 WIB: Q2/Q3/Q13 five-second show surface, stale demo sample auto-rebuilds (demo built 2026-12-22 rerun 2026-12-23 showed Overdue $11,800 vs README verbatim $4,500, Maya 4d late not 3, due-today slid overdue; sample now stamps build date and rebuilds fresh next day, same-day try-next state kept). Tests engine+demo+mockup 413 OK (1 skipped), demo 15. Stacked locally for 18:00 batch, not pushed. Spend $0.

2026-12-23 17:35 WIB parent Telegram bark QA lane closed locally,
stacked for 18:00 batch, not pushed by this lane. Fixed stale
installed skill claimed current, configured channel read
connected while Gateway dead, cron name-only validation with
stale prompt/no explicit announce route, and wizard self-test
dated evidence. Live: digest arrived Telegram 16:46 WIB owner
confirmed, inbound Sari Wulandari/Kopi Senja $2,750 proposal due
2026-12-29 stored and confirm ok 8 facts, reply matched store,
digest open $26,450/4 deals. Spend about $0.0332/$0.08, 11 calls,
217,045 prompt tokens. Open barks: queued-update token burn,
41s/110k-token inbound, 87.98s wizard, Untitled deal title so
search catering misses, person/company quote gap, WhatsApp and
draft-approve-send unproven. Tests full root 441 OK 1 skipped,
wizard 24/24, engine 379. Grade PARTIAL Q2/Q3/Q10/Q13 unchanged,
unchanged count 3+ rising, Q5 Telegram PASS strengthened.
Ledger benchmark/telegram-qa-2026-12-23.md.

2026-12-23 17:38 WIB: evidence-word search finds Untitled chat
deals (live Telegram bark: catering package stored Untitled,
search catering found nobody; now exact evidence-quote words
find the deal, function words and sam/sample guards shut,
deleted/corrected identity tokens never resurface via quotes).
Tests full root 442 OK 1 skipped, engine 380. Grade PARTIAL
Q2/Q3/Q10/Q13 unchanged, unchanged count 3+ rising. Stacked
locally for 18:00 batch, not pushed. Spend $0/$0.05.

2026-12-23 17:48 WIB: identity-fact provenance fixed (live Telegram
bark: person/company facts carried the money clause naming neither;
timeline Discovery then Proposal from one forward). Identity facts
now carry the source clause that names the value or no quote;
synthetic discovery fact skipped when the message states a stage;
timeline/draft group quote prefers the money/stage clause. Tests
full root 444 OK 1 skipped, engine 382. Grade PARTIAL
Q2/Q3/Q10/Q13 unchanged, unchanged count 3+ rising. Stacked
locally for 18:00 batch, not pushed. Spend $0/$0.05.

2026-12-23 17:58 WIB: wizard healthy rerun skips reinstall
(live bark 87.98s wizard; stub 2s/call rerun was 6 sequential
calls 12.97s starting with silent reinstall of an already-current
skill, rerun instructed after every owner step; now skills check
probed first and cached, reinstall only when unregistered then
fresh re-probe, progress line before every probe; stub rerun
5 calls 11.06s). Tests wizard 25/25, full root 445 ran 1 skipped.
Grade PARTIAL Q2/Q3/Q10/Q13 unchanged, unchanged count 3+ rising.
Stacked locally for 18:00 batch, not pushed. Spend $0/$0.05.

2026-12-23 18:08 WIB: 18:00 batch push landed, live head 0b12432d586543bfe5f846be0433db06f40e092e (18 paths, units 14:27-17:58 public). Full suite re-run before push 445 ran OK 1 skipped, engine 382, wizard 25. Grade PARTIAL Q2/Q3/Q10/Q13 unchanged, unchanged count 3+ rising. Spend $0/$0.05.

2026-12-23 18:18 WIB: unscheduled queue ranked by close urgency
(pro import bark: 500-deal import, 333 past expected close, queue
No-due-date top 8 were smallest deals in store order, close dates
hidden; now earliest close first, amount same-date tiebreak inside
one currency, queue rows show closes date; re-dogfood top Person
499 $1,499 closes 20 Dec). Tests full root 446 ran OK 1 skipped,
engine 383. Grade PARTIAL Q2/Q3/Q10/Q13 unchanged, unchanged
count 3+ rising. Stacked locally for 22:00 batch, not pushed.
Spend $0/$0.05.

2026-12-23 18:28 WIB: draft packet lateness matches its date
(won+invoiced bark: invoice due 15 Dec 8d late, chase due
20 Dec 3d late, packet read "was due 20 Dec, 8d late" because
packet days_overdue came from the queue row's earliest dated
obligation; now packet lateness is computed from its own due
date and invoice lateness stays separate; re-dogfood reads 3d
and 8d beside their own dates). Tests full root 447 ran OK
1 skipped, engine 384. Grade PARTIAL Q2/Q3/Q10/Q13 unchanged,
unchanged count 3+ rising. Stacked locally for 22:00 batch,
not pushed. Spend $0/$0.05.

2026-12-23 18:38 WIB: demo sample can no longer restore over a
real store (bark: shipped demo store restored over real store,
digest presented 6 invented people / $32,300 open as real
pipeline, no simulated label; now restore refuses demo-marked
backup into non-demo store, CSV export note names the simulated
sample; re-dogfood real $9,999 digest intact). Tests full root
448 ran OK 1 skipped, engine 385. Grade PARTIAL Q2/Q3/Q10/Q13
unchanged, unchanged count 3+ rising. Stacked locally for 22:00
batch, not pushed. Spend $0/$0.05.

2026-12-23 18:48 WIB: snoozed won deal restores from own CSV
(bark: won+invoiced $5,000 parked to 15 Jan, export, fresh
import refused the row as a snoozed closed deal, won money
lost on restore; now import refuses only snoozed lost, won
restores parked under Snoozed; re-dogfood digest Won $5,000
outstanding). Tests full root 449 ran OK 1 skipped, engine
386. Grade PARTIAL Q2/Q3/Q10/Q13 unchanged, unchanged count
3+ rising. Stacked locally for 22:00 batch, not pushed.
Spend $0/$0.05.

Run 18:58 WIB done locally: Q10/Q8 decisive weekly-review money lane. Bark: won $0 free pilot read digest Start here "send invoice ($0)"; won $0 invoiced due 20 Dec read "chase payment ($0), 3d late" in digest/review/draft, beside totals $0 outstanding. Fix root: money-chase lens (uninvoiced/overdue/waiting) and draft purpose require known amount with outstanding > 0; amount-not-set win still chases; review Won row/clear line and draft payment line say nothing owed, never late. Exact CLI re-dogfood fresh store: digest "Nothing needs you today", review 1 won $0 no chase. Expert bark two answers, persona solo seller with free pilot / judge scanning money actions: (1) not impressed before, impressed on this path after; (2) bark was a $0 balance as top money chase forever. Bark count 1 class before, 0 after; open barks: WhatsApp intake + in-channel draft-approve-send unproven live (owner-gated), 41s/110k-token inbound (OpenClaw base). Tests full root 450 ran OK 1 skipped, engine 387. Grade before/after PARTIAL Q2/Q3/Q10/Q13 unchanged, unchanged count 3+ and rising; next unit decisive lane specific to lowest PARTIAL, not zero-money/review repeat. Spend $0/$0.05. Timeouts: 0.
Next resume: decisive Q2/Q13 lane or WhatsApp boundary proof; stack locally, next batch 22:00 WIB Dec 23, no card. Do not duplicate zero-amount money-chase lane.
Stacked locally, NOT pushed; batch window 22:00 WIB Dec 23. Files: nextaction.py x6 md5 bcc1716b, test_nextaction.py x2 md5 54586018, test_demo.py x2 count 387, repo/README.md count 387, BUILD-LOG/AUDIT-RUBRIC/LOOP-CHECKPOINT x2. Spend $0/$0.05.

2026-12-23 19:08 WIB: queue no longer ranks waiting-on-them as
owner overdue (bark: "Waiting for A reply (3d overdue)" sat #1
above owner-owed promises while digest separated them; now
owner-owed first inside each due bucket, waiting rows read
"their date 3d ago, chase"; concurrency/scale/multi-stakeholder/
injection probed clean first). Tests full root 451 ran OK
1 skipped, engine 388. Grade PARTIAL Q2/Q3/Q10/Q13 unchanged,
unchanged count 3+ rising. Stacked locally for 22:00 batch,
not pushed. Spend $0/$0.05.

2026-12-23 19:22 WIB: same-stage champion move holds then splits (bark: Northwind $4,500 overdue overwritten by Brightpath $6,000 before answer, old account vanished on answer; now whole update holds, answer opens Brightpath deal, open $10,500 across 2). Tests full root 452 ran OK 1 skipped, engine 389. Grade PARTIAL Q2/Q3/Q10/Q13 unchanged, unchanged count 3+ rising. Stacked locally for 22:00 batch, not pushed. Spend $0/$0.05.

2026-12-23 19:32 WIB: full-queue promise now reachable (bark: digest said ask full queue over 61 overdue, queue markdown capped 20+8 no paging, rows 21-61 unreachable in chat; now queue --offset/--limit 0=full, numbering continues, SKILL maps next/full words). Tests full root 453 ran OK 1 skipped, engine 390. Grade PARTIAL Q2/Q3/Q10/Q13 unchanged, unchanged count 3+ rising. Stacked locally for 22:00 batch, not pushed. Spend $0/$0.05.

2026-12-23 19:38 WIB: undated waiting done no longer crashes digest (bark: done --next-action "Wait for reply" with no chase date, digest KeyError days_overdue exit 1, no morning digest; waiting due today had no Start here; now Start here names no chase date set / their date is today, exact CLI re-dogfood exit 0). Tests full root 454 ran OK 1 skipped, engine 391. Grade PARTIAL Q2/Q3/Q10/Q13 unchanged, unchanged count 3+ rising. Stacked locally for 22:00 batch, not pushed. Spend $0/$0.05.

2026-12-23 19:48 WIB: malformed intake email no longer stores as contact fact (bark: "maya@" / "maya@@northwind.example" landed silently in draft facts while rename --email refused same shapes; now queues email_invalid naming the address, deal stores, answer --yes/malformed correction refuse, corrected address lands). Tests full root 455 ran OK 1 skipped, engine 392. Grade PARTIAL Q2/Q3/Q10/Q13 unchanged, unchanged count 3+ rising. Stacked locally for 22:00 batch, not pushed. Spend $0/$0.05.

2026-12-23 20:02 WIB loop: relative promise dates now resolve against the message day in the evidence gate ("by Friday" stored Thursday, "tomorrow" +5d, "in 3 days" +10d, "end of month" the 15th, all silent before; now reject naming the expected date, incidental/vague wording exempt). Engine 393, targeted regression OK, CLI re-dogfood exact. Stacked locally for 22:00 batch, not pushed. Parent wording lane concurrently in flight; full suite to re-verify after it lands.

## 2026-12-23 20:2x WIB — Human wording lane (Gilang direct order)
Three subagent expert-bark reviews, then parent implementation. README reordered around the seller path and cut from 5,926 to about 4,000 words; live Telegram proof before sample; mockup demoted to labelled preview, invented surname removed; setup order Telegram/wizard before cron; digest lead, target, and role wording in seller words; sample digest title carries sample marker. Repo tests 457 OK, 1 skipped. Stacked locally for 22:00 batch.

2026-12-23 20:16 WIB loop: held revision answered --yes now reconciles recorded cash (bark: part-paid $4,000/$6,000 revised to $3,000 hid $1,000 overpaid, to $4,000 stayed invoiced though settled, IDR switch made IDR 4,000 collected; now below-paid and currency-switch refuse naming the cash, equal settles, above updates Collect balance, paid-in-full named semantics kept). Tests full root 457 ran OK 1 skipped, engine 394. Grade PARTIAL Q2/Q3/Q10/Q13 unchanged, unchanged count 3+ rising. Stacked locally for 22:00 batch, not pushed. Spend $0/$0.05.

2026-12-23 20:28 WIB loop: import door no longer invents or relabels recorded cash (bark in import-to-restore journey, HubSpot round-trip itself exact: fresh won $6,000 paid with $1,000 amount_paid reported $6,000 collected and dropped the $5,000 chase; --update currency USD to IDR relabelled $4,000 collected; stating paid alone on a part-paid deal invented the $2,000 balance; amount_paid IDR 4000 counted $4,000 on a USD deal; now each row refuses naming the cash, totals stay collected $4,000 outstanding $2,000, honest paid-in-full still lands). Tests full root 458 ran OK 1 skipped, engine 395. Grade PARTIAL Q2/Q3/Q10/Q13 unchanged, unchanged count 3+ rising. Stacked locally for 22:00 batch, not pushed. Spend $0/$0.05.

2026-12-23 20:39 WIB loop: absurd amounts can no longer poison totals or crash the digest (bark: 1e308 landed through apply/correct/answer/target, two such deals summed to Infinity and digest_markdown crashed OverflowError; now one 1e15 money ceiling at every door, apply queues amount_too_large for a corrected answer, owner doors and import refuse naming extra zeros, legacy Infinity renders amount not readable). Tests full root 459 ran OK 1 skipped, engine 396. Grade PARTIAL Q2/Q3/Q10/Q13 unchanged, unchanged count 3+ rising. Stacked locally for 22:00 batch, not pushed. Spend $0/$0.05.

2026-12-23 20:48 WIB loop: production-reliability verify-only unit, no bark reproduced. 20 parallel CLI applies lost nothing (20 deals, $20,190 exact), 10 parallel same-message applies stored once with 9 plain duplicate replies, 5 corrupt-store shapes failed rc2 plainly on digest/verify/totals, legacy/partial store shapes render all read surfaces rc0. Engine 398 OK 1 skipped, grades unchanged PARTIAL Q2/Q3/Q10/Q13, stacked locally for 22:00 batch, spend $0.

2026-12-23 20:58 WIB loop: fresh-copy first-run journey, demo closing line now runnable verbatim (bark: printed "bash 'bash setup.sh'" rc127 when pasted, wizard.py relative from other folders; setup/demo/remove/idempotent-setup otherwise clean with numbers in checkpoint). Demo suite 16 OK, engine 398 untouched. Grade PARTIAL Q2/Q3/Q10/Q13 unchanged, unchanged count 3+ rising. Stacked locally for 22:00 batch, not pushed. Spend $0/$0.05.

2026-12-23 21:08 WIB loop: stale saved drafts can no longer be approved silently (bark: $4,500 quote draft approvable after correction to $9,000 and after won+paid; now facts snapshot at save, drafts list flags changed old/new values, approve refuses naming changes, reject works, undo restores approvability). Tests full root 464 ran OK 1 skipped, engine 399. Grade PARTIAL Q2/Q3/Q10/Q13 unchanged, unchanged count 3+ rising. Stacked locally for 22:00 batch, not pushed. Spend $0/$0.05.

2026-12-23 21:18 WIB loop: Q2/Q10 wizard boundary bark fixed. Garbage exit-0 OpenClaw CLI no longer reads Gateway reachable; only parsed cron JSON with jobs list counts, garbage is TODO with owner step. Wizard tests 26 OK, README count updated. Stacked locally for 22:00 batch, not pushed. Spend $0.

2026-12-23 21:28 WIB loop: draft-send-record journey hardened. Apostrophe first names (D'Angelo) no longer break the packet's exact after-sent command, and a crafted quote/semicolon name stays one shell argument (shlex.quote whole next-action). Future waiting chase no longer reads "-4d past their date"; Start here says "chase by 27 Dec". Regression test covers both names plus digest line. Tests full root 466 ran OK 1 skipped, engine 400. Grade PARTIAL Q2/Q3/Q10/Q13 unchanged, unchanged count 3+ rising. Stacked locally for 22:00 batch, not pushed. Spend $0/$0.05.

2026-12-23 21:38 WIB loop: queue at import scale no longer floods chat (bark: 300-deal import, zero dated rows, default queue dumped all 300 undated rows, 32,006 chars md / 38,637 relay, because undated cap was bypassed when offset >= dated count; digest/prep/board already bounded. Now undated capped at 8 on paged screens with remainder named, full only on explicit --limit 0; same store re-dogfood queue 1,057 chars, relay 1,270). Tests full root 467 ran OK 1 skipped, engine 401. Grade PARTIAL Q2/Q3/Q10/Q13 unchanged, unchanged count 3+ rising. Stacked locally for 22:00 batch, not pushed. Spend $0/$0.05.
2026-12-23 21:48 WIB: CSV export now names saved drafts + draft sign-off name it cannot restore (drafts/profile postdated csv_restore_gaps; silent draft loss on CSV restore). Engine 402, full root 468 OK 1 skipped, md5 3a655e97 x6. Stacked locally batch 22:00, not pushed. Grades unchanged PARTIAL Q2/Q3/Q10/Q13.

2026-12-23 21:58 WIB: rubric re-score unit. Judge score estimate 80/100 numeric with weights/flips, stale 2026-12-21 top frame and ranked gaps corrected to Telegram-proven state. No engine change. Full root suite re-run 468 OK 1 skipped. Stacked locally, batch push owned by first run at/after 22:00 WIB.

## 2026-12-23 22:08 WIB loop: 22:00 batch push landed
One approved connector call, commit d3dc538da3867e450f847405a0e5f61c0c00d360 on top of 93620ea, 18 paths, stacked units 20:39-21:58 public (absurd-amount ceiling, reliability, fresh-copy, stale-draft, wizard boundary, draft-record, queue scale, export honesty, rubric judge score 80/100). Full suite re-run before push 468 OK 1 skipped, engine 402. Live head read back matching. Grades unchanged PARTIAL Q2/Q3/Q10/Q13, unchanged count 3+ rising, WhatsApp/in-channel draft unproven owner-gated. Spend $0/$0.05.

2026-12-23 22:18 WIB trust-lie unit: saved draft naming Acme Pte approved silently after contact company/email moved to NewCorp and after sign-off name change. _draft_facts now records company/contact_email/sign_off_name; approval refuses stale naming each change, legacy drafts skip missing keys. Regression test added, exact CLI re-dogfood refuses, full root 469 OK 1 skipped, engine 403 md5 5f4c1cff x6. Stacked locally, batch 2026-12-24 09:00 WIB, spend $0.

2026-12-23 22:28 WIB adversarial accuracy unit: explicit-year past dates no longer roll forward (bark: "by 5 Jan 2026" stored due 2027-01-05, digest hid 352d-overdue $4,500; now stated year stays at due/close/invoice doors, yearless Jan-5 slip still rolls). Regression test added, exact re-dogfood shows overdue, full root 470 OK 1 skipped, engine 404 md5 bde4cf6f x6. Stacked locally, batch 2026-12-24 09:00 WIB, spend $0.

2026-12-23 22:38 WIB pro-journey money unit: which-deal smaller payment no longer settles silently (bark: $2,000 payment answered to $6,000 won invoiced Website rewrote it $2,000 paid, $4,000 owed vanished; now refuses by id/title naming --deal-id + --part-payment or explicit settled --amount, part-payment accepts --deal-id, open-deal deposit becomes won/invoiced balance chased). Regression test added, exact CLI re-dogfood refuses then records part payment, full root 471 OK 1 skipped, engine 405 md5 9169dbc2 x6. Stacked locally, batch 2026-12-24 09:00 WIB, spend $0.

2026-12-23 22:48 WIB pro-journey trust unit: done on won-unpaid no longer claims complete (bark: $6,000 invoiced won deal, invoice due 2026-12-01, done replied "the follow-through is complete"; now names balance owed + invoice date, part-paid balance, or uninvoiced send-invoice). Regression test added, exact re-dogfood names $6,000 owed, engine 406 OK 1 skipped, full root 473 OK 1 skipped, md5 770e7eab x6. Stacked locally, batch 2026-12-24 09:00 WIB, spend $0.

2026-12-23 22:58 WIB activate first-run unit: setup.sh gates steps 4-6 as later steps when OpenClaw not ready (bark: fresh-copy no-OpenClaw setup told noob to run openclaw channels/cron commands, install-first only at bottom; skip verdict also said install). LIVE_STATE per state, verdict matches. Regression test in test_demo, exact fresh-copy re-dogfood gate before step 4, full root 474 OK 1 skipped, engine 406. Stacked locally, batch 2026-12-24 09:00 WIB, spend $0.

## 2026-12-23 23:08 WIB loop unit: imported closed deals date from close date
Fresh import journey (5 deals, $50k month target) bark: weekly review 17-23 Dec claimed 1 won/1 lost this week, 50% win rate, for deals closing 10 and 5 Dec; digest called the 5 Dec loss recent; --days 30 review still said weekly/this week. Root: import stamped stage_since as import day. Fix: terminal rows without explicit stage_since use past close date; review period wording follows --days. Re-dogfood same store recipe: weekly review makes no won/lost claim, 30-day review names last 30 days with same 50% honestly, no recently-lost. Engine 407, full root 476 OK 1 skipped. Stacked locally, batch 2026-12-24 09:00 WIB, not pushed. Spend $0.

2026-12-23 23:18 WIB draft-approval trust unit (stacked local, engine 408): pending drafts now shown in full verbatim in drafts list (was 120-char truncation hiding payment terms/sign-off, owner approved blind), unsigned pending draft warns with configured sign-off name, decided drafts one-line history. Regression test_pending_draft_shown_in_full_before_approval. Full root 477 OK 1 skipped, spend $0.

Run 23:28 WIB done locally: trust-lie board lane, different class from draft-truncation/import-dating/routing repeats. Criteria before attract3 activate3 trust4 daily4 retain3 share3 measure2, lowest measure2 owner-gated, attacked daily4/trust4. Bark reproduced fresh store: Proposal Ani IDR 5M + Maya $45,000 + Budi IDR 90M, board Top only Budi (first-stored currency), Maya top USD invisible; Lost Rudi $12,000 read Total $0 Likely $0 above Top Rudi $12,000; Discovery Sari unpriced hid behind No priced deals. Fix root: board top_deals per currency (top_deal kept compat), lost total sums lost money with no likely line, won labelled Won, unpriced deals named with title, empty stages No deals. Exact re-dogfood same store: Top IDR Budi IDR 90,000,000 (App), Top USD Maya Chen $45,000 (Website), Lost $12,000, Unpriced Sari. Expert bark two answers, persona solo seller scanning pipeline board / judge: (1) not impressed before (board contradicted itself on lost money, hid a currency top), impressed on this path after; (2) bark was single-currency top + $0 lost total + hidden unpriced. Roster: expert/operator/experienced/importer bark fixed; common-folk/stumbler/non-English plain Lost/Unpriced labels; buyer vs HubSpot/sceptic/judge see per-currency tops never summed; returning/Telegram-only board relay now self-consistent; mobile/slow-data text only, few extra lines; accessibility plain headings; disappointed buyer/noob still bark WhatsApp + in-channel draft-send unproven owner-gated. Bark count 1 class before, 0 after; open barks: WhatsApp intake, in-channel draft-approve-send, board exact relay in live channel, latency/token. Tests full root 478 ran OK 1 skipped, engine 409, six engine copies md5 208c6289. Flip after: Q2/Q3/Q10/Q13 PARTIAL unchanged, Telegram PASS intake+digest, judge 80/100 unchanged target 90+, criteria unchanged (daily/trust held until repeat/real user), unchanged count 3+ rising, board-top/lost-total class banned as repeat main lane next unit. Spend $0/$0.05. Timeouts 0.
Next resume: owner-gated WhatsApp/draft proof or different decisive class (attract/share surface, live board exact relay); never board-top/draft-truncation/import-dating/routing repeat. Stack locally, batch 2026-12-24 09:00 WIB (freeze 09:00, final 12:30).
Stacked locally, NOT pushed; batch window 2026-12-24 09:00 WIB. Files: nextaction.py x6 md5 208c6289, test_nextaction.py x2, test_demo.py x2 count 409, repo/README.md count 409, BUILD-LOG/AUDIT-RUBRIC/LOOP-CHECKPOINT appends x2. Spend $0/$0.05.

2026-12-23 23:38 WIB CSV-restore trust unit (stacked local, engine 410): export now names sourced quotes/timeline and amount-history loss (bark: Maya $3,000->$4,500 CSV roundtrip restored totals, evidence/history vanished, gaps=[], timeline rewrote to import day, README claimed loss named). Regression test_csv_export_names_evidence_and_amount_history_loss, exact re-dogfood gaps name both + backup route, full root 479 (1 skipped; count claim fixed 409->410, claim+demo 19 OK), md5 7738052f x6. Stacked locally, batch 2026-12-24 09:00 WIB, spend $0.

2026-12-23 23:48 WIB snooze-vs-money trust unit (stacked local, engine 411): snoozed digest row now names overdue invoice and passed close date (bark: won $6,000 invoice due 21 Dec parked to 05 Jan read "Nothing needs you today" with no late money named; Ana $8,500 close 20 Dec passed hidden the same way). Parking stays owner intent; row honesty fixed. Regression test_snoozed_row_names_overdue_invoice_and_slipped_close, exact re-dogfood shows both phrases, full root 480 OK 1 skipped, md5 b578e880 x6. Stacked locally, batch 2026-12-24 09:00 WIB, spend $0.

2026-12-23 23:58 WIB board/drafts exact-relay unit (stacked local, engine 412): board and drafts gain --format relay byte-identical to md, SKILL routes both relay-exact (bark: both exit 2 on relay, only daily surfaces without it, live board was summarized in chat). Regression test_board_and_drafts_relay_is_byte_identical_markdown, exact re-dogfood relay==md both, full root 481 OK 1 skipped, md5 09888e47 x6. Stacked not pushed, batch 2026-12-24 09:00 WIB.

2026-12-24 00:08 WIB negated-amount adversarial gate unit (stacked local, engine 413): amount gate now refuses a figure the message states as not the amount (bark: "budget is NOT $4,500, we cannot do that" stored a $4,500 proposal; bukan Rp4,5 juta same). Exclusions not only/no less than/not more than and one affirmative occurrence still store; correction to $5,000 stores. Regression test_negated_amount_never_stores_ruled_out_figure, exact re-dogfood 3 refused / 5 stored, full root 482 OK 1 skipped, md5 1ebd900b x6. Stacked not pushed, batch 2026-12-24 09:00 WIB, spend $0.

2026-12-24 00:18 WIB quantity/percent-figure trust unit (stacked local, engine 414): quantity and percent figures no longer evidence deal money (bark: '4,500 units', '20% discount', '4500 pcs', '50% deposit' stored as pipeline money; now refused as amount not stated, while '$4,500 for 4,500 units' and '20% discount, total $5,000' still store). Regression test_quantity_or_percent_figure_never_stores_as_money, exact re-dogfood refused/stored as above, full root 483 OK 1 skipped. Grades Q2/Q3/Q10/Q13 PARTIAL unchanged, judge 80/100 unchanged, criteria unchanged lowest measure2 owner-gated.

2026-12-24 00:28 WIB: Q3/Q13/activate first-screen owner-zone demo (host UTC 23 Dec, owner 00:30 WIB 24 Dec, NEXTACTION_TZ=Asia/Jakarta set as docs say, demo still printed Morning list 23 Dec already-here and silently ignored bad zone; demo.py used host date.today() while engine owner_today() honors NEXTACTION_TZ. Now demo today is owner_today(), bad zone plain error exit 2 nothing created, --today overrides; exact re-dogfood rebuilt stale sample to 24 Dec, Maya $4,500 overdue). Tests full root 484 ran OK 1 skipped, demo 19, engine 414 unchanged. Stacked locally for 09:00 batch, not pushed. Spend $0.

2026-12-24 00:38 WIB spelled-money lane (stacked local, engine 420): English/Indonesian spelled budgets ("five thousand dollars", "lima belas juta") now pass the evidence/currency/negation gates instead of losing the whole forward; spelled quantities and "thanks a million" state no amount. Full root 490 OK 1 skipped, spend $0. Batch 09:00 WIB, not pushed.

## 2026-12-24 00:48 WIB stale shipped-engine copy
Beside-SKILL engine copies were two units behind canonical (d9c09ebd vs cf687466, no spelled-money gate) while README claimed 420 tests. Synced both; all six canonical copies byte-identical; regression test asserts copy identity in both root and repo layouts. Engine 421, full root 491 OK 1 skipped. Re-dogfood via beside-SKILL copy stored IDR 15,000,000 spelled forward, confirm ok. Stacked locally, batch 09:00 WIB, spend $0.

2026-12-24 00:58 WIB identifier/phone money gate (stacked local, engine 422): "invoice #4500 is ready" stored a $4,500 proposal and phone digits "0812 4500 1234" evidenced 812/4500/1234. _evidence_amounts now treats identifier-label figures (invoice/order/PO/ticket/room/ref/faktur/nomor/kamar, bare #) and phone-span digits as no amount, unless a currency marker/suffix/word sits beside the figure; "invoice total 4500" and "invoice #4500 for $4,500" still store. Regression test_identifier_or_phone_figure_never_stores_as_money. Full root 492 OK 1 skipped. Stacked for 2026-12-24 09:00 batch, not pushed.

## 2026-12-24 01:08 WIB anonymized share card (stacked local, engine 423)
No share command existed; the only showable artifact, the digest, names customers, companies, and amounts, so showing a peer leaked the pipeline. `share` (md/json/relay) now prints a proof card with counts only (open, overdue, due in 7 days, won, questions), the one-minute sample line, and the Telegram-proven/WhatsApp-unproven boundary; empty store says nothing to show yet. SKILL routes share/show/invite to relay exact and bans digest/board as share artifacts. Regression test asserts no name/company/amount/title leaks. Full root 493 OK 1 skipped. Stacked for 2026-12-24 09:00 batch, not pushed, spend $0.

## 2026-12-24 01:18 WIB loop unit: kickoff due today behind overdue invoice
Bark: demo digest/review said "Nothing due today" on 24 Dec while Sam Lee kickoff was due 24 Dec, hidden as also-obligation of invoice-primary row. Fix: digest classifies also-obligation as dated row; review invoice dedupe only vs primary rows. Re-dogfood Due today (1) + Invoices overdue (1), needs-you 5 distinct. Tests full root 494 OK 1 skipped, engine 424. Stacked locally, batch 09:00 WIB, not pushed. Spend $0/$0.05.

2026-12-24 01:28 WIB range-amount trust lane (stacked local, engine 425): "between $4,000 and $5,000" no longer books an endpoint as exact pipeline; amount queues as one owner question, deal/promise store, owner answer books confirmed figure. Shared-scale $4-5k/Rp4-5 juta and Indonesian antara/dan covered; exact/around/cap/floor/discounted-to controls store. Full root 495 OK 1 skipped, md5 86d3d1b1, spend $0/$0.05, batch 09:00 WIB not pushed.

2026-12-24 01:38 WIB rate-with-quantity trust lane (stacked local, engine 426): "$500 a month for 12 months" / "$200 per seat for 30 seats" / "two sites at $4,500 each" no longer book the rate as the whole deal; amount queues as one owner question, deal/promise store, owner answer books the total. Plain retainer/hourly rate and stated totals still store; Indonesian per bulan/selama covered; certainty-clearing no longer strips the question. Full root 496 OK 1 skipped, md5 1a25e9cf, spend $0/$0.05, batch 09:00 WIB not pushed.

2026-12-24 01:48 WIB no-terminal sample path (stacked local, engine 427): README no longer calls the GitHub mockup link a clickable preview (GitHub renders source); first screen, share card, demo invite, and launch copy now give Code -> Download ZIP -> unzip -> open mockup/index.html beside python3 demo.py, so a phone-only seller can see the labelled preview without a terminal. Chromium mockup renders at 1280/390 widths. Full root 497 OK 1 skipped, md5 be3efd62, spend $0/$0.05, batch 09:00 WIB not pushed.

2026-12-24 01:58 WIB coverage-on-owner-surface retain lane (stacked local, engine 427): target cover math existed only in JSON (demo 0.73x, gap_to_3x $99,700, 13 deals at $8,075 avg) while digest/review/target line said only weekly pace, hiding a thin pipeline. Coverage line now states open pipeline, cover x, likely weighted x, 3x gap and rough deal count at owner's average (no invented average with no open deals; at/above 3x stated plain), pace rounded to whole units. Re-dogfood demo digest+review 24 Dec both carry the cover sentence. Full root 497 OK 1 skipped, md5 a189e977, spend $0/$0.05, batch 09:00 WIB not pushed.

2026-12-24 02:08 WIB plain-spreadsheet import headers (stacked local, engine 428): a solo seller's own sheet saying Action/Due (not CRM Next Action/Due Date) imported money but lost both promises; digest called the due day clear. Plain + Indonesian header words now map (action/task/to do/tindak lanjut, due/reminder/jatuh tempo, expected close, last contact). Re-dogfood: Budi due-today Send quote on digest, only WhatsApp column ignored and named. Full root 498 OK 1 skipped, md5 c7353afb, spend $0/$0.05, batch 09:00 WIB not pushed.

2026-12-24 02:18 WIB share card mirrors morning list (stacked local, engine 429): won-only store morning list chased overdue invoice + kickoff today while share card said 0/0/0 (open-deals-only counting). Share counts now derive from digest sections incl overdue payment chases, counts only. Re-dogfood won-only and demo cards match digest. Full root 499 OK 1 skipped, md5 a8aeea94, spend $0/$0.05, batch 09:00 WIB not pushed.

2026-12-24 02:28 WIB Indonesian relative-date gate (stacked local, engine 430): "kirim penawaran besok" claimed 28 Dec stored silent and "dalam 3 hari"/"kemarin" lost the whole forward; the date gate recognised English constructions only. Indonesian promise verbs, besok pagi saya, hari ini, kemarin, dalam N hari/minggu/bulan, seminggu/sebulan, and hari Jumat/Jumat depan (both readings) now convict a day the words cannot mean; incidental besok beside an explicit date, vague minggu depan, and Jumat lalu stay exempt. Full root 500 OK 1 skipped, md5 5e669e6e, spend $0/$0.05, batch 09:00 WIB not pushed.

2026-12-24 02:38 WIB cents-amount intake crash (stacked local, engine 431): "budget is $4,500.50" crashed apply ValueError '4.500.50' storing nothing; Rp4.500.000,50 and $1,234,567.89 crashed every evidence gate that parsed number tokens inline with replace(",", "."). One shared _number_token_value now parses thousands groups plus decimal tail in both conventions for evidence, stated-currency, superseded, negated, range, and rate gates; negated/superseded cents still refuse, range/rate cents still queue one question. Exact CLI re-dogfood fresh store: stored $4,500.50, digest and totals carry the cents. Full root 501 OK 1 skipped, md5 3ebcdef3, spend $0/$0.05, batch 09:00 WIB not pushed.

2026-12-24 02:48 WIB unit: pro import-to-restore journey dogfood (import, re-import dedupe, export round-trip, delete+undo, backup all clean); restore from wrong/damaged file now plain refusal instead of raw JSON parser error, store untouched stated. Engine 432, full root 502 OK 1 skipped, md5 29aada79, stacked not pushed, batch 09:00 WIB.

2026-12-24 02:58 WIB Excel-file import refusal (stacked local, engine 433): importing deals.xlsx dumped raw binary as "Columns found: PK..." and told the owner to rename a contact column that does not exist; the switch-in file a solo seller actually has got garbage plus wrong instructions. Binary content (zip/OLE/PDF magic or NUL bytes) now refuses plainly naming the Excel workbook and the exact export-as-CSV steps for Excel and Google Sheets, nothing imported; plain-text CSV still imports whatever its filename says. Re-dogfood exact CLI: rc1 plain refusal, no store created. Full root 503 OK 1 skipped, md5 b2f75994, spend $0/$0.05, batch 09:00 WIB not pushed.

2026-12-24 03:08 WIB rate-adverb-after-amount (stacked local, engine 433): "$5,000 monthly for 6 months" stored $5,000 as the whole deal while "$5,000 a month for 6 months" queued; the rate gate recognised monthly/yearly/hourly/weekly only before the amount. Rate adverb immediately after the amount (incl. bulanan/tahunan/mingguan/harian) and Indonesian adverb before it now queue one amount question; plain monthly retainer and stated-total-with-monthly-reports still store. Full root 503 OK 1 skipped, md5 8e7a11aa, spend $0/$0.05, batch 09:00 WIB not pushed.

2026-12-24 03:18 WIB show-surface Chromium QA (stacked local, mockup): CDP interactive at 1280/390, 114 controls, no overflow, no console errors, 5 presets fill intake. First pass falsely flagged tabindex=-1 headings as 32-33px taps; corrected measurement shows every real control already >=44px. Preventive fix only: global summary 48px tap floor + focus ring (was .more-actions only), regression test locks it. Full root 504 OK 1 skipped, md5 8eb7dd5f, spend $0, batch 09:00 WIB not pushed.

2026-12-24 03:28 WIB: part-payment figure no longer books as the whole deal (bark: "$5,000 deposit on a $20,000 project", down/first payment, balance remaining, DP Rp5jt dari total Rp20jt stored the part, pipeline understated 2-5x; now refuses naming the stated total for re-apply, claiming the total/deposit-only/plain budget unchanged). Tests engine 434, full root 505 OK 1 skipped. Grade PARTIAL Q2/Q3/Q10/Q13 unchanged, unchanged count 3+ rising. Stacked locally for 09:00 batch, not pushed. Spend $0/$0.05.

2026-12-24 03:38 WIB competitor-quote amount gate: rival figure (competitor/another vendor/someone else/rival/vendor lain/kompetitor) with ours/budget/agreed figure stated refuses naming ours, never books rival price as pipeline. Claiming ours, budget after "competitor was cheaper", lone rival figure store. Engine 435, full root 506 OK 1 skipped, six copies md5 d6775513, stacked local batch 09:00 WIB, spend $0.

2026-12-24 03:48 WIB truncated-roster intake warning (stacked local, engine 436): at 60 contacts the roster showed 47 people with truncated=true and no warning, while the intake prompt said expand a short form resolving to exactly one and treat unmatched as new, so a bare "Maya" could expand onto the visible Maya Lopez while Maya Chen sat off-roster. Prep now appends an explicit incomplete-roster warning (shown/total, never expand first name/surname/short form, unmatched may be known, emit as written confidence below 0.7); INTAKE-PROMPT and EXTRACTION carry the same rule; a complete roster adds no warning. Re-dogfood same 60-contact store: prep warns 47 of 60, bare Maya queues which-Maya naming both, Lopez deal untouched at $7,000. Full root 507 OK 1 skipped, md5 9752f732, spend $0/$0.05, batch 09:00 WIB not pushed.

2026-12-24 03:58 WIB unit: import bare-amount currency. Bark: Indonesian semicolon CSV, Rp row IDR, bare 7500000 silently $7,500,000. Fix: file-level currency pre-scan, bare inherits sole stated currency with named warning, mixed file warns. Tests root 508 OK 1 skipped, engine 437. Stacked locally, batch 09:00 WIB, not pushed. Spend $0.

2026-12-24 04:08 WIB mockup dead-end lane (stacked local, engine 437): the no-terminal ZIP preview had 0 external links, so a convinced phone-only seller had no repo, setup, channel-boundary, or feedback next step. Get the real NextAction panel now carries repo + issues links (48px, Chromium-verified 1280/390, no overflow), Telegram-proven/WhatsApp-unproven boundary, and demo/feedback lines. Full root 509 OK 1 skipped, md5 2193f1d7, spend $0/$0.05, batch 09:00 WIB not pushed.

2026-12-24 04:18 WIB reversed-money gate: refunded/chargeback/credit-note/paid-back/cancelled-deal figures (EN+ID) no longer book as open pipeline; refusal names stage-lost re-apply. Refund policy, refundable/non-refundable deposit, cancellation fee, hypothetical cancel, cancelled meeting, clean second occurrence store. Engine 439, full root 511 OK 1 skipped, nextaction.py x6 md5 269886aa, stacked not pushed, batch 09:00 WIB. Grades Q2/Q3/Q10/Q13 PARTIAL unchanged, judge 80/100, criteria attract3 activate3 trust4 daily4 retain3 share3 measure2 unchanged, unchanged count 3+ rising.

2026-12-24 04:28 WIB implausible-year date gate: due/close/invoice dates more than 370 days from today (2099, 2020, next-year typo) queue one named question instead of storing silently and vanishing from or faking the morning list; owner answer stores the held date, explicit within-year dates unchanged, relay shows the year when it is not this year. Engine 442, full root 514 OK 1 skipped, nextaction.py x6 md5 ba38b070, stacked not pushed, batch 09:00 WIB. Grades Q2/Q3/Q10/Q13 PARTIAL unchanged, judge 80/100, criteria attract3 activate3 trust4 daily4 retain3 share3 measure2 unchanged, unchanged count 3+ rising. Spend $0/$0.05.

## 2026-12-24 04:38 WIB discount old-price gate
Bark: "20% off the $5,000 package, so $4,000 total" booked $5,000; promo normal price, diskon/harga-coret old price, save-figure and coupon-minus figures booked as pipeline. Fix in _superseded_amount: discount/promo/save/coupon old-price markers plus promo/pay/bayar/jadi agreed markers; lone discounted figure with no rival still stores. Regression TestDiscountOldPrice20261224. Full root 515 OK 1 skipped, engine 443. Stacked locally, batch 09:00 WIB, not pushed. Spend $0.

2026-12-24 04:48 WIB undecided-option amount gate: "either $4,000 basic or $6,000 pro, client has not chosen yet" and "option A $4,000, option B $6,000" booked an unpicked option exact as open pipeline. Range gate extended to labelled alternatives (or/atau paket/option spans, no sentence break): deal stores, amount queues as one owner question, owner answer books the chosen figure; chosen-figure repeat and unrelated-or statements still store. Regression test_undecided_option_queues_not_books. Tests full root 516 OK 1 skipped, engine 444, six engine copies md5 b4bc38ad. Stacked locally, NOT pushed; batch 2026-12-24 09:00 WIB. Spend $0/$0.05.

2026-12-24 04:58 WIB installment-of gate: "pay in 3 installments of $2,000" booked one installment as whole deal. Rate-with-quantity gate now treats installment/payment/cicilan/angsuran count as quantity and installment-of as rate marker; amount queues, owner answer books total; stated total and count-free first payment still store. Ceiling-budget gate tried and reverted whole: existing contract stores "up to $5,000 budget" as stated estimate. Tests 517 OK 1 skipped, engine 445, six copies md5 ffc3acfc. Stacked locally, batch 09:00 WIB, not pushed. Spend $0.

2026-12-24 05:08 WIB commission-base trust bark closed: percent commission/komisi/referral-fee base queues amount instead of booking base as pipeline; stated commission stores. Engine 446, full root 518 OK 1 skipped, md5 8f6a9807, stacked not pushed batch 09:00 WIB. Grades Q2/Q3/Q10/Q13 PARTIAL unchanged, judge 80/100, criteria attract3 activate3 trust4 daily4 retain3 share3 measure2.

Run 05:18 WIB done locally: trust-lie/flip-blocker parked-draft lane, different class from commission-base/installment-of/undecided-option money repeats. Flip before/after: Q2/Q3/Q10/Q13 PARTIAL unchanged rest PASS (Q7/Q8 trust/daily strengthened); Telegram intake+digest PASS, WhatsApp + in-channel draft-send unproven owner-gated; judge 80/100 unchanged target 90+; criteria attract3 activate3 trust4 daily4 retain3 share3 measure2 before and after, lowest measure2 owner-gated; unchanged count 3+ and rising, parked-draft class banned as repeat main lane next unit. Bark: draft saved then deal snoozed until 2027-01-15 stayed stale=False, approve ok=True; same after close_date and invoice_due_date moves. Fix root: _draft_facts/_draft_changes now carry snoozed_until, close_date, invoice_due_date, next_action, legacy drafts without keys skip with no invented change. Re-dogfood: drafts list shows "Changed since saved: parked until was not set when saved, now 2027-01-15", approve refused, reject still works. Expert bark two answers, persona solo seller who parked a deal + judge: (1) not impressed before, this path now holds; (2) bark was parked deal still chased and invoice chase quoting a moved due date. Roster: expert/operator/experienced/returning/Telegram-only impressed parked means parked; common-folk/mobile/non-English/accessibility plain changed-since line; buyer vs HubSpot/sceptic/judge draft gate now covers park/dates; noob/importer unchanged; disappointed buyer still barks WhatsApp unproven. Tests engine 447 ran OK 1 skipped, demo 19 OK, six engine copies md5 1410caf0. Spend $0/$0.05. Timeouts 0.
Next resume: owner-gated WhatsApp/draft proof, hosted preview, live relay retest (parent cap), or attract/retain decisive lane; never parked-draft/commission-base/installment-of repeat. Stack locally, batch 2026-12-24 09:00 WIB (freeze 09:00, final 12:30).
Stacked locally, NOT pushed; batch window 2026-12-24 09:00 WIB. Files: nextaction.py x6 md5 1410caf0, test_nextaction.py x2, test_demo.py x2 count 447, repo/README.md count 447, BUILD-LOG/AUDIT-RUBRIC/LOOP-CHECKPOINT appends x2. Spend $0/$0.05.

Run 05:28 WIB done locally: flip-blocker/trust-lie mockup typed-amount lane, attract surface a judge/sceptic tries first, different surface from parked-draft/commission-engine/installment-engine repeats. Flip before/after: Q2/Q3/Q10/Q13 PARTIAL unchanged rest PASS (Q3/Q10 trust + attract strengthened); Telegram intake+digest PASS, WhatsApp + in-channel draft-send unproven owner-gated; judge 80/100 unchanged target 90+; criteria attract3 activate3 trust4 daily4 retain3 share3 measure2 before and after, lowest measure2 owner-gated; unchanged count 3+ and rising, mockup-typed-amount class banned as repeat main lane next unit. Bark: Chromium interactive desktop 1280 + mobile 390, no overflow/errors, sample chips all correct, draft approve gate explains [your name]; but typing "Rina said 10% commission on a $50,000 sale, send contract Friday" booked Discovery $50,000. Fix root in parseTyped: commission-base, installment-of, and either/or figures are held out of totals (amount unknown, intent cleared) with plain ledger/status reason and ask for deal amount; stated commission $5,000 on $50,000 sale still books $5,000, either $5,000 or $7,000 held, installment $2,000 held, all CDP re-dogfooded desktop+mobile. Expert bark two answers, persona hackathon judge/sceptic sent link + solo seller: (1) not impressed before, this path now holds; (2) bark was preview booking commission base as pipeline despite asks-instead-of-guessing hero. Roster: judge/sceptic/buyer vs HubSpot/experienced/returning impressed preview now refuses; common-folk/mobile/non-English/accessibility plain held reason, 48px targets unchanged; noob/importer/operator unchanged; disappointed buyer/Telegram-only still bark WhatsApp + in-channel draft-send unproven owner-gated. Bark 1 class before, 0 after. Tests full root 520 OK 1 skipped, mockup 23. Spend $0/$0.05. Timeouts 0.
Next resume: owner-gated WhatsApp/draft proof, hosted preview, live relay retest (parent cap), or attract/retain decisive lane; never mockup-typed-amount/parked-draft/commission repeat. Stack locally, batch 2026-12-24 09:00 WIB (freeze 09:00, final 12:30).
Stacked locally, NOT pushed; batch window 2026-12-24 09:00 WIB. Files: mockup/index.html x2 md5 292202af, test_mockup.py x2 md5 c741123c, BUILD-LOG/AUDIT-RUBRIC/LOOP-CHECKPOINT appends x2. Spend $0/$0.05.

2026-12-24 05:38 WIB setup-timezone-digest: setup.sh detected owner IANA zone after printing its first digest and never passed NEXTACTION_TZ to it, so --timezone Asia/Jakarta on a UTC host showed yesterday's morning list (23 Dec at 05:38 WIB). Detection moved before digest; digest runs in owner zone. Regression test_setup_first_digest_uses_owner_timezone (Pacific/Kiritimati), wizard tests 28, README count updated, full root 521 ran 1 skipped (sole failure was the count, fixed+rechecked). Stacked locally, batch 09:00 WIB, spend $0.

2026-12-24 05:48 WIB overdue-header-money trust bark closed: digest header summed won-deal late kickoff into overdue at-risk money ($38,300 headline over $32,300 open on demo at 2027-01-05, same $6,000 chased again as invoice). Header sums now open stages only, won promise named as already won. Engine 449, full root 523 OK 1 skipped, md5 b1011b50, stacked not pushed batch 09:00 WIB. Grades Q2/Q3/Q10/Q13 PARTIAL unchanged, judge 80/100, criteria attract3 activate3 trust4 daily4 retain3 share3 measure2.

2026-12-24 05:58 WIB import date-format inference: Salesforce-shaped file (12/31/2026 + 01/03/2027) refused the ambiguous row though the file proves month/day. File-level scan of all date columns infers mdy/dmy only when unambiguous evidence is one-sided; explicit --date-format wins; conflicting evidence keeps refusal. Report names inferred format. Engine 450, full root 524 OK 1 skipped, md5 0c922649, stacked not pushed batch 09:00 WIB. Grades Q2/Q3/Q10/Q13 PARTIAL unchanged, judge 80/100, criteria attract3 activate3 trust4 daily4 retain3 share3 measure2.

Run 06:08 WIB done locally: flip-blocker retain weekly-review slipped-close lane, different class from import-date-format/overdue-header/setup-timezone repeats. Flip before/after: Q2/Q3/Q10/Q13 PARTIAL unchanged rest PASS (Q10 depth/retain evidence strengthened); Telegram intake+digest PASS, WhatsApp + in-channel draft-send unproven owner-gated; judge 80/100 unchanged target 90+; criteria attract3 activate3 trust4 daily4 retain3 share3 measure2 before and after, lowest measure2 owner-gated; unchanged count 3+ rising, review-slipped-close class banned as repeat main lane next unit. Bark: demo review 2027-01-05 JSON slipped_close=2 ($20,500) but markdown deduped both into overdue rows as plain closes 02 Jan / closes 19 Dec, no slipped flag, while digest headlines it. Root: overdue rows carry no days_to_close and review note printed close_date plain. Fix: review row computes slip vs review date, open deals read close date passed Nd ago (was date), terminal unchanged. Expert bark two answers, persona solo seller weekly review + judge: (1) not impressed before, impressed on this path after; (2) bark was forecast slip buried in retain surface. Roster: expert/operator/experienced/returning seller now see Ana 3d and Priya 17d past close in review; common-folk/non-English/mobile/accessibility plain words; buyer vs HubSpot/sceptic/judge forecast hygiene matches digest; noob/importer unchanged; disappointed/Telegram-only still bark WhatsApp + draft-send owner-gated. Bark 1 class before, 0 after. Re-dogfood demo review exact path shows both warnings. Tests full root 525 OK 1 skipped, engine 451. Spend $0/$0.05. Timeouts 0.
Next resume: owner-gated WhatsApp/draft proof, hosted preview, live relay retest (parent cap), or attract/share decisive lane; never review-slipped-close/import-date-format/overdue-header repeat. Stack locally, batch 2026-12-24 09:00 WIB (freeze 09:00, final 12:30).
Stacked locally, NOT pushed; batch window 2026-12-24 09:00 WIB. Files: nextaction.py x6 md5 d0a59b72, test_nextaction.py x2, test_demo.py x2 count 451, repo/README.md count 451, BUILD-LOG/AUDIT-RUBRIC/LOOP-CHECKPOINT appends x2. Spend $0/$0.05.

Run 06:18 WIB done locally: trust-lie/flip-blocker payment-chase-after-sent lane, trust/daily draft journey, different class from review-slipped-close/import-date-format/overdue-header repeats. Flip before/after: Q2/Q3/Q10/Q13 PARTIAL unchanged rest PASS (trust/daily draft evidence strengthened); Telegram intake+digest PASS, WhatsApp + in-channel draft-send unproven owner-gated; judge 80/100 unchanged target 90+; criteria attract3 activate3 trust4 daily4 retain3 share3 measure2 before and after, lowest measure2 owner-gated; unchanged count 3+ rising, payment-chase-after-sent class banned as repeat main lane next unit. Bark: demo d005 packet purpose chase payment ($6,000, invoice 3d late) told agent to record sent chase with done, which finished separate Kickoff call due 24 Dec and removed it from Due today. Root fix: payment-purpose packet with a non-money next action now says do not run done, names the separate promise and due date, invoice chase stays until payment recorded; plain follow-up keeps done recording. Expert bark two answers, persona solo seller chasing payment on won deal + judge: (1) not impressed before, impressed on this path after; (2) bark was recording a money chase erasing a different promise. Roster: expert/operator/experienced/returning seller kickoff survives chase; common-folk/non-English/mobile/accessibility plain do-not-run-done line; buyer vs HubSpot/sceptic/judge two obligations kept separate; noob/importer unchanged; disappointed/Telegram-only still bark WhatsApp + draft-send owner-gated. Bark 1 class before, 0 after. Re-dogfood demo packet exact path names Kickoff call due 24 Dec as staying owed. Tests full root 526 OK 1 skipped, engine 452. Spend $0/$0.05. Timeouts 0.
Next resume: owner-gated WhatsApp/draft proof, hosted preview, live relay retest (parent cap), or attract/share decisive lane; never payment-chase-after-sent/review-slipped-close/import-date-format repeat. Stack locally, batch 2026-12-24 09:00 WIB (freeze 09:00, final 12:30).
Stacked locally, NOT pushed; batch window 2026-12-24 09:00 WIB. Files: nextaction.py x6 md5 027168cf, test_nextaction.py x2, test_demo.py x2 count 452, repo/README.md count 452, BUILD-LOG/AUDIT-RUBRIC/LOOP-CHECKPOINT appends x2. Spend $0/$0.05.

Run 06:28 WIB done locally: trust-lie/flip-blocker stale period-target label lane, retain/trust returning-user surface, different class from payment-chase-after-sent/review-slipped-close/import-date-format repeats. Flip before/after: Q2/Q3/Q10/Q13 PARTIAL unchanged rest PASS (retain/trust target evidence strengthened); Telegram intake+digest PASS, WhatsApp + in-channel draft-send unproven owner-gated; judge 80/100 unchanged target 90+; criteria attract3 activate3 trust4 daily4 retain3 share3 measure2 before and after, lowest measure2 owner-gated; unchanged count 3+ rising, stale-period-target class banned as repeat main lane next unit. Bark: December month target read 15 Jan 2027 said "Target: $10,000 this month by 31 Dec". Root fix: _coverage_line names the actual window once ended (for Dec 2026 / for Q4 2026 / for 2026), "this month/quarter/year" only inside the window. Re-dogfood exact path: demo copy digest 15 Jan now "Target: $10,000 for Dec 2026 by 31 Dec ... target date passed 15d ago"; 24 Dec still "this month". Expert bark two answers, persona returning solo seller + judge: (1) not impressed before, impressed on this path after; (2) bark was morning list pacing against a misnamed period. Roster: expert/operator/experienced/returning seller period now true; common-folk/stumbler/buyer/sceptic plain window name; mobile/slow-data/non-English/accessibility unchanged text; disappointed buyer + judge still bark WhatsApp/in-channel draft-send unproven owner-gated; Telegram-only/noob/importer unchanged. Bark 1 class before, 0 after. Tests engine+demo 472 ran OK 1 skipped (453 engine), six engine copies md5 18f3a7e7. Spend $0/$0.05. Timeouts 0.
Next resume: owner-gated WhatsApp/draft proof, hosted preview, live relay retest (parent cap), or attract/share decisive lane; never stale-period-target/payment-chase-after-sent/review-slipped-close repeat. Stack locally, batch 2026-12-24 09:00 WIB (freeze 09:00, final 12:30).
Stacked locally, NOT pushed; batch window 2026-12-24 09:00 WIB. Files: nextaction.py x6 md5 18f3a7e7, test_nextaction.py x2, test_demo.py x2 count 453, repo/README.md count 453, BUILD-LOG/AUDIT-RUBRIC/LOOP-CHECKPOINT appends x2. Spend $0/$0.05.

Run 06:38 WIB done locally: trust-lie/flip-blocker held-amount-answer lane, trust/daily question journey, different mechanism from rate/commission intake queues and stale-period/payment-chase repeats. Flip before/after: Q2/Q3/Q10/Q13 PARTIAL unchanged rest PASS (trust held-amount evidence strengthened); Telegram intake+digest PASS, WhatsApp + in-channel draft-send unproven owner-gated; judge 80/100 unchanged target 90+; criteria attract3 activate3 trust4 daily4 retain3 share3 measure2 before and after, lowest measure2 owner-gated; unchanged count 3+ rising, held-amount-answer class banned as repeat main lane next unit. Bark: "$500 a month for 12 months" queued vague confirm question and answer --yes booked $500 whole-deal pipeline. Root fix: reason-coded holds amount_rate_quantity/amount_commission_base/amount_range, question names rate/base/range not whole deal and asks whole-deal total, plain yes refuses with nothing changed, stated total books. Re-dogfood exact CLI path: question names rate, --yes refused rc1 pipeline $0 question still waiting, --amount 6000 books open $6,000. Expert bark two answers, persona solo seller on retainer/commission deals + judge: (1) not impressed before, impressed on this path after; (2) bark was confirming the seen figure silently booking it as total. Roster: expert/operator/experienced/returning seller total now explicit; common-folk/stumbler/non-English plain whole-deal total wording; buyer vs HubSpot/sceptic/judge rate/base/range cannot inflate or understate by yes; mobile/accessibility unchanged text; disappointed/Telegram-only still bark WhatsApp + draft-send owner-gated; noob/importer unchanged. Bark 1 class before, 0 after. Tests engine+demo 473 OK 1 skipped (454 engine), six engine copies md5 6d49afa8. Spend $0/$0.05. Timeouts 0.
Next resume: owner-gated WhatsApp/draft proof, hosted preview, live relay retest (parent cap), or attract/share decisive lane; never held-amount-answer/stale-period/payment-chase repeat. Stack locally, batch 2026-12-24 09:00 WIB (freeze 09:00, final 12:30).
Stacked locally, NOT pushed; batch window 2026-12-24 09:00 WIB. Files: nextaction.py x6 md5 6d49afa8, test_nextaction.py x2, test_demo.py x2 count 454, repo/README.md count 454, BUILD-LOG/AUDIT-RUBRIC/LOOP-CHECKPOINT appends x2. Spend $0/$0.05.

Run 06:48 WIB done locally: trust-lie/flip-blocker merge-question lane, trust/daily merge journey, different class from held-amount-answer/stale-period/payment-chase repeats. Flip before/after: Q2/Q3/Q10/Q13 PARTIAL unchanged rest PASS (trust merge evidence strengthened); Telegram intake+digest PASS, WhatsApp + in-channel draft-send unproven owner-gated; judge 80/100 unchanged target 90+; criteria attract3 activate3 trust4 daily4 retain3 share3 measure2 before and after, lowest measure2 owner-gated; unchanged count 3+ rising, merge-question class banned as repeat main lane next unit. Bark: merge Sam Ortiz p006 into Sam Lee p005 left waiting question "Sam Lee (p005), or Sam Ortiz (p005)?" and reported 0 waiting questions moved. Root fix: merge counts candidate/merge-candidate questions as moved and, when candidates collapse to the survivor, rewrites the question as resolved identity ("Sam Ortiz merged into Sam Lee, so this held update is about Sam Lee (p005) now. Confirm it to store it, or dismiss it"). Re-dogfood exact CLI demo copy: questions_moved 1, resolved question text, answer --yes then asks which deal (d005/d006) instead of impossible person choice. Expert bark two answers, persona solo seller cleaning duplicate contacts + judge: (1) not impressed before, impressed on this path after; (2) bark was merge creating a same-id choice. Roster: expert/operator/experienced/returning seller merge now resolves held question; common-folk/stumbler/non-English plain resolved wording; buyer vs HubSpot/sceptic/judge no impossible choice; mobile/accessibility unchanged text; disappointed/Telegram-only still bark WhatsApp + draft-send owner-gated; noob/importer unchanged. Bark 1 class before, 0 after. Tests full root 529 OK 1 skipped (455 engine), six engine copies md5 2e64edfc. Spend $0/$0.05. Timeouts 0.
Next resume: owner-gated WhatsApp/draft proof, hosted preview, live relay retest (parent cap), or attract/share decisive lane; never merge-question/held-amount-answer/stale-period repeat. Stack locally, batch 2026-12-24 09:00 WIB (freeze 09:00, final 12:30).
Stacked locally, NOT pushed; batch window 2026-12-24 09:00 WIB. Files: nextaction.py x6 md5 2e64edfc, test_nextaction.py x2, test_demo.py x2 count 455, repo/README.md count 455, BUILD-LOG/AUDIT-RUBRIC/LOOP-CHECKPOINT appends x2. Spend $0/$0.05.

- 2026-12-24 06:58 WIB snooze-money-note lane: snoozing a won kickoff silently parked its overdue invoice chase; snooze note now names parked money (overdue/waiting invoice or uninvoiced won, amount via _money_display, invoice due date, park-until date), no warning invented when nothing owed. Regression test_snooze_note_names_parked_invoice_money. Engine 456, full root 530 OK 1 skipped, six copies md5 86c682da. Stacked locally, batch 2026-12-24 09:00 WIB, spend $0/$0.05.

- 2026-12-24 07:08 WIB setup-rerun-empty-claim lane (fresh-copy activation journey, demo 0.3s setup 0.9s): setup rerun on a 6-people/6-deals store closed twice with "Your store starts empty"; verify counts now drive closing lines naming kept people/deals, starts-empty only when truly empty. Regression test_setup_rerun_on_store_with_deals_never_says_empty. Wizard 29, full root 531 OK 1 skipped, setup.sh md5 422d847a x2. Stacked locally, batch 2026-12-24 09:00 WIB, spend $0/$0.05.

2026-12-24 07:18 WIB share zero-proof fix: won-only card no longer prints 0 open/0 overdue/0 due, won deals are proof; lost-only card names stored lost deals instead of claiming none stored. Regression test_share_card_won_only_and_lost_only_never_zero_proof. Full root 532 OK 1 skipped, engine 457, six copies md5 b07d9ebc. Stacked locally, batch 09:00 WIB, not pushed.

2026-12-24 07:28 WIB stale-draft people/paid fix: champion, signer, amount_paid, lost_reason now in saved draft facts; approve refuses naming each change, legacy drafts unaffected. Regression test_draft_stale_when_champion_signer_or_paid_moves. Full root 533 OK 1 skipped, engine 458, six copies md5 59420b7a. Stacked locally, batch 09:00 WIB, not pushed.

2026-12-24 07:38 WIB silent-unpark fix: done/reschedule on a parked deal now name the wake ("parked until 15 Jan") in the note and was_snoozed_until in the result; unparked deals unchanged. Regression test_done_and_reschedule_name_the_park_they_woke. Full root 534 OK 1 skipped, engine 459, six copies md5 b0479f73. Stacked locally, batch 09:00 WIB, not pushed.

2026-12-24 07:48 WIB invented-draft-price fix: currency-marked figures in a saved draft are checked against the deal amount, part paid, balance owed, and amount history; save and drafts list name a mismatch ("draft names $9,999 but this deal is $4,500"), approve refuses unless --confirm <draft-id> for a deliberate new offer, reject ungated, nothing sends. Regression test_draft_invented_price_warns_and_gates_approval. Full root 535 OK 1 skipped, engine 460, six copies md5 f9a81e39. Stacked locally, batch 09:00 WIB, not pushed.

2026-12-24 07:58 WIB conditional-terminal gate fix: "if we sign" stored won, "payment not made yet" stored paid/collected, "may choose another vendor" stored lost. Clause-wise conditional/negated checks in _won_is_premature, _lost_is_premature, _paid_is_negated_or_future; stated-done controls (signed, paid in full, chose another) unchanged. Regression test_conditional_terminal_and_negated_paid_never_store. Full root 536 OK 1 skipped, engine 461, six copies md5 296eda9d. Stacked locally, batch 09:00 WIB, not pushed.

2026-12-24 08:08 WIB unsigned/verbal-won trust fix: unsigned contract, verbal yes + contract to follow, agreed in principle, handshake deal, PO pending, and we-signed-waiting-on-them stored won $4,500; now negotiation open $4,500 won $0, signed/paid/bare-WON controls stay won. Tests full root 537 OK 1 skipped, engine 462, six copies md5 7eb9dc71. Stacked locally, batch 09:00 WIB, spend $0.

Run 08:18 WIB done locally: trust-lie/flip-blocker contradictory target period+date lane, retain target-pace journey, different class from unsigned/conditional/invented-draft repeats. Flip before/after: Q2/Q3/Q10/Q13 PARTIAL unchanged rest PASS (retain/trust pace strengthened); Telegram intake+digest PASS, WhatsApp + in-channel draft-send unproven owner-gated; judge 80/100 unchanged target 90+; criteria attract3 activate3 trust4 daily4 retain3 share3 measure2 before and after, lowest measure2 owner-gated; unchanged count 3+ rising, contradictory-target class banned as repeat main lane next unit. Bark reproduced: --period month --by 2027-02-02 stored "this month by 02 Feb", pace $7,700/week, days_left 40. Root fix in _set_target: period plus a date other than the derived period end refuses plainly naming both dates, nothing changed; exact period end, date-only, period-only controls pass. Re-dogfood exact CLI on demo copy: bad call rc1 refusal, prior target untouched, exact-end and date-only rc0. Expert bark two answers, persona solo seller setting monthly target + judge: (1) not impressed before, impressed on this path after; (2) bark was monthly target silently stretching to February, pace understated 5.7x. Roster: expert/operator/experienced/returning seller pace now honest; common-folk/stumbler/non-English plain choose-one error; buyer vs HubSpot/Salesforce/Breakcold/Dench, sceptic, judge no contradictory window; mobile/accessibility/Telegram-only text path same refusal; noob/importer unchanged; disappointed buyer still barks WhatsApp unproven. Bark 1 class before, 0 after; open WhatsApp, draft-send, video gate, latency. Tests full root 538 OK 1 skipped (engine 463), six copies md5 ef26fd01. Spend $0/$0.05. Timeouts 0.
Next resume: 09:00 freeze + batch window; only money/trust/safety or claim-honesty fixes, submission-package verification; never contradictory-target/unsigned/conditional repeat. Stack locally, batch 2026-12-24 09:00 WIB, final 12:30.
Stacked locally, NOT pushed; batch window 2026-12-24 09:00 WIB. Files: nextaction.py x6 md5 ef26fd01, test_nextaction.py x2, test_demo.py x2 count 463, repo/README.md count 463, BUILD-LOG/AUDIT-RUBRIC/LOOP-CHECKPOINT appends x2. Spend $0/$0.05.

Run 08:28 WIB done locally: flip-blocker decisive re-score + claim-honesty lane, judge/sceptic rerun-the-README journey, different class from contradictory-target/unsigned/conditional repeats. Flip before/after: Q2/Q3/Q10/Q13 PARTIAL unchanged rest PASS (Q3/Q6/Q13 evidence strengthened, no grade flip: WhatsApp/video/real-user evidence still missing); Telegram intake+digest PASS, WhatsApp + in-channel draft-send unproven owner-gated; judge 80/100 unchanged target 90+; criteria attract3 activate3 trust4 daily4 retain3 share3 measure2 before and after, lowest measure2 owner-gated; unchanged count 3+ rising, re-score/claim class banned as repeat main lane next unit. Bark reproduced fresh repo copy: README scorer commands failed 5 of 10 (perfect input core 39.58%, totals wrong, lost $0) and run-4 scorer command printed core 64.58% gate fail vs published 97.92%, because engine gate grew date/lost evidence claims while scorer legacy detection covered only amount/won/paid/roles and expected_events carried no evidence. Root fix in score.py: _needs_evidence mirrors engine claim list (terminal stage, ISO due/close/invoice dates), expected_events synthesize quoted evidence/source_text like real intake. Re-dogfood fresh copy: scorer 12 of 12 OK (2 new regression tests), run-4 command core 97.92% totals exact gate pass legacy_replay 37 named, demo 0.54s sample block matches README, root suite 538 OK 1 skipped. README claim fixes: scorer 12 of 12, five fixtures 60/55/55/46/46 (was three), accuracy line names six repeats/three fixtures plus adversarial pass@2 after 75-90.91% failures. Rubric frame re-scored 2026-12-24 08:28 WIB at engine 463/full 538/scorer 12. Expert bark two answers, persona hackathon judge/sceptic rerunning README commands: (1) not impressed before, this path now holds; (2) bark was your own verification commands contradict your numbers. Roster: judge/sceptic/buyer vs HubSpot/experienced/operator rerun path holds; noob/common-folk/mobile/non-English/accessibility demo unchanged plain; importer/returning unchanged; disappointed buyer/Telegram-only still bark WhatsApp + draft-send unproven owner-gated. Bark 1 class before, 0 after; open WhatsApp, draft-send, video gate, latency, real-user evidence. Spend $0/$0.05. Timeouts 0.
Next resume: 09:00 freeze + batch window; only money/trust/safety or claim-honesty fixes, submission-package verification; never re-score/scorer-claim repeat. Stack locally, batch 2026-12-24 09:00 WIB, final 12:30.
Stacked locally, NOT pushed; batch window 2026-12-24 09:00 WIB. Files: score.py x2, test_score.py x2, repo/README.md, BUILD-LOG/AUDIT-RUBRIC/LOOP-CHECKPOINT appends x2. Spend $0/$0.05.

2026-12-24 08:38 WIB unit: fresh-copy noob journey (demo 0.38s, isolated setup rc0) found share card on marked sample store claiming invented deals "for me" unlabelled; share() sample flag + share_markdown sample labelling, 1 regression test, engine 464, full root 539 OK 1 skipped, six copies md5 a44f89a9. Stacked locally, NOT pushed, batch 09:00 WIB. Spend $0.

2026-12-24 08:48 WIB unit: importer sync journey found deleting won Sam Lee $6,000 row then import --update kept the money silently with no mention; absent_from_file report + markdown naming (kept, never deleted on absence), 1 regression test, engine 465, full root 540 OK 1 skipped, six copies md5 627fd03c. Stacked locally, NOT pushed, batch 09:00 WIB. Spend $0.

2026-12-24 08:58 WIB unit: freeze-eve submission-package claim verification; demo block/README/wizard-29/engine-465/share command all verified against stacked code, DEV-DRAFT + ENDGAME stacked note corrected 471/405 -> 540/465, FINAL-CHECK placeholders kept for post-batch public numbers. No code change. Stacked locally, NOT pushed, batch 09:00 WIB by next run. Spend $0.

Run 09:08 WIB done: FREEZE batch push unit (trust-lie/flip-blocker, public repo now matches frozen tested tree). Flip before/after: Q2/Q3/Q10/Q13 PARTIAL unchanged rest PASS; Telegram intake+digest PASS, WhatsApp + in-channel draft-send unproven owner-gated; judge 80/100 unchanged target 90+; criteria attract3 activate3 trust4 daily4 retain3 share3 measure2 before and after, lowest measure2 owner-gated; unchanged count 3+ rising, batch/claim class banned as repeat main lane next unit. Frozen full suite rerun this unit: 540 tests OK 1 skipped. Live head verified d3dc538 = last sync base before push, no parallel push. ONE push-files card (approved), 19 paths, public head be7d3b679aa7acc2340399cef1108dd110fdae09 read back via list_commits, sync record appended (72 entries). DEV-DRAFT FINAL-CHECK placeholders refreshed to public be7d3b6 / 540 / engine 465, zero placeholders in post body; ENDGAME state refreshed. Expert bark two answers, persona judge/sceptic clicking repo link + solo seller: (1) impressed on this path, public code now carries every number the draft names; (2) remaining bark is WhatsApp + in-channel draft-send unproven, stated plain in post, plus DEV exact-text approval still Gilang gate. Roster: judge/sceptic/buyer vs HubSpot claims now public-verifiable; noob/common-folk/mobile/non-English/accessibility demo unchanged; experienced/operator/importer/returning frozen tree = tested tree; disappointed/Telegram-only still bark WhatsApp owner-gated. Bark 1 class before (public lag), 0 after; open WhatsApp, draft-send, DEV exact-text gate, latency, real-user evidence. Spend $0/$0.05. Timeouts 0.
Next resume: freeze rules only (money/trust/safety or claim-honesty fixes, submission-package verification, fresh-copy public verification); final batch 12:30 WIB only if freeze fixes stack; never batch/claim repeat. DEV exact text + submit target 13:30 are Gilang/parent gates, loop never posts.
Pushed 09:00 batch: be7d3b6, 19 paths (push-paths-0908.bin), sync record updated. Local-only after push: DEV-DRAFT.md, ENDGAME-CHECKLIST.md, this log append x2 (stack for 12:30 if needed). Spend $0/$0.05.

Run 09:18 WIB done locally: freeze-verification unit, class maintenance (submission-package verification per ENDGAME FREEZE, no feature/surface repeat). Flip before/after: Q2/Q3/Q10/Q13 PARTIAL unchanged rest PASS; Telegram intake+digest PASS, WhatsApp + in-channel draft-send unproven owner-gated; judge 80/100 unchanged target 90+; criteria attract3 activate3 trust4 daily4 retain3 share3 measure2 before and after, lowest measure2 owner-gated; unchanged count 3+ rising, freeze-verification class banned as repeat main lane next unit. Bark reproduced: none. Fresh-copy verification (repo copy, store files removed as public clone ships none, *-store.json gitignored): python3 demo.py built sample in 0.68s exit 0, morning list 24 Dec 2026, DEV-DRAFT 5-line block matches verbatim (Needs you 5/1, Maya Chen $4,500, overdue $4,500, open $32,300/4, won $6,000 collected $0, likely $13,450); bash setup.sh --skip-openclaw --timezone Asia/Jakarta 2.03s exit 0, empty store verified, first digest dated 24 Dec 2026, exact owner steps printed, no credential asked. Claim check: README engine 465/465 and DEV 540 OK 1 skipped at be7d3b6 consistent; only FINAL-CHECK hit in DEV-DRAFT is the checked checklist line 122, zero placeholders/TODO in post body. Expert bark two answers, persona judge/sceptic fresh-cloning + first-run noob seller: (1) impressed on this path, sample under a second and setup honest about the owner boundary; (2) remaining bark unchanged, WhatsApp + in-channel draft-send unproven and DEV exact-text approval is Gilang gate. Roster: noob/common-folk/mobile/non-English sample+setup plain; judge/sceptic/buyer vs HubSpot claims reproduce from fresh copy; experienced/operator/importer/returning frozen tree untouched; disappointed/Telegram-only still bark WhatsApp owner-gated; accessibility text surface unchanged. Bark 0 before, 0 after; open WhatsApp, draft-send, DEV exact-text, latency, real-user evidence. No code changed, no tests rerun (540 OK 1 skipped at 09:08 on identical frozen tree). Spend $0/$0.05. Timeouts 0.
Next resume: freeze rules only; final batch 12:30 WIB only if a freeze fix stacks (currently local-only log/checklist appends, no code); DEV exact text + submit 13:30 Gilang/parent gates, loop never posts.
Stacked locally, NOT pushed; no code change this unit. Files: LOOP-CHECKPOINT/BUILD-LOG appends x2, ENDGAME-CHECKLIST state. Spend $0/$0.05.

2026-12-24 09:28 WIB freeze unit: historical-spend money lie fixed; last-year/previously/tahun-lalu spend queued as amount_historical_spend instead of booking as current pipeline, plain yes blocked, current/same-price controls store. Engine 466 OK 1 skipped, full root 541 OK 1 skipped, six copies md5 94c6d3cc. Stacked locally for 12:30 final batch, NOT pushed; DEV numbers stay public be7d3b6 540/465 until that batch lands. Spend $0.

2026-12-24 09:47 WIB freeze unit: context-money lie fixed; competitor quote, friend's closed deal, example package, and annual revenue queue as amount_context_money instead of booking as open pipeline, plain yes blocked, budget/referral controls store. Engine 467, full root 542 OK 1 skipped, six copies md5 441d746d. Stacked locally for 12:30 final batch, NOT pushed; DEV numbers stay public be7d3b6 540/465 until that batch lands. Spend $0.

2026-12-24 10:08 WIB freeze unit: company-finance context money lie fixed; salary, raised funding, office rent, market size, and sales target queue as amount_context_money instead of booking as open pipeline, plain yes blocked, stated-budget controls store. Engine 468 OK 1 skipped, other suites 75 OK, full root 543 OK 1 skipped, six copies md5 e1b4d96e. Stacked locally for 12:30 final batch, NOT pushed; DEV numbers stay public be7d3b6 540/465 until that batch lands. Spend $0.

2026-12-24 10:18 WIB freeze unit: rejected-quote money lie fixed; too-expensive, rejected/declined quote or price, no-budget, kemahalan, and ditolak figures queue as amount_rejected_quote instead of booking as open pipeline, plain yes blocked, stated-budget controls store. Engine 469 OK 1 skipped, other suites 75 OK, full root 544 OK 1 skipped, six copies md5 e9de4390. Stacked locally for 12:30 final batch, NOT pushed; DEV numbers stay public be7d3b6 540/465 until that batch lands. Spend $0.

Run 10:19 WIB done, verify-only (freeze, anti-duplicate after 10:18 unit): submission-package claim honesty. Flip before/after unchanged: Q2/Q3/Q10/Q13 PARTIAL rest PASS; Telegram intake+digest PASS, WhatsApp + in-channel draft-send unproven owner-gated; judge 80/100 target 90+; criteria attract3 activate3 trust4 daily4 retain3 share3 measure2, lowest measure2 owner-gated; unchanged count 3+ rising, verify-only class not a main lane. No bark reproduced, stated plainly: DEV-DRAFT morning-list block matches fresh-copy demo output verbatim (Needs you 5/1, Maya $4,500, Open $32,300, Likely $13,450), fresh demo built in 2.56s wall in isolated copy, zero FINAL-CHECK/TODO/TBD placeholders in DEV-DRAFT or repo README, DEV numbers honestly name public be7d3b6 540/465 not local stack 544/469, WhatsApp/draft-send unproven stated plainly, proof-link anchors verified against repo headings (real-telegram-channel-2026-12-22-evening-wib, adversarial-unseen-fixture-2-messier-threads-2026-12-22, generic-assistant-baseline). Expert bark two answers, persona judge/sceptic sent the link: (1) impressed by claim honesty on this path; (2) remaining bark is WhatsApp/draft-send unproven plus pre-post checklist section still in DEV-DRAFT.md file (must confirm absent from saved DEV draft before publish, owner/parent gate). Roster: judge/sceptic/buyer claims check out; noob fresh demo 2.56s; expert/operator/experienced/returning/importer/mobile/accessibility/non-English unchanged; disappointed still barks WhatsApp. Bark 0 new before/after; open WhatsApp, draft-send, checklist-in-saved-draft check, 12:30 batch + numbers refresh. No code change, no tests rerun (544/469 from 10:18 unit stands), six engine copies md5 e9de4390 unchanged. Spend $0/$0.05. Timeouts 0.
Next resume: freeze rules only; 12:30 final batch carries stack, then refresh DEV commit/counts 544/469 and confirm checklist absent from saved draft before publish; never claim-honesty verify repeat as main lane.
Stacked locally, NOT pushed; final batch 2026-12-24 12:30 WIB. Files: LOOP-CHECKPOINT/BUILD-LOG/AUDIT-RUBRIC appends x2 only. Spend $0/$0.05.

2026-12-24 10:28 WIB freeze unit: non-deal-figure money lie fixed; savings/discount/tax/penalty/loan/credit-limit/insurance/grant and hemat/diskonnya/pajaknya queue as amount_non_deal_figure instead of booking as open pipeline, plain yes blocked, agreed/jadi/percent controls store. Engine 470, full root 545 OK, six copies md5 5eb134e3. Stacked locally for 12:30 final batch, NOT pushed; DEV numbers stay public be7d3b6 540/465 until that batch lands. Spend $0.

2026-12-24 10:38 WIB freeze unit: count-figure money lie fixed; users/followers/downloads/employees and pengguna/pengikut headcounts queue as amount_count_figure instead of booking as open pipeline, plain yes blocked, money-beside-count controls store. Engine 471, full root 546 OK 1 skipped, six copies md5 6a14e9f9. Stacked locally for 12:30 final batch, NOT pushed; DEV numbers stay public be7d3b6 540/465 until that batch lands. Spend $0.

2026-12-24 10:48 WIB freeze unit: starting/list-price money lie fixed; packages start at / starting from / list price and mulai dari queue as amount_bounded_figure instead of booking as agreed pipeline, plain yes blocked, exact occurrence and client budget-ceiling controls store. Engine 472, full root 547 OK, six copies md5 d1ce8d66. Stacked locally for 12:30 final batch, NOT pushed; DEV numbers stay public be7d3b6 540/465 until that batch lands. Spend $0.

2026-12-24 11:02 WIB freeze unit: submission-package claim verification, no code change, no bark reproduced. DEV proof anchors 3/3 resolve in stacked repo, draft numbers trace to BENCHMARK/LIVE-PROOF ($15,500 = 83,900-68,400), FINAL-CHECK/TODO 0, checklist marked remove-before-posting, draft correctly names public be7d3b6 540/465 until 12:30 batch lands stack 547/472. Duplicate-forward probe: duplicate:true, totals unchanged. Full root 547 OK. Stacked locally for 12:30 final batch, NOT pushed. Spend $0.

2026-12-24 11:08 WIB freeze unit (trust-lie, stacked not pushed, final batch 12:30): import paid-cash bark fixed. Proposal $4,500 paid/4500 imported and was chased as open with collected $0; won amount-blank paid/4500 imported with collected $0. Import row validation now refuses amount_paid with no deal amount and paid cash on a non-won stage, naming the fix; won paid-in-full and open no-cash controls land, sync regression refuses. Regression test_import_paid_cash_needs_won_stage_and_amount. Full root 548 OK, engine 473, six copies md5 84417c0a. Grades unchanged Q2/Q3/Q10/Q13 PARTIAL, judge 80/100, criteria attract3 activate3 trust4 daily4 retain3 share3 measure2. Spend $0/$0.05.

- 2026-12-24 11:18 WIB freeze trust-lie: won deal with known close_date after target end no longer counts toward target attainment (coverage won branch, mirrors open-deal exclusion); regression test_won_closing_after_target_date_not_counted; full root 549 OK, engine 474; stacked locally for 12:30 batch, not pushed. Spend $0.

2026-12-24 11:28 WIB freeze verification, no code change, no bark reproduced: fresh copy of repo/ alone, demo.py 0.39s README lines match exactly, setup.sh --skip-openclaw Asia/Jakarta 0.82s honest not-ready verdict, full suite 549 OK 1 skipped in fresh copy. DEV numbers stay public be7d3b6 540/465 until 12:30 batch lands stack 549/474. Stacked locally, NOT pushed. Spend $0.

2026-12-24 11:38 WIB freeze unit: trust-lie probe across merge/export-import roundtrip/share anonymization/correct/draft-decide/delete-undo/snooze-done/rename collision/stage regression/restore corruption/mixed currency; no bark reproduced, no code change, stated plainly. Engine 474/full 549 from 11:28 stands, md5 cb002ceb. Stacked locally for 12:30 final batch, NOT pushed; DEV numbers stay public be7d3b6 540/465 until that batch lands. Spend $0.

## 2026-12-24 11:48 WIB freeze unit: owner-corrected date never rolls
Bark 3/3 date fields: correcting held 2027-02-30 to explicit 2025-01-01 stored 2027-01-01, hiding overdue. Root: yearless-roll ran on owner channel. Fix: owner-channel ISO dates stored as typed (due/close/invoice); forwarded yearless roll and explicit-year overdue controls unchanged. Regression TestOwnerCorrectedDateNeverRolls20261224. Full suite 550 OK 1 skipped, engine 475/475. Stacked locally, NOT pushed; final batch 12:30 WIB. Spend $0/$0.05.

2026-12-24 11:58 WIB freeze verification, no code change, no bark reproduced: post-11:48 tree re-proven fresh (11:28 proof predated the date-roll fix). Six shipped engine copies md5 edfb4347 identical; fresh copy of repo/ alone demo 0.28s README/DEV lines match, setup Asia/Jakarta 0.69s honest not-ready, full suite 550 OK 1 skipped. DEV numbers stay public be7d3b6 540/465 until 12:30 batch lands stack 550/475. Stacked locally, NOT pushed. Spend $0.

Run start 2026-12-24 12:08 WIB (freeze, pre-12:30 final batch). Flip before: Q2/Q3/Q10/Q13 PARTIAL rest PASS; Telegram intake+digest PASS, WhatsApp + in-channel draft-send unproven owner-gated; judge 80/100 target 90+; criteria attract3 activate3 trust4 daily4 retain3 share3 measure2, lowest measure2 owner-gated, attacked trust4/daily4 draft-packet money truth. Class: trust-lie probe (freeze-allowed only; not decisive, unchanged count 3+ rising; verify/amount-figure/import-paid/won-close/merge-roundtrip/owner-date classes banned, not repeated). Plan: fresh-store probe draft packet after partial/full payment, closed deal, snoozed deal, and draft-approve recording; fix root + regression only if bark reproduces, else say plainly. Expert bark two answers pre-work, persona solo seller approving a chase draft + judge: (1) impressed only if draft packet never asks for money already paid or chases a closed deal; (2) bark would be approving a draft that demands settled money. Files claimed: nextaction.py/tests/README only if bark, LOOP-CHECKPOINT/BUILD-LOG/AUDIT-RUBRIC appends x2. Stack locally, final batch 12:30 WIB, no push/card this run. Cap $0.05 planned $0. Timeouts 0.

Run 12:08 WIB done locally: freeze trust-lie lost/paid draft-guard lane (draft-packet class, different from verify/amount-figure/import-paid/won-close/merge-roundtrip/owner-date repeats). Flip before/after unchanged: Q2/Q3/Q10/Q13 PARTIAL rest PASS (trust evidence strengthened); Telegram intake+digest PASS, WhatsApp + in-channel draft-send unproven owner-gated; judge 80/100 unchanged target 90+; criteria attract3 activate3 trust4 daily4 retain3 share3 measure2 before and after, lowest measure2 owner-gated; unchanged count 3+ rising, lost/paid-draft class banned as repeat main lane. Bark reproduced fresh store: draft_packet refused lost deal but save_draft saved "ready to proceed?" and approve blessed it; "please pay the invoice" (no figure) on paid-in-full $4,500 saved warning-free and approved. Root fix: save_draft and approve refuse lost deals on every surface; payment-ask language on nothing-owed deal warns and gates approval on explicit confirm, thank-you control approves clean. Re-dogfood CLI exact path: lost apply stored, draft --save refused plainly exit 1 nothing saved. Expert bark two answers, persona solo seller approving a chase + judge: (1) not impressed before, this path now guarded; (2) bark was approving a chase to a lost deal / settled invoice. Roster: expert/operator/experienced/returning seller draft guard holds; judge/sceptic/buyer vs HubSpot no lost-deal chase; noob/common-folk/mobile/non-English/accessibility plain refusal; importer/Telegram-only unaffected; disappointed still barks WhatsApp + draft-send unproven. Bark 1 class before, 0 after; open WhatsApp, draft-send, publish gate, latency, real-user evidence. Tests full root 551 OK 1 skipped, engine 476, six copies md5 2c1d13db. DEV-DRAFT numbers stay public be7d3b6 540/465 until 12:30 batch lands, then refresh to landed commit 551/476 before publish. Spend $0/$0.05. Timeouts 0.
Next resume: freeze rules only; 12:30 final batch carries stack (one card max, first run at/after window), then refresh DEV commit/counts 551/476 from readback and confirm checklist absent from saved DEV draft before publish. Publish + submit Gilang/parent gates, loop never posts.
Stacked locally, NOT pushed; final batch 2026-12-24 12:30 WIB. Files: nextaction.py x6 md5 2c1d13db, test_nextaction.py x2, test_demo.py x2 count 476, repo/README.md count 476, LOOP-CHECKPOINT/BUILD-LOG/AUDIT-RUBRIC appends x2. Spend $0/$0.05.

2026-12-24 12:18 WIB freeze trust-lie: won invoiced deal corrected to $0 no longer queues chase payment/send invoice (queue obligation source now skips known-amount nothing-owed, mirroring digest lens; kickoff stays, amount-not-set win still chases); regression TestZeroOwedQueueChase20261224; full root 552 OK 1 skipped, engine 477; six copies md5 1d068fd0. Stacked locally for 12:30 final batch, NOT pushed; DEV numbers stay public be7d3b6 540/465 until that batch lands, then refresh to 552/477. Spend $0.

2026-12-24 12:28 WIB freeze claim-honesty: DEV-DRAFT audited against live public head be7d3b6 (post names 540/465, anchors land, morning lines match demo, WhatsApp unproven plain); ENDGAME-CHECKLIST stale 09:18 state refreshed to 12:28 (local stack 552/477 md5 1d068fd0 stacked not pushed, 12:30 final one card, DEV refresh from readback, checklist-absence confirm before publish). No engine change, tests stand 552 OK 1 skipped engine 477. Spend $0.

Run 12:38 WIB done: final batch push attempted once, did NOT land. Flip before/after unchanged: Q2/Q3/Q10/Q13 PARTIAL rest PASS; Telegram intake+digest PASS, WhatsApp + in-channel draft-send unproven owner-gated; judge 80/100 unchanged target 90+; criteria attract3 activate3 trust4 daily4 retain3 share3 measure2, lowest measure2 owner-gated; unchanged count 3+ rising. Evidence: live head before push be7d3b679aa7acc2340399cef1108dd110fdae09, repo-copy full suite 552 tests OK in 51.3s (engine 477, md5 1d068fd0), one push-files call (19 paths, manifest push-paths-1238.bin) interrupted by service restart, live head re-read after still be7d3b6, no GitHub approval card pending. Per batch rule no retry/second card; stack stays local NOT pushed. DEV-DRAFT already correctly names public be7d3b6 540/465, do not refresh to 552/477 unless a later parent/Gilang-approved push lands and readback confirms. Expert bark two answers, persona judge cloning repo: (1) not impressed on public tree, freeze fixes not cloneable; (2) bark is claimed local proof ahead of public commit, mitigated only by DEV naming be7d3b6 honestly. Roster: judge/sceptic/buyer see be7d3b6 claims matching DEV; seller/noob/importer local stack intact; Telegram-only/disappointed still bark WhatsApp. Bark 1 public-staleness before/after. Spend $0/$0.05. Timeouts: service restart during push 1.
Next resume: freeze only; publish+submit Gilang/parent gates by 13:30 naming be7d3b6, or parent-approved push then refresh DEV numbers from readback before posting. Loop never posts, never second card.
Stacked locally, NOT pushed. Files: LOOP-CHECKPOINT/BUILD-LOG/AUDIT-RUBRIC appends x2, push-paths-1238.bin manifest.
