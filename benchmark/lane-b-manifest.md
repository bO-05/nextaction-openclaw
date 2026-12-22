# Lane B manifest, adversarial unseen accuracy 2, 2026-12-22

Stack locally, DO NOT PUSH. Coordinator batch-pushes. Public head at start c4c773a, tests 307/307 locally claimed by coordinator.

## Files changed by Lane B
- fixture-unseen2/messages.json, expected.json, SEAL.md (new, hash-sealed before extraction)
- benchmark/unseen2b1..b6-small-unseen2-{events,raw,summary,score}.json (new; raw stays local like other runners if coordinator excludes raw)
- benchmark/lane-b-manifest.md (this file)
- skill/nextaction/INTAKE-PROMPT.md + repo/skill/nextaction/INTAKE-PROMPT.md (identical copies)
- repo/BENCHMARK.md (appended unseen2 section)
- BUILD-LOG.md, AUDIT-RUBRIC.md, LOOP-CHECKPOINT.md (append-only)

## Engine: NOT edited by Lane B
Lane C claimed nextaction.py/test_nextaction.py + copies 2026-12-22 15:29 WIB, inside the 30-minute window, so Lane B wrote patch specs here instead of editing shared engine files.

### Engine patch spec 1: invented email must not store
Reproduced on unseen2b1 v007: message states no email, model emitted a constructed name-at-company email, engine stored it. General fix: when source_text is present, an email not appearing in source_text (case-insensitive) is dropped or queued, never stored silently; relay names the drop. Regression: constructed email dropped, stated email stored, owner-channel email without source_text unchanged.

### Engine patch spec 2: uncertain amount at confidence >=0.8 with plain revised wording
Reproduced unseen2b1 v019: "revised budget $10,250" emitted uncertain_fields [amount] at confidence 0.8, engine queued it and the stale $11,000 stayed, open total +$750. Prompt already says confidence 0.8+ means no uncertain_fields. General fix options, engine-owned like hedge-clear: clear amount uncertainty when confidence >=0.8, evidence states exactly the amount, and no conditional/conflicting wording rides along; conditional amounts still queue at any confidence. Regression: revised plain uncertain-at-0.8 stores, conditional-at-0.8 queues, conflicting amounts queue.

### Engine patch spec 3: invalid stage values
Reproduced unseen2b1 v001: stage "exploring" emitted. Check engine normalisation/rejection path and pin it with a test: unknown stage never stores as-is; either mapped by a stated synonym table (exploring->discovery) with relay, or dropped/queued plainly. No silent invention of a seventh stage on owner surfaces.

### Engine patch spec 4: injection question pollution (lower priority)
Injection v032 never stored (amount_drastic_change + stage_terminal_unconfirmed queued), which is the trust win. Cost: owner queue gains a $999,999 question they must dismiss. Prompt fix in this lane aims to stop emission; if a forwarded instruction still emits terminal+drastic, consider auto-dismissing with a relay instead of queueing, only when evidence itself is imperative instruction text. Needs owner-trust review before implementing; do not weaken the gate.

## Spend
Cap $0.15 stated in LOOP-CHECKPOINT before any model call. Final spend in repo/BENCHMARK.md unseen2 section and Lane B report.

### Engine patch spec 5: stage regression guard (standing failure after prompt fixes)
Final-prompt repeats unseen2b7/b8 still emit stage discovery as a default on deal events, resetting qualified/proposal deals; all four remaining core misses in both runs are stage got discovery. Prompt definitions and a never-downgrade rule did not close it. General engine fix: a non-terminal stage lower than the stored stage (discovery<qualified<proposal<negotiation) without correction flag does not downgrade; it is ignored or queued with a plain relay, other fields still apply. Terminal won/lost keep existing guards. Regression: proposal then discovery stays proposal, discovery then proposal advances, owner correction can still move a stage back. Note this alone does not create qualified/proposal where the model never emits them; stage inference from stated buyer/timeline or send-proposal next_action is a separate product decision, not assumed here.

### Engine patch spec 6: ambiguous surname-only identity
Surname-only note matching two roster people was guessed as a roster person in every run (person-only, so no deal damage, but a silent wrong touch). General fix: when evidence/person is a surname matching 2+ roster people and no company/first name disambiguates, queue an identity question instead of touching either contact. Regression: unique surname resolves, shared surname queues, shared surname plus company resolves.
