# Run3 queued questions: analysis and piece 5 general fixes

Reproduced by applying benchmark/run3-ministral8b-contractfix-events.json
through the engine: 13 queued questions.

| Source | Queued fields | General cause |
|---|---|---|
| m001 | amount | Hedged stated amount marked uncertain despite the approximate-amount rule. Later certain amount resolves it. |
| m002 | amount | Amount value invented for a message stating no amount, then marked uncertain. Later certain amount resolves it. |
| m010 | low_confidence | Customer question, no storable field, low confidence queues a question about nothing. |
| m013 | due_date | Explicit calendar date marked uncertain. Later correction resolves it. |
| m016 | low_confidence | Intro message, no storable field, low confidence. |
| m018 | stage_backward | Activity chatter read as an earlier stage; stored stage never moved, yet owner was asked. |
| m020 | next_action | Restated overdue next action marked uncertain. No later message resolves it. |
| m021 | amount | Hedged stated amount marked uncertain and dropped; this is the missing open-pipeline amount. No later message resolves it. |
| m022 | due_date | Vague relative date guessed, then marked uncertain. Later explicit date resolves it. |
| m028 | due_date, next_action | Inferred values marked uncertain. Later explicit event resolves both. |
| m048 | due_date, low_confidence | Weekday-only date guessed, then marked uncertain. Later correction resolves it. |
| m055 | low_confidence | Nudge, no storable field, low confidence. |
| m060 | low_confidence | Chatter, no storable field, low confidence. |

Classes: hedged stated values marked uncertain (m001, m021, plus invented-then-uncertain m002); guessed relative dates (m022, m048) and explicit date marked uncertain (m013); low-confidence no-ops (m010, m016, m055, m060); backward-stage chatter (m018); questions later messages already answered (m001, m002, m013, m022, m028, m048).

## Labelled general fixes, no fixture names, amounts, or dates in any rule

Contract, skill/nextaction/EXTRACTION.md (piece 5 section at end of file):
1. Hedge words around a stated number or date do not make it uncertain; confidence at least 0.8. Uncertain only for conflicting stated values or ambiguous identity.
2. Never invent a value then mark it uncertain; unstated fields are omitted; uncertain_fields only lists keys present.
3. Explicit calendar date is certain. Weekday-only or vague relative date: omit due_date, do not guess, do not mark uncertain.
4. No-new-fact message: person-only event, confidence 0.9, no stage, next_action, or uncertain_fields.
5. Stage only when explicit or stage-defining (quote/proposal document sent or requested, signature, loss). Reviewing, approving a budget, asking for a sample/demo/test does not set or advance stage.
6. Scheduled event plus preparation task: next_action is the scheduled event on its stated date; no invented earlier preparation due date.
7. Default confidence 0.9+ for stated facts; below 0.7 only for ambiguous identity or conflicting stated values.
8. Replaced the old hedged-amount uncertainty example, which taught the opposite of the approximate-amount rule, with a conflicting-stated-values example.

Engine, nextaction.py (piece 5 comments in code, tests in TestPiece5QuestionCuts):
9. A later certain event resolves an earlier open question for the same person: confirmed fields are removed from open questions, and a question left empty (or only low_confidence) is dropped.
10. Low confidence queues a question only when the event carries a storable field or a present uncertain field; a low-confidence no-op asks nothing.
11. A non-terminal backward stage mention without correction is recorded as a stage_mention fact and never moves the stored stage, but no longer queues an owner question. Terminal reopen still queues.

## No-cost check before run4

Rescoring the unchanged run3 events with the fixed engine: core accuracy
0.9375 (unchanged), queued questions 13 to 2 (the two no later message
resolves: the restated next action and the hedged dropped amount),
totals unchanged. Engine tests 26 passing (6 new), scorer tests 2 passing.
Run4 then tests whether the contract fixes also stop the model producing
the hedged-amount and guessed-date uncertainty in the first place.
