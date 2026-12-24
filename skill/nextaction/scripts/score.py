#!/usr/bin/env python3
"""Score extracted events against fixture ground truth.

Applies events to a fresh in-memory engine store, then compares the final
state with expected.json. Metrics, each over all expected deals so missing
deals count against the score:

- entity: person (canonical name or a listed alias) and company both match
- stage / date / amount: exact match (null due date must stay null)
- next_action: normalized token overlap (Jaccard) >= 0.5, null matches null.
  This is a deterministic stand-in for semantic judging; a human or judge
  model pass can replace it, and the threshold is printed with results.
- duplicate merges: aliases from expected.json that resolve to the same
  stored person as the canonical name; duplicate_people counts unmatched
  stored people who still look like an expected person (same name, alias,
  or name fragment), i.e. a split identity. A stored person with no deal
  and no expected match is an extra_contact, not a duplicate: a deal-less
  lead is a legitimate CRM state, and deals-only ground truth cannot
  call it a copy of anybody. Expected deal-less contacts may be listed
  under "contacts" in expected.json and then match like deals do.
- false alarms: queued questions + rejected events + unmatched extra deals
- claim gate: core and amount accuracy >= 0.9, zero duplicate people,
  zero extra deals, AND open/won/lost totals exactly equal to ground
  truth (tolerance 0). Per-deal accuracy alone can pass while a whole
  lost total vanishes (unseen2: core 95%, amount 90%, lost $0 against
  $6,500 expected, gate passed before this check existed).
  extra_contacts is published in every result, not gated: a deal-less
  lead is a legitimate state deals-only ground truth cannot judge.
- sourced-fact rate: stored facts carrying a source_msg_id / all facts

Feeding expected events back in must score 100 percent. That checks the
scorer, not any model. No model accuracy is claimed by this script.

Evidence honesty: published benchmark events were extracted before
the evidence gate existed and carry no evidence/source_text. Those
replay through the engine's internal legacy_replay path and are
counted in the result; a legacy rescore measures extraction and
engine state handling, and does not prove current forwarded intake
passes the gate. Events that do carry evidence go through the gate.
"""
import argparse, importlib.util, json, os, sys

HERE = os.path.dirname(os.path.abspath(__file__))


def _load_engine():
    # Explicit path load: scripts/nextaction.py is a full engine copy
    # (not a thin wrapper), and a plain `import nextaction` from this
    # folder could pick up a stray module instead of the bundled one.
    # Bundled engine only: never the cwd or an env-supplied path, so a
    # stray nextaction.py cannot be executed by pointing the scorer at it.
    for cand in (os.path.join(HERE, "..", "nextaction.py"),
                 os.path.join(HERE, "..", "..", "..", "nextaction.py")):
        if cand and os.path.isfile(cand):
            spec = importlib.util.spec_from_file_location(
                "nextaction_engine", os.path.abspath(cand))
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            return mod
    sys.exit("nextaction engine not found beside the skill")


_engine = _load_engine()
Store, norm = _engine.Store, _engine.norm


def expected_events(expected):
    """Perfect-input events built from ground truth, for scorer sanity."""
    events = []
    for d in expected["deals"]:
        for i, amt in enumerate(d.get("amount_history") or [d["amount"]]):
            ev = {"source_msg_id": f"exp-{d['deal_id']}-{i}",
                  "person": d["person"], "company": d["company"],
                  "deal_title": d["title"], "amount": amt}
            if i == 0 and d.get("aliases"):
                # Confirmed aliases, as extraction or one owner answer
                # would supply; unconfirmed near-names stay separate.
                ev["aliases"] = d["aliases"]
            events.append(ev)
        # Alias events exercise duplicate merging.
        for alias in d.get("aliases") or []:
            events.append({"source_msg_id": f"exp-{d['deal_id']}-alias",
                           "person": alias, "company": d["company"],
                           "deal_title": d["title"]})
        final = {"source_msg_id": f"exp-{d['deal_id']}-final",
                 "person": d["person"], "company": d["company"],
                 "deal_title": d["title"], "stage": d["stage"]}
        if d["stage"] not in ("won", "lost"):
            # A correction-claimed terminal stage queues for the
            # owner by design; perfect extraction of a won/lost
            # message carries no correction flag.
            final["correction"] = True
        if d.get("next_action"):
            final["next_action"] = d["next_action"]
        if d.get("due_date"):
            final["due_date"] = d["due_date"]
        if d.get("lost_reason"):
            final["lost_reason"] = d["lost_reason"]
        events.append(final)
    for ev in events:
        # Perfect extraction carries quoted evidence like real
        # intake; without it the current gate rightly rejects
        # amount/date/terminal claims and the sanity check lies.
        bits = [ev["person"]]
        if ev.get("amount") is not None:
            bits.append(f"amount ${ev['amount']:,}")
        if ev.get("stage"):
            bits.append("signed contract" if ev["stage"] == "won"
                        else f"stage {ev['stage']}")
        if ev.get("next_action"):
            bits.append(ev["next_action"])
        if ev.get("due_date"):
            bits.append(f"due {ev['due_date']}")
        if ev.get("lost_reason"):
            bits.append(ev["lost_reason"])
        text = ". ".join(bits) + "."
        ev["evidence"] = text
        ev["source_text"] = text
    return events


def _tokens(s):
    return set(norm(s).split())


NEGATIONS = {"not", "no", "never", "cancel", "cancelled", "dont", "stop"}


def _next_action_match(got, want):
    if want is None:
        return got is None
    if not got:
        return False
    a, b = _tokens(got), _tokens(want)
    if bool(a & NEGATIONS) != bool(b & NEGATIONS):
        return False  # "Do not send the quote" is not "Send the quote"
    return len(a & b) / max(1, len(a | b)) >= 0.5


def _needs_evidence(ev):
    # Mirror the engine's claim list: amount, terminal stage, paid,
    # roles, and any ISO date claim. A pre-gate published event
    # carrying only a due date is legacy replay, not a rejection.
    if not isinstance(ev, dict):
        return False
    if (ev.get("amount") is not None
            or ev.get("stage") in ("won", "lost")
            or ev.get("payment_status") == "paid"
            or ev.get("champion") or ev.get("economic_buyer")):
        return True
    return any(isinstance(ev.get(f), str)
               and len(ev[f].strip()) == 10
               and ev[f].strip()[4] == "-" and ev[f].strip()[7] == "-"
               for f in ("due_date", "close_date",
                         "invoice_due_date"))


def score(events, expected):
    store = Store()
    rejected = 0
    legacy_replay_events = 0
    for ev in events:
        legacy = _needs_evidence(ev) and not (
            ev.get("evidence") and ev.get("source_text"))
        if legacy:
            legacy_replay_events += 1
        if not store.apply_event(ev, legacy_replay=legacy).get("ok"):
            rejected += 1
    people = {p["id"]: p for p in store.data["people"]}
    deals = store.data["deals"]

    def names_of(person):
        return {norm(person["name"])} | {norm(a) for a in person["aliases"]}

    hits = {"entity": 0, "stage": 0, "next_action": 0, "date": 0, "amount": 0}
    matched_deal_ids, matched_person_ids, misses = set(), set(), []
    alias_total = alias_merged = 0
    for want in expected["deals"]:
        want_names = {norm(want["person"])} | {norm(a) for a in want.get("aliases") or []}
        deal = next((d for d in deals
                     if d["id"] not in matched_deal_ids
                     and names_of(people[d["person_id"]]) & want_names
                     and norm(people[d["person_id"]].get("company")) == norm(want["company"])),
                    None)
        if deal is None:
            misses.append(f"{want['deal_id']} {want['person']}: no matching deal")
            alias_total += len(want.get("aliases") or [])
            continue
        matched_deal_ids.add(deal["id"])
        person = people[deal["person_id"]]
        matched_person_ids.add(person["id"])
        hits["entity"] += 1
        for key, ok in [
                ("stage", deal["stage"] == want["stage"]),
                ("next_action", _next_action_match(deal["next_action"], want.get("next_action"))),
                ("date", deal["due_date"] == want.get("due_date")),
                ("amount", deal["amount"] == want["amount"])]:
            hits[key] += bool(ok)
            if not ok:
                misses.append(f"{want['deal_id']} {want['person']}: {key} "
                              f"got {deal.get(key if key != 'date' else 'due_date')!r} "
                              f"want {want.get(key if key != 'date' else 'due_date')!r}")
        for alias in want.get("aliases") or []:
            alias_total += 1
            alias_merged += norm(alias) in names_of(person)

    # Expected deal-less contacts, when ground truth lists them.
    for want in expected.get("contacts") or []:
        want_names = {norm(want["person"])} | \
            {norm(a) for a in want.get("aliases") or []}
        person = next((q for q in people.values()
                       if q["id"] not in matched_person_ids
                       and names_of(q) & want_names
                       and norm(q.get("company")) ==
                       norm(want.get("company"))), None)
        if person is not None:
            matched_person_ids.add(person["id"])

    n = len(expected["deals"])
    facts = [f for d in deals for f in d["facts"]]
    extra_deals = len(deals) - len(matched_deal_ids)
    questions = len(store.data["questions"])
    deal_person_ids = {d["person_id"] for d in deals}
    expected_names = set()
    for want in list(expected["deals"]) + \
            list(expected.get("contacts") or []):
        expected_names.add(norm(want["person"]))
        expected_names |= {norm(a) for a in want.get("aliases") or []}
    expected_fragments = {tok for name in expected_names
                          for tok in name.split() if len(tok) > 1}

    def looks_like_expected(person):
        names = names_of(person)
        if names & expected_names:
            return True
        # A fragment of an expected name ("Maya", "Chen") stored as
        # its own person is a split identity, deal or no deal.
        return any(len(name.split()) == 1 and name in expected_fragments
                   for name in names)

    unmatched = [q for q in people.values()
                 if q["id"] not in matched_person_ids]
    duplicate_people = sum(1 for q in unmatched
                           if looks_like_expected(q))
    extra_contacts = sum(1 for q in unmatched
                         if q["id"] not in deal_person_ids
                         and not looks_like_expected(q))
    extra_people_with_deals = sum(
        1 for q in unmatched if q["id"] in deal_person_ids
        and not looks_like_expected(q))
    totals = store.totals()
    expected_totals = {
        "open_pipeline": sum(d["amount"] or 0 for d in expected["deals"]
                             if d["stage"] not in ("won", "lost")),
        "won": sum(d["amount"] or 0 for d in expected["deals"]
                   if d["stage"] == "won"),
        "lost": sum(d["amount"] or 0 for d in expected["deals"]
                    if d["stage"] == "lost"),
    }
    totals_delta = {
        k: (None if totals.get(k) is None
            else round(totals[k] - expected_totals[k], 2))
        for k in expected_totals}
    totals_exact = all(v == 0 for v in totals_delta.values())
    result = {
        "expected_deals": n, "events": len(events),
        **{f"{k}_accuracy": round(v / n, 4) for k, v in hits.items()},
        "core_accuracy": round(sum(hits[k] for k in
                                   ("entity", "stage", "next_action", "date")) / (4 * n), 4),
        # Headline gate (Droid H1 + unseen2 hole): core alone can hit
        # 1.0 with every amount missing, and per-deal accuracy can pass
        # while a whole lost total vanishes, so the claim gate also
        # requires amount accuracy, zero duplicate people / extra
        # deals, and open/won/lost totals exact (tolerance 0).
        "all_field_accuracy": round(sum(hits.values()) / (5 * n), 4),
        "alias_merge_rate": round(alias_merged / alias_total, 4) if alias_total else 1.0,
        "aliases_merged": f"{alias_merged}/{alias_total}",
        "duplicate_people": duplicate_people,
        "extra_contacts": extra_contacts,
        "extra_people_with_deals": extra_people_with_deals,
        "extra_deals": extra_deals,
        "queued_questions": questions,
        "rejected_events": rejected,
        "false_alarms": questions + rejected + extra_deals,
        "claim_gate_pass": bool(
            sum(hits[k] for k in ("entity", "stage", "next_action", "date")) / (4 * n) >= 0.9
            and hits["amount"] / n >= 0.9
            and duplicate_people == 0
            and extra_deals == 0
            and totals_exact),
        "expected_totals": expected_totals,
        "totals_exact": totals_exact,
        "totals_delta": totals_delta,
        "sourced_fact_rate": round(
            sum(1 for f in facts if f.get("source_msg_id")) / len(facts), 4) if facts else 0.0,
        "facts": len(facts),
        "totals": totals,
        "legacy_replay_events": legacy_replay_events,
        "evidence_gate_note": (
            f"{legacy_replay_events} event(s) predated the evidence "
            "gate and replayed without it; this score does not "
            "prove current forwarded intake passes the gate"
            if legacy_replay_events else
            "every amount/won/role claim carried evidence and "
            "passed the gate"),
        "misses": misses,
    }
    return result


def main(argv=None):
    ap = argparse.ArgumentParser(prog="score")
    ap.add_argument("events", nargs="?", help="JSON list of events, or {events: [...]}")
    ap.add_argument("--expected", default=os.path.join(
        HERE, "..", "..", "..", "fixture", "expected.json"))
    ap.add_argument("--perfect", action="store_true",
                    help="score ground-truth events (scorer sanity, not a model)")
    a = ap.parse_args(argv)
    with open(a.expected) as f:
        expected = _engine._json_load(f)
    if a.perfect:
        events = expected_events(expected)
    else:
        with open(a.events) as f:
            data = _engine._json_load(f)
        events = data["events"] if isinstance(data, dict) else data
    print(json.dumps(score(events, expected), indent=1,
                     allow_nan=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
