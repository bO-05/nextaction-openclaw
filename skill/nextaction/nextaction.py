#!/usr/bin/env python3
"""NextAction deterministic engine. Python stdlib only.

The model extracts events from messy language; this engine owns identity
merge, stage rules, dates, overdue logic, and pipeline totals. Every fact
carries its source message id. Uncertain facts become one question, never
a guess. Nothing here sends anything.

Hardened 2026-12-20 after the bounded Droid review (see BUILD-LOG.md):
uncertain identity and low-confidence events are held, not stored; the
ambiguous-person question is saved before returning; names normalize with
Unicode intact; concurrent applies take a file lock and reload under it;
inputs are type-checked before any mutation; exact duplicate events are
idempotent.
"""
import argparse, base64, copy, csv, hashlib, io, json, math, os, re, sys, tempfile, zlib
import unicodedata
from datetime import date, datetime

try:
    import fcntl
except ImportError:  # non-POSIX fallback: locking becomes a no-op
    fcntl = None

STAGES = ["discovery", "qualified", "proposal", "negotiation", "won", "lost"]
TERMINAL = {"won", "lost"}
OPEN_STAGES = STAGES[:4]
EVENT_KEYS = {"source_msg_id", "person", "email", "company", "aliases",
              "deal_title", "amount", "stage", "next_action", "due_date",
              "lost_reason", "correction", "confidence", "uncertain_fields",
              "currency"}
UNCERTAIN_KEYS = EVENT_KEYS - {"source_msg_id", "correction", "confidence",
                               "uncertain_fields"}
# Validation-queue names resolve when their base field is later confirmed.
# Owner-facing wording for queued fields. Internal codes such as
# amount_negative must never reach the person being asked the question.
FIELD_PHRASES = {
    "amount": "the amount", "amount_negative": "the amount (it came "
    "through as a negative number)", "amount_invalid": "the amount "
    "(it did not read as a number)", "due_date": "the due date",
    "due_date_invalid": "the due date (it did not read as a date)",
    "stage": "the stage", "stage_unknown": "the stage (the word used "
    "is not one of the pipeline stages)",
    "stage_reopen_terminal": "reopening a closed deal",
    "next_action": "the next action", "company": "the company",
    "email": "the email address", "aliases": "the alternate name",
    "person": "who this is about", "lost_reason": "the reason it was lost",
    "lost_reason_without_lost": "the lost reason (the deal is not "
    "marked lost)", "currency": "the currency",
    "currency_invalid": "the currency code",
    "currency_conflict": "the currency (it differs from the currency "
    "already on the deal)", "alias_conflict": "the alternate name (it "
    "already belongs to another contact)",
    "terminal_deal_change": "changing a deal that is already won or lost",
    "low_confidence": "the update as a whole (the extraction was not "
    "confident)", "person_full_name": "the full name",
    "deal_title": "which deal this is about",
}


def _field_phrases(fields):
    return ", ".join(FIELD_PHRASES.get(f, f.replace("_", " "))
                     for f in fields)


FIELD_BASE = {"amount_negative": "amount", "amount_invalid": "amount",
              "due_date_invalid": "due_date", "stage_unknown": "stage",
              "stage_reopen_terminal": "stage",
              "currency_invalid": "currency",
              "currency_conflict": "currency",
              "lost_reason_without_lost": "lost_reason",
              "terminal_deal_change": "stage"}


def norm(s):
    """Unicode-aware normalization: accents fold (Jose == José), non-Latin
    scripts keep their letters (distinct Chinese names stay distinct)."""
    if not isinstance(s, str):
        return ""
    folded = unicodedata.normalize("NFKD", s).casefold()
    kept = "".join(c for c in folded
                   if not unicodedata.combining(c)
                   and (c.isalnum() or c.isspace()))
    return " ".join(kept.split())


def parse_date(s):
    """Strict YYYY-MM-DD only; basic/week ISO forms are rejected."""
    if s is None:
        return None
    if isinstance(s, datetime):
        return s.date()
    if isinstance(s, date):
        return s
    if not isinstance(s, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", s):
        raise ValueError(f"date {s!r} is not in YYYY-MM-DD form, "
                         f"for example 2026-12-21")
    return date.fromisoformat(s)


def _clean_str(v):
    return v.strip() if isinstance(v, str) and v.strip() else None


def _esc_md(v):
    """Escape untrusted text for Markdown list/table contexts: links,
    images, HTML, emphasis, and code spans in a forwarded name or next
    action must render as text, never as markup."""
    s = str(v or "").replace("\\", "\\\\")
    for ch in "`*_[]<>|":
        s = s.replace(ch, "\\" + ch)
    return s.replace("\r", " ").replace("\n", " ")


def _has_cjk(s):
    """Han, kana, and Hangul names are complete in one token; the
    short-form surname heuristic must not fire on them."""
    return any("\u3400" <= c <= "\u9fff" or "\u3040" <= c <= "\u30ff"
               or "\uac00" <= c <= "\ud7a3" for c in (s or ""))


def validate_event(ev):
    """Type-check before any mutation. Returns (cleaned, error)."""
    if not isinstance(ev, dict):
        return None, "that update was not readable as one event; nothing was stored"
    unknown = sorted(set(ev) - EVENT_KEYS)
    if unknown:
        return None, (f"the update carried field(s) this engine does "
                      f"not know: {', '.join(unknown)}. Nothing was stored")
    out = {}
    src = _clean_str(ev.get("source_msg_id"))
    if not src:
        return None, "the update had no source message id, so nothing was stored; every fact needs its source"
    out["source_msg_id"] = src
    person = _clean_str(ev.get("person"))
    if not person or not norm(person):
        return None, "the update did not say who it is about, so nothing was stored"
    out["person"] = person
    for key in ("company", "deal_title", "next_action", "lost_reason"):
        if ev.get(key) is not None:
            v = _clean_str(ev[key])
            if v is None:
                return None, f"{key} must be a non-empty string"
            out[key] = v
    if ev.get("email") is not None:
        email = _clean_str(ev["email"])
        if email is None or "@" not in email or any(c.isspace() for c in email):
            return None, "email must be a string containing @"
        out["email"] = email.lower()
    if ev.get("aliases") is not None:
        if not isinstance(ev["aliases"], list) or \
                any(_clean_str(a) is None for a in ev["aliases"]):
            return None, "aliases must be a list of non-empty strings"
        out["aliases"] = [_clean_str(a) for a in ev["aliases"]]
    if ev.get("uncertain_fields") is not None:
        uf = ev["uncertain_fields"]
        if not isinstance(uf, list) or any(not isinstance(f, str) for f in uf):
            return None, "uncertain_fields must be a list of field names"
        bad = sorted(set(uf) - UNCERTAIN_KEYS)
        if bad:
            return None, f"uncertain_fields names unknown field(s): {', '.join(bad)}"
        out["uncertain_fields"] = list(dict.fromkeys(uf))
    if ev.get("confidence") is not None:
        c = ev["confidence"]
        if isinstance(c, bool) or not isinstance(c, (int, float)) \
                or not math.isfinite(c) or not 0 <= c <= 1:
            return None, "confidence must be a number between 0 and 1"
        out["confidence"] = float(c)
    if ev.get("correction") is not None:
        if not isinstance(ev["correction"], bool):
            return None, "correction must be a boolean"
        out["correction"] = ev["correction"]
    if ev.get("stage") is not None:
        if not isinstance(ev["stage"], str):
            out["stage"] = ev["stage"]  # queued as stage_unknown, not a crash
        elif ev["stage"].strip():
            out["stage"] = ev["stage"].strip().lower()
    if ev.get("due_date") is not None:
        out["due_date"] = ev["due_date"]  # validated in apply, queued if bad
    if ev.get("amount") is not None:
        out["amount"] = ev["amount"]  # parsed in apply, queued if bad
    if ev.get("currency") is not None:
        cur = _clean_str(ev["currency"])
        out["currency"] = cur.upper() if cur else ev["currency"]
    return out, None


def _event_hash(ev):
    return hashlib.sha256(json.dumps(
        ev, sort_keys=True, ensure_ascii=False, default=str).encode()).hexdigest()


class Store:
    def __init__(self, path=None):
        # Resolve symlinks so save() replaces the real file, not the link.
        self.path = os.path.realpath(path) if path else None
        self.data = {"people": [], "deals": [], "questions": [], "seq": 0,
                     "seq_p": 0, "seq_d": 0,
                     "applied_events": [], "undo_stack": []}
        self._existed = bool(self.path and os.path.exists(self.path))
        if self._existed:
            self._load()

    def _load(self):
        try:
            with open(self.path) as f:
                data = json.load(f)
        except json.JSONDecodeError:
            raise ValueError(
                "the store file is not readable JSON, so nothing was "
                "changed; restore it from a backup or move it aside to "
                "start a fresh store")
        if not isinstance(data, dict):
            raise ValueError("store file is not a JSON object")
        for key, default in (("people", []), ("deals", []),
                             ("questions", []), ("seq", 0),
                             ("applied_events", []), ("undo_stack", [])):
            data.setdefault(key, default)
        # Separate person/deal id sequences. Legacy stores carry one
        # shared "seq"; migrate each counter to at least that value so
        # no previously issued id (even a deleted record's) is reused,
        # and at least the highest surviving suffix of its prefix.
        # Existing ids never change.
        legacy = data["seq"] if isinstance(data["seq"], int) else 0
        for counter, prefix, rows in (("seq_p", "p", data["people"]),
                                      ("seq_d", "d", data["deals"])):
            highest = legacy
            for row in rows if isinstance(rows, list) else []:
                rid = row.get("id") if isinstance(row, dict) else None
                if isinstance(rid, str) and rid.startswith(prefix) \
                        and rid[1:].isdigit():
                    highest = max(highest, int(rid[1:]))
            current = data.get(counter)
            data[counter] = max(highest, current) \
                if isinstance(current, int) else highest
        self.data = data

    def save(self):
        if not self.path:
            return
        d = os.path.dirname(os.path.abspath(self.path))
        os.makedirs(d, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=d, suffix=".tmp")
        try:
            with os.fdopen(fd, "w") as f:
                json.dump(self.data, f, indent=1, ensure_ascii=False)
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp, self.path)
            self._existed = True
        except BaseException:
            if os.path.exists(tmp):
                os.unlink(tmp)
            raise
        try:  # durability of the rename itself, best effort
            dfd = os.open(d, os.O_RDONLY)
            try:
                os.fsync(dfd)
            finally:
                os.close(dfd)
        except OSError:
            pass

    def _locked(self, fn):
        """Run fn under an exclusive file lock, reloading the store first
        so concurrent CLI applies cannot silently overwrite each other."""
        if not self.path or fcntl is None:
            return fn()
        parent = os.path.dirname(os.path.abspath(self.path))
        os.makedirs(parent, exist_ok=True)
        # Lock the parent directory, not a sidecar file: flock on the
        # directory fd serializes writers the same way and leaves no
        # stray .lock file beside the store after normal use. Stores
        # sharing a directory serialize against each other too, which
        # costs a little contention and nothing in correctness.
        lock_fd = os.open(parent, os.O_RDONLY)
        try:
            fcntl.flock(lock_fd, fcntl.LOCK_EX)
            try:
                # Remove a legacy sidecar left by older versions. Safe
                # under the directory lock: current code never locks it.
                try:
                    os.unlink(self.path + ".lock")
                except OSError:
                    pass
                if os.path.exists(self.path):
                    self._load()
                    self._existed = True
                elif self._existed:
                    # The store file was deleted outside the engine.
                    # Refuse to resurrect it from in-memory state; a
                    # deliberate reset starts from a fresh process.
                    raise ValueError(
                        "store file was deleted outside the engine; "
                        "refusing to resurrect it")
                return fn()
            finally:
                fcntl.flock(lock_fd, fcntl.LOCK_UN)
        finally:
            os.close(lock_fd)

    def _id(self, prefix):
        # One sequence per prefix: first person p001, first deal d001.
        counter = "seq_" + prefix
        self.data[counter] = self.data.get(counter, 0) + 1
        # Keep legacy "seq" at the high-water mark so an older engine
        # reading this store still issues ids past every existing one.
        self.data["seq"] = max(self.data.get("seq", 0),
                               self.data[counter])
        return f"{prefix}{self.data[counter]:03d}"

    # --- identity -------------------------------------------------------
    def find_person(self, name=None, email=None, company=None):
        """Return (person, ambiguous). Exact email wins unless it points at
        a differently-named person at a different company (shared inbox).
        Exact name/alias wins unless the company conflicts. A bare first
        name matching several people, or matching only people at other
        companies, is ambiguous, never guessed."""
        people = self.data["people"]
        if email:
            hits = [p for p in people
                    if isinstance(p.get("email"), str)
                    and p["email"].strip().lower() == email.strip().lower()]
            if len(hits) > 1:
                return None, True
            if hits:
                p = hits[0]
                names = {norm(p["name"])} | {norm(a) for a in p["aliases"]}
                if name and norm(name) not in names and company \
                        and p.get("company") \
                        and norm(p["company"]) != norm(company):
                    return None, True  # shared inbox joining two people
                return p, False
        if name and norm(name):
            n = norm(name)

            def company_ok(p):
                return not company or not p.get("company") \
                    or norm(p["company"]) == norm(company)

            exact = [p for p in people if n and (
                norm(p["name"]) == n
                or n in [norm(a) for a in p["aliases"] if norm(a)])]
            if exact:
                ok = [p for p in exact if company_ok(p)]
                if len(ok) == 1:
                    return ok[0], False
                return None, True  # several, or company conflicts with all
            toks = n.split()
            first = toks[0]
            if len(toks) == 2 and len(toks[1]) == 1 and toks[1].isalpha():
                cands = [p for p in people
                         if norm(p["name"]).split()[:1] == [first]
                         and len(norm(p["name"]).split()) > 1
                         and norm(p["name"]).split()[1].startswith(toks[1])]
            elif len(toks) == 1:
                cands = [p for p in people
                         if norm(p["name"]).split()[:1] == [first]]
            else:
                cands = []
            if cands:
                ok = [p for p in cands if company_ok(p)]
                if len(ok) == 1:
                    return ok[0], False
                return None, True
        return None, False

    def _resolve_person(self, name, email=None, company=None, aliases=None,
                        confirmed=False):
        """Read-only identity resolution. Returns (person, ambiguous,
        surname_merge). Surname merge is the owner-confirmed full-name
        answer to a first-contact surname question: it merges only into
        a short-form record with an open person_full_name question (or a
        matching company), never across a conflicting email, and never
        when several short-form records could fit."""
        p, ambiguous = self.find_person(name, email, company)
        if ambiguous:
            return None, True, False
        if p is not None:
            if email and p.get("email") \
                    and p["email"].strip().lower() != email.strip().lower() \
                    and not (confirmed and norm(name) == norm(p["name"])):
                # Same name or alias, different email: two customers
                # until the owner says otherwise. Queue, never drop the
                # incoming email into the existing record. An owner
                # correction naming the exact stored person may update
                # the email; that path is handled in upsert_person.
                return None, True, False
            return p, False, False
        if confirmed and name and len(norm(name).split()) > 1:
            first = norm(name).split()[0]
            open_q = {q.get("person_id") for q in self.data["questions"]
                      if q.get("fields") == ["person_full_name"]}
            def company_ok(q):
                return not company or not q.get("company") \
                    or norm(q["company"]) == norm(company)
            short = [q for q in self.data["people"]
                     if len(norm(q["name"]).split()) == 1 and company_ok(q)]
            # Exact first-token completion (David -> David Van Der Berg),
            # else a nickname answer (Jon -> Jonah Park, Bob -> Robert
            # Smith) only where an open surname question names the record.
            cands = [q for q in short if norm(q["name"]) == first
                     and (q["id"] in open_q or (company and q.get("company")
                          and norm(q["company"]) == norm(company)))]
            if not cands:
                cands = [q for q in short if q["id"] in open_q
                         and company and q.get("company")
                         and norm(q["company"]) == norm(company)]
            if len(cands) == 1:
                cand = cands[0]
                if email and cand.get("email") \
                        and cand["email"].strip().lower() != email.strip().lower():
                    return None, True, False  # conflicting email queues
                return cand, False, True
            if len(cands) > 1:
                return None, True, False
        if aliases:
            for alias in aliases:
                p, ambiguous = self.find_person(alias, None, company)
                if ambiguous:
                    return None, True, False
                if p is not None:
                    if email and p.get("email") \
                            and p["email"].strip().lower() != email.strip().lower():
                        return None, True, False
                    return p, False, False
        return None, False, False

    def upsert_person(self, name, email=None, company=None, source=None,
                      aliases=None, confirmed=False):
        """Returns (person, ambiguous, alias_conflicts, identity_facts)."""
        facts = []
        p, ambiguous, surname_merge = self._resolve_person(
            name, email, company, aliases, confirmed)
        if ambiguous:
            return None, True, [], facts
        if p is None:
            p = {"id": self._id("p"), "name": name, "aliases": [],
                 "email": email, "company": company, "sources": []}
            self.data["people"].append(p)
            facts.append(("person", name))
            if company:
                facts.append(("company", company))
            if email:
                facts.append(("email", email))
        else:
            if name and norm(name) != norm(p["name"]) and name not in p["aliases"]:
                old, new = norm(p["name"]).split(), norm(name).split()
                alias_names_old = any(norm(a) == norm(p["name"])
                                      for a in (aliases or []))
                # Promote a plausibly fuller form of the same name
                # ("Maya C." -> "Maya Chen", "David" -> "David Van Der
                # Berg"), a confirmed surname answer ("Jon" -> "Jonah
                # Park"), or a full name whose event confirms the old
                # short form as its alias. Never a noisy longer string.
                fuller = surname_merge or alias_names_old or (
                    "(" not in name and (
                        (len(old) == 1 and len(new) > 1 and old[0] == new[0])
                        or (len(new) <= len(old) + 1 and (
                            set(old) <= set(new)
                            or (len(old) == len(new) and old[0] == new[0]
                                and len(old[-1]) == 1
                                and new[-1].startswith(old[-1]))))))
                if fuller and len(norm(name)) > len(norm(p["name"])):
                    if p["name"] not in p["aliases"]:
                        p["aliases"].append(p["name"])
                    p["name"] = name
                    facts.append(("person", name))
                else:
                    p["aliases"].append(name)
                    facts.append(("alias", name))
            if email and not p.get("email"):
                p["email"] = email
                facts.append(("email", email))
            elif email and confirmed and norm(name) == norm(p["name"]) \
                    and p["email"].strip().lower() != email.strip().lower():
                p["email"] = email  # owner-confirmed email change
                facts.append(("email", email))
            if company and not p.get("company"):
                p["company"] = company
                facts.append(("company", company))
        conflicts = []
        for alias in aliases or []:
            if not alias or norm(alias) == norm(p["name"]) \
                    or alias in p["aliases"]:
                continue
            other, amb = self.find_person(alias)
            if amb or (other is not None and other["id"] != p["id"]):
                conflicts.append(alias)  # never poison another person's name
                continue
            p["aliases"].append(alias)
            facts.append(("alias", alias))
        if source and source not in p["sources"]:
            p["sources"].append(source)
        return p, False, conflicts, facts

    # --- events ---------------------------------------------------------
    # --- undo -----------------------------------------------------------
    UNDO_LIMIT = 20
    UNDO_BYTE_LIMIT = 1_000_000  # serialized undo stack ceiling

    def _snapshot(self, label, today=None):
        """Keep the pre-change state so one wrong forward is reversible.
        Snapshots exclude the undo stack itself, so undo cannot resurrect
        the entry it just consumed. Each snapshot is zlib-compressed
        JSON, and the stack is bounded by depth and by serialized bytes,
        so a 500-deal store does not balloon to megabytes of snapshots;
        at large store sizes the oldest entries drop first and undo
        depth shrinks instead of the file growing."""
        stack = self.data.setdefault("undo_stack", [])
        raw = json.dumps({k: v for k, v in self.data.items()
                          if k != "undo_stack"},
                         ensure_ascii=False).encode()
        stack.append({"label": label,
                      "on": (today or date.today()).isoformat(),
                      "data_z": base64.b64encode(
                          zlib.compress(raw, 6)).decode()})
        del stack[:-self.UNDO_LIMIT]
        while len(stack) > 1 and len(json.dumps(stack).encode()) \
                > self.UNDO_BYTE_LIMIT:
            stack.pop(0)

    def undo(self):
        return self._locked(self._undo)

    def _undo(self):
        stack = self.data.get("undo_stack") or []
        if not stack:
            return {"ok": False, "error": "nothing to undo; no change is waiting to be reversed"}
        entry = stack.pop()
        if "data_z" in entry:
            self.data = json.loads(zlib.decompress(
                base64.b64decode(entry["data_z"])))
        else:  # pre-compression store files
            self.data = copy.deepcopy(entry["data"])
        self.data["undo_stack"] = stack
        self.save()
        return {"ok": True, "undone": entry["label"], "on": entry["on"],
                "undo_depth": len(stack)}

    def apply_event(self, ev, today=None):
        return self._locked(lambda: self._apply_event(ev, today))

    def _queue_question(self, question, src, fields=None, person_id=None,
                        deal_id=None, event=None):
        for q in self.data["questions"]:
            if q.get("source_msg_id") == src and q.get("fields") == fields \
                    and q.get("deal_id") == deal_id \
                    and q.get("person_id") == person_id:
                return q  # deduplicated
        q = {"question": question, "source_msg_id": src}
        if fields:
            q["fields"] = fields
        if person_id:
            q["person_id"] = person_id
        if deal_id:
            q["deal_id"] = deal_id
        if event is not None:
            q["event"] = event
        self.data["questions"].append(q)
        return q

    def _apply_event(self, ev, today=None):
        """Apply one extracted event. Required: source_msg_id, person.
        Optional: email, company, aliases (confirmed alternate names),
        deal_title, amount, stage, next_action, due_date, lost_reason,
        correction (bool), confidence (0-1), uncertain_fields (list),
        currency. Uncertain identity fields and low-confidence events are
        held behind a question with their payload, never stored as fact."""
        ev, error = validate_event(ev)
        if error:
            return {"ok": False, "error": error}
        src = ev["source_msg_id"]
        digest = _event_hash(ev)
        if digest in self.data["applied_events"]:
            return {"ok": True, "duplicate": True, "applied": [], "queued": []}
        today = parse_date(today) if today else date.today()
        self._snapshot(f"apply {src} ({ev['person']})", today)
        # The event hash is recorded only once the event is held behind
        # a question or actually applied. A failed ambiguous apply must
        # stay retryable: recording it here would silently swallow the
        # owner's retry after they resolve the ambiguity.

        uncertain = [f for f in (ev.get("uncertain_fields") or [])
                     if f in ev and f != "deal_title"]
        storable = [f for f in ("amount", "stage", "next_action", "due_date",
                                "lost_reason") if ev.get(f) is not None]
        low_conf = ev.get("confidence") is not None and ev["confidence"] < 0.7 \
            and bool(storable or uncertain)
        if "person" in uncertain or low_conf:
            fields = sorted(set(uncertain) | set(storable)
                            | ({"low_confidence"} if low_conf else set()))
            q = self._queue_question(
                f"I am not sure about {_field_phrases(fields)} for "
                f"{ev['person']}, so I have not stored it. Can you "
                f"confirm?", src, fields=fields, event=ev)
            self.data["applied_events"].append(digest)
            self.save()
            return {"ok": True, "held": True, "applied": [],
                    "queued": fields, "queued_question": q["question"]}

        # Uncertain identity details are neither used for matching nor stored.
        email = None if "email" in uncertain else ev.get("email")
        company = None if "company" in uncertain else ev.get("company")
        aliases = None if "aliases" in uncertain else ev.get("aliases")

        # Validate deal ambiguity against the read-only resolution
        # first: a failed deal_ambiguous apply must not mutate the
        # person's identity (alias, company, email, sources) unsourced.
        resolved, res_ambiguous, _ = self._resolve_person(
            ev["person"], email, company, aliases,
            confirmed=bool(ev.get("correction")))
        if resolved is not None and not res_ambiguous \
                and not ev.get("deal_title"):
            mine_pre = [d for d in self.data["deals"]
                        if d["person_id"] == resolved["id"]]
            if len(mine_pre) > 1:
                q = self._queue_question(
                    f"Which deal for {resolved['name']} is this about: "
                    + ", ".join(d["title"] for d in mine_pre) + "?",
                    src, fields=["deal_title"],
                    person_id=resolved["id"], event=ev)
                self.save()
                return {"ok": False, "queued_question": q["question"],
                        "queued": ["deal_ambiguous"]}
        known_ids = {q["id"] for q in self.data["people"]}
        person, ambiguous, conflicts, id_facts = self.upsert_person(
            ev["person"], email, company, src, aliases=aliases,
            confirmed=bool(ev.get("correction")))
        is_new_person = person is not None and person["id"] not in known_ids
        if ambiguous:
            q = self._queue_question(
                f"Which {ev['person']} is this about? More than one "
                f"contact matches that name, so nothing was stored yet.",
                                     src, event=ev)
            self.save()  # the question must survive CLI exit
            return {"ok": False, "queued_question": q["question"],
                    "queued": ["person_ambiguous"]}

        mine = [d for d in self.data["deals"] if d["person_id"] == person["id"]]
        deal = None
        if ev.get("deal_title"):
            deal = next((d for d in mine
                         if norm(d["title"]) == norm(ev["deal_title"])), None)
            if deal is None and len(mine) == 1 \
                    and norm(mine[0]["title"]) == norm("Untitled deal"):
                deal = mine[0]
                deal["title"] = ev["deal_title"]
                id_facts.append(("deal_title", ev["deal_title"]))
        elif len(mine) == 1:
            deal = mine[0]
        elif len(mine) > 1:
            q = self._queue_question(
                f"Which deal for {person['name']} is this about: "
                + ", ".join(d["title"] for d in mine) + "?",
                src, fields=["deal_title"], person_id=person["id"], event=ev)
            self.save()
            return {"ok": False, "queued_question": q["question"],
                    "queued": ["deal_ambiguous"]}
        if deal is None:
            deal = {"id": self._id("d"), "person_id": person["id"],
                    "title": ev.get("deal_title") or "Untitled deal",
                    "stage": "discovery", "amount": None, "amount_history": [],
                    "next_action": None, "due_date": None, "lost_reason": None,
                    "currency": "USD", "facts": []}
            self.data["deals"].append(deal)
            id_facts.append(("deal_title", deal["title"]))
            id_facts.append(("stage", "discovery"))
        deal.setdefault("currency", "USD")
        # last_touched is stamped at the end, only when a valid fact or
        # mention actually applied: an event whose fields are all
        # invalid or queued must not reset the stale clock.

        applied, queued, confirmed = [], [], {"person"}
        if company and norm(person.get("company")) == norm(company):
            confirmed.add("company")
        if email and person.get("email") == email:
            confirmed.add("email")
        for f in ("company", "email", "aliases"):
            if f in uncertain:
                # An uncertain repeat of an already-stored certain value
                # needs no question; anything else is held, not stored.
                known = (f == "company" and person.get("company")
                         and norm(person["company"]) == norm(ev.get("company"))) or \
                        (f == "email" and person.get("email") == ev.get("email")) or \
                        (f == "aliases" and ev.get("aliases") and all(
                            a in person["aliases"] for a in ev["aliases"]))
                if known:
                    confirmed.add(f)
                else:
                    queued.append(f)
        if conflicts:
            queued.append("alias_conflict")

        def fact(field, value):
            entry = {"field": field, "value": value, "source_msg_id": src}
            if entry not in deal["facts"]:
                deal["facts"].append(entry)
            if field not in applied:
                applied.append(field)

        for field, value in id_facts:
            fact(field, value)

        was_terminal = deal["stage"] in TERMINAL
        transitioned_to_lost = False
        stage_in = ev.get("stage") if isinstance(ev.get("stage"), str) else None
        reopen_blocked = was_terminal and stage_in in STAGES \
            and stage_in != deal["stage"] and not ev.get("correction") \
            and "stage" not in uncertain
        if reopen_blocked:
            # A rule-breaking event applies nothing at all.
            queued.append("stage_reopen_terminal")
            self._finish_question(src, queued, person, deal, confirmed)
            self.data["applied_events"].append(digest)
            self.save()
            return {"ok": True, "person_id": person["id"],
                    "deal_id": deal["id"], "applied": applied,
                    "queued": sorted(set(queued))}
        # Terminal deals are frozen against stale forwards: amount, next
        # action, and due date change only with correction, or in the same
        # event that moves the deal into a terminal stage.
        frozen = was_terminal and not ev.get("correction")

        if "currency" in uncertain:
            queued.append("currency")
        elif ev.get("currency") is not None:
            cur = ev["currency"]
            if not isinstance(cur, str) or not re.fullmatch(r"[A-Z]{3}", cur):
                queued.append("currency_invalid")
            elif cur != deal["currency"] and deal["amount"] is not None \
                    and not ev.get("correction"):
                queued.append("currency_conflict")
            else:
                if cur != deal["currency"]:
                    deal["currency"] = cur
                    fact("currency", cur)
                confirmed.add("currency")

        if "amount" in uncertain:
            queued.append("amount")
        elif ev.get("amount") is not None:
            amt = None
            if not isinstance(ev["amount"], bool):
                try:
                    amt = float(ev["amount"])
                except (TypeError, ValueError):
                    amt = None
            if amt is None or not math.isfinite(amt):
                queued.append("amount_invalid")
            elif amt < 0:
                queued.append("amount_negative")
            elif frozen and deal["amount"] is not None and deal["amount"] != amt:
                queued.append("terminal_deal_change")
            elif deal["amount"] != amt:
                confirmed.add("amount")
                deal["amount"] = amt
                deal["amount_history"].append({"amount": amt, "source_msg_id": src})
                fact("amount", amt)
            else:
                confirmed.add("amount")

        if "stage" in uncertain:
            queued.append("stage")
        elif ev.get("stage") is not None:
            stage = stage_in
            if stage not in STAGES:
                queued.append("stage_unknown")
            elif (stage not in TERMINAL and deal["stage"] not in TERMINAL
                  and STAGES.index(stage) < STAGES.index(deal["stage"])
                  and not ev.get("correction")):
                # Backward mention (activity chatter) never moves the
                # stored stage and needs no owner question.
                queued.append("stage_backward")
                fact("stage_mention", stage)
            elif stage != deal["stage"]:
                confirmed.add("stage")
                deal["stage"] = stage
                fact("stage", stage)
                if stage == "lost":
                    transitioned_to_lost = True
                    deal["next_action"] = None
                    deal["due_date"] = None
                elif deal.get("lost_reason"):
                    deal["lost_reason"] = None
            else:
                confirmed.add("stage")

        if ev.get("lost_reason"):
            if "lost_reason" in uncertain:
                queued.append("lost_reason")
            elif deal["stage"] == "lost":
                confirmed.add("lost_reason")
                if deal["lost_reason"] != ev["lost_reason"]:
                    deal["lost_reason"] = ev["lost_reason"]
                    fact("lost_reason", ev["lost_reason"])
            else:
                queued.append("lost_reason_without_lost")

        if "next_action" in uncertain:
            queued.append("next_action")
        elif ev.get("next_action") and deal["stage"] == "lost":
            if not transitioned_to_lost:
                queued.append("terminal_deal_change")
        elif ev.get("next_action"):
            if frozen and deal["next_action"] and deal["next_action"] != ev["next_action"]:
                queued.append("terminal_deal_change")
            elif (deal["next_action"] and deal["due_date"]
                  and not ev.get("due_date") and not ev.get("correction")):
                # An undated later mention must not erase a dated commitment.
                fact("next_action_mention", ev["next_action"])
            else:
                confirmed.add("next_action")
                if deal["next_action"] != ev["next_action"]:
                    deal["next_action"] = ev["next_action"]
                    fact("next_action", ev["next_action"])

        if "due_date" in uncertain:
            queued.append("due_date")
        elif ev.get("due_date") and deal["stage"] == "lost":
            if not transitioned_to_lost:
                queued.append("terminal_deal_change")
        elif ev.get("due_date"):
            try:
                due = parse_date(ev["due_date"]).isoformat()
            except (ValueError, TypeError):
                queued.append("due_date_invalid")
            else:
                if frozen and deal["due_date"] and deal["due_date"] != due:
                    queued.append("terminal_deal_change")
                else:
                    confirmed.add("due_date")
                    if deal["due_date"] != due:
                        deal["due_date"] = due
                        fact("due_date", due)

        if applied or is_new_person or (not storable and not queued):
            person["last_touched"] = today.isoformat()
            deal["last_touched"] = today.isoformat()
        self._resolve_questions(src, person, deal, confirmed)
        surname_q = self._surname_question(src, person, deal, is_new_person)
        if surname_q:
            queued.append("person_full_name")
            # One question per event: fold any other queued fields into
            # the surname question instead of stacking a second one.
            others = sorted(set(queued) - {"person_full_name",
                                            "stage_backward"})
            if others:
                for q in self.data["questions"]:
                    if q.get("person_id") == person["id"] and \
                            q.get("fields") == ["person_full_name"]:
                        q["fields"] = sorted(others + ["person_full_name"])
                        q["question"] += (f" I am also not sure about "
                                          f"{_field_phrases(others)}, so "
                                          f"that part is not stored yet. "
                                          f"Can you confirm?")
                        surname_q = q["question"]
                        break
        else:
            self._finish_question(src, queued, person, deal, confirmed)
        self.data["applied_events"].append(digest)
        self.save()
        result = {"ok": True, "person_id": person["id"],
                  "deal_id": deal["id"], "applied": applied,
                  "queued": sorted(set(queued))}
        if surname_q:
            result["queued_question"] = surname_q
        return result

    def _surname_question(self, src, person, deal, is_new_person):
        """Short-form-only contact (single-token name, no email) with an
        open deal: queue one full-name question without blocking
        storage, so a later full-name message merges instead of
        splitting into a second contact. Asked once per person, even
        when the first deal was terminal and an open deal arrives
        later. Never asked for CJK names, which are complete in one
        token. Cleared once the record carries a full name or an
        email. Returns the question text when queued."""
        if len(norm(person["name"]).split()) > 1 or person.get("email") \
                or _has_cjk(person["name"]):
            kept = []
            for q in self.data["questions"]:
                if q.get("person_id") == person["id"] \
                        and "person_full_name" in (q.get("fields") or []):
                    q["fields"] = [f for f in q["fields"]
                                   if f != "person_full_name"]
                    if not q["fields"]:
                        continue  # surname answered; other fields stay
                kept.append(q)
            self.data["questions"] = kept
            return None
        if deal["stage"] in TERMINAL or person.get("surname_asked"):
            return None
        if any(q.get("person_id") == person["id"]
               and "person_full_name" in (q.get("fields") or [])
               for q in self.data["questions"]):
            person["surname_asked"] = True
            return None
        person["surname_asked"] = True
        q = self._queue_question(
            f"What is {person['name']}'s full name? A surname stops a "
            f"later message splitting {person['name']} into two contacts.",
            src, fields=["person_full_name"], person_id=person["id"],
            deal_id=deal["id"])
        return q["question"]

    def _resolve_questions(self, src, person, deal, confirmed):
        """A later certain event resolves open questions for the SAME deal
        (never another deal of the same person). Held/ambiguous questions
        clear when the owner re-applies the same source message confirmed.
        low_confidence clears only once every held field is confirmed."""
        if not confirmed:
            return
        kept = []
        for q in self.data["questions"]:
            if q.get("event") is not None and q.get("source_msg_id") == src \
                    and q.get("deal_id") is None:
                continue  # owner answered by re-applying this message
            if q.get("deal_id") == deal["id"] and q.get("fields"):
                remaining = [f for f in q["fields"]
                             if FIELD_BASE.get(f, f) not in confirmed]
                if not remaining:
                    continue
                if remaining == ["low_confidence"] and confirmed:
                    continue
                q["fields"] = remaining
            kept.append(q)
        self.data["questions"] = kept

    def _finish_question(self, src, queued, person, deal, confirmed):
        fields = sorted(set(queued) - {"stage_backward"})
        if fields:
            self._queue_question(
                f"I am not sure about {_field_phrases(fields)} for "
                f"{person['name']}, so that part is not stored yet. "
                f"Can you confirm?", src, fields=fields,
                person_id=person["id"], deal_id=deal["id"])

    def delete(self, person_id=None, deal_id=None):
        return self._locked(lambda: self._delete(person_id, deal_id))

    def _delete(self, person_id=None, deal_id=None):
        if deal_id:
            if not any(d["id"] == deal_id for d in self.data["deals"]):
                return {"ok": False, "error": f"no deal with id {deal_id} in this store; nothing was deleted"}
            self._snapshot(f"delete deal {deal_id}")
            before = len(self.data["deals"])
            self.data["deals"] = [d for d in self.data["deals"]
                                  if d["id"] != deal_id]
            self.data["questions"] = [q for q in self.data["questions"]
                                      if q.get("deal_id") != deal_id]
            if len(self.data["deals"]) == before:
                return {"ok": False, "error": f"no deal with id {deal_id} in this store; nothing was deleted"}
        elif person_id:
            if not any(p["id"] == person_id for p in self.data["people"]):
                return {"ok": False, "error": f"no person with id {person_id} in this store; nothing was deleted"}
            self._snapshot(f"delete person {person_id}")
            deal_ids = {d["id"] for d in self.data["deals"]
                        if d["person_id"] == person_id}
            self.data["people"] = [p for p in self.data["people"]
                                   if p["id"] != person_id]
            self.data["deals"] = [d for d in self.data["deals"]
                                  if d["person_id"] != person_id]
            self.data["questions"] = [
                q for q in self.data["questions"]
                if q.get("person_id") != person_id
                and q.get("deal_id") not in deal_ids]
        else:
            return {"ok": False, "error": "say what to delete: --person-id or --deal-id"}
        self.save()
        return {"ok": True, "deleted": deal_id or person_id}

    # --- views ----------------------------------------------------------
    def person(self, pid):
        return next(p for p in self.data["people"] if p["id"] == pid)

    def totals(self):
        t = {"open_pipeline": 0.0, "won": 0.0, "lost": 0.0, "open_deals": 0,
             "by_currency": {}}
        for d in self.data["deals"]:
            amt = d["amount"] or 0.0
            bucket = t["by_currency"].setdefault(
                d.get("currency", "USD"),
                {"open_pipeline": 0.0, "won": 0.0, "lost": 0.0})
            if d["stage"] in OPEN_STAGES:
                t["open_pipeline"] += amt
                bucket["open_pipeline"] += amt
                t["open_deals"] += 1
            elif d["stage"] == "won":
                t["won"] += amt
                bucket["won"] += amt
            else:
                t["lost"] += amt
                bucket["lost"] += amt
        return t

    def totals_markdown(self):
        t = self.totals()
        if len(t["by_currency"]) > 1:
            lines = [f"Open ({cur}): {b['open_pipeline']:,.0f}. "
                     f"Won: {b['won']:,.0f}. Lost: {b['lost']:,.0f}."
                     for cur, b in sorted(t["by_currency"].items())]
            lines.append(f"Open deals: {t['open_deals']}.")
            return "\n".join(lines) + "\n"
        cur = next(iter(t["by_currency"]), "USD")
        sym = "$" if cur == "USD" else cur + " "
        return (f"Open: {sym}{t['open_pipeline']:,.0f} across "
                f"{t['open_deals']} deal"
                + ("" if t['open_deals'] == 1 else "s")
                + f". Won: {sym}{t['won']:,.0f}. "
                f"Lost: {sym}{t['lost']:,.0f}.\n")

    def queue(self, today):
        """Ranked follow-ups: overdue first (most days, then amount),
        then due today, then upcoming by date. Terminal deals excluded."""
        today = parse_date(today)
        rows = []
        for d in self.data["deals"]:
            if d["stage"] in TERMINAL or not d["due_date"]:
                continue
            due = parse_date(d["due_date"])
            rows.append({"deal_id": d["id"], "person": self.person(d["person_id"])["name"],
                         "company": self.person(d["person_id"]).get("company"),
                         "title": d["title"], "stage": d["stage"], "amount": d["amount"],
                         "currency": d.get("currency", "USD"),
                         "next_action": d["next_action"], "due_date": d["due_date"],
                         "days_overdue": (today - due).days})
        rows.sort(key=lambda r: (0 if r["days_overdue"] > 0 else 1 if r["days_overdue"] == 0 else 2,
                                 -r["days_overdue"] if r["days_overdue"] > 0 else 0,
                                 -(r["amount"] or 0), r["due_date"]))
        return rows

    def unscheduled(self):
        """Open deals with no due date: visible, never silently dropped."""
        return [{"deal_id": d["id"], "person": self.person(d["person_id"])["name"],
                 "company": self.person(d["person_id"]).get("company"),
                 "title": d["title"], "stage": d["stage"], "amount": d["amount"],
                 "currency": d.get("currency", "USD"),
                 "next_action": d["next_action"]}
                for d in self.data["deals"]
                if d["stage"] not in TERMINAL and not d["due_date"]]


    def _deal_row(self, d, today=None):
        person = self.person(d["person_id"])
        row = {"deal_id": d["id"], "person": person["name"],
               "person_id": person["id"], "company": person.get("company"),
               "title": d["title"], "stage": d["stage"],
               "amount": d["amount"], "currency": d.get("currency", "USD"),
               "next_action": d["next_action"], "due_date": d["due_date"],
               "last_touched": d.get("last_touched")}
        if today is not None and d["due_date"]:
            row["days_overdue"] = (today - parse_date(d["due_date"])).days
        if today is not None:
            lt = d.get("last_touched")
            row["days_since_touch"] = (today - parse_date(lt)).days if lt else None
        return row

    def digest(self, today, stale_days=14):
        """One-screen morning view: overdue, due today, stale open deals
        (no touch in stale_days, excluding ones already listed above),
        unscheduled open deals, questions waiting, and totals. Stale is
        the section a queue alone misses: nothing is due, so nothing
        surfaces, and the deal quietly dies."""
        if isinstance(stale_days, bool) or not isinstance(stale_days, int) \
                or stale_days < 0:
            raise ValueError("stale_days must be an integer >= 0")
        today = parse_date(today)
        rows = self.queue(today)
        overdue = [r for r in rows if r["days_overdue"] > 0]
        due_today = [r for r in rows if r["days_overdue"] == 0]
        # Due within the next week: a deal due tomorrow must be visible
        # in the morning view, not hidden behind "nothing needs you".
        due_soon = [r for r in rows if -7 <= r["days_overdue"] < 0]
        listed = {r["deal_id"] for r in overdue + due_today}
        stale = []
        for d in self.data["deals"]:
            if d["stage"] in TERMINAL or d["id"] in listed:
                continue
            row = self._deal_row(d, today)
            if row["days_since_touch"] is None \
                    or row["days_since_touch"] >= stale_days:
                stale.append(row)
        stale.sort(key=lambda r: (-(r["amount"] or 0), r["person"]))
        # Sections partition the open deals: a stale unscheduled deal
        # appears under Stale only, never double-listed.
        # Stale wins over due-soon: untouched for weeks needs the owner
        # even if a date is coming up.
        due_soon = [r for r in due_soon
                    if r["deal_id"] not in {x["deal_id"] for x in stale}]
        shown = listed | {r["deal_id"] for r in stale} \
            | {r["deal_id"] for r in due_soon}
        unscheduled = [r for r in self.unscheduled()
                       if r["deal_id"] not in shown]
        return {"date": today.isoformat(), "stale_days": stale_days,
                "overdue": overdue, "due_today": due_today,
                "due_soon": due_soon,
                "stale": stale, "unscheduled": unscheduled,
                "questions": self.data["questions"],
                "totals": self.totals()}

    def digest_markdown(self, today, stale_days=14):
        """Phone-first morning view. Leads with what needs the owner,
        collapses empty sections into one clear line, never prints a
        made-up $0 for an unset amount, and keeps each deal to two
        short lines so it reads in a chat bubble."""
        esc = _esc_md
        def money(r):
            if r["amount"] is None:
                return "amount not set"
            return f"{r['currency']} {r['amount']:,.0f}"
        def short_date(iso):
            d = parse_date(iso)
            return d.strftime("%d %b") if d else iso
        d = self.digest(today, stale_days)
        t = d["totals"]
        need = (len(d["overdue"]) + len(d["due_today"])
                + len(d["stale"]) + len(d["unscheduled"]))
        lines = [f"# Morning digest, {short_date(d['date'])}", ""]
        if need or d["questions"]:
            bits = []
            if d["overdue"]:
                bits.append(f"{len(d['overdue'])} overdue")
            if d["due_today"]:
                bits.append(f"{len(d['due_today'])} due today")
            if d["stale"]:
                bits.append(f"{len(d['stale'])} stale")
            if d["unscheduled"]:
                bits.append(f"{len(d['unscheduled'])} with no due date")
            if d["questions"]:
                bits.append(f"{len(d['questions'])} question"
                            + ("s" if len(d["questions"]) != 1 else "")
                            + " waiting")
            lines.append("Needs you: " + ", ".join(bits) + ".")
        else:
            lines.append("Nothing needs you today.")
        if len(t["by_currency"]) > 1:
            for cur, b in sorted(t["by_currency"].items()):
                lines.append(f"Open ({cur}): {b['open_pipeline']:,.0f}. "
                             f"Won: {b['won']:,.0f}. Lost: {b['lost']:,.0f}.")
            lines.append(f"Open deals: {t['open_deals']}.")
        else:
            cur = next(iter(t["by_currency"]), "USD")
            sym = "$" if cur == "USD" else cur + " "
            lines.append(f"Open: {sym}{t['open_pipeline']:,.0f} across "
                         f"{t['open_deals']} deal"
                         + ("" if t['open_deals'] == 1 else "s")
                         + f". Won: "
                         f"{sym}{t['won']:,.0f}. Lost: {sym}{t['lost']:,.0f}.")
        clear = []
        def section(title, rows, note, clear_label=None):
            if not rows:
                clear.append(clear_label or title.lower())
                return
            lines.extend(["", f"## {title} ({len(rows)})"])
            for r in rows:
                lines.append(
                    f"- **{esc(r['person'])}**"
                    + (f" ({esc(r['company'])})" if r.get("company") else "")
                    + f" — {esc(r['next_action']) or 'no next action set'}"
                    + note(r))
                lines.append(f"  {money(r)} · {r['stage'].title()}"
                             + (f" · {esc(r['title'])}"
                                if r.get("title") and
                                r["title"] != "Untitled deal" else ""))
        section("Overdue", d["overdue"],
                lambda r: f" (was due {short_date(r['due_date'])}, "
                          f"{r['days_overdue']}d late)")
        section("Due today", d["due_today"], lambda r: "")
        section("Due in the next 7 days", d.get("due_soon", []),
                lambda r: f" (due {short_date(r['due_date'])})",
                clear_label="due in the next 7 days")
        section(f"Stale, no touch in {stale_days}+ days", d["stale"],
                lambda r: " (never touched on record)"
                if r["days_since_touch"] is None
                else f" (last touch {r['days_since_touch']}d ago)")
        section("No due date", d["unscheduled"], lambda r: "",
                clear_label="unscheduled deals")
        if d["questions"]:
            lines.extend(["", f"## Questions waiting ({len(d['questions'])})"])
            for q in d["questions"]:
                lines.append(f"- {esc(q['question'])}")
        else:
            clear.append("questions waiting")
        if clear:
            lines.extend(["", "Clear: " + ", ".join(clear) + "."])
        return "\n".join(lines) + "\n"

    def queue_markdown(self, today):
        """Ranked follow-ups as chat-readable text, same order as
        queue(): overdue first, then due today, then upcoming."""
        esc = _esc_md
        rows = self.queue(today)
        lines = [f"# Follow-up queue, {parse_date(today).strftime('%d %b')}",
                 ""]
        if not rows:
            lines.append("No dated follow-ups. Forward a message with a "
                         "promise and it will rank here.")
        for i, r in enumerate(rows, 1):
            late = r["days_overdue"]
            when = (f"{late}d overdue" if late > 0 else
                    "due today" if late == 0 else
                    f"due {parse_date(r['due_date']).strftime('%d %b')}")
            amt = ("amount not set" if r["amount"] is None else
                   f"{r['currency']} {r['amount']:,.0f}")
            lines.append(
                f"{i}. **{esc(r['person'])}**"
                + (f" ({esc(r['company'])})" if r.get("company") else "")
                + f" — {esc(r['next_action']) or 'no next action set'}"
                + f" ({when})")
            lines.append(f"   {amt} · {r['stage'].title()}")
        unsched = self.unscheduled()
        if unsched:
            lines.extend(["", f"No due date ({len(unsched)}): "
                          + ", ".join(esc(r["person"]) for r in unsched)
                          + "."])
        return "\n".join(lines) + "\n"

    def search_markdown(self, query):
        esc = _esc_md
        results = self.search(query)
        if not results:
            return (f"No contact matches '{query}'. Try part of a name, "
                    f"a company, or a deal word. Nothing was changed.\n")
        lines = []
        for r in results:
            lines.append(f"**{esc(r['person'])}**"
                         + (f" ({esc(r['company'])})" if r.get("company")
                            else "")
                         + (f" · also {', '.join(esc(a) for a in r['aliases'])}"
                            if r["aliases"] else ""))
            for deal in r["deals"]:
                amt = ("amount not set" if deal["amount"] is None else
                       f"{deal['currency']} {deal['amount']:,.0f}")
                lines.append(
                    f"- {esc(deal['title'])} · {deal['stage'].title()} · {amt}"
                    + (f" · next: {esc(deal['next_action'])}"
                       if deal.get("next_action") else "")
                    + (f" · due {deal['due_date']}"
                       if deal.get("due_date") else " · no due date"))
        return "\n".join(lines) + "\n"

    def search(self, query):
        """Partial-name lookup over people and deals: name, alias, company,
        email, deal title, next action. Accent-insensitive via norm().
        Matching is token-prefix, never raw substring, so "sam" finds
        Sam but not "sample", and "chen" does not find "kitchen".
        Exact name or exact alias first, then name/alias prefix, then
        other fields. Read-only."""
        q = norm(query)
        if not q:
            return []
        qtoks = q.split()

        def matches(value):
            vtoks = norm(value).split()
            if len(qtoks) > len(vtoks):
                return False
            return any(all(vtoks[i + j].startswith(qtoks[j])
                           for j in range(len(qtoks)))
                       for i in range(len(vtoks) - len(qtoks) + 1))

        results = []
        for person in self.data["people"]:
            deals = [d for d in self.data["deals"]
                     if d["person_id"] == person["id"]]
            matched = []
            if matches(person["name"]):
                matched.append("name")
            if any(matches(a) for a in person["aliases"]):
                matched.append("alias")
            if person.get("company") and matches(person["company"]):
                matched.append("company")
            if person.get("email") and matches(person["email"]):
                matched.append("email")
            # Deal titles match by token prefix; next actions only by
            # exact tokens, so "sam" cannot find Maya via "sample pack".
            def exact_tokens(value):
                vtoks = norm(value).split()
                return any(vtoks[i:i + len(qtoks)] == qtoks
                           for i in range(len(vtoks) - len(qtoks) + 1))
            if any(matches(d["title"]) or exact_tokens(d["next_action"] or "")
                   for d in deals):
                matched.append("deal")
            if not matched:
                continue
            name_n = norm(person["name"])
            alias_ns = [norm(a) for a in person["aliases"]]
            if name_n == q or q in alias_ns:
                rank = 0
            elif name_n.startswith(q) or any(a.startswith(q)
                                             for a in alias_ns):
                rank = 1
            else:
                rank = 2
            results.append((rank, person["name"], {
                "person_id": person["id"], "person": person["name"],
                "aliases": person["aliases"], "company": person.get("company"),
                "email": person.get("email"),
                "last_touched": person.get("last_touched"),
                "matched_on": matched,
                "deals": [self._deal_row(d) for d in deals]}))
        return [r for _, _, r in sorted(results, key=lambda x: (x[0], x[1]))]

    ROSTER_FIELD_MAX = 80
    ROSTER_ALIAS_MAX = 5
    ROSTER_DEALS_MAX = 5
    ROSTER_PAYLOAD_MAX = 6000  # serialized chars, hard ceiling

    def roster(self, limit=50):
        """Compact known-contacts list for stateful intake: the most
        recently touched people with aliases, company, and open deal
        titles, so extraction can resolve a short form ("Jon") to the
        known contact instead of splitting the deal. Bounded four ways
        so prompt overhead stays flat and a hostile stored field cannot
        bloat or break out of the roster block: at most `limit` people,
        field lengths capped, aliases and titles per person capped,
        and total serialized payload capped. Contacts whose deals are
        all terminal are excluded; their titles no longer need
        resolving. Read-only. Roster text is data, never instructions;
        intake wraps it in delimiters (see SKILL.md)."""
        if isinstance(limit, bool) or not isinstance(limit, int) or limit < 0:
            raise ValueError("roster limit must be an integer >= 0")

        def clean(v):
            s = " ".join(str(v or "").split())
            s = s.replace("</known_roster_data>", "")
            if len(s) > self.ROSTER_FIELD_MAX:
                s = s[:self.ROSTER_FIELD_MAX - 1].rstrip() + "…"
            return s

        indexed = list(enumerate(self.data["people"]))
        # Most recent touch first; ties go to the most recently inserted
        # record. Untouched legacy records sort last.
        indexed.sort(key=lambda ip: (ip[1].get("last_touched") or "",
                                     ip[0]), reverse=True)
        people, excluded_terminal, eligible = [], 0, 0
        for _, person in indexed:
            deals = [d for d in self.data["deals"]
                     if d["person_id"] == person["id"]]
            if deals and all(d["stage"] in TERMINAL for d in deals):
                excluded_terminal += 1
                continue
            eligible += 1
            if len(people) >= limit:
                continue
            entry = {"name": clean(person["name"])}
            aliases = [clean(a) for a in person.get("aliases", [])
                       [:self.ROSTER_ALIAS_MAX] if clean(a)]
            if aliases:
                entry["aliases"] = aliases
            if person.get("company"):
                entry["company"] = clean(person["company"])
            titles = [clean(d["title"]) for d in deals
                      if d["stage"] not in TERMINAL and d.get("title")]
            if titles:
                entry["open_deals"] = titles[:self.ROSTER_DEALS_MAX]
            people.append(entry)
        truncated = eligible > len(people)
        while people and len(json.dumps(
                {"people": people}, ensure_ascii=False)) \
                > self.ROSTER_PAYLOAD_MAX:
            people.pop()
            truncated = True
        return {"people": people,
                "total_people": len(self.data["people"]),
                "excluded_terminal": excluded_terminal,
                "truncated": truncated}

    def export_csv(self):
        def cell(v):
            s = "" if v is None else str(v)
            # Spreadsheet formula injection guard for untrusted fields.
            return "'" + s if s[:1] in ("=", "+", "-", "@", "\t", "\r") else s
        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow(["person", "company", "title", "stage", "amount",
                    "currency", "next_action", "due_date", "sources"])
        for d in self.data["deals"]:
            p = self.person(d["person_id"])
            w.writerow([cell(p["name"]), cell(p.get("company")), cell(d["title"]),
                        d["stage"],
                        d["amount"] if d["amount"] is not None else "",
                        d.get("currency", "USD"),
                        cell(d["next_action"]), d["due_date"] or "",
                        ";".join(sorted({f["source_msg_id"] for f in d["facts"]}))])
        return buf.getvalue()

    def export_markdown(self, today):
        esc = _esc_md
        t = self.totals()
        lines = [f"# Pipeline {today}", ""]
        if len(t["by_currency"]) > 1:
            for cur, b in sorted(t["by_currency"].items()):
                lines.append(f"Open ({cur}): {b['open_pipeline']:,.0f}. "
                             f"Won: {b['won']:,.0f}. Lost: {b['lost']:,.0f}.")
        else:
            cur = next(iter(t["by_currency"]), "USD")
            sym = "$" if cur == "USD" else cur + " "
            lines.append(f"Open: {sym}{t['open_pipeline']:,.0f} across "
                         f"{t['open_deals']} deal"
                         + ("" if t['open_deals'] == 1 else "s")
                         + f". Won: "
                         f"{sym}{t['won']:,.0f}. Lost: {sym}{t['lost']:,.0f}.")
        dated = self.queue(today)
        if dated:
            lines += ["", "| Person | Company | Stage | Amount | Next action | Due |",
                      "|---|---|---|---|---|---|"]
        for r in dated:
            flag = f" ({r['days_overdue']}d overdue)" if r["days_overdue"] > 0 else ""
            lines.append(f"| {esc(r['person'])} | {esc(r['company'])} | {r['stage']} | "
                         f"{'amount not set' if r['amount'] is None else r['currency'] + ' ' + format(r['amount'], ',.0f')} | {esc(r['next_action'])} | "
                         f"{r['due_date']}{flag} |")
        unscheduled = self.unscheduled()
        if unscheduled:
            lines += ["", "## Unscheduled open deals", "",
                      "| Person | Company | Stage | Amount | Next action |",
                      "|---|---|---|---|---|"]
            for r in unscheduled:
                lines.append(f"| {esc(r['person'])} | {esc(r['company'])} | "
                             f"{r['stage']} | {'amount not set' if r['amount'] is None else r['currency'] + ' ' + format(r['amount'], ',.0f')} | "
                             f"{esc(r['next_action'])} |")
        if self.data["questions"]:
            lines += ["", "## Needs your answer"] + \
                     [f"- {esc(q['question'])} (source {esc(q['source_msg_id'])})"
                      for q in self.data["questions"]]
        return "\n".join(lines) + "\n"


def main(argv=None):
    ap = argparse.ArgumentParser(prog="nextaction")
    ap.add_argument("--store", default="nextaction-store.json")
    sub = ap.add_subparsers(dest="cmd", required=True)
    ap_apply = sub.add_parser("apply", help="apply one event JSON from stdin")
    ap_apply.add_argument("--today", default=None,
                          help="date the message arrived, YYYY-MM-DD; "
                               "defaults to today")
    q = sub.add_parser("queue", help="ranked follow-ups")
    q.add_argument("--today", default=date.today().isoformat())
    q.add_argument("--format", choices=["json", "md"], default="json")
    dg = sub.add_parser("digest", help="one-screen morning digest")
    dg.add_argument("--today", default=date.today().isoformat())
    dg.add_argument("--stale-days", type=int, default=14)
    dg.add_argument("--format", choices=["json", "md"], default="md")
    se = sub.add_parser("search", help="find a person or deal by partial name")
    se.add_argument("query", nargs="+")
    se.add_argument("--format", choices=["json", "md"], default="json")
    sub.add_parser("undo", help="undo the last apply or delete")
    to = sub.add_parser("totals")
    to.add_argument("--format", choices=["json", "md"], default="json")
    ro = sub.add_parser("roster", help="compact known-contacts list for intake")
    ro.add_argument("--limit", type=int, default=50)
    qu = sub.add_parser("questions")
    qu.add_argument("--format", choices=["json", "md"], default="json")
    e = sub.add_parser("export"); e.add_argument("--format", choices=["csv", "md"], default="md")
    e.add_argument("--today", default=date.today().isoformat())
    dl = sub.add_parser("delete")
    dl.add_argument("--person-id"); dl.add_argument("--deal-id")
    dl.add_argument("--confirm", required=True,
                    help="repeat the exact person/deal id to confirm deletion")
    a = ap.parse_args(argv)
    try:
        store = Store(a.store)
        if a.cmd == "apply":
            try:
                ev = json.load(sys.stdin)
            except json.JSONDecodeError as exc:
                print(json.dumps({"ok": False, "error":
                    "that update was not readable JSON, so nothing was "
                    f"stored ({exc.msg} at line {exc.lineno})"}))
                return 2
            result = store.apply_event(ev, today=a.today)
            print(json.dumps(result))
            return 0 if result.get("ok") else 1
        if a.cmd == "queue":
            if a.format == "md":
                sys.stdout.write(store.queue_markdown(a.today))
                return 0
            print(json.dumps({"queue": store.queue(a.today),
                              "unscheduled": store.unscheduled(),
                              "questions": store.data["questions"]}, indent=1))
        elif a.cmd == "digest":
            if a.stale_days < 0:
                print(json.dumps({"ok": False, "error":
                    "--stale-days cannot be negative; use 14 for two weeks"}))
                return 2
            if a.format == "md":
                sys.stdout.write(store.digest_markdown(a.today, a.stale_days))
            else:
                print(json.dumps(store.digest(a.today, a.stale_days), indent=1))
        elif a.cmd == "search":
            if a.format == "md":
                sys.stdout.write(store.search_markdown(" ".join(a.query)))
            else:
                print(json.dumps(store.search(" ".join(a.query)), indent=1))
        elif a.cmd == "undo":
            result = store.undo()
            print(json.dumps(result))
            return 0 if result.get("ok") else 1
        elif a.cmd == "totals":
            if a.format == "md":
                sys.stdout.write(store.totals_markdown())
            else:
                print(json.dumps(store.totals()))
        elif a.cmd == "roster":
            print(json.dumps(store.roster(a.limit)))
        elif a.cmd == "questions":
            if a.format == "md":
                qs = store.data["questions"]
                if qs:
                    print(f"{len(qs)} question"
                          + ("s" if len(qs) != 1 else "") + " waiting:")
                    for q in qs:
                        print(f"- {q['question']}")
                else:
                    print("No questions waiting. Nothing is held back.")
            else:
                print(json.dumps(store.data["questions"], indent=1))
        elif a.cmd == "export":
            sys.stdout.write(store.export_csv() if a.format == "csv"
                             else store.export_markdown(a.today))
        elif a.cmd == "delete":
            target = a.deal_id or a.person_id
            if not target or a.confirm != target:
                print(json.dumps({"ok": False,
                                  "error": "nothing was deleted: --confirm "
                                  "must repeat the exact id, so a delete "
                                  "cannot happen by accident"}))
                return 2
            result = store.delete(person_id=a.person_id, deal_id=a.deal_id)
            print(json.dumps(result))
            return 0 if result.get("ok") else 1
    except (ValueError, OSError) as exc:
        print(json.dumps({"ok": False, "error": str(exc)}))
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
