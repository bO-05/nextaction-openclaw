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

Runs 1 to 3 were scored with the engine as it stood at the time. Their events are published in `benchmark/`, and rescoring them with the current engine gives core accuracy 91.67% for run 1, 85.42% for run 2, and 93.75% for run 3, because later engine fixes resolve questions and deal splits that the earlier engine counted against those runs. Run 4 was scored with the current engine, so its number reproduces exactly.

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

## Total spend

All benchmark, baseline, and latency runs cost about $0.0144 in total at list price, under a stated $0.50 cap on existing platform credit.

## Limits of this benchmark

- One fixture of 60 mock messages. The fixture author also wrote the extraction contract, so the messages may be kinder to the contract than real customer threads.
- Batches of 10 for accuracy. Real intake is one message at a time, which costs more per message and may extract differently.
- Next-action scoring is token overlap with the expected wording. A correct paraphrase can lose points, and a close wording with a wrong meaning can gain them.
- One baseline run, one model family, temperature 0. Variance across models and days is unmeasured.
