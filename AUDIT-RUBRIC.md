# NextAction audit rubric, 2026-12-21

Vision: a solo seller forwards the chat message that already exists and
never loses a promise again. Morning list, sourced facts, approval-gated
drafts, local store, no CRM seat fee, inside OpenClaw.

Field bar, live DEV tag 2026-12-21: strongest entries lead with a named
person and a named loss plus live proof. Surprise-party privacy 38
reactions, ScamShell for parents 16, prompt-injected PR blocked 3/3 with
44 comments, Clawback money-back deadlines with a 10-run ablation. Most
security entries sit at 0-2 reactions and blur together. Judges reward a
story felt in five seconds, live system proof, and numbers that survive
rerunning. This rubric grades the app, not any post.

Grade scale: pass means evidence a stranger can rerun. Partial means true
in a bounded path, stated plainly. Fail means not true today.

## Questions, pass bar, evidence method, grade

1. Real problem, not invented? Bar: a named owner loses money or trust
   when a promise in chat is forgotten, and incumbents charge per seat
   while taxing forms. Evidence: competitor teardown prices, forgotten
   quote scene, stale-deal digest section. Grade: PASS for solo
   chat-led seller, narrow by design. Not proven for teams or email-led.
2. Noob operates end to end? Bar: non-technical owner reaches full value
   under 5 minutes, no credentials, plain errors. Evidence: one-command
   demo measured 0.701s machine, copy-paste next steps, mockup QA both
   widths. Grade: PARTIAL. Demo and mockup pass; live chat still needs
   gateway, model, channel setup only the owner can credential.
3. Show, do not tell? Bar: first screen shows forward to morning list
   before any feature claim. Evidence: hero chat panel, digest Start
   here plus overdue money, screenshot judged at mobile width. Grade:
   PARTIAL. Simulated hero labelled; no live channel or video proof yet,
   rivals Clawback and Latch show live systems.
4. Delivers what it promised? Bar: every promise in README maps to a
   command and a test. Evidence: 161 tests, digest sections, undo,
   import, backup/restore, snooze/done/reschedule/correct. Grade: PASS
   on shipped scope, live delivery excluded and stated.
5. Integration end to end? Bar: message in real OpenClaw channel becomes
   stored fact, cron digest arrives, draft approved, owner sends.
   Evidence: skill installs Ready in isolated OpenClaw 2026.12.16,
   wizard self-test through installed engine, cron flags verified.
   Grade: FAIL today. Gateway, model provider, channel, first digest
   delivery are owner-gated and unproven. Never fake this.
6. Accuracy a stranger can rerun? Bar: single-message core at least 90%
   mean across repeats, duplicates zero, totals exact, failures
   published. Evidence: variance 3 repeats, fixture one mean 95.14%,
   held-out mean 97.73%, gate 3/3 both, scorer and events published.
   Grade: PASS on mock fixtures, self-authored caveat stated.
7. Trust when wrong? Bar: uncertain facts queue one plain question,
   silent merges refused, every fact sourced, undo reverses. Evidence:
   37 adversarial findings fixed, injection 11/12 then guard broadened,
   timeline shows sources. Grade: PASS.
8. Daily usefulness? Bar: morning digest answers what first, what money
   is late, what is stale, what waits on me, in one screen. Evidence:
   simulated week, Start here, overdue money, stale and unscheduled
   sections, weekly review. Grade: PASS.
9. Ease of correction? Bar: owner fixes typo, date, done, snooze in
   plain words, no JSON. Evidence: reschedule, done, snooze,
   correct amount, rename, merge, and answer shipped 2026-12-21
   with undo and plain errors; merge moves deals whole, never
   collapsed; answer confirms held values, takes a corrected
   value, names the deal or person, or dismisses storing
   nothing, one undo for the whole answer. Grade: PASS.
10. Depth versus incumbents? Bar: materially better for the narrow
    owner than HubSpot, Salesforce, Breakcold, Dench on entry tax,
    price, locality, refusal to silently merge. Evidence: teardown,
    prices rechecked 2026-12-21, free tiers honestly kill price as a
    certain argument. Grade: PARTIAL. Wins narrow, loses email,
    LinkedIn, prospecting, second seat, non-technical without OpenClaw.
11. Safety and privacy? Bar: local store, nothing sends without
    approval, forwarded text never owner, roster is data not
    instructions. Evidence: owner-channel flag outside event JSON,
    injection lane published, no send path found in review. Grade: PASS.
12. Recovery? Bar: backup, verify, restore, undo, import dry-run,
    corrupt store plain error, nothing silently wiped. Evidence: tests
    and owner walkthroughs. Grade: PASS.
13. Five-second judge scan? Bar: title and first screen name person,
    loss, number. Evidence: field comparison, hero rebuilt. Grade:
    PARTIAL. Stronger, still weaker than money-back and Mum stories.
14. Cost honesty? Bar: model spend, caps, setup exclusions stated.
    Evidence: total spend about $0.492 published, demo exclusions
    stated, wizard prints exact owner steps. Grade: PASS.

## Ranked gaps into loop queue

1. Live integration proof, FAIL, owner-gated. Wizard rerun loop ready;
   needs Gilang gateway, model, channel, cron confirm. Never fake.
2. Show-dont-tell live proof, PARTIAL, blocked by gap 1 plus video gate.
3. Manual merge/rename duplicate by hand, FIXED 2026-12-21 22:10 run.
4. Answer-question shortcut in plain words, FIXED 2026-12-21 22:23 run.
5. Real-user evidence beyond self-authored fixtures, PARTIAL real
   problem proof. One real seller week would flip this.
6. Second-seat and email-led scope, stated loss, do not chase before
   deadline.

Fixed in this audit run: amount-typo correction had no plain path, only
hand-crafted apply JSON. Shipped `correct --deal-id --amount` with
sourced owner fact, amount history, undo, plain errors, README and
SKILL wording, 2 new tests, suite 161/161.

Fixed in 22:10 loop run: rename and merge commands (old name kept
as alias, deals move whole, conflicts named, undo splits back),
search shows person id, README test count corrected 150 to 155,
3 new tests, suite 164/164. Q9 stays PARTIAL on answer shortcut.

Fixed in 22:23 loop run: answer command (numbered questions,
--yes confirms held values, corrected value overrides, --name
surname, --deal-id which-deal, --person-id/--new-person identity,
--dismiss stores nothing, atomic rollback, one undo), folded
surname question now keeps held values, all six engine copies
synced (skill copies had drifted), 3 new tests, suite 167/167.
Q9 ease of correction PARTIAL to PASS. Q5 live integration
still FAIL, owner-gated.

## UI/UX section, human not robot, added 2026-12-21 22:31 run

Mission surface: solo seller never forgets a promise. The real UI is
chat (digest, question, draft approval), the mockup is its showroom.
Famous-app taste extracted, values not vibes:

- HubSpot: deal board, stage columns, amount on card face, one primary
  action per record. Lesson: money and stage visible without a click.
- Salesforce: path chevrons, stage always named in words. Lesson:
  never a code, always the stage word a human says.
- Breakcold: one inbox thread per person, AI task queue beside it.
  Lesson: conversation first, record second, queue ranked.
- Dench: activity timeline per record. Lesson: history one tap away,
  dated, sourced.
- WhatsApp: green own-bubble, grey other-bubble, time under text,
  48px+ targets, one thumb. Lesson: forward feels like chat, not form.
- Telegram: dense list, bold name, one-line preview, unread count.
  Lesson: morning list scannable in one screen, bold who, plain what.

Our exact values: paper #f6f0e2, ink panel #1d1710, red #8f2a1c,
green bubble #37543a, rule #c9bb9c, serif Georgia scene 21px desktop
19px mobile, body 15px, meta 12-13px mono, CTA min-height 52px,
tap targets 48px, digest two lines per deal, money one format ($ for
USD everywhere), stage title-case word, dates "18 Dec", late as "3d
late". Signature: ledger paper, red late stamp, chat panel as proof.

UI/UX questions, pass bar, grade 2026-12-21:

U1 Five-second mission? Bar: stranger says "forward chat, morning
   list, never forget" from first screen both widths. Grade: PASS
   after 22:38 run. Mobile order is scene, chat proof, pitch, CTAs;
   Chromium 390x844 phone 187-693px, morning list 425-678px, both
   fully above the 844 fold; desktop 1280x900 phone 80-516px.
U2 One obvious next action, thumb reach? Bar: single primary CTA
   52px, no equal-weight rivals, mobile stacked full width. Grade:
   PASS after this run (was squeezed two-column wrap).
U3 Chat surface human, not robot? Bar: digest/question/draft contain
   no CLI flags, no JSON, no internal codes, one money format.
   Grade: PASS after this run (question leaked --person-id flags,
   digest mixed USD and $; both fixed, regression test added).
   Person id in parentheses stays, agent needs it, human can ignore.
U4 Money and lateness at a glance? Bar: overdue money total, per-deal
   amount, days late, Start here first action, one screen. Grade:
   PASS in digest; mockup totals strip below hero on mobile PARTIAL.
U5 Correction without fear? Bar: done/snooze/push/undo visible
   buttons, editing un-approves draft, nothing sends. Grade: PASS
   mockup, CLI plain words; live chat buttons unproven, owner gate.
U6 Empty and error states teach? Bar: empty digest says clear, error
   says nothing stored and what to do. Grade: PASS tested.
U7 Accessibility floor? Bar: 48px targets, 4.5:1 body contrast,
   visible focus, reduced motion, no horizontal overflow 390px.
   Grade: PASS after 22:38 run. Contrast computed for every text
   pair, minimum 5.45:1 (bubble timestamp, was 4.2:1 at 65% opacity,
   fixed to 80%); muted on paper 7.05, red-ink 8.76, CTA 7.85,
   placeholder 5.75. Focus outline 3px solid measured on search
   input (input was missing from the focus rule, fixed), buttons,
   textarea, links. Reduced-motion block present. OverflowX none
   at 390 and 1280. Disabled-button opacity not claimed.
U8 Swap test? Bar: competitor logo swap breaks it. Ledger paper,
   red late stamp, forwarded-bubble proof are ours. Grade: PASS.

Fixed this run: digest question plain reply wording, one money
format, mobile CTA stack. Tests 168/168. Queue: U1 mobile hero
chat above fold, U7 contrast/focus measurement, U4 mobile totals.

Fixed 22:38 run: mobile hero reordered scene, chat proof, pitch,
CTAs (phone fully above fold measured); bubble timestamp contrast
4.2 to 5.45:1; search input focus ring added. U1 and U7 PARTIAL to
PASS. Tests 168/168. Queue: U4 mobile totals strip below hero,
live integration Q5 FAIL owner-gated.
