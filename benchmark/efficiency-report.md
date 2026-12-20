# NextAction efficiency lane, 2026-12-21 (hillclimb lane 3)

Scope: prompt tokens, package size, engine CLI timing at 500 deals, cold
setup docs. EXTRACTION.md and nextaction.py untouched by this lane; other
lanes were editing both during measurement, so file sizes below are a
snapshot at 2026-12-20 17:19 UTC. Model: ministral-8b-2512, batches of 10,
temperature 0, existing custom.mistral route. Lane cap $0.05; lane spend
$0.009085 list price across five runs. Cumulative project model cost about
$0.0265 of the $0.50 cap.

## 1. Prompt tokens: trimmed prompt keeps accuracy, cuts cost 40 percent

Before: the runner sends the whole EXTRACTION.md contract (9,437 chars at
lane start, including Scoring, engine-rules, and changelog sections the
model does not need) plus a wrapper sentence, and the message payload
pretty-printed with indent=1.

After (benchmark/trimmed-prompt.md, 3,870 chars, benchmark-only): trust
boundary, field list, and every extraction rule condensed; compact JSON
payload (10,092 to 8,766 payload chars on held-out, minus 13 percent).

| Run | Prompt tokens | Completion | Cost | Core | Claim gate |
|---|---|---|---|---|---|
| Held-out, full contract (97.73% baseline) | 16,191 | 3,375 | $0.002935 | 0.9773 | pass |
| Held-out, trimmed v1 | 8,648 | 3,408 | $0.001808 | 0.9318 | fail |
| Held-out, trimmed v2 | 8,858 | 2,946 | $0.001771 | 0.9773 | pass |
| Held-out, trimmed v3 (final) | 8,960 | 2,728 | $0.001753 | 0.9773 | pass |
| Fixture 1, full contract run 4 (97.92%) | 16,480 | 3,715 | $0.003029 | 0.9792 | pass |
| Fixture 1, trimmed v2 | 9,069 | 3,795 | $0.001930 | 0.8333 | fail |
| Fixture 1, trimmed v3 (final) | 9,171 | 2,985 | $0.001823 | 0.9792 | pass |

Final v3 vs full contract, held-out: prompt tokens minus 44.7 percent,
cost per message $0.000053 to $0.000032 (minus 40 percent), same core
0.9773, same sole miss (H08 stage), totals exact, aliases 3/6 vs 1/6.
Fixture 1: prompt tokens minus 44.4 percent, cost minus 40 percent, same
core 0.9792, totals exact, aliases 3/6 vs 1/6, one rejected event and one
false alarm where run 4 had zero. Wall time single runs: held-out 38.2s to
32.0s, fixture 1 53.4s to 30.0s; treat as indicative, provider variance is
large (trimmed v2 held-out took 43.3s).

Two failure modes found and fixed in the trimmed text, both real contract
gaps worth keeping regardless: v1 let the model emit person "owner note"
(the sender label) on owner notes, losing two due dates and creating a
duplicate person, core 0.9318. V2 fixed that but on fixture 1 one batch
returned an array wrapping the events object, dropping two deals, core
0.8333. V3 states the output shape explicitly ("never a bare array and
never an array wrapping that object") and both fixtures pass.

Honesty note: v2 and v3 fixes were derived from failures on these two
fixtures, so trimmed v3 is no longer held-out-clean on either. It matches
the full contract on both with 40 percent lower cost, but adopting it as
the shipped prompt needs one fresh fixture or a live-message trial before
claiming no accuracy loss in general. Recommendation: KEEP as candidate.
The extraction lane should fold the two gap fixes into EXTRACTION.md now
(owner-note person rule, explicit output shape) and decide on adopting the
trimmed text as the model-facing prompt, keeping EXTRACTION.md as the
human contract. Single-message calls benefit most: prompt was about 1,568
tokens per message; trimmed system is roughly 870 tokens estimated from
batch usage, so per-message cost falls from about $0.000248 toward about
$0.00015. That single-message figure is an estimate, not measured.

Cached tokens: provider reported 868 to 2,020 cached prompt tokens per
batch on repeated system prompts. List-price cost above counts all tokens;
actual billed amount was not retrieved, same caveat as earlier runs.

## 2. Package size

Snapshot 2026-12-20 17:19 UTC, excluding __pycache__:

- Skill folder: 6 files, 78,317 bytes; tar.gz 22,801 bytes. Largest:
  nextaction.py 45,701 (grew from 37,277 during Droid fixes and tonight's
  lanes), EXTRACTION.md 11,485, score.py 8,535, SKILL.md 8,383.
- Repo folder: 35 files, 323,328 bytes; tar.gz 83,015 bytes. Duplication
  is deliberate: engine at root and inside skill (45,701 twice) so the
  skill installs alone. Mockup 32,664 and DROID.md 22,598 are demo and
  review material, not runtime.
- Runtime footprint stays far under the 1 MB spec target. No cut
  recommended: removing the duplicate engine breaks skill-alone install,
  which cold setup proved matters. KILL size trimming; nothing here is
  user-facing weight.

## 3. Engine CLI timing, 500-deal synthetic store

benchmark/cli_timing_500.py builds a 500-person, 500-deal store (564,654
bytes at measurement time; undo snapshots have since been compressed
and byte-bounded after the second adversarial review found 20 plain
snapshots could take a 500-deal store to about 8 MB, so current store
size at that scale is bounded near 2 MB) and
times CLI subprocesses, median of 5, under parallel-lane load (bare
python3 startup alone measured 0.169s wall in the same window).

| Command | Median | Stdout |
|---|---|---|
| totals | 0.126s | 150 B |
| export md | 0.177s | 40,038 B |
| export csv | 0.177s | 37,072 B |
| search one person | 0.184s | 500 B |
| digest md | 0.211s | 31,681 B |
| queue | 0.218s | 127,876 B |
| apply one insert | 0.379s | small |

Everything is Python-startup-bound, not store-bound, at 500 deals. No
engine change recommended from this lane. One usability note: queue JSON
at 500 deals is 128 KB, digest markdown is 32 KB; the morning surface
should stay digest, which SKILL.md already does. KEEP as is.

## 4. Cold setup docs

93.496s total was 43.043s skills install plus 48.975s skills list, both
OpenClaw CLI waits on an unconfigured Gateway; engine steps 1.418s. The
list check was our verification step, not a user requirement. README Setup
now says: configure Gateway and model provider before installing, and skip
the separate skills list check because install output plus the first queue
request verify it. Expected saving up to about 49s of the measured 93.5s;
the configure-first ordering benefit is a hypothesis from the Gateway-wait
attribution, not re-measured. KEEP doc change, stacked in repo/README.md.

## Keep or kill summary

- Trimmed prompt v3: KEEP as candidate, 40 percent cheaper, accuracy equal
  on both fixtures, needs one fresh-fixture or live trial before shipping
  claim. Two contract gap fixes inside it should land regardless.
- Compact JSON payload: KEEP, part of the measured saving.
- Package size cuts: KILL, duplication is load-bearing, footprint fine.
- Engine CLI optimization: KILL, startup-bound at 500 deals, no waste found.
- Cold setup doc shortcut: KEEP, stacked, saving labelled expected not
  re-measured.
