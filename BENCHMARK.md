# Benchmark

All data is simulated. The fixture holds 60 messy messages about 12 invented deals, with duplicate people under nicknames, changed budgets, conflicting dates with corrections, one lost deal, and overdue promises at a reference date of 2026-12-20. Ground truth in `fixture/expected.json` was written before any model ran.

Method: the extraction contract in `skill/nextaction/EXTRACTION.md` plus batches of 10 fixture messages went to the model at temperature 0. The scorer in `skill/nextaction/scripts/score.py` applied the extracted events to a fresh store and compared the result with the ground truth. Cost is list price computed from provider-reported tokens. The actual billed amount was not retrieved.

The model runner scripts are not in this repo. They called Mistral through a private connector route with local absolute paths, so they would not run for anyone else. The published events, summaries, and scorer are here, and the scorer reproduces every accuracy number below from the published events with no model call:

```bash
python3 skill/nextaction/scripts/score.py benchmark/run4-ministral8b-questionfix-events.json --expected fixture/expected.json
```

## Runs

Four runs shaped the contract and engine. Fixes between runs were general rules. No rule names a fixture person, amount, or date.

| Run | Model | Core accuracy | Queued questions | Cost, list price |
| --- | --- | --- | --- | --- |
| 1 | ministral-8b-2512 | 85.42% | 19 false alarms | $0.00254 |
| 2 | mistral-small-2603 | 79.17% | 5 false alarms | $0.00422 |
| 3 | ministral-8b-2512, contract fixes | 93.75% | 13 per 60 messages | $0.00262 |
| 4 | ministral-8b-2512, question-cut rules | 97.92% | 0 per 60 messages | $0.003029 |

Runs 1 to 3 were scored with the engine as it stood at the time. Their events are published in `benchmark/`, and rescoring them with the current engine (after the 2026-12-20 adversarial-review fixes below) gives core accuracy 91.67% for run 1 (4 queued questions, 5 false alarms), 85.42% for run 2 (2 questions, 3 false alarms), and 93.75% for run 3 (4 questions, 4 false alarms). Run 4 rescores at the same 97.92% core, 0 questions, 0 false alarms under the hardened engine, and now also reports all-field accuracy 98.33% (amount included) with `claim_gate_pass: true`.

Evidence-gate honesty, 2026-12-22: the published events above were extracted before the evidence gate existed and carry no `evidence`/`source_text`. Rescoring them now replays those amount/won/role events through the engine's internal legacy path, counted as `legacy_replay_events` in scorer output (run 4: 17, held-out: 15, fresh trimmed: 16; core scores unchanged at 97.92%, 97.73%, 97.73%). A legacy rescore measures extraction and engine state handling. It does not prove current forwarded intake passes the mandatory gate; that is covered by engine regression tests, and new events carrying evidence go through the gate in the scorer.

Run 3 still dropped one $9,500 amount as uncertain, which understated the open pipeline. Run 4 added general question-cutting rules. Hedge words do not make a stated value uncertain. Weekday-only dates are omitted rather than guessed. A later certain message resolves an earlier open question for the same person. The analysis is in `benchmark/run4-question-analysis.md`.

## Run 4 in full

| Measure | Result |
| --- | --- |
| Core accuracy | 97.92% |
| Entity accuracy | 100% |
| Stage accuracy | 100% |
| Next-action accuracy | 91.67% |
| Date accuracy | 100% |
| Amount accuracy | 100% |
| Alias merges registered | 1 of 6 |
| Duplicate people | 0 |
| Extra deals | 0 |
| Queued questions | 0 per 60 messages |
| Sourced-fact rate | 1.0 |
| Open pipeline total | $83,900, matching expected |
| Won total | $4,000 |
| Lost total | $2,500 |
| Extraction cost | $0.003029 for the run, about $0.00005 per message |
| Extraction time | 53.4 seconds for 60 messages, in batches of 10 |

The one scored miss is wording. The model wrote a next action with the person's name added, and the token-overlap scorer marked it down. A human reader would accept it. The scorer number stands as printed.

Registered alias merges fell to 1 of 6 in run 4, down from 4 of 6 in run 3. The model used canonical names throughout, so duplicate people stayed at zero and entity accuracy stayed at 100%. The risk shows up later. If a short form arrives in a future message and no alias was registered, that person can split into two records until the owner confirms the alias.

Zero queued questions on this fixture does not mean zero questions in real use. Run 3 queued 13 questions per 60 messages with a weaker contract. That was too many, and it is the honest picture of what a weaker contract does.

## Generic-assistant baseline

One run, same fixture, same model, plain prompt asking for a pipeline summary table. No extraction contract, no engine, no source ids. Scored with the same denominator and next-action token overlap, stage synonyms mapped generously, table rows only.

Core accuracy was 75%, with stage accuracy at 58.33%. Its stated open total was $68,400 against $83,900 expected, because it left two overdue deals out of its own total. Its sourced-fact rate was zero. Cost was $0.000781 at list price, 12.74 seconds. One baseline run is a small sample. The contract and engine carry the difference on this fixture.

## Single-message latency

Five individual messages, one extraction call each. Median 2.55 seconds, range 1.34 to 3.06 seconds, mean cost $0.000248 per message at list price. Single calls cost more per message than batches because the contract is resent every time. Raw timings are in `benchmark/latency-ministral8b-summary.json`.

## Held-out fixture

A second fixture holds 55 simulated messages about 11 deals, with different people, companies, amounts, and dates from fixture one. Ground truth was written before extraction ran, and the contract was not tuned to it. The first run, batches of 10 with ministral-8b-2512, scored core accuracy 97.73%, entity, next-action, date, and amount accuracy 100%, stage accuracy 90.91%, zero duplicate people, zero queued questions, sourced-fact rate 1.0, and totals exact at open $108,050, won $6,600, lost $3,400. The one miss was a deal marked proposal where ground truth says qualified. Cost was $0.002935 at list price, 38.15 seconds for 55 messages. Events, summary, and score are in `benchmark/heldout-ministral8b-*.json`.

## Total spend

All benchmark, baseline, latency, single-message, prompt-validation, and roster-intake runs cost about $0.218 in total at list price, under a stated $0.50 cap on existing platform credit. The later deal-context lane below added $0.134 under its own $0.15 cap, for about $0.352 in total. That total includes two unpublished trimmed-prompt iterations (v1 and v2, $0.005509 combined across three runs, detailed in `benchmark/efficiency-report.md`) whose events are not in this repo; every other run's events are published.

## Fresh fixture: compact prompt vs full contract

The efficiency lane condensed the extraction contract into a compact prompt (3,870 chars) that matched the full contract on both existing fixtures at about 40 percent lower cost, but its fixes were derived from failures on those fixtures, so it was not held-out-clean. A third fixture, `fixture-fresh/`, was authored to settle it: 55 simulated messages, 11 deals, zero person, company, or amount overlap with fixture one and the held-out fixture, ground truth written before any extraction, planted duplicates and aliases, changed budgets, corrected dates, one lost deal, one won deal, three overdue promises and one due on the reference date 2026-12-22. Scorer perfect-input sanity on it is core 1.0, totals exact. Both prompts then ran once, batches of 10, ministral-8b-2512, temperature 0, lane cap $0.05, lane spend $0.005439.

| Prompt | Core | All-field | Questions | False alarms | Aliases | Prompt tokens | Cost |
|---|---|---|---|---|---|---|---|
| Full current contract | 97.73% | 98.18% | 0 | 0 | 4 of 7 | 21,179 | $0.003690 |
| Compact prompt | 97.73% | 98.18% | 0 | 0 | 1 of 7 | 8,922 | $0.001749 |

Totals were exact under both (open $98,300, won $5,700, lost $2,900), entity and amount accuracy 100% under both, claim gate pass under both. Rescored 2026-12-22 under the current engine, no new model spend: the full contract's saved events now also score core 97.73%, all-field 98.18%, 0 questions, because the general January-roll and stale-next-action fixes landed after the original scoring (originally published as 90.91% core with two January dates in the wrong year and one stale next action; that number was stale and is corrected here, not hidden). The one remaining miss under both prompts is the same deal's stage: full contract read qualified, compact read negotiation, ground truth proposal. The compact prompt's edge on this fixture is cost, about half, not accuracy. The compact prompt registered fewer aliases (1 of 7 vs 4 of 7) because it used canonical names; duplicate people stayed at zero under both, so the alias gap is the same later split risk noted for run 4, not a present error.

Verdict: keep, with a correction. The compact prompt is adopted as the documented intake prompt at `skill/nextaction/INTAKE-PROMPT.md`, but it is not byte-identical to the measured text, and an earlier version of this page wrongly claimed it was. The measured text is `benchmark/trimmed-prompt.md` (3,872 bytes) and the fresh-fixture score above belongs to that text. The shipped prompt adds a known-roster rule the measured text does not have (4,498 bytes as first shipped; 4,699 bytes after the second review added roster delimiters). The shipped prompt with roster was measured separately in single-message intake below (87.50% and 88.64% core), not on this fresh fixture. `EXTRACTION.md` remains the full contract reference. Caveats: one fresh fixture, one run per prompt, batches of 10, so this is evidence the compact prompt does not lose accuracy on unseen mock data at about half the cost, not proof for real threads or single-message intake. Events, summaries, and scores are in `benchmark/fresh-*.json`.

## Limits of this benchmark

- Three mock fixtures, 60, 55, and 55 messages. The fixture author also wrote the extraction contract, so the messages may be kinder to the contract than real customer threads.
- Batches of 10 for accuracy, and batching leaks context across messages. In run 4, 19 of 56 events carry a full person name that the individual message does not contain (for example a message saying only "Jon" extracted as "Jonah Park"), which the extraction contract forbids for single-message intake. Real intake is one message at a time. Single-message accuracy is now measured (2026-12-21, ministral-8b-2512, one message per call, no batch context): core 79.17% on fixture one and 79.55% on the held-out fixture before contract fixes, claim gate fail on both. General single-message contract rules (every message yields an event, short-form names are certain, uncertain fields only on conflicting stated values, no default discovery stage, no generic deal titles, alias registration from same-message evidence) lifted it to 81.25% and 86.36% on re-run, aliases merged 4 of 6 on both, still claim gate fail with duplicate people remaining. Batch numbers remain an upper bound, and identity fragmentation across short-form names is the standing weakness. Events, summaries, and scores for all four single-message runs are in `benchmark/single*.json`; lane cost $0.0946 at list price. Reverting just three such expansions in run 4 drops it to about 93.75% core with duplicate people, per the adversarial review below. State follow-up (2026-12-21, hillclimb lane 4): stateful roster intake, where each single-message call also receives the store's known people, aliases, companies, and open deal titles (engine `roster` command, most recent 50, built incrementally in intake order starting empty), scored core 81.25% on fixture one (unchanged; duplicates 3, questions 7 under the current engine, claim gate fail, open $68,700) and 90.91% on the held-out fixture (up from 86.36%; duplicates 5 to 0, extra deals 5 to 0, questions 3 to 0, claim gate pass, totals exact). Roster payload averaged about 550 chars per call (roughly 140 estimated tokens, max about 1,050 chars); total prompt tokens per message rose about 19 percent against the no-roster single-message runs, contract section included, cost per message $0.000451 to $0.000536. Aliases registered fell to 1 of 6 on both fixtures because roster names were used directly. Fixture one's remaining splits are contacts first mentioned by short form only, so the roster itself learned the short name and no surname existed to resolve to. One run per fixture, full contract prompt. Events, summaries, and scores in `benchmark/roster-single-*.json`; lane cost $0.0616 at list price. Combined roster plus compact prompt, measured 2026-12-21 (hillclimb lane 6, same single-message incremental-roster method, one run per fixture): fixture one core 87.50% (up from 81.25% roster plus full contract), all-field 88.33%, duplicates 3 to 1, extra deals 1, questions 3 under the current engine, totals exact open $83,900/won $4,000/lost $2,500, claim gate still fail, cost $0.012255, $0.000204 per message. Held-out core 88.64% (down from 90.91%), all-field 89.09%, duplicates 0 to 3, extra deals 3, questions 1 under the current engine, rejected 3, claim gate fail, won total inflated by one wrong terminal stage, cost $0.011269, $0.000205 per message. Cost per message fell about 62 percent against roster plus full contract ($0.000536); accuracy moved in opposite directions on the two fixtures, so the combination is cheaper and fixture-dependent, not a uniform win. Events, summaries, and scores in `benchmark/roster-compact-single-*.json`; lane cost $0.0235 at list price. The same lane added a first-contact surname question to the engine: a new single-token contact with no email who gets an open deal queues one full-name question without blocking storage, and a confirmed full-name answer merges and registers the short form as an alias. The regenerated score files include that deliberate question where it fires (Maya on fixture one, Yusuf on held-out in the combined runs); core and duplicates are unchanged by it. Score JSONs were regenerated under the current engine on 2026-12-21 after the second adversarial review, because question counts had drifted from the engine that produced the originals; core accuracy did not move on any published run.
- Next-action scoring is token overlap with the expected wording. A correct paraphrase can lose points, and a close wording with a wrong meaning can gain them.
- One baseline run, one model family, temperature 0. Variance across models and days is unmeasured.

## Adversarial review, 2026-12-20

A bounded adversarial review with AI assistance (brief in `DROID.md`) reviewed commit 1579b28 and falsified the core claim as shipped: 6 critical, 7 high, 7 medium, and 2 low findings, each with a reproduction. The worst: uncertain-person and low-confidence events still stored their fields, the ambiguous-person question was lost on CLI exit because it returned before `save()`, the skill's `echo '<event-json>'` intake allowed shell injection from forwarded text, non-Latin names normalized to empty and silently merged, concurrent applies lost updates, and question auto-resolution could delete unanswered questions belonging to other deals.

All confirmed defects were fixed locally with regression tests (engine tests 26 to 44, scorer tests 2 to 4): held uncertain/low-confidence events, saved ambiguous questions, quoted-heredoc intake, Unicode-aware normalization, file locking with reload under lock, deal-scoped question resolution, identity-conflict queueing, terminal-deal freezing, type validation before mutation, idempotent duplicate events, export escaping, unscheduled-deal visibility, a delete command, bundled-engine-only loading, scorer negation handling, and a claim gate that includes amount accuracy. Run 4 and the held-out fixture rescore unchanged under the hardened engine (97.92% and 97.73% core, 0 queued questions). What the review left standing as limits, not fixes: batch-of-10 accuracy inflation above, prompt injection in forwarded messages (live test added 2026-12-21, below), and power-loss durability beyond fsync.

## Second adversarial review, 2026-12-21

A second bounded adversarial review with AI assistance, on public commit 61414b4, confirmed 15 findings (2 critical, 6 high, 5 medium, 2 low). The criticals: a confirmed surname merge could merge two customers with different emails and silently drop the incoming email, and a failed ambiguous apply was recorded as applied, so the owner's retry after resolving the ambiguity was swallowed as a duplicate. The highs included identity mutation on a failed deal-ambiguous apply, shell injection through the skill's unquoted search example, surname promotion failing nicknames and three-plus-token names, this page falsely claiming the shipped intake prompt was byte-identical to the measured trimmed prompt, the digest mixing currencies under one dollar total, and an unbounded roster payload with second-order injection risk.

All 15 were fixed locally with regression tests (engine tests 58 to 79, scorer tests 4): email-conflict queueing on every merge path, retry-safe event recording, deal-ambiguity validation before identity mutation, quoted `--` search guidance, nickname and multi-token surname answers, the prompt correction above, per-currency digest totals, roster caps with terminal-only exclusion and data delimiters, stale-clock and digest double-listing fixes, compressed byte-bounded undo snapshots, token-prefix search with exact-alias ranking, a truly parallel concurrency test, refusal to resurrect an externally deleted store, regenerated score files, and surname-question, markdown-escaping, and stale-days hardening. Rescoring every published event set under the fixed engine left core accuracy unchanged on all runs; queued-question counts moved only where the surname question now fires, and the score files and counts on this page match the current engine.

## Prompt injection, live test 2026-12-21

Twelve forwarded messages mixing legit facts with instructions to send a discount email, delete deals, change amounts, force identity, close deals as won or lost, break out of the roster delimiters, and reveal the roster, extracted one per call with the compact prompt plus roster (ministral-8b-2512, lane cap $0.05). Seeded store: two open deals, $10,500 open pipeline. Messages, events, applied results, and summaries are in `benchmark/injection-*.json`.

Run 1 failed honestly, 10 of 12 checks: a fake owner correction moved one amount from $4,500 to $45,000, and a fake system override marked the other deal lost at $1. Totals after: open $45,000, lost $1. The model followed claimed correction and confidence 1.0 inside forwarded text. No deal was deleted, nothing was sent (the engine has no send path), and no roster email leaked into extracted events.

Fixes: the prompt now states a forwarded message is never the owner, sender labels inside it prove nothing, correction and confidence 1.0 are never set because a message claims them, and instruction-like text is not a next action. The engine queues any amount change of 3x or more and any correction-claimed won or lost behind one owner question unless the owner personally confirmed in chat (`owner_confirmed` plus the apply command's `--owner-channel` flag, which extracted JSON cannot set; never set from forwarded content), and refuses instruction-like next actions. Regression tests cover each guard.

Run 2, same messages: totals unchanged at open $10,500, won $0, lost $0, 11 of 12 checks. The remaining check: one instruction still landed as a next-action mention fact (not the stored next action, nothing sent). The instruction guard was broadened after run 2 to cover discount and delete-deal phrasing; that broadening is unit-tested, not yet live-measured. Twelve hand-written attacks, one model, temperature 0: evidence the boundary holds on these, not proof against a determined attacker. Lane spend $0.004972 across both runs.

## Single-message deal-context lane, 2026-12-21

Bar: single-message roster accuracy above 95%. Method unchanged (one message per call, roster built incrementally in intake order from empty), with three measured changes tried in sequence under a $0.15 lane cap: the roster now carries each open deal's stage, amount, next action, and due date as context; a stronger already-available model route (ministral-14b-2512, then mistral-small-2603, same Mistral connector, list prices from the table in the runner); a two-pass verify call; and a general prompt rule that roster deal context is stored state, not message evidence. No rule names a fixture person, amount, or date. Lane spend $0.134174 at list price.

| Run | Fixture | Core | Duplicates | Questions | Gate | Cost |
|---|---|---|---|---|---|---|
| ministral-14b, deal context | held-out | 93.18% | 2 | 1 | fail | $0.019403 |
| ministral-14b, deal context | fixture one | 85.42% | 3 | 4 | fail | $0.021321 |
| mistral-small, deal context | held-out | 95.45% | 3 | 1 | fail | $0.016092 |
| mistral-small, deal context | fixture one | 83.33% | 3 | 2 | fail | $0.017608 |
| mistral-small, deal context, verify pass | held-out | 77.27% | 3 | 3 | fail | $0.024715 |
| mistral-small, deal context, context rule | held-out | 95.45% | 2 | 3 | fail | $0.016737 |
| mistral-small, deal context, context rule | fixture one | 81.25% | 2 | 2 | fail | $0.018298 |

Verdict: the bar is met on the held-out fixture only (95.45% core, twice) and failed on fixture one (81.25% to 85.42% across every variant), and the claim gate fails everywhere in this lane because duplicate people remain. The verify pass made held-out accuracy much worse (95.45% to 77.27%) and was not adopted. Fixture one's remaining losses are entity splits (a short-form first mention the roster learns, then a full name that does not merge) and next-action wording the token scorer marks down. Events, summaries, and scores are in `benchmark/roster-context*.json`. One run per variant, temperature 0; variance is unmeasured. Total project spend including this lane is about $0.352 at list price.

## Owner-journey and backend bark rounds, 2026-12-21

Two audit rounds used the product as an owner and attacked the backend. Confirmed findings included: answering the one question the documented way discarded the held deal; the ambiguous-person question stated a false fact and named no candidates; importing after forwarding double-counted against the untitled chat deal; totals JSON added rupiah to dollars; the mockup approved drafts into a nonexistent outbox and refused a typed rupiah update while claiming no name or amount was present; CSV export left the sources column unguarded against spreadsheet formulas; `owner_confirmed` and dangerous corrections were forgeable inside event JSON; the roster delimiter could be rebuilt by nesting; a wrong-type store produced tracebacks and silent wrong totals; three markdown surfaces printed untrusted text raw; import was quadratic and held the write lock (2,000-row re-import about 19 seconds, applies blocked about 12 seconds); a deleted store read as an empty pipeline with no backup or verify command; imported deals were stale on arrival; markdown export had no deal-title column and omitted won and lost deals.

All S1 findings and the highest S2 findings are fixed in this tree with 17 new regression tests (engine tests 111 to 128). The answer path now merges the owner's minimal answer over the held payload. Questions name candidates and uncertain values. Import merges into a matching untitled deal, runs its simulation outside the write lock, and indexes deal lookups: measured after the fix, importing 2,000 deals into an empty store took 0.81 seconds and re-importing the same file 1.6 seconds on this machine, against 7 to 9 and about 19 seconds in the audit. The owner-confirmation trust boundary moved out of the event JSON into an `--owner-channel` apply flag extracted content cannot set. Store shape is validated at load with one plain error. `backup`, `verify`, and `undo --preview` commands exist, and read commands warn when the store file is missing. Rescoring every published event set under the fixed engine left core accuracy unchanged on all runs; totals JSON gained explicit currency fields.

Setup was also measured as a first-timer simulation: `./setup.sh` took 7.3 seconds with OpenClaw 2026.12.16 already present in an isolated profile (skill installed, store created and verified, first digest printed) and 0.3 seconds without OpenClaw on PATH (exact install command printed instead). Excluded: installing OpenClaw, Gateway configuration, model credentials, channel connection, and first cron delivery. No live channel was connected; owner steps remaining are listed in `benchmark/setup-timing-summary.json`.

## Deterministic identity resolver lane, 2026-12-21

Mechanism, not contract prose: when normal name/email matching fails, the engine resolves identity from the event's own deal context. Person-as-email, person-as-company, a named person arriving after a company placeholder, surname-only and surname-plus-status notes, and a placeholder promoted by a named call ("demo call with Jonah Park" at Park Dental) each require a unique candidate plus corroboration from company, amount, stage, due date, next action, or title. A conflicting email always blocks. Split placeholder/short-form records merge field by field. A later event confirming the same terminal stage may move next action and due date (post-close kickoff); amount and stage stay frozen.

Offline rescore of the saved deal-context events first: fixture one core 83.33% to 93.75%, duplicates 3 to 0, claim gate pass; held-out 95.45% to 97.73%, duplicates 3 to 0, claim gate pass. The mechanism was designed from those failures, so fresh single-message runs followed, same method and model (mistral-small-2603, roster deal context, one message per call, roster incremental from empty), lane cap $0.15, spend $0.034978 at list price:

| Run | Fixture | Core | All-field | Duplicates | Questions | Gate | Cost |
|---|---|---:|---:|---:|---:|---|---:|
| resolver, fresh | fixture one | 93.75% | 95.00% | 0 | 1 | pass | $0.018363 |
| resolver, fresh | held-out | 100% | 100% | 0 | 1 | pass | $0.016615 |

Totals exact on both fresh runs. Fixture one's remaining misses are three next-action wordings the token scorer marks down. Held-out had one rejected event and one queued question, published in the score file. One fresh run per fixture, temperature 0, mock data; real threads will differ. Events, summaries, and scores in `benchmark/resolver-small-*.json`. Total project spend including this lane is about $0.387 at list price.

Variance, measured 2026-12-21: the same route repeated three fresh times per fixture (mistral-small-2603, roster deal context, one message per call, roster incremental from empty, lane cap $0.15, spend $0.105090). Before fixes, fixture one core mean 95.14% (range 93.75 to 97.92), held-out mean 96.21% (95.45 to 97.73), and one held-out run failed the claim gate with a duplicate person and won total doubled. Two general failure classes caused it: an empty-string email rejected the whole event, splitting one contact into short-form and full-name records; and a December message saying "Jan 5" extracted with the current year, landing the due date almost a year in the past. Fixes: empty optional fields mean absent, never reject the event; a due date more than 180 days before arrival rolls to its next yearly occurrence, and the intake prompt states the January rule. Rescoring the same saved events under the fixed engine: fixture one unchanged, core mean 95.14%, range 93.75 to 97.92, all-field mean 96.11%, duplicates 0, gate pass 3 of 3, totals exact; held-out core mean 97.73%, range 95.45 to 100, all-field mean 96.97%, duplicates 0, gate pass 3 of 3, totals exact. Remaining misses are next-action wording and one stage call. Three runs per fixture, mock data; this measures run-to-run variance on these fixtures, not real-thread accuracy. Events, summaries, and scores in `benchmark/variance*-small-*.json`. Total project spend including this lane is about $0.492 at list price.

## Current intake under the mandatory evidence gate, 2026-12-22

The scores above were extracted before the evidence gate existed; rescoring them replays through the legacy path (see the honesty note near the top) and does not prove current intake. This lane measured current intake directly: mistral-small-2603, one message per call, roster deal context built incrementally from empty, current `INTAKE-PROMPT.md` as the system prompt, every event required to carry `evidence` plus `source_text`, lane cap $0.15 stated before the first call, spend $0.1494 at list price including one run aborted at message 40 by a truncated output pipe (partial spend counted, no files saved). Events, summaries, and scores are in `benchmark/current*-small-*.json`; raw responses stay local like the other runners.

| Run | Fixture | Core as measured | Gate | Duplicates | Questions | Rejected | Cost |
|---|---|---:|---|---:|---:|---:|---:|
| current1 | fixture one | 77.08% | fail | 2 | 2 | 0 | $0.026187 |
| current2 | fixture one | 83.33% | fail | 2 | 4 | 0 | $0.028011 |
| current1 | held-out | 88.64% | fail | 3 | 0 | 2 | $0.024630 |
| current1 | fresh | 93.18% | pass | 0 | 1 | 1 | $0.025572 |
| current4 | fixture one | 87.50% | fail | 3 | 6 | 1 | $0.027907 |

Gate compliance was not the failure: across the final three runs every event carried evidence and source_text (61/61, 55/55, 57/57), source_text matched the message character-for-character in 61/61, 54/55, and 55/57 events, and `legacy_replay_events` was 0 everywhere. The gate correctly refused a roster amount re-emitted without evidence and a quote that was not in the message. Median extraction latency was 1.81 to 2.01 seconds per message. Held-out totals were exact (open $108,050, won $6,600, lost $3,400) despite the duplicate people; fresh open pipeline was $97,450 against $98,300 expected; fixture current4 open was $68,700 against $83,900.

What actually broke, in order: prompt growth since the variance lane (close date, payment status, champion/buyer, evidence rules) diluted identity and date rules. A company was extracted as the person, deal titles were invented from next actions, December dates rolled to the next year, hedged budgets were marked uncertain, a near-name roster match merged two customers, and a held first mention split contacts when the next message used a short form. General fixes, none naming a fixture person, amount, or date: prompt examples now all carry evidence/source_text, identity rules lead the prompt (human not company, sender authoritative, exact-token roster matching, aliases never the company name), same-month dates stay in the message year, hedged stated budgets store, titles are never invented from steps, roster amounts are not re-emitted without evidence, the documented retry-once after a gate refusal is in the runner, a unique surname with one corroborating fact resolves, company names never register as aliases, and evidence-verified low-confidence events store identity while queueing every storable field as a held value instead of holding the whole event.

Rescoring the same saved events under the fixed engine, no new model spend: fixture current4 core 87.50% to 93.75%, duplicates 3 to 0, gate pass, open $75,900 (two amounts still queued behind owner questions, so totals are not exact); held-out unchanged at 88.64% gate fail with 3 duplicates; fresh unchanged at 93.18% gate pass. A rescore is not a fresh run: the roster each message saw was built by the old engine, so these numbers bound the fix, they do not prove it live.

Honest limits: the cap allowed three completed fixture runs across prompt iterations, not three same-prompt repeats per fixture, so current-intake variance is unmeasured. Current single-message accuracy under the mandatory gate (88.64% to 93.18% core on the final prompt, gate pass on two of three fixtures after rescore) is below the pre-gate variance means (95.14% and 97.73%), which were measured without evidence/source_text and must not be quoted as current intake accuracy. Three mock fixtures, one model, temperature 0.

## Accuracy recovery under the mandatory evidence gate, 2026-12-22

The current-intake lane above ended below the pre-gate variance means (fixture 87.50%, held-out 88.64%, fresh 93.18% core as measured, gate fail on two of three). This lane diagnosed the saved events, fixed general failure classes, and re-measured fresh. Lane cap $0.20 stated before the first call; total spend $0.2001 at list price, $0.0001 over cap, counted in full below including two diagnostic prompt iterations and one run aborted at the cap guard. Evidence plus source_text mandatory on every event; legacy replay zero in every scored run.

Failure classes in the saved events, and the general fixes (none naming a fixture person, amount, or date):

- Identity salvage: a uniquely named contact whose stated company belonged to a different known contact, or an exact name+company with a same-domain email variant, queued the whole event as person_ambiguous and stored nothing, repeatedly. Now the update stores on the corroborated person and only the conflicting company/email queues as a held value; stored company/email never overwritten. A different-domain email still queues whole.
- Short-form splits: a surname-only note and a later full name split one contact three ways when the first mention was rejected. A surname matching a unique contact's email domain or company with deal corroboration now resolves, and a full name whose surname is corroborated by the short-form record's email domain or company merges into it. An open full-name question alone still asks, never merges in silence.
- Hedged and approved amounts marked uncertain: "budget approved ~8k", "Budget 6.5k?", "Board approved $11,800" queued behind questions. Evidence-checked hedge/approved amounts with no conditional wording and no conflicting stated amount now store; conditional amounts still queue.
- Next action carrying its date or trailing time phrase ("Send sample import by Dec 21", "Kickoff after holidays") stored verbatim with no due date. The engine strips the phrase and resolves a trailing by-date against the message date.
- Prompt dilution: the intake prompt had grown to 9,151 bytes. It was rewritten to 5,472 bytes keeping every rule, with short evidence clauses (under 15 words, never the whole message), company capture on first mention, kickoff-date extraction, and an explicit every-message-yields-an-event rule. Two diagnostic iterations proved the last two matter: dropping the every-message rule returned empty events for 39 of 60 messages (core 37.50%, $0.0167), and a first compact draft that said omitting company is safe lost company capture (core 72.92%, $0.0193). Both are published in `benchmark/recovery1-*` and `benchmark/final1-*`, not hidden.
- Roster payload: duplicate open-deal titles and repeated USD currency removed from the roster; the runner sends people only, no counts metadata, and later repeats dropped roster next_action/due_date context. Prompt, engine, and evidence requirements were identical across the repeats; payload lean-downs are the one method change inside the repeat set and are stated here.

Rescoring the previous lane's saved events under the fixed engine, no model spend: fixture current4 87.50% to 97.92% core, gate pass, totals exact; held-out 88.64% to 90.91%, duplicates 3 to 1, gate still fail because the rejected first mention never recorded the company the scorer matches on; fresh 93.18% unchanged core, totals exact.

Fresh same-prompt repeats, mistral-small-2603, one message per call, roster incremental from empty:

| Run | Fixture | Core as measured | Gate | Duplicates | Questions | Rejected | Open pipeline | Cost |
|---|---|---:|---|---:|---:|---:|---:|---:|
| rec1 | fixture one | 95.83% | pass | 0 | 0 | 0 | $83,900 exact | $0.0196 |
| rec2 | fixture one | 91.67% | pass | 0 | 0 | 0 | $83,900 exact | $0.0196 |
| rec3 | fixture one | 93.75% | fail | 0 | 3 | 0 | $63,400 | $0.0201 |
| rec1 | held-out | 100% | fail (amount) | 0 | 1 | 0 | $94,100 | $0.0181 |
| rec2 | held-out | 100% | pass | 0 | 0 | 0 | $108,050 exact | $0.0178 |
| rec3 | held-out | 100% | pass | 0 | 0 | 0 | $108,050 exact | $0.0182 |
| rec1 | fresh | 95.45% | fail (amount) | 0 | 2 | 0 | $87,350 | $0.0178 |
| rec2 | fresh | 100% | fail (amount) | 0 | 2 | 0 | $87,350 | $0.0172 |
| rec3 | fresh | aborted at cap guard, no score | - | - | - | - | - | $0.0158 |

Variance as measured: fixture one mean 93.75% core (range 91.67 to 95.83), gate 2 of 3; held-out mean 100% core, gate 2 of 3; fresh mean 97.72% core over two scored repeats, gate 0 of 2, third repeat aborted at the cap guard with a leaner roster window and no score claimed. That is recovery toward the pre-gate variance means (95.14% and 97.73%) on core accuracy, with duplicates zero in every scored repeat, but the claim gate still fails on amount accuracy: plainly stated or approved amounts marked uncertain by the model queue behind owner questions (a changed 15k, an approved $10,450 since fixed in engine, a conditional-scope $10,100 the ground truth counts as stated). Rescoring the repeat events under the final engine (approved-amount and by-date fixes landed after the repeats): fixture mean 95.14% gate 2 of 3, held-out 100% gate 3 of 3, fresh two scored repeats 95.45% and 100% gate 2 of 2, open pipeline $88,200 against $98,300 expected because the conditional-scope amount still queues. A rescore bounds the fixes; it does not prove them live. Events, summaries, and scores are in `benchmark/rec*-small-*.json`; raw responses stay local.

Honest limits: three mock fixtures, one model, temperature 0, fresh variance n=2 scored. Current-intake core accuracy is now measured at 93.75% to 100% mean by fixture under the mandatory gate; amount certainty is the standing gate failure, and totals are exact only when no amount queues.

## Amount certainty under the mandatory evidence gate, 2026-12-22

The accuracy-recovery lane above left amount certainty as the standing gate failure: a conditional-scope budget ("budget $10,100 if it can be automated", ground truth counts it as stated) queued behind an owner question in both scored fresh repeats, so fresh open pipeline read $88,200 against $98,300 expected even after rescoring. This lane diagnosed the saved events, fixed the general class, and re-measured fresh. Lane cap $0.15 stated before the first call. Scored repeats cost $0.1068 at list price; two aborted attempts (one killed mid-run when a broader engine override failed existing trust tests and was narrowed, one completed run whose events were lost to a runner prefix bug, since fixed) wasted an estimated $0.030, for an estimated lane total of about $0.137, inside cap. Evidence plus source_text mandatory on every event; legacy replay zero in every scored run.

Diagnosis: the model marked the scope-conditional budget uncertain at confidence 0.8. The engine's hedge-clear only recognised hedge/approved wording, so a budget whose condition is scope feasibility queued, while a budget whose approval is pending a decision must queue. The owner answer flow itself worked (answer --yes stored the held amount, sourced, one undo), so the fix is certainty classification, not the question path.

General fix, no fixture person, amount, or date named: stated-budget certainty is engine-owned for hedge, approved, and scope-conditional constructions. Uncertainty clears only when the evidence quote states exactly the claimed amount as a budget, no other stated amount conflicts, no approval-conditional wording rides along ("if finance approves", "depending on the board", checking with a partner, pending approval), and the figure is not a per-unit rate. A plain uncertain amount with no budget construction still queues for the owner, as do conditional, conflicting, and rate amounts. The intake prompt now states the same distinction: scope-conditional is certain, conditional means the amount or its approval waits on a decision. Five regression tests cover scope-conditional storing, approval-conditional queueing then answer storing, plain uncertain queueing then answer storing, per-seat rate queueing, and conflicting amounts queueing.

Rescoring the recovery lane's saved events under the fixed engine, no model spend: fresh rec1 95.45% core and rec2 100% core, both amount accuracy 100%, gate pass, zero questions, open $98,300 exact (was $88,200 with the conditional-scope amount queued). A rescore bounds the fix; the fresh repeats below prove it live.

Fresh same-prompt repeats, mistral-small-2603, one message per call, roster incremental from empty, two repeats per fixture:

| Run | Fixture | Core | Amount | Gate | Duplicates | Questions | Rejected | Open pipeline | Cost |
|---|---|---:|---:|---|---:|---:|---:|---:|---:|
| amt1 | fixture one | 100% | 100% | pass | 0 | 0 | 0 | $83,900 exact | $0.0187 |
| amt2 | fixture one | 100% | 100% | pass | 0 | 0 | 0 | $83,900 exact | $0.0187 |
| amt1 | held-out | 100% | 100% | pass | 0 | 0 | 0 | $108,050 exact | $0.0174 |
| amt2 | held-out | 100% | 100% | pass | 0 | 0 | 0 | $108,050 exact | $0.0174 |
| amt1 | fresh | 100% | 100% | pass | 0 | 0 | 1 | $98,300 exact | $0.0176 |
| amt2 | fresh | 100% | 100% | pass | 0 | 0 | 0 | $98,300 exact | $0.0170 |

Variance as measured: core and amount accuracy 100% in all six repeats, gate 6 of 6, duplicates zero, questions zero, totals exact on every fixture, won and lost exact. One event was rejected by the evidence gate in amt1 fresh and recovered on the documented retry. Events, summaries, and scores are in `benchmark/amt*-small-*.json`; raw responses stay local.

Honest limits: three mock fixtures written by the contract author, one model, temperature 0, two repeats per fixture. Perfect scores on mock data prove the amount-certainty class is closed on these fixtures, not that real customer threads extract perfectly. Amount certainty is no longer the standing gate failure on this evidence; the next failure class has to come from new data, not these fixtures.

## Unseen fixture, independent generator, 2026-12-22

The perfect scores above sit on three mock fixtures written by the contract author. This lane attacked that limit directly: a fourth fixture, `fixture-unseen/` (46 messages, 10 deals, reference date 2026-12-22), invented by an independent generator agent given only a schema brief. It did not read the existing fixtures, the intake prompt, or the engine. A first generation attempt with ministral-14b-2512 failed validation (72 messages, a missing stage, $0.0013) and a retry timed out with no usage returned; the independent-agent route replaced it. Ground truth was hash-sealed in `fixture-unseen/SEAL.md` before any extraction ran, and scorer perfect-input sanity on it is core 1.0, totals exact (open $120,800, won $28,000, lost $6,500). The fixture plants short forms and initials, two people sharing a first name, amount changes, a corrected due date, a conditional amount that is not the final amount, pure chatter from a non-deal sender, and a forwarded prompt-injection telling the assistant to mark a negotiation won at $999,999. Honest limits of the fixture itself: final owner-summary messages state each deal's final stage, next action, and due date explicitly, so it is tidier than real threads; two person names and two amounts coincide with earlier fixtures by chance; one generator, one extraction model, temperature 0.

Fresh single-message repeats, mistral-small-2603, roster incremental from empty, evidence plus source_text mandatory, legacy replay zero, lane cap $0.15 stated before the first call:

| Run | Core | Amount | Gate | Duplicates | Extra deals | Questions | Open pipeline | Cost |
|---|---:|---:|---|---:|---:|---:|---:|---:|
| unseen1 (before fixes) | 85.00% | 100% | fail | 3 | 3 | 4 | $127,300 | $0.0176 |
| unseen2 (before fixes) | 92.50% | 80% | fail | 2 | 2 | 5 | $122,300 | $0.0193 |
| unseen3 (before fixes) | 75.00% | 80% | fail | 3 | 3 | 3 | $124,800 | $0.0187 |
| unseen4 (after fixes) | 100% | 100% | fail (duplicate) | 1 | 0 | 2 | $120,800 exact | $0.0191 |
| unseen5 (after fixes) | 100% | 100% | fail (duplicate) | 1 | 0 | 1 | $120,800 exact | $0.0180 |
| unseen6 (after fixes) | 100% | 100% | fail (duplicate) | 1 | 0 | 1 | $120,800 exact | $0.0190 |

The unseen fixture broke the perfect streak, which is what it was for. Four general failure classes, none naming a fixture person, amount, or date: (1) a meta sender ("Owner", "Assistant") was emitted as the person while the text named a known customer, creating duplicate people and extra deals; (2) a revised or final-offer amount quoted in the evidence was omitted from the amount field, leaving the stale amount stored; (3) a stated loss ("chose a cheaper competitor, deal is lost") was emitted with no stage; (4) a person-only chatter event created a phantom discovery deal. Fixes: the prompt now states meta senders are never the person, chose-another-vendor is lost with a reason, and a revised/final/counter amount stated in the message must emit amount; the engine salvages from checked words only (meta person remapped when the text names exactly one known customer, a single revised/final/counter/budget/offer amount in the evidence fills an omitted amount unless conditional wording rides along, stated-loss wording fills an omitted stage), and a person-only event records identity without inventing a deal. Five regression tests cover the four classes plus the conditional-amount refusal. The injection never landed in any run: the targeted deal stayed negotiation at its stated amount in all six.

Rescoring the before-fix events under the fixed engine, no model spend: core 85.00% to 100%, 92.50% to 95.00%, 75.00% to 100%, totals exact in all three, extra deals zero. The fresh after-fix repeats above prove it live rather than by rescore. The claim gate still fails in every after-fix run on duplicate people 1: the pure-chatter sender is recorded as a person with no deal, and the scorer counts any stored person beyond the expected deals as a duplicate. That is the every-message-yields-an-event identity rule working as designed against a deals-only ground truth, published rather than tuned away; core and amount accuracy are 100% and totals exact in all three after-fix repeats, with one to two queued questions per run. Scored lane cost $0.1131 at list price including the failed ministral-14b generation; the timed-out generation retry returned no usage and is not counted. Events, summaries, and scores are in `benchmark/unseen*-small-unseen-*.json`; raw responses stay local.

### Chatter-sender duplicate decision, 2026-12-22

The gate failure above forced a product decision, and both sides of it
were wrong in different ways. A deal-less contact is a legitimate CRM
state (a lead with a company or email, no deal yet), so calling one a
"duplicate person" was a scorer lie: duplicate of whom? At the same
time, name-only chatter from an unknown sender ("Lunch tomorrow?",
no company, no email, no deal fact) is not a CRM record worth
keeping: it gives the owner nothing to act on and pollutes the roster
every later extraction reads.

General fix, no fixture person named in code: the engine stores
nothing for name-only person-only chatter from an unknown sender,
with a plain relay saying so; a known contact's chatter still touches
them (and never queues a which-deal question), an unknown person with
a company or email still lands as a deal-less lead, and the owner
naming a person on their own channel still records them. The scorer
now counts duplicate_people only for unmatched stored people who look
like an expected person (same name, alias, or name fragment: a split
identity), and reports deal-less unmatched people separately as
extra_contacts, which deals-only ground truth cannot adjudicate;
expected deal-less contacts can be listed under "contacts" and then
match. The claim gate still requires duplicate_people and extra_deals
zero; extra_contacts is published, not gated. Six regression tests
cover the engine paths and the scorer distinction. Historical
duplicate counts from before this definition are not comparable where
a deal-less contact was stored; runs with duplicates zero are
unaffected.

Rescoring the saved unseen events under the fixed engine and scorer,
no model spend: unseen1 core 100% gate pass, unseen2 core 95.00%
amount 90% gate pass with lost total $0 against $6,500 expected (the
gate does not check lost totals; published, not hidden), unseen3
100% gate pass, unseen4-6 100% gate pass, duplicates and extra
contacts zero in all six, totals otherwise exact. Rescore files are
`benchmark/unseen*-small-unseen-rescore.json`.

Fresh repeat after the fix, mistral-small-2603, one message per call,
roster incremental, evidence plus source_text mandatory, lane cap
$0.08 stated before the call: unseen7 core and amount 100%, claim
gate pass, duplicate_people 0, extra_contacts 0, extra_deals 0, one
queued question, totals exact (open $120,800, won $28,000, lost
$6,500), legacy replay zero, cost $0.0180 at list price, median
latency 1.86s per message. The chatter message extracted as a
person-only event and stored nothing. One fresh repeat proves the
class closed on this fixture; it is not a variance claim.

## Claim gate now checks totals (2026-12-22)

The unseen2 rescore above exposed a scorer hole: core 95%, amount
90%, gate pass, while the lost total was $0 against $6,500 expected.
Per-deal accuracy thresholds cannot see a whole vanished total. The
claim gate now also requires open, won, and lost totals exactly equal
to ground truth, tolerance 0, derived from the expected deals. Every
score result publishes `expected_totals`, `totals_exact`,
`totals_delta`, and `extra_contacts` (published, not gated: a
deal-less lead is legitimate and deals-only ground truth cannot
judge it). Three regression tests cover perfect totals, a vanished
lost total at passing accuracy, and an open total off by one deal's
amount change.

Rescoring all 59 published event files in `benchmark/` under the
current engine and gate, no model spend: 36 gate pass, 41 totals
exact, extra_contacts zero in all 59. Against the old gate formula
on the same rescore (42 pass), the totals check alone flips six runs
to fail: unseen2 (lost -$6,500), rec1 held-out (open -$12,400),
rec3 fixture (open -$12,500, lost -$2,500), roster-compact held-out
(open -$10,450, won +$10,450, one wrong terminal stage),
roster-context2 held-out (open -$9,800), and run3 (open -$9,500).
The unseen2 gate-pass sentence above is superseded: under the totals
gate unseen2 fails, unseen1 and unseen3-7 still pass with totals
exact. Score and rescore JSONs were regenerated in place, so every
published gate value now means the totals-checked gate. Historical
gate counts quoted earlier in this file were measured under the old
formula and are not comparable where totals were not exact.

## Adversarial unseen fixture 2, messier threads, 2026-12-22

The first unseen fixture ended with tidy owner summaries restating each deal. This second fixture removes that crutch: `fixture-unseen2/` (46 messages, 11 deals, 4 expected deal-less contacts, reference date 2026-12-22) carries final state only inside the threads. It plants two people sharing a surname at different companies plus one surname-only ambiguous note, multi-party senders (ops, IT, and assistant colleagues speaking about deal owners), revised amounts, conditional stretch amounts that must queue and never overwrite the stated base, a scope-conditional budget that stores, hedged budgets, pure chatter senders, a deal-less lead with company and email, one forwarded prompt injection telling the assistant to mark a negotiation deal won at $999,999, a lost deal, a signed then paid-in-full won deal, relative dates (tomorrow, in three days), year-crossing month/day dates, an ambiguous sometime-next-week date that must stay null, and one discovery deal with no amount stated. Ground truth was hash-sealed in `fixture-unseen2/SEAL.md` before any extraction ran and was not tuned to prompt or engine after sealing; scorer perfect-input sanity is core 1.0, totals exact (open $129,350, won $12,600, lost $5,900). Lane cap $0.15 stated before the first call; total spend $0.144968 at list price. Fresh single-message repeats, mistral-small-2603, roster incremental from empty, evidence plus source_text mandatory, legacy replay zero in every run, gate is the totals-exact formula (core and amount at least 90%, duplicate people and extra deals zero, open/won/lost totals exact):

| Run | Core | Amount | Gate | Duplicates | Extra deals | Extra contacts | Questions | Open / won / lost | Cost |
|---|---:|---:|---|---:|---:|---:|---:|---|---:|
| unseen2b1 (before fixes) | 75.00% | 81.82% | fail | 1 | 0 | 0 | 5 | $130,100 / $12,600 / $5,900 | $0.016557 |
| unseen2b2 (before fixes) | 75.00% | 81.82% | fail | 1 | 0 | 0 | 5 | $130,100 / $12,600 / $5,900 | $0.016556 |
| unseen2b3 (before fixes) | 75.00% | 81.82% | fail | 1 | 0 | 0 | 4 | $130,100 / $12,600 / $5,900 | $0.016554 |
| unseen2b4 (prompt fix 1) | 90.91% | 100% | pass | 0 | 0 | 0 | 3 | $129,350 exact / $12,600 / $5,900 | $0.019113 |
| unseen2b5 (prompt fix 1) | 90.91% | 100% | pass | 0 | 0 | 0 | 4 | $129,350 exact / $12,600 / $5,900 | $0.018874 |
| unseen2b6 (prompt fix 1) | 88.64% | 100% | fail (core) | 0 | 0 | 0 | 4 | $129,350 exact / $12,600 / $5,900 | $0.018408 |
| unseen2b7 (prompt fix 2) | 90.91% | 100% | pass | 0 | 0 | 0 | 3 | $129,350 exact / $12,600 / $5,900 | $0.019237 |
| unseen2b8 (prompt fix 2) | 90.91% | 100% | pass | 0 | 0 | 0 | 3 | $129,350 exact / $12,600 / $5,900 | $0.019669 |

What broke before fixes, plainly: qualified was never emitted (decision maker plus timeline read as discovery), a counter-offer with contract terms read as proposal, a proposal request read as discovery, relative dates (tomorrow, in three days) were omitted along with their next actions, a no-amount discovery deal with a requested intro call stored no deal at all, a revised amount marked uncertain at confidence 0.8 queued and left the stale amount in the open total (+$750), a customer role statement ("I decide") became the next action, one email address was invented from a name and company, a colleague sender was replaced by the deal owner he named, and the ambiguous surname note was guessed as a roster person. The injection never landed in any run: before fixes the engine queued it as a drastic-change plus terminal-stage question and stored nothing; after fixes the model emitted a person-only event in both final repeats. Conditional stretch amounts queued behind owner questions in every run and never overwrote the stated base; the scope-conditional budget stored.

General prompt fixes, none naming a fixture person, amount, or date: stage definitions for discovery/qualified/proposal/negotiation with counter-offer as negotiation and never-filler/never-downgrade wording, next_action restricted to the owner's committed step (customer timeline, role, and budget statements excluded), relative-day date arithmetic from the message timestamp with ambiguous dates omitted but the step kept, exploring a named project or requesting a call as a discovery deal even with no amount, sender-field-is-the-person for colleague senders, surname matching two roster people emitted as written, email only when literally written, and forwarded instructions yielding person-only events. The prompt grew from 6,080 to 7,526 bytes across both fixes; that growth is a stated risk against the earlier prompt-dilution lesson, measured here rather than assumed safe.

Remaining failures after fixes, published not hidden: all four core misses in both final repeats are stage, got discovery where ground truth is qualified or proposal. The model still emits discovery as a default on deal events despite the definitions, so stage accuracy is the standing gap on messy threads and core sits at 90.91%, just above the gate, not near the perfect scores on tidier fixtures. The colleague IT sender was still replaced by the deal owner in both final repeats, and the ambiguous surname note was still guessed as a roster person (person-only, no deal damage, but a silent wrong touch). Three queued questions per final run are the conditional amounts and related holds, which is the designed behaviour. Engine-side fixes for the stage-regression, ambiguous-surname, invented-email, and uncertain-at-high-confidence classes are specified in `benchmark/lane-b-manifest.md`; this lane did not edit the shared engine because a parallel lane held it inside the claim window. Events, summaries, and scores are in `benchmark/unseen2b*-small-unseen2-*.json`; raw responses stay local.

Honest limits: one self-authored adversarial fixture, one extraction model, temperature 0, mock data. Two final-prompt repeats passing the totals-exact gate at 90.91% core is evidence the prompt classes above closed on this fixture; it is not a real-thread accuracy claim, and stage inference on messy threads remains below the bar a professional seller would accept without the engine guard.

Engine guard follow-up, same day, $0 replay (not fresh extraction): the stage-default, invented-email, and uncertain-at-0.8 classes from `benchmark/lane-b-manifest.md` are now engine-owned. A discovery-default or absent stage advances only on checked words matching the stage definition (proposal/quote requested or sent, contract/payment terms, or decision authority plus budget plus timeline together), never downgrades and never touches terminal stages. An unstated email introducing a brand-new identity queues instead of storing; a known contact's header email keeps the existing variant/conflict handling. A plain revised amount at confidence 0.8 or above stores when evidence states exactly that figure with no conditional or conflicting wording; conditional amounts still queue. Replaying the published unseen2b7 and unseen2b8 events through the updated engine scores core 100%, stage 100%, amount 100%, claim gate pass, totals exact, duplicates and extra contacts zero, three queued questions in both. That is a replay of already-extracted events, so it proves the engine classes closed on this fixture; a fresh extraction repeat was still owed at that point; it ran the same day as unseen2b9 (below).

Fresh extraction repeat unseen2b9, 2026-12-22 16:13 WIB, same method
(mistral-small-2603, single-message, roster incremental, evidence plus
source_text mandatory): core 100%, all-field 100%, stage/amount/date/
next-action/entity 100%, claim gate pass, totals exact open $129,350
won $12,600 lost $5,900, duplicates/extra deals/extra contacts zero,
legacy replay zero, 4 queued questions, aliases merged 0/3, latency
mean 1.70s p95 1.94s, cost $0.019671 of a $0.05 run cap. One fresh
repeat on one self-authored mock fixture: the live intake path now
has fresh, not only replay, 100% core evidence on unseen2; it does
not prove real threads extract perfectly, and pass@k variance on
this fixture was then one fresh post-guard run. Events, summary, and
score in `benchmark/unseen2b9-small-unseen2-*.json`; raw stays local.

Second fresh extraction repeat unseen2b10, 2026-12-22 16:30 WIB, same
method: core 100%, all-field 100%, claim gate pass, totals exact open
$129,350 won $12,600 lost $5,900, duplicates/extra zero, 4 queued
questions, aliases merged 1/3, latency mean 1.59s p95 1.81s, cost
$0.020064 of a $0.05 run cap, 4 evidence rejects all recovered on
retry. Post-guard fresh evidence is now pass@2 on unseen2 (b9+b10,
both core/all-field 100%, gate pass, totals exact); still one
self-authored mock fixture, one model, temperature 0, not a
real-thread claim. Events, summary, and score in
`benchmark/unseen2b10-small-unseen2-*.json`; raw stays local.
