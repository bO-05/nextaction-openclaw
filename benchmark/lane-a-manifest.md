# Lane A stack manifest, 2026-12-22 15:45 WIB

No push by this lane. Coordinator batch-pushes. Public head at
lane start c4c773a, surname push eed77c6 landed during lane.

## Changed files (md5, root = repo copy where listed)

- wizard.py = repo/wizard.py aa43b7775fa0debcb179e565dce59687
- test_wizard.py = repo/test_wizard.py 069174bc779af57970c86a20bca547d5
- skill/nextaction/SKILL.md = repo/skill/nextaction/SKILL.md daac454d1479953425de2aab1f60fd36
- LIVE-PROOF.md = repo/LIVE-PROOF.md 3d781064dc76d62aede5a43b302302fe
- benchmark/live-lane-a/notes.md e72a812cba84bc1b85241247025305a2
- benchmark/live-lane-a/run_live.py 2dd7d410c13382a29f3902dc62e4a22c
- benchmark/live-lane-a/ evidence: fresh-wizard.json,
  live-wizard.json, live-wizard-after-fix.json, turns.json,
  s1/s2/s3 forward + timeline + digest stdout/stderr,
  cron-run.txt, proxy-usage.jsonl, proxy-usage-cron.jsonl,
  store-before.json (local evidence, publish at coordinator
  discretion; no tokens in these files)
- BUILD-LOG.md, AUDIT-RUBRIC.md, LOOP-CHECKPOINT.md appends
  only, short timestamped (root copies; repo copies lag by
  design in this workspace)

Not touched: mockup files, engine nextaction.py/test (Lane C
claimed engine 15:29 WIB), INTAKE-PROMPT.md (Lane B), demo.py.

## Tests

- test_wizard 11/11 (2 new regression tests), wizard +
  live_proxy 15/15. Full suite not rerun by this lane; Lane C
  reported 308/308 root+repo at its finish, before this
  lane's wizard/skill edits. Coordinator reruns full suite
  before batch push.

## Engine patch spec (not edited, engine claimed by Lane C)

Digest/timeline replies dropped `#`/`##` headers live. Add an
engine `relay` field to digest/timeline output like apply
already returns, and SKILL instruction to copy that field, so
relay fidelity is mechanical. Regression test: digest and
timeline relay equals markdown output byte for byte.

## Numbers

Spend about $0.0754 / $0.08 cap (38 calls, 485,682 prompt,
4,229 completion, list price). Routing 3/3 fresh sessions.
Fresh wizard 128.68s, live wizard after fix 28.43s warm.
Grades Q2/Q3/Q5/Q13 PARTIAL unchanged.
