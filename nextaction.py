#!/usr/bin/env python3
"""NextAction deterministic engine. Python stdlib only.

The model extracts events from messy language; this engine owns identity
merge, stage rules, dates, overdue logic, and pipeline totals. Every fact
carries its source message id. Uncertain facts become one question, never
a guess. Nothing here sends anything.
"""
import argparse, csv, io, json, os, re, sys, tempfile
from datetime import date

STAGES = ["discovery", "qualified", "proposal", "negotiation", "won", "lost"]
TERMINAL = {"won", "lost"}
OPEN_STAGES = STAGES[:4]


def norm(s):
    return re.sub(r"[^a-z0-9 ]", "", (s or "").lower()).strip()


def parse_date(s):
    if s is None:
        return None
    return date.fromisoformat(s)  # raises ValueError on bad input


class Store:
    def __init__(self, path=None):
        self.path = path
        self.data = {"people": [], "deals": [], "questions": [], "seq": 0}
        if path and os.path.exists(path):
            with open(path) as f:
                self.data = json.load(f)

    def save(self):
        if not self.path:
            return
        d = os.path.dirname(os.path.abspath(self.path))
        fd, tmp = tempfile.mkstemp(dir=d, suffix=".tmp")
        with os.fdopen(fd, "w") as f:
            json.dump(self.data, f, indent=1)
        os.replace(tmp, self.path)

    def _id(self, prefix):
        self.data["seq"] += 1
        return f"{prefix}{self.data['seq']:03d}"

    # --- identity -------------------------------------------------------
    def find_person(self, name=None, email=None, company=None):
        """Return (person, ambiguous). Exact email wins, then exact
        normalized name or alias. A bare first name matching several
        people is ambiguous, never guessed."""
        people = self.data["people"]
        if email:
            for p in people:
                if p.get("email") and p["email"].lower() == email.lower():
                    return p, False
        if name:
            n = norm(name)
            exact = [p for p in people
                     if norm(p["name"]) == n or n in [norm(a) for a in p["aliases"]]]
            if len(exact) == 1:
                return exact[0], False
            if len(exact) > 1:
                return None, True
            toks = n.split()
            first = toks[0] if toks else ""
            if len(toks) == 2 and len(toks[1]) == 1:
                # "Maya C." / "Nina P." / "Sam O.": first name + surname initial.
                cands = [p for p in people
                         if norm(p["name"]).split()[:1] == [first]
                         and len(norm(p["name"]).split()) > 1
                         and norm(p["name"]).split()[1].startswith(toks[1])]
                if company:
                    same = [p for p in cands if norm(p.get("company")) == norm(company)]
                    cands = same or cands
                if len(cands) == 1:
                    return cands[0], False
                if len(cands) > 1:
                    return None, True
            cands = [p for p in people if norm(p["name"]).split()[:1] == [first]]
            if company:
                cands = [p for p in cands if norm(p.get("company")) == norm(company)] or cands
            if len(cands) == 1 and len(n.split()) == 1:
                return cands[0], False
            if len(cands) > 1 and len(n.split()) == 1:
                return None, True
        return None, False

    def upsert_person(self, name, email=None, company=None, source=None,
                      aliases=None):
        p, ambiguous = self.find_person(name, email, company)
        if ambiguous:
            return None, True
        if p is None and aliases:
            # A confirmed alias ("Jon" for Jonah Park) merges into the
            # person already known by that alias. Unconfirmed near-names
            # still stay separate; extraction or the owner supplies this.
            for alias in aliases:
                p, ambiguous = self.find_person(alias, None, company)
                if p is not None or ambiguous:
                    break
            if ambiguous:
                return None, True
        if p is None:
            p = {"id": self._id("p"), "name": name, "aliases": [],
                 "email": email, "company": company, "sources": []}
            self.data["people"].append(p)
        else:
            if name and norm(name) != norm(p["name"]) and name not in p["aliases"]:
                # A fuller name replaces a shorter canonical name.
                if len(norm(name)) > len(norm(p["name"])):
                    p["aliases"].append(p["name"])
                    p["name"] = name
                else:
                    p["aliases"].append(name)
            if email and not p.get("email"):
                p["email"] = email
            if company and not p.get("company"):
                p["company"] = company
        for alias in aliases or []:
            if alias and norm(alias) != norm(p["name"]) \
                    and alias not in p["aliases"]:
                p["aliases"].append(alias)
        if source and source not in p["sources"]:
            p["sources"].append(source)
        return p, False

    # --- events ---------------------------------------------------------
    def apply_event(self, ev):
        """Apply one extracted event. Required: source_msg_id, person.
        Optional: email, company, aliases (confirmed alternate names),
        deal_title, amount, stage, next_action,
        due_date, lost_reason, correction (bool), confidence (0-1),
        uncertain_fields (list). Returns a result dict; uncertain or
        rule-breaking parts are queued as questions, not applied."""
        src = ev.get("source_msg_id")
        if not src:
            return {"ok": False, "error": "missing source_msg_id: every fact needs a source"}
        if not ev.get("person"):
            return {"ok": False, "error": "missing person"}
        # Only fields actually present can be uncertain. An absent field
        # listed as uncertain, or a cosmetic one like deal_title, must not
        # queue a question for the owner.
        uncertain = [f for f in (ev.get("uncertain_fields") or [])
                     if f in ev and f != "deal_title"]
        # Piece 5: low confidence queues a question only when the event
        # carries a storable field the owner would need to confirm. A
        # low-confidence no-op (identity/title only, e.g. chatter) stores
        # nothing uncertain, so there is nothing to ask about.
        storable = [f for f in ("amount", "stage", "next_action", "due_date",
                                "lost_reason") if ev.get(f) is not None]
        if (ev.get("confidence") is not None and ev["confidence"] < 0.7
                and (storable or uncertain)):
            uncertain = sorted(set(uncertain) | {"low_confidence"})
        person, ambiguous = self.upsert_person(
            ev["person"], ev.get("email"), ev.get("company"), src,
            aliases=ev.get("aliases"))
        if ambiguous:
            q = {"question": f"Which {ev['person']} is this about?",
                 "source_msg_id": src, "event": ev}
            self.data["questions"].append(q)
            return {"ok": False, "queued_question": q["question"]}

        deal = None
        for d in self.data["deals"]:
            if d["person_id"] == person["id"] and (
                    not ev.get("deal_title") or norm(d["title"]) == norm(ev["deal_title"])):
                deal = d
                break
        if deal is None and ev.get("deal_title"):
            # First message often has no title, a later one names the deal.
            # Adopt the title into the person's single untitled deal instead
            # of splitting one deal into two.
            mine = [d for d in self.data["deals"] if d["person_id"] == person["id"]]
            if len(mine) == 1 and norm(mine[0]["title"]) == norm("Untitled deal"):
                deal = mine[0]
                deal["title"] = ev["deal_title"]
        if deal is None:
            deal = {"id": self._id("d"), "person_id": person["id"],
                    "title": ev.get("deal_title") or "Untitled deal",
                    "stage": "discovery", "amount": None, "amount_history": [],
                    "next_action": None, "due_date": None, "lost_reason": None,
                    "facts": []}
            self.data["deals"].append(deal)

        applied, queued, confirmed = [], [], set()
        def fact(field, value):
            deal["facts"].append({"field": field, "value": value, "source_msg_id": src})
            applied.append(field)

        if "amount" in uncertain:
            queued.append("amount")
        elif ev.get("amount") is not None:
            amt = float(ev["amount"])
            if amt < 0:
                queued.append("amount_negative")
            elif deal["amount"] != amt:
                confirmed.add("amount")
                deal["amount"] = amt
                deal["amount_history"].append({"amount": amt, "source_msg_id": src})
                fact("amount", amt)
            else:
                confirmed.add("amount")

        if "stage" in uncertain:
            queued.append("stage")
        elif ev.get("stage"):
            stage = ev["stage"].lower()
            if stage not in STAGES:
                queued.append("stage_unknown")
            elif deal["stage"] in TERMINAL and stage != deal["stage"] and not ev.get("correction"):
                queued.append("stage_reopen_terminal")
            elif (stage not in TERMINAL and deal["stage"] not in TERMINAL
                  and STAGES.index(stage) < STAGES.index(deal["stage"])
                  and not ev.get("correction")):
                # Piece 5: a backward stage mention without a correction
                # (activity chatter like "reviewing") never moves the stored
                # stage, so it needs no owner question; record it as a
                # mention. Terminal reopen still queues below/above.
                queued.append("stage_backward")
                fact("stage_mention", stage)
            elif stage != deal["stage"]:
                confirmed.add("stage")
                deal["stage"] = stage
                fact("stage", stage)
                if stage == "lost":
                    deal["next_action"] = None
                    deal["due_date"] = None
            else:
                confirmed.add("stage")

        if ev.get("lost_reason") and deal["stage"] == "lost":
            deal["lost_reason"] = ev["lost_reason"]
            fact("lost_reason", ev["lost_reason"])

        if "next_action" in uncertain:
            queued.append("next_action")
        elif ev.get("next_action") and deal["stage"] != "lost":
            # An undated later mention (a customer question, a payment note)
            # must not erase a dated commitment. Only a dated event or an
            # explicit correction replaces a dated next action.
            if (deal["next_action"] and deal["due_date"]
                    and not ev.get("due_date") and not ev.get("correction")):
                fact("next_action_mention", ev["next_action"])
            else:
                confirmed.add("next_action")
                deal["next_action"] = ev["next_action"]
                fact("next_action", ev["next_action"])

        if "due_date" in uncertain:
            queued.append("due_date")
        elif ev.get("due_date") and deal["stage"] != "lost":
            try:
                due = parse_date(ev["due_date"]).isoformat()
            except (ValueError, TypeError):
                queued.append("due_date_invalid")
            else:
                confirmed.add("due_date")
                deal["due_date"] = due
                fact("due_date", due)

        if "low_confidence" in uncertain:
            queued.append("low_confidence")
        # Piece 5: a later certain event resolves an earlier open question
        # for the same person. Fields this event confirmed are removed from
        # open questions; a question left with no fields (or only the
        # low_confidence marker) is dropped instead of asking the owner
        # about something already answered by a later message.
        if confirmed:
            kept = []
            for q in self.data["questions"]:
                if q.get("person_id") == person["id"] and q.get("fields"):
                    q["fields"] = [f for f in q["fields"] if f not in confirmed]
                    if not q["fields"] or q["fields"] == ["low_confidence"]:
                        continue
                kept.append(q)
            self.data["questions"] = kept
        question_fields = sorted(set(queued) - {"stage_backward"})
        if question_fields:
            q = {"question": f"Uncertain about {', '.join(question_fields)} "
                             f"for {person['name']}: confirm before I store it?",
                 "source_msg_id": src, "fields": question_fields,
                 "person_id": person["id"], "deal_id": deal["id"]}
            self.data["questions"].append(q)
        self.save()
        return {"ok": True, "person_id": person["id"], "deal_id": deal["id"],
                "applied": applied, "queued": sorted(set(queued))}

    # --- views ----------------------------------------------------------
    def person(self, pid):
        return next(p for p in self.data["people"] if p["id"] == pid)

    def totals(self):
        t = {"open_pipeline": 0.0, "won": 0.0, "lost": 0.0, "open_deals": 0}
        for d in self.data["deals"]:
            amt = d["amount"] or 0.0
            if d["stage"] in OPEN_STAGES:
                t["open_pipeline"] += amt
                t["open_deals"] += 1
            elif d["stage"] == "won":
                t["won"] += amt
            else:
                t["lost"] += amt
        return t

    def queue(self, today):
        """Ranked follow-ups: overdue first (most days, then amount),
        then due today, then upcoming by date. Terminal deals excluded."""
        today = parse_date(today) if isinstance(today, str) else today
        rows = []
        for d in self.data["deals"]:
            if d["stage"] in TERMINAL or not d["due_date"]:
                continue
            due = parse_date(d["due_date"])
            rows.append({"deal_id": d["id"], "person": self.person(d["person_id"])["name"],
                         "company": self.person(d["person_id"]).get("company"),
                         "title": d["title"], "stage": d["stage"], "amount": d["amount"],
                         "next_action": d["next_action"], "due_date": d["due_date"],
                         "days_overdue": (today - due).days})
        rows.sort(key=lambda r: (0 if r["days_overdue"] > 0 else 1 if r["days_overdue"] == 0 else 2,
                                 -r["days_overdue"] if r["days_overdue"] > 0 else 0,
                                 -(r["amount"] or 0), r["due_date"]))
        return rows

    def export_csv(self):
        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow(["person", "company", "title", "stage", "amount",
                    "next_action", "due_date", "sources"])
        for d in self.data["deals"]:
            p = self.person(d["person_id"])
            w.writerow([p["name"], p.get("company") or "", d["title"], d["stage"],
                        d["amount"] if d["amount"] is not None else "",
                        d["next_action"] or "", d["due_date"] or "",
                        ";".join(sorted({f["source_msg_id"] for f in d["facts"]}))])
        return buf.getvalue()

    def export_markdown(self, today):
        t = self.totals()
        lines = [f"# Pipeline {today}", "",
                 f"Open: ${t['open_pipeline']:,.0f} across {t['open_deals']} deals. "
                 f"Won: ${t['won']:,.0f}. Lost: ${t['lost']:,.0f}.", "",
                 "| Person | Company | Stage | Amount | Next action | Due |",
                 "|---|---|---|---|---|---|"]
        for r in self.queue(today):
            flag = f" ({r['days_overdue']}d overdue)" if r["days_overdue"] > 0 else ""
            lines.append(f"| {r['person']} | {r['company'] or ''} | {r['stage']} | "
                         f"${(r['amount'] or 0):,.0f} | {r['next_action'] or ''} | "
                         f"{r['due_date']}{flag} |")
        if self.data["questions"]:
            lines += ["", "## Needs your answer"] + \
                     [f"- {q['question']} (source {q['source_msg_id']})"
                      for q in self.data["questions"]]
        return "\n".join(lines) + "\n"


def main(argv=None):
    ap = argparse.ArgumentParser(prog="nextaction")
    ap.add_argument("--store", default="nextaction-store.json")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("apply", help="apply one event JSON from stdin")
    q = sub.add_parser("queue"); q.add_argument("--today", default=date.today().isoformat())
    sub.add_parser("totals")
    e = sub.add_parser("export"); e.add_argument("--format", choices=["csv", "md"], default="md")
    e.add_argument("--today", default=date.today().isoformat())
    a = ap.parse_args(argv)
    store = Store(a.store)
    if a.cmd == "apply":
        print(json.dumps(store.apply_event(json.load(sys.stdin))))
    elif a.cmd == "queue":
        print(json.dumps(store.queue(a.today), indent=1))
    elif a.cmd == "totals":
        print(json.dumps(store.totals()))
    elif a.cmd == "export":
        sys.stdout.write(store.export_csv() if a.format == "csv"
                         else store.export_markdown(a.today))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
