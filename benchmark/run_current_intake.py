#!/usr/bin/env python3
"""Fresh single-message intake proof under mandatory evidence gate.

Usage: run_current_intake.py <model> <fixture-dir> <out-prefix> <cap-usd>
One message per call, roster deal context built incrementally from empty
(live intake order), current INTAKE-PROMPT.md verbatim as system prompt.
Records evidence/source_text compliance, apply results, latency, cost.
Aborts partial if list-price cost passes cap.
"""
import importlib.util, json, pathlib, statistics, sys, tempfile
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
from run_extraction import call, PRICES, ROOT
from nextaction import Store

spec = importlib.util.spec_from_file_location(
    "score_mod", ROOT / "skill/nextaction/scripts/score.py")
score_mod = importlib.util.module_from_spec(spec); spec.loader.exec_module(score_mod)

def parse(content):
    try:
        p = json.loads(content)
        ev = p["events"] if isinstance(p, dict) else p
        return ev if isinstance(ev, list) else []
    except Exception:
        return []

def main():
    model, fixture_dir, prefix = sys.argv[1], sys.argv[2], sys.argv[3]
    # Output always lands in benchmark/; accept a benchmark/-prefixed
    # prefix instead of losing a completed run at write time.
    prefix = prefix.removeprefix("benchmark/")
    cap = float(sys.argv[4])
    contract = (ROOT / "skill/nextaction/INTAKE-PROMPT.md").read_text()
    messages = json.loads((ROOT / fixture_dir / "messages.json").read_text())["messages"]
    expected = json.loads((ROOT / fixture_dir / "expected.json").read_text())
    store = Store(str(pathlib.Path(tempfile.mkdtemp()) / "store.json"))
    events, raw, lat = [], [], []
    tot_in = tot_out = 0; tot_time = 0.0; aborted = False
    comp = {"events": 0, "evidence_present": 0, "source_present": 0,
            "source_exact": 0, "evidence_in_source": 0,
            "apply_ok": 0, "apply_rejected": 0, "parse_fail_messages": 0,
            "no_event_messages": 0, "retries": 0, "retry_recovered": 0}
    reject_reasons = {}
    pin, pout = PRICES[model]
    for msg in messages:
        roster = store.roster()
        # Intake payload carries people only; counts/truncation
        # metadata is for the owner surface, not extraction.
        people = []
        for person in roster["people"]:
            entry = {"name": person["name"]}
            if person.get("aliases"):
                entry["aliases"] = person["aliases"]
            if person.get("company"):
                entry["company"] = person["company"]
            deals = [{k: d[k] for k in ("title", "stage", "amount")
                      if k in d} for d in person.get("deals", [])]
            if deals:
                entry["deals"] = deals
            people.append(entry)
        roster_json = json.dumps({"people": people},
                                 separators=(",", ":"))
        user = ("<known_roster_data>" + roster_json +
                "</known_roster_data>\nMessage: " +
                json.dumps({k: msg[k] for k in
                            ("id", "from", "text", "ts") if k in msg},
                           separators=(",", ":")) +
                "\nsource_text = the \"text\" value, exact.")
        payload, dt = call(model, contract, user)
        usage = payload.get("usage", {})
        tot_in += usage.get("prompt_tokens", 0)
        tot_out += usage.get("completion_tokens", 0)
        tot_time += dt; lat.append(dt)
        content = payload["choices"][0]["message"]["content"]
        msg_events = parse(content)
        if not msg_events:
            comp["no_event_messages"] += 1
            try: json.loads(content)
            except Exception: comp["parse_fail_messages"] += 1
        today = str(msg.get("ts", ""))[:10] or None
        results = []
        for ev in msg_events:
            if not isinstance(ev, dict):
                continue
            comp["events"] += 1
            ev_text = ev.get("evidence"); src = ev.get("source_text")
            if ev_text: comp["evidence_present"] += 1
            if src: comp["source_present"] += 1
            if src == msg["text"]: comp["source_exact"] += 1
            if ev_text and src and " ".join(str(ev_text).split()).lower() in \
                    " ".join(str(src).split()).lower():
                comp["evidence_in_source"] += 1
            r = store.apply_event(ev, today=today)
            results.append(r)
            if r.get("ok"): comp["apply_ok"] += 1
            else:
                comp["apply_rejected"] += 1
                key = str(r.get("error", "?"))[:120]
                reject_reasons[key] = reject_reasons.get(key, 0) + 1
        # SKILL.md intake: if the gate refuses, copy words exactly and
        # retry once. Mirror live intake: one re-extraction with the
        # engine error, only for a single rejected event.
        if len(msg_events) == 1 and results and not results[0].get("ok"):
            comp["retries"] += 1
            ruser = user + ("\n\nThe engine refused your event: " +
                            str(results[0].get("error", "")) +
                            "\nExtract again. Copy evidence and "
                            "source_text character-for-character from "
                            "the message text; omit any amount not "
                            "written in this message.")
            rpayload, rdt = call(model, contract, ruser)
            rusage = rpayload.get("usage", {})
            tot_in += rusage.get("prompt_tokens", 0)
            tot_out += rusage.get("completion_tokens", 0)
            tot_time += rdt; lat.append(rdt)
            rcontent = rpayload["choices"][0]["message"]["content"]
            revents = [e for e in parse(rcontent) if isinstance(e, dict)]
            rresults = []
            for ev in revents:
                comp["events"] += 1
                if ev.get("evidence"): comp["evidence_present"] += 1
                if ev.get("source_text"): comp["source_present"] += 1
                if ev.get("source_text") == msg["text"]:
                    comp["source_exact"] += 1
                if ev.get("evidence") and ev.get("source_text") and \
                        " ".join(str(ev["evidence"]).split()).lower() in \
                        " ".join(str(ev["source_text"]).split()).lower():
                    comp["evidence_in_source"] += 1
                r = store.apply_event(ev, today=today)
                rresults.append(r)
                if r.get("ok"):
                    comp["apply_ok"] += 1; comp["retry_recovered"] += 1
                else:
                    comp["apply_rejected"] += 1
                    key = str(r.get("error", "?"))[:120]
                    reject_reasons[key] = reject_reasons.get(key, 0) + 1
            raw_retry = {"content": rcontent, "usage": rusage,
                         "seconds": round(rdt, 3), "apply_results": rresults}
            if revents and rresults and rresults[0].get("ok"):
                msg_events = revents; results = rresults
            else:
                msg_events = revents or msg_events
            # stash for raw record below
            results = results + [{"retry": raw_retry}]
        events.extend([e for e in msg_events if isinstance(e, dict)])
        raw.append({"message_id": msg["id"], "seconds": round(dt, 3),
                    "usage": usage, "roster_people": len(roster["people"]),
                    "content": content, "apply_results": results})
        cost = tot_in / 1e6 * pin + tot_out / 1e6 * pout
        print(f"{msg['id']}: {len(msg_events)} ev {dt:.1f}s cost ${cost:.6f}", flush=True)
        if cost > cap:
            print(f"CAP {cap} passed, aborting partial"); aborted = True; break
    cost = tot_in / 1e6 * pin + tot_out / 1e6 * pout
    n = len(raw)
    score = score_mod.score(events, expected) if not aborted else None
    summary = {"model": model, "batch_size": 1, "roster_intake": True,
               "roster_deal_context": True,
               "prompt": "INTAKE-PROMPT.md current (evidence+source_text mandatory)",
               "fixture": fixture_dir, "messages": n,
               "messages_total": len(messages), "events": len(events),
               "prompt_tokens": tot_in, "completion_tokens": tot_out,
               "seconds": round(tot_time, 2),
               "latency_s": {"mean": round(statistics.mean(lat), 3) if lat else None,
                             "median": round(statistics.median(lat), 3) if lat else None,
                             "p95": round(sorted(lat)[int(0.95 * (len(lat) - 1))], 3) if lat else None,
                             "max": round(max(lat), 3) if lat else None},
               "list_price_usd_per_1m": [pin, pout],
               "cost_usd_list_price": round(cost, 6),
               "cost_per_message_usd": round(cost / n, 6) if n else None,
               "cap_usd": cap, "aborted_at_cap": aborted,
               "evidence_compliance": comp,
               "reject_reasons": reject_reasons,
               "live_store_totals": store.totals(),
               "live_store_questions": len(store.data["questions"]),
               "score": score}
    out = ROOT / "benchmark"
    (out / f"{prefix}-events.json").write_text(json.dumps(events, indent=1))
    (out / f"{prefix}-raw.json").write_text(json.dumps(raw, indent=1))
    (out / f"{prefix}-summary.json").write_text(json.dumps(summary, indent=1))
    if score:
        (out / f"{prefix}-score.json").write_text(json.dumps(score, indent=1))
    print(json.dumps({k: summary[k] for k in
          ("fixture", "messages", "events", "seconds", "latency_s",
           "cost_usd_list_price", "evidence_compliance", "reject_reasons")}, indent=1))
    if score:
        print(json.dumps({k: score[k] for k in
              ("core_accuracy", "all_field_accuracy", "duplicate_people",
               "extra_deals", "queued_questions", "rejected_events",
               "claim_gate_pass", "legacy_replay_events", "totals", "misses")}, indent=1))
    return 1 if aborted else 0

if __name__ == "__main__":
    raise SystemExit(main())
