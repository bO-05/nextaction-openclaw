#!/usr/bin/env python3
"""Lane A live runner: 3 fresh sessions, mock customers only.

Per turn: wall seconds, proxy model calls, prompt/completion tokens,
spend at conservative list price ($0.15/$0.60 per 1M, mistral-small).
Aborts remaining turns if cumulative spend would risk the $0.08 cap.
"""
import json, pathlib, subprocess, time

OC = str(pathlib.Path.home() / ".local/openclaw-test/node_modules/.bin/openclaw")
OUT = pathlib.Path(__file__).resolve().parent
USAGE = OUT / "proxy-usage.jsonl"
STORE = OUT.parents[1] / "live-proof/workspace/nextaction-store.json"
CAP = 0.08
ABORT_AT = 0.070

TURNS = [
    ("s1-forward", "nextaction-lanea-1",
     'Today is 2026-12-22. Forwarding a WhatsApp message, id wa-lanea-001, '
     'from Maya Chen at Northwind Bakery: "We accepted the $4,500 quote. '
     'Please send the contract by 2026-12-25 and we will sign."'),
    ("s2-forward", "nextaction-lanea-2",
     'Today is 2026-12-22. Forwarding a Telegram message, id tg-lanea-002, '
     'from Jon Park at Harbor Legal: "Budget is $12,000 for the intake '
     'automation. Send the proposal by 2026-12-24 please."'),
    ("s3-forward", "nextaction-lanea-3",
     'Today is 2026-12-22. Forwarding a WhatsApp message, id wa-lanea-003, '
     'from Priya Nair at Lotus Dental: "Budget approved, $7,200 for the '
     'booking page. Send the quote by 2026-12-23."'),
    ("s1-timeline", "nextaction-lanea-1",
     "What happened with Maya Chen? Show her timeline."),
    ("s2-digest", "nextaction-lanea-2",
     "What is due? Show the morning digest as of 2026-12-26."),
]


def usage():
    rows = []
    if USAGE.exists():
        for line in USAGE.read_text().splitlines():
            try:
                rows.append(json.loads(line))
            except json.JSONDecodeError:
                pass
    return rows


def totals(rows):
    p = sum(r.get("prompt_tokens") or 0 for r in rows)
    c = sum(r.get("completion_tokens") or 0 for r in rows)
    return len(rows), p, c, p * 0.15 / 1e6 + c * 0.60 / 1e6


results = []
for name, session, msg in TURNS:
    calls, p, c, spend = totals(usage())
    if spend > ABORT_AT:
        print(f"ABORT before {name}: spend ${spend:.4f} near cap ${CAP}")
        results.append({"turn": name, "aborted": True, "spend_before": spend})
        break
    before = usage()
    t = time.monotonic()
    proc = subprocess.run(
        [OC, "--profile", "nextaction-live", "agent",
         "--session-key", f"agent:main:{session}",
         "--message", msg, "--json", "--timeout", "600"],
        capture_output=True, text=True, timeout=900)
    secs = round(time.monotonic() - t, 1)
    (OUT / f"{name}.stdout.json").write_text(proc.stdout)
    (OUT / f"{name}.stderr.txt").write_text(proc.stderr)
    try:
        text = json.loads(proc.stdout)["result"]["payloads"][0]["text"]
    except Exception:
        text = "(unparseable) " + proc.stdout[:400]
    after = usage()
    dc, dp, dcomp, dspend = totals(after[len(before):])
    _, _, _, cum = totals(after)
    store = json.loads(STORE.read_text())
    row = {"turn": name, "session": session, "seconds": secs,
           "rc": proc.returncode, "model_calls": dc,
           "prompt_tokens": dp, "completion_tokens": dcomp,
           "spend_usd": round(dspend, 4), "cum_spend_usd": round(cum, 4),
           "people": len(store["people"]), "deals": len(store["deals"]),
           "questions": len(store["questions"]), "reply": text}
    results.append(row)
    print(f"{name} {secs}s rc={proc.returncode} calls={dc} "
          f"prompt={dp} compl={dcomp} spend=${dspend:.4f} cum=${cum:.4f} "
          f"people={row['people']} deals={row['deals']} q={row['questions']}")
    print(text[:1200]); print("---", flush=True)

(OUT / "turns.json").write_text(json.dumps(results, indent=1))
calls, p, c, spend = totals(usage())
print(f"TOTAL calls={calls} prompt={p} completion={c} "
      f"spend=${spend:.4f} cap=${CAP}")
