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
import argparse, base64, copy, csv, functools, hashlib, io, json, math, os, re, shlex, shutil, sys, tempfile, zlib
import unicodedata
from datetime import date, datetime, timedelta

try:
    from zoneinfo import ZoneInfo
except ImportError:  # very old Python: NEXTACTION_TZ cannot be honored
    ZoneInfo = None

try:
    import fcntl
except ImportError:  # non-POSIX fallback: locking becomes a no-op
    fcntl = None


def _owner_zone():
    """The owner's IANA zone from NEXTACTION_TZ, or None for host time.

    OpenClaw commonly runs on a UTC VPS while the owner lives elsewhere;
    host date then puts due-today and overdue a day off every evening.
    An unreadable zone is a plain error, never a silent host fallback,
    because a silent fallback is exactly the wrong-day bug."""
    name = os.environ.get("NEXTACTION_TZ", "").strip()
    if not name:
        return None
    if ZoneInfo is None:
        raise ValueError(
            f"NEXTACTION_TZ={name} cannot be honored on this Python "
            "(no zoneinfo); unset it or pass --today explicitly. "
            "Nothing was changed")
    try:
        return ZoneInfo(name)
    except Exception:
        raise ValueError(
            f"NEXTACTION_TZ={name} is not a known IANA timezone; "
            "use a name like Asia/Jakarta or America/New_York, or "
            "unset it to use host time. Nothing was changed")


def owner_today():
    zone = _owner_zone()
    return datetime.now(zone).date() if zone else date.today()


def owner_now():
    zone = _owner_zone()
    return datetime.now(zone) if zone else datetime.now()


def _strict_constant(value):
    # Python's json accepts NaN/Infinity, which are not JSON. A
    # forwarded event or store carrying them is unreadable input,
    # never a number that can poison totals or sorting.
    raise ValueError(f"{value} is not valid JSON")


def _strict_float(value):
    number = float(value)
    if not math.isfinite(number):
        raise ValueError(f"{value} is not a finite JSON number")
    return number


def _json_load(fileobj):
    return json.load(fileobj, parse_constant=_strict_constant,
                     parse_float=_strict_float)


def _json_loads(text):
    return json.loads(text, parse_constant=_strict_constant,
                      parse_float=_strict_float)


def _json_dumps(value, **kwargs):
    kwargs.setdefault("allow_nan", False)
    return json.dumps(value, **kwargs)

STAGES = ["discovery", "qualified", "proposal", "negotiation", "won", "lost"]
TERMINAL = {"won", "lost"}
# Won is signed; collected is paid. Conflating them is how a seller
# feels rich on a signed deal that never paid. Payment moves
# uninvoiced -> invoiced (with a due date) -> paid, independently
# of stage, because deposits invoice before signing too.
PAYMENT_STATUSES = ["uninvoiced", "invoiced", "paid"]
OPEN_STAGES = STAGES[:4]
# Stage odds for the weighted pipeline, the number a seller actually
# forecasts from. Defaults follow the usual CRM convention (HubSpot
# and Salesforce ship similar stage probabilities); they are stated
# wherever the weighted number prints, never hidden inside it.
STAGE_PROBABILITY = {"discovery": 0.10, "qualified": 0.25,
                     "proposal": 0.50, "negotiation": 0.75,
                     "won": 1.0, "lost": 0.0}
# Age-in-stage limits, days a deal may sit in one stage before the
# forecast is rotting even if messages keep arriving. Stale (no
# touch) and stuck (touch, no movement) are different diseases;
# a pro watches both. Late stages get less rope.
STAGE_AGE_LIMIT = {"discovery": 21, "qualified": 21,
                   "proposal": 14, "negotiation": 14}
# The two names that decide a deal: the champion sells it inside
# their building, the economic buyer can sign the money. A late
# deal with neither named is single-threaded hope, not pipeline.
ROLE_FIELDS = ("champion", "economic_buyer")
_WAITING_RE = None  # compiled below, after re is imported


def _waiting_on_them(next_action):
    """Ball in their court: the next step is the customer's move
    (legal redlines, their signature, their reply), not a promise
    the owner made. A pro never reads their lateness as his miss,
    and Start here must never say 'wait'."""
    global _WAITING_RE
    if _WAITING_RE is None:
        import re as _re
        _WAITING_RE = _re.compile(
            r"^\s*(wait|waiting|await|awaiting)\b"
            r"|\bwaiting (on|for)\b", _re.I)
    return bool(next_action and _WAITING_RE.search(next_action))
def _is_payment_chase(next_action):
    """A next action whose whole job is getting money in: chase or
    collect an invoice, payment, or balance, send/resend the
    invoice, a payment reminder. Kickoff, delivery, signature, and
    reply waits are not payment chases and survive payment."""
    if not next_action:
        return False
    text = next_action.strip().lower()
    if "payment reminder" in text or "invoice payment" in text:
        return True
    money = ("invoice" in text or "payment" in text
             or "balance" in text)
    if not money:
        return False
    return text.startswith((
        "chase", "collect", "follow up", "follow-up", "remind",
        "send", "resend", "request"))


def _clear_paid_chase(deal):
    """Paid in full ends the payment chase. Leaving 'Chase invoice
    payment' as the next action after the money lands puts a
    collected deal at Start here overdue and lets a draft ask for
    money already received. Only the chase clears; a kickoff or
    delivery next action on the same paid deal stays."""
    if deal.get("payment_status") == "paid" and \
            _is_payment_chase(deal.get("next_action")):
        deal["next_action"] = None
        deal["due_date"] = None
        return True
    return False

# One generous ceiling for every money door. A solo seller deal or
# target above a quadrillion in any currency is extra zeros or a
# broken extraction, not pipeline: left in, two such amounts sum to
# Infinity, totals stop being valid JSON, and the morning digest
# crashes formatting them. Apply queues it for a corrected answer;
# owner doors refuse plainly; verify flags a legacy store carrying it.
MAX_MONEY = 1_000_000_000_000_000


def _money_too_large(value):
    try:
        return abs(float(value)) > MAX_MONEY
    except (TypeError, ValueError):
        return False


EVENT_KEYS = {"source_msg_id", "person", "email", "company", "aliases",
              "deal_title", "amount", "stage", "next_action", "due_date", "close_date",
              "payment_status", "invoice_due_date",
              "champion", "economic_buyer",
              "lost_reason", "correction", "confidence", "uncertain_fields",
              "owner_confirmed", "evidence", "source_text",
              "currency"}
UNCERTAIN_KEYS = EVENT_KEYS - {"source_msg_id", "correction", "confidence",
                               "owner_confirmed", "evidence", "source_text",
                               "uncertain_fields"}
# Validation-queue names resolve when their base field is later confirmed.
# Owner-facing wording for queued fields. Internal codes such as
# amount_negative must never reach the person being asked the question.
FIELD_PHRASES = {
    "amount": "the amount", "amount_negative": "the amount (it came "
    "through as a negative number)", "amount_invalid": "the amount "
    "(it did not read as a number)",
    "amount_too_large": "the amount (it is larger than any deal "
    "this store can total, so it probably has extra zeros)",
    "due_date": "the due date",
    "due_date_invalid": "the due date (it did not read as a date)",
    "due_date_implausible": "the due date (the year looks off, it "
    "lands more than a year from today)",
    "close_date": "the expected close date",
    "close_date_invalid": "the expected close date (it did not read "
    "as a date)",
    "close_date_implausible": "the expected close date (the year "
    "looks off, it lands more than a year from today)",
    "payment_status": "whether it has been invoiced or paid",
    "payment_status_unknown": "the payment status (the word used "
    "is not uninvoiced, invoiced, or paid)",
    "payment_backward": "moving payment backwards (it was already "
    "further along)",
    "invoice_due_date": "the invoice due date",
    "invoice_due_date_invalid": "the invoice due date (it did not "
    "read as a date)",
    "invoice_due_date_implausible": "the invoice due date (the year "
    "looks off, it lands more than a year from today)",
    "champion": "who is championing it inside their team",
    "economic_buyer": "who can sign off the money",
    "stage": "the stage", "stage_unknown": "the stage (the word used "
    "is not one of the pipeline stages)",
    "stage_reopen_terminal": "reopening a closed deal",
    "next_action": "the next action", "company": "the company",
    "email": "the email address",
    "email_invalid": "the email address (it did not read as an "
    "email address)", "aliases": "the alternate name",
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
    "amount_drastic_change": "the amount (it changed by a lot at once)",
    "amount_conditional_change": "the amount (it was stated as "
    "conditional, not confirmed)",
    "stage_terminal_unconfirmed": "closing the deal as won or lost",
    "next_action_instruction": "the next action (it read like an "
    "instruction, not a task)",
    "person_split": "whether this is the same person as the "
    "short-form contact already on file",
    "amount_stale_forward": "the amount (the update reads older "
    "than the stage already stored)",
    "amount_below_paid": "the amount (it is below the money "
    "already recorded as paid on this deal)",
    "amount_rate_quantity": "the amount (that figure is a rate "
    "with its quantity stated, not the whole deal)",
    "amount_commission_base": "the amount (that figure is the "
    "sale a commission percent is taken from, not the commission)",
    "amount_range": "the amount (that figure is one end of a "
    "range, not an agreed amount)",
    "amount_historical_spend": "the amount (that figure is "
    "past spend on an earlier project, not this deal)",
    "amount_context_money": "the amount (that figure is "
    "context money, a competitor quote, someone else's deal, "
    "an example, or company finance, not this deal)",
    "amount_rejected_quote": "the amount (that figure is a "
    "price the client already refused, not an agreed amount)",
    "amount_non_deal_figure": "the amount (that figure is "
    "savings, a discount, tax, a penalty, a loan, a credit "
    "limit, insurance, or a grant, not this deal's price)",
    "amount_count_figure": "the amount (that figure is a "
    "count of people or things, not money)",
    "amount_bounded_figure": "the amount (that figure is a "
    "starting or list price, not an agreed amount)",
    "next_action_stale_forward": "the next action (the update "
    "reads older than the stage already stored)",
    "due_date_stale_forward": "the due date (the update reads "
    "older than the stage already stored)",
    "close_date_stale_forward": "the expected close date (the "
    "update reads older than the stage already stored)",
    "champion_stale_forward": "who is championing it (the update "
    "reads older than the stage already stored)",
    "economic_buyer_stale_forward": "who can sign off the money "
    "(the update reads older than the stage already stored)",
}


def _field_phrases(fields):
    return ", ".join(FIELD_PHRASES.get(f, f.replace("_", " "))
                     for f in fields)


FIELD_BASE = {"amount_negative": "amount", "amount_invalid": "amount",
              "amount_too_large": "amount",
              "due_date_invalid": "due_date", "close_date_invalid": "close_date",
              "due_date_implausible": "due_date",
              "close_date_implausible": "close_date",
              "invoice_due_date_implausible": "invoice_due_date",
              "payment_status_unknown": "payment_status",
              "payment_backward": "payment_status",
              "invoice_due_date_invalid": "invoice_due_date",
              "stage_unknown": "stage",
              "stage_reopen_terminal": "stage",
              "currency_invalid": "currency",
              "email_invalid": "email",
              "currency_conflict": "currency",
              "lost_reason_without_lost": "lost_reason",
              "terminal_deal_change": "stage",
              "amount_drastic_change": "amount",
              "amount_conditional_change": "amount",
              "stage_terminal_unconfirmed": "stage",
              "next_action_instruction": "next_action",
            "amount_stale_forward": "amount",
            "amount_below_paid": "amount",
            "amount_rate_quantity": "amount",
            "amount_commission_base": "amount",
            "amount_range": "amount",
            "amount_historical_spend": "amount",
            "amount_context_money": "amount",
            "amount_rejected_quote": "amount",
            "amount_non_deal_figure": "amount",
            "amount_count_figure": "amount",
            "amount_bounded_figure": "amount",
            "next_action_stale_forward": "next_action",
            "due_date_stale_forward": "due_date",
            "close_date_stale_forward": "close_date",
            "champion_stale_forward": "champion",
            "economic_buyer_stale_forward": "economic_buyer"}


@functools.lru_cache(maxsize=200000)
def _norm_str(s):
    """Unicode-aware normalization: accents fold (Jose == José), non-Latin
    scripts keep their letters (distinct Chinese names stay distinct)."""
    if not isinstance(s, str):
        return ""
    folded = unicodedata.normalize("NFKD", s).casefold()
    kept = "".join(c for c in folded
                   if not unicodedata.combining(c)
                   and (c.isalnum() or c.isspace()))
    return " ".join(kept.split())


def norm(s):
    return _norm_str(s) if isinstance(s, str) else ""


@functools.lru_cache(maxsize=65536)
def _parse_date_str(s):
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", s):
        raise ValueError(f"date {s!r} is not in YYYY-MM-DD form, "
                         f"for example 2026-12-21")
    return date.fromisoformat(s)


def parse_date(s):
    """Strict YYYY-MM-DD only; basic/week ISO forms are rejected."""
    if s is None:
        return None
    if isinstance(s, datetime):
        return s.date()
    if isinstance(s, date):
        return s
    if not isinstance(s, str):
        raise ValueError(f"date {s!r} is not in YYYY-MM-DD form, "
                         f"for example 2026-12-21")
    return _parse_date_str(s)


_CONTROL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f"
                         r"\u202a-\u202e\u2066-\u2069]")


def _clean_str(v):
    if not isinstance(v, str):
        return None
    v = _CONTROL_RE.sub("", v)
    # Forwarded chat is untrusted: a newline inside a name, title, or
    # next action forges digest headings in the relay and every
    # owner surface ("Ana Ruiz\n\n# Morning digest FAKE"). Every
    # stored field is one line; collapse all whitespace runs.
    v = " ".join(v.split())
    return v or None


def _email_shape_ok(email):
    """One address shape on every path: intake, owner correction,
    and question answers agree on what reads as an email. Intake
    used to accept "maya@" and "maya@@x.example" as sourced facts
    while rename refused the same shapes as malformed."""
    return (isinstance(email, str) and len(email) <= 200
            and email.count("@") == 1
            and bool(email.split("@")[0])
            and "." in email.split("@")[1]
            and not email.split("@")[1].startswith(".")
            and not email.split("@")[1].endswith(".")
            and not any(c.isspace() for c in email))


def _esc_md(v):
    """Escape untrusted text for Markdown list/table contexts: links,
    images, HTML, emphasis, and code spans in a forwarded name or next
    action must render as text, never as markup."""
    s = str(v or "").replace("\\", "\\\\")
    for ch in "`*_[]<>|~":
        s = s.replace(ch, "\\" + ch)
    return s.replace("\r", " ").replace("\n", " ")


def _fmt_money(amount, currency):
    """One money format on every human surface: $ for USD, the code
    otherwise (never guess a symbol for another currency), and an
    unset amount said plainly, never $0."""
    if amount is None:
        return "amount not set"
    sym = "$" if currency == "USD" else (currency or "USD") + " "
    try:
        value = float(amount)
    except (TypeError, ValueError):
        return "amount not readable"
    if not math.isfinite(value):
        return "amount not readable"
    if abs(value) > MAX_MONEY:
        return f"over {sym}{MAX_MONEY:,}"
    return f"{sym}{_fmt_num(amount)}"


def _fmt_num(amount):
    """Money number without lying: whole amounts stay clean
    ($12,500), cents are shown when they exist ($12,500.50),
    never rounded away on a human surface."""
    value = float(amount)
    if not math.isfinite(value) or abs(value) > MAX_MONEY:
        return _fmt_money(value, "USD").removeprefix("$")
    if value == int(value):
        return f"{amount:,.0f}"
    return f"{amount:,.2f}"


def _count(n, word):
    """Human count, never robot "question(s)": 1 question,
    2 questions. Owner-facing notes and errors only."""
    return f"{n} {word}" if n == 1 else f"{n} {word}s"


def _needs_you_line(bits, category_rows, n_questions):
    """Needs-you lead that never inflates the morning: categories
    overlap (one deal can be overdue, stale, and stuck at once), so
    when the category counts sum past the distinct deals plus
    questions, lead with that distinct count and keep the breakdown
    in parentheses. bits ends with the question bit when questions
    wait; the lead already names them, so it leaves the breakdown.
    No overlap keeps the plain category line."""
    distinct = {r["deal_id"] for rows in category_rows for r in rows}
    lead = []
    if distinct:
        lead.append(_count(len(distinct), "deal"))
    if n_questions:
        lead.append(_count(n_questions, "question"))
    if lead:
        return "Needs you: " + ", ".join(lead) + "."
    return "Needs you: " + ", ".join(bits) + "."


def _real_title(title):
    """A chat-created deal is stored as "Untitled deal" because the
    store needs a title; that placeholder is not a name a human
    gave it, so human surfaces show nothing instead. Machine
    surfaces (store, CSV, JSON) keep the stored title."""
    return title if title and title != "Untitled deal" else None


def _fmt_date(iso, year=False):
    """One date format on every human surface: 18 Dec, or
    18 Dec 2026 where the year matters. ISO stays in the store,
    CSV and JSON, which are machine surfaces."""
    d = parse_date(iso)
    if not d:
        return iso
    return d.strftime("%d %b %Y" if year else "%d %b")


def _amount_paid(deal):
    """Money actually collected on a deal. Paid in full means the
    whole amount; a confirmed part payment records amount_paid
    below the total, so collected and outstanding split the won
    money instead of either claiming all of it."""
    amt = deal.get("amount") or 0.0
    if deal.get("payment_status") == "paid":
        return float(amt)
    paid = deal.get("amount_paid") or 0.0
    return max(0.0, min(float(paid), float(amt)))


def _outstanding_amount(deal):
    return max(0.0, float(deal.get("amount") or 0.0)
               - _amount_paid(deal))


def _money_display(row):
    """The money figure a chase surface may quote. A part-paid
    deal quoted at its full amount asks the customer for money
    already received, so the balance leads and the split rides
    with it; every other deal quotes its amount plain."""
    cur = row.get("currency", "USD")
    amt = row.get("amount")
    paid = _amount_paid(row)
    if amt is not None and 0 < paid < amt:
        return (f"{_fmt_money(amt - paid, cur)} still owed "
                f"({_fmt_money(paid, cur)} of "
                f"{_fmt_money(amt, cur)} paid)")
    return _fmt_money(amt, cur)


def _deal_label(deal):
    """How a deal is named to the owner when they must pick one.
    Every candidate carries the facts that tell it apart (stage,
    amount, payment state, next step, id), titled or not: a bare
    title list beside a held $3,000 payment cannot be answered
    from the digest, and the chat agent had to search just to map
    the owner's reply back to a deal."""
    title = _real_title(deal["title"])
    bits = []
    if title:
        bits.append(title)
    bits.append(deal["stage"].title())
    bits.append(_fmt_money(deal["amount"],
                           deal.get("currency", "USD")))
    if 0 < _amount_paid(deal) < (deal.get("amount") or 0):
        bits.append(
            f"{_fmt_money(_amount_paid(deal), deal.get('currency', 'USD'))}"
            f" of {_fmt_money(deal['amount'], deal.get('currency', 'USD'))}"
            " paid")
    elif deal.get("payment_status"):
        bits.append(deal["payment_status"])
    if deal.get("next_action"):
        bits.append(deal["next_action"])
    if deal.get("due_date"):
        bits.append(f"due {_fmt_date(deal['due_date'])}")
    if deal.get("close_date"):
        bits.append(f"closes {_fmt_date(deal['close_date'])}")
    return ", ".join(bits) + f" ({deal['id']})"


def _which_deal_question(name, deals, ev):
    """The held update is named too, not just the candidates:
    'this' told the owner nothing about the $3,000 payment waiting
    behind the question."""
    amount = ev.get("amount")
    money = _fmt_money(amount, ev.get("currency") or "USD") \
        if amount is not None else None
    if ev.get("payment_status") == "paid":
        what = f"the {money} payment" if money else "the payment"
    elif ev.get("payment_status") == "invoiced":
        what = f"the {money} invoice" if money else "the invoice"
    elif ev.get("stage"):
        what = f"the {ev['stage']} update" + \
            (f" at {money}" if money else "")
    elif money:
        what = f"the {money} update"
    elif ev.get("next_action"):
        what = f"the update ({ev['next_action']})"
    else:
        what = "this update"
    covers = _payment_covers_all(deals, ev)
    if covers:
        both = "both" if len(covers) == 2 else "all of them"
        return (f"Which deal for {name} is {what} about: "
                + "; ".join(_deal_label(d) for d in deals)
                + f"? That amount exactly covers {both} unpaid "
                  f"deals together. Reply {both} to mark every "
                  "one paid at its own amount, reply with one "
                  "deal name or its id, or reply new deal if it "
                  "is a separate deal; nothing is stored yet.")
    return (f"Which deal for {name} is {what} about: "
            + "; ".join(_deal_label(d) for d in deals)
            + "? Reply with the deal name or its id and I will "
              "store it; nothing is stored yet.")


def _payment_covers_all(deals, ev):
    """Unpaid deals a held payment exactly covers together, or
    None. One transfer paying two invoices is everyday seller
    life; forcing it onto one deal inflated that deal to the
    transfer total and left the other invoice outstanding, so
    won and outstanding both lied (2026-12-23 bark)."""
    if ev.get("payment_status") != "paid" \
            or ev.get("amount") is None:
        return None
    cur = ev.get("currency") or "USD"
    unpaid = [d for d in deals
              if d.get("payment_status") != "paid"
              and _outstanding_amount(d) > 0
              and (d.get("currency") or "USD") == cur]
    if len(unpaid) < 2:
        return None
    if abs(sum(_outstanding_amount(d) for d in unpaid)
           - float(ev["amount"])) > 0.005:
        return None
    return unpaid


def _has_cjk(s):
    """Han, kana, and Hangul names are complete in one token; the
    short-form surname heuristic must not fire on them."""
    return any("\u3400" <= c <= "\u9fff" or "\u3040" <= c <= "\u30ff"
               or "\uac00" <= c <= "\ud7a3" for c in (s or ""))


def _fold_quote(s):
    """Fold only presentation, never words: case, curly quotes, and
    whitespace runs. The evidence gate compares exact words."""
    s = s.replace("\u2018", "'").replace("\u2019", "'")
    s = s.replace("\u201c", '"').replace("\u201d", '"')
    return " ".join(s.casefold().split()).strip('"')


IDENTITY_FIELDS = ("person", "company", "email", "alias", "aliases",
                   "deal_title", "champion", "economic_buyer")


def _identity_evidence(value, evidence, source_text):
    """The quote that actually supports an identity fact. The main
    evidence clause states the money or promise and often names
    nobody, so attaching it to person/company facts claims proof
    the quote does not carry (live Telegram bark 2026-12-23).
    Prefer the main quote when it names the value, else the source
    clause that does, else no quote at all: a roster-reused name
    was not stated in this message and must not borrow its words."""
    if not isinstance(value, str) or not value.strip():
        return evidence
    needle = norm(value)
    if evidence and needle and needle in norm(evidence):
        return evidence
    if source_text and needle and needle in norm(source_text):
        for clause in re.split(r"[.!?;\n]+", source_text):
            clause = clause.strip(" ,")
            if clause and needle in norm(clause):
                return clause[:200].strip()
        return source_text.strip()[:200]
    return None


_MONTH_WORDS = ("january|february|march|april|may|june|july|august|"
                "september|october|november|december|jan|feb|mar|apr|"
                "jun|jul|aug|sep|sept|oct|nov|dec")


_EN_ONES = {"zero": 0, "one": 1, "two": 2, "three": 3, "four": 4,
            "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9,
            "ten": 10, "eleven": 11, "twelve": 12, "thirteen": 13,
            "fourteen": 14, "fifteen": 15, "sixteen": 16,
            "seventeen": 17, "eighteen": 18, "nineteen": 19}
_EN_TENS = {"twenty": 20, "thirty": 30, "forty": 40, "fifty": 50,
            "sixty": 60, "seventy": 70, "eighty": 80, "ninety": 90}
_ID_ONES = {"satu": 1, "dua": 2, "tiga": 3, "empat": 4, "lima": 5,
            "enam": 6, "tujuh": 7, "delapan": 8, "sembilan": 9}
_SCALES = {"thousand": 1000, "million": 1000000,
           "billion": 1000000000, "ribu": 1000, "juta": 1000000,
           "miliar": 1000000000}
_WORD_CURRENCY = {"dollars": "USD", "dollar": "USD",
                  "rupiah": "IDR", "euros": "EUR", "euro": "EUR",
                  "ringgit": "MYR", "baht": "THB", "yen": "JPY",
                  "yuan": "CNY", "rupees": "INR", "rupee": "INR"}


def _word_amounts(text):
    """Spelled-out money a person writes in chat: "five thousand
    dollars", "fifteen thousand", "lima juta rupiah", "lima
    belas juta", "dua ratus lima puluh ribu". Returns
    (value, start, end) spans. A bare small number word states
    no amount ("one question", "two seats", "December
    twenty-four"): a phrase counts only with a scale word
    (hundred/thousand/million, ratus/ribu/juta/miliar) or a
    currency word beside it, and never when it counts things
    ("five thousand units", "lima ribu orang")."""
    lowered = (text or "").casefold()
    toks = [(m.group(0), m.start(), m.end())
            for m in re.finditer(r"[a-z]+", lowered)]
    words = [t[0] for t in toks]

    def under_1000(i):
        # Returns (value, next_i, used_scale) or None.
        start = i
        val = 0
        used_scale = False
        w = words[i] if i < len(words) else ""
        if w in _ID_ONES or w in ("sepuluh", "sebelas", "seratus"):
            if w == "seratus":
                val, i, used_scale = 100, i + 1, True
            elif i + 1 < len(words) and words[i + 1] == "ratus" \
                    and w in _ID_ONES:
                val, i, used_scale = _ID_ONES[w] * 100, i + 2, True
            if i < len(words):
                w = words[i]
                if w == "sepuluh":
                    val, i = val + 10, i + 1
                elif w == "sebelas":
                    val, i = val + 11, i + 1
                elif w in _ID_ONES and i + 1 < len(words) \
                        and words[i + 1] == "belas":
                    val, i = val + 10 + _ID_ONES[w], i + 2
                elif w in _ID_ONES and i + 1 < len(words) \
                        and words[i + 1] == "puluh":
                    val, i = val + _ID_ONES[w] * 10, i + 2
                    if i < len(words) and words[i] in _ID_ONES:
                        val, i = val + _ID_ONES[words[i]], i + 1
                elif w in _ID_ONES:
                    val, i = val + _ID_ONES[w], i + 1
            return (val, i, used_scale) if i > start else None
        if w == "a" and i + 1 < len(words) and (
                words[i + 1] in ("hundred",) or words[i + 1] in _SCALES):
            val, i = 1, i + 1
        elif w in _EN_ONES:
            val, i = _EN_ONES[w], i + 1
        elif w in _EN_TENS:
            val, i = _EN_TENS[w], i + 1
            if i < len(words) and words[i] in _EN_ONES \
                    and _EN_ONES[words[i]] < 10:
                val, i = val + _EN_ONES[words[i]], i + 1
            return val, i, used_scale
        else:
            return None
        if i < len(words) and words[i] == "hundred":
            val, i, used_scale = (val or 1) * 100, i + 1, True
            if i < len(words) and words[i] == "and":
                i += 1
            if i < len(words) and words[i] in _EN_TENS:
                val, i = val + _EN_TENS[words[i]], i + 1
                if i < len(words) and words[i] in _EN_ONES \
                        and _EN_ONES[words[i]] < 10:
                    val, i = val + _EN_ONES[words[i]], i + 1
            elif i < len(words) and words[i] in _EN_ONES:
                val, i = val + _EN_ONES[words[i]], i + 1
        return val, i, used_scale

    out = []
    i = 0
    while i < len(words):
        w = words[i]
        if w in ("seribu", "sejuta"):
            val, j, used_scale = _SCALES[w[2:]], i + 1, True
            # "sejuta lima ratus ribu": a remainder group follows.
            rest = under_1000(j) if j < len(words) else None
            if rest and j < len(words):
                rval, rj, _ = rest
                if rj < len(words) and words[rj] in _SCALES \
                        and _SCALES[words[rj]] < val:
                    val, j = val + rval * _SCALES[words[rj]], rj + 1
        else:
            first = under_1000(i)
            if not first:
                i += 1
                continue
            val, j, used_scale = first
            # Decimal spelled out: "one point five million".
            if j < len(words) and words[j] in ("point", "koma"):
                k, frac, digits = j + 1, 0.0, 0
                while k < len(words) and (
                        words[k] in _EN_ONES
                        and _EN_ONES[words[k]] < 10
                        or words[k] in _ID_ONES):
                    d = _EN_ONES.get(words[k], _ID_ONES.get(words[k], 0))
                    digits += 1
                    frac += d / (10 ** digits)
                    k += 1
                if digits:
                    val, j = val + frac, k
            total = None
            while j < len(words) and words[j] in _SCALES:
                scale = _SCALES[words[j]]
                total = (total or 0) + val * scale
                used_scale = True
                j += 1
                rest = under_1000(j) if j < len(words) else None
                if rest and j < len(words):
                    rval, rj, rscale = rest
                    if rj < len(words) and words[rj] in _SCALES:
                        val, j = rval, rj
                        continue
                    if rscale or rval:
                        total, j = total + rval, rj
                break
            if total is not None:
                val = total
        after = words[j] if j < len(words) else ""
        before = lowered[max(0, toks[i][1] - 16):toks[i][1]]
        currency = after in _WORD_CURRENCY or re.search(
            r"(?:\$|\u20ac|\u00a3|rp\.?|usd|idr|eur)\s*$", before)
        quantity = after in (
            "units", "unit", "pcs", "pieces", "items", "boxes",
            "people", "persons", "attendees", "guests", "seats",
            "orang", "tamu", "kursi", "buah", "kotak", "dus",
            "lembar", "percent", "persen", "days", "hari",
            "weeks", "minggu", "months", "bulan", "hours", "jam")
        # "thanks a million" states no budget: an a-led phrase
        # counts only beside a currency word.
        if words[i] == "a" and not currency:
            quantity = True
        if (used_scale or currency) and not quantity and val:
            out.append((float(val), toks[i][1], toks[j - 1][2]))
            i = j
        else:
            i += 1
    return out


def _number_token_value(raw):
    """Value of one number token as written in chat, both money
    conventions: $4,500.50 and Rp4.500.000,50 are 4500.50 and
    4500000.50, $1,234,567.89 likewise; 4,500 and 4.500 stay
    thousands (4500), 4,5 and 4.5 stay decimals. With two or
    more separators the last one is the decimal point when its
    group is not three digits or it differs from the separator
    before it; otherwise every separator is a thousands mark.
    Before 2026-12-24 each evidence gate parsed tokens inline
    with replace(",", ".") and a cents amount crashed intake
    with ValueError, storing nothing."""
    seps = [i for i, c in enumerate(raw) if c in ".,"]
    if len(seps) >= 2:
        last = seps[-1]
        tail = raw[last + 1:]
        if len(tail) != 3 or raw[last] != raw[seps[-2]]:
            whole = raw[:last].replace(",", "").replace(".", "")
            return float(whole + "." + tail)
        return float(raw.replace(",", "").replace(".", ""))
    if len(seps) == 1:
        if re.fullmatch(r"\d{1,3}[.,]\d{3}", raw):
            return float(raw.replace(",", "").replace(".", ""))
        return float(raw.replace(",", "."))
    return float(raw)


def _evidence_amounts(text):
    """Numbers as a person writes them in chat: $4,500, 4.5k,
    Rp2.000.000, 4,5 juta. Returns the values those tokens state.

    Date and time numbers state no amount: "by 24 Dec" must not
    evidence a $24 deal, "Dec 24, 2026" neither 24 nor 2026, a
    3pm call not $3. A phone extension states no amount either:
    "call me on ext 4500" is not a $4,500 budget. A year-shaped
    number counts only with a currency marker ($2026, 2026
    dollars, 2,026). A quantity or percent states no amount
    either: "4,500 units", "20% discount" and "50% deposit"
    stored $4,500, $20 and $50 deals before 2026-12-24. An
    identifier states no amount either: "invoice #4500 is
    ready", "order 4500 shipped", "room 4500" and the digits
    of a phone number ("0812 4500 1234") stored a $4,500
    pipeline before 2026-12-24. A currency marker beside the
    figure still makes it money ("invoice total 4500",
    "$4,500 invoice", "invoice 4500 dollars"). One money
    occurrence of the same figure ("$4,500 for 4,500 units")
    still counts, from the money token."""
    values = []
    lowered = text.casefold()
    # Phone spans: a leading 0 or +country run of digit groups
    # totalling 9+ digits. A spaced money figure carries a
    # currency marker and is exempted below.
    _phone_spans = []
    for _pm in re.finditer(r"\+?\d[\d\s-]*\d", lowered):
        _digits = re.sub(r"\D", "", _pm.group(0))
        if len(_digits) >= 9 and (
                _pm.group(0).startswith(("+", "0"))
                or re.search(
                    r"\b(?:call|phone|tel|wa|whatsapp|hp|contact|"
                    r"nomor|hubungi)\b[^.]{0,24}$",
                    lowered[max(0, _pm.start() - 32):_pm.start()])):
            _phone_spans.append((_pm.start(), _pm.end()))
    for match in re.finditer(
            r"(\d{1,3}(?:[.,]\d{3})+(?:[.,]\d+)?|\d+(?:[.,]\d+)?)"
            r"\s*(k|m|juta|jt|ribu|rb)?\b", lowered):
        raw, suffix = match.group(1), match.group(2)
        before = lowered[max(0, match.start(1) - 24):match.start(1)]
        after = lowered[match.end(1):match.end(1) + 16]
        if re.search(
                r"\b(?:ext\.?|extension|x)\s*(?:no\.?|number|#)?\s*$",
                before):
            continue
        # Identifier or phone digits state no amount, unless a
        # currency marker or money suffix beside the figure
        # makes it money. The label must sit directly before
        # the figure, so "invoice total 4500" still counts.
        if not suffix and not re.search(
                r"(?:\$|\u20ac|\u00a3|rp\.?|usd|idr|eur|sgd|"
                r"aud|gbp|myr|thb|php|inr|jpy|cny|krw|vnd|"
                r"chf|hkd|nzd|cad)\s*$", before) \
                and not re.match(
                    r"\s*(?:dollars?|usd|rupiah|idr|euros?|eur|"
                    r"pounds?|gbp|ringgit|myr|baht|yen|yuan)\b",
                    lowered[match.end():match.end() + 16]):
            if re.search(
                    r"(?:#\s*$|\b(?:invoice|order|po|p\.o\.|ticket|"
                    r"room|ref(?:erence)?|booking|account|member|"
                    r"case|id|no\.|nomor|faktur|pesanan|tiket|"
                    r"kamar)\s*(?:no\.?|number|#|:)?\s*$)",
                    before):
                continue
            if any(start <= match.start(1) < end
                   for start, end in _phone_spans):
                continue
        after_full = lowered[match.end():match.end() + 16]
        if re.match(r"\s*(?:%|percent\b|persen\b)", after_full):
            continue
        if re.match(
                r"\s*(?:units?|pcs|pieces?|items?|boxes|cartons?|"
                r"people|persons?|attendees?|guests?|seats?|"
                r"orang|tamu|kursi|buah|kotak|dus|lembar|"
                r"kg|grams?|liters?|litres?|hours?|jam|"
                r"days?|hari|weeks?|minggu|months?|bulan)\b",
                after_full) and not re.search(
                    r"(?:\$|\u20ac|\u00a3|rp\.?|usd|idr|eur|sgd|"
                    r"aud|gbp|myr|thb|php|inr|jpy|cny|krw|vnd|"
                    r"chf|hkd|nzd|cad)\s*$", before):
            continue
        if not suffix:
            if re.match(r"(?:st|nd|rd|th)\b", after) \
                    or re.match(r"\s*(?:am|pm)\b", after) \
                    or re.match(r":\d{2}\b", after) \
                    or re.search(r"\d:$", before) \
                    or re.match(r"/\d", after) \
                    or re.search(r"\d/$", before) \
                    or re.match(r"\s*(?:" + _MONTH_WORDS + r")\b",
                                after) \
                    or re.search(r"(?:" + _MONTH_WORDS + r")\s+$",
                                 before):
                continue
            if re.fullmatch(r"\d{4}", raw) \
                    and 1900 <= int(raw) <= 2099 \
                    and not re.search(
                        r"(?:\$|\u20ac|\u00a3|rp|usd|idr|eur)\s*$",
                        before) \
                    and not re.match(
                        r"\s*(?:dollars?|usd|rupiah|idr|euros?|eur)\b",
                        after):
                continue
        value = _number_token_value(raw)
        if suffix in ("k", "ribu", "rb"):
            value *= 1000
        elif suffix in ("m", "juta", "jt"):
            value *= 1000000
        values.append(value)
    # Shared scale across a range: "$4-5k" / "Rp4-5 juta" state
    # the first endpoint at the second figure's scale too, so a
    # claim of that endpoint is stated (then queued as a range,
    # never booked exact).
    for match in re.finditer(
            r"(\d+(?:[.,]\d+)?)\s*[-\u2013\u2014~]\s*"
            r"\d+(?:[.,]\d+)?\s*(k|m|juta|jt|ribu|rb)\b",
            lowered):
        first = _number_token_value(match.group(1))
        values.append(first * (1000 if match.group(2) in
                               ("k", "ribu", "rb") else 1000000))
    values.extend(v for v, _a, _b in _word_amounts(text))
    return values


_CURRENCY_BEFORE = (
    ("SGD", r"(?:s\$|sgd)"), ("AUD", r"(?:a\$|aud)"),
    ("HKD", r"(?:hk\$|hkd)"), ("NZD", r"(?:nz\$|nzd)"),
    ("CAD", r"(?:c\$|can\$|cad)"), ("USD", r"(?:us\$|usd|\$)"),
    ("EUR", r"(?:\u20ac|eur)"), ("GBP", r"(?:\u00a3|gbp)"),
    ("IDR", r"(?:rp\.?|idr)"), ("MYR", r"(?:rm|myr)"),
    ("THB", r"(?:\u0e3f|thb)"), ("PHP", r"(?:\u20b1|php)"),
    ("INR", r"(?:\u20b9|inr|rs\.?)"), ("JPY", r"(?:jpy|\u00a5)"),
    ("CNY", r"(?:cny|rmb)"), ("KRW", r"(?:\u20a9|krw)"),
    ("VND", r"vnd"), ("CHF", r"chf"),
)
_CURRENCY_AFTER = (
    ("SGD", r"singapore dollars?"), ("AUD", r"australian dollars?"),
    ("HKD", r"hong kong dollars?"), ("NZD", r"new zealand dollars?"),
    ("CAD", r"canadian dollars?"),
    ("USD", r"(?:us dollars?|dollars?|usd)"),
    ("EUR", r"(?:euros?|eur)"), ("GBP", r"gbp"),
    ("IDR", r"(?:rupiah|idr)"), ("MYR", r"(?:ringgit|myr)"),
    ("THB", r"(?:baht|thb)"), ("PHP", r"php"),
    ("INR", r"(?:rupees?|inr)"), ("JPY", r"(?:yen|jpy)"),
    ("CNY", r"(?:yuan|cny|rmb)"), ("KRW", r"krw"),
    ("VND", r"(?:dong|\u0111\u1ed3ng|vnd)"), ("CHF", r"chf"),
    ("SGD", r"sgd"), ("AUD", r"aud"), ("HKD", r"hkd"),
    ("NZD", r"nzd"), ("CAD", r"cad"),
)


def _stated_currencies(text, amount):
    """Currencies the message states for this exact amount: a
    marker adjacent to a number token equal to the claimed
    amount (Rp12,000, EUR 12,000, 12,000 rupiah, 12 juta).
    A marker beside a different figure states nothing here."""
    found = set()
    lowered = (text or "").casefold()
    for match in re.finditer(
            r"(\d{1,3}(?:[.,]\d{3})+(?:[.,]\d+)?|\d+(?:[.,]\d+)?)"
            r"\s*(k|m|juta|jt|ribu|rb)?\b", lowered):
        raw, suffix = match.group(1), match.group(2)
        value = _number_token_value(raw)
        if suffix in ("k", "ribu", "rb"):
            value *= 1000
        elif suffix in ("m", "juta", "jt"):
            value *= 1000000
        if abs(value - amount) >= 0.01:
            continue
        if suffix in ("juta", "jt", "ribu", "rb"):
            found.add("IDR")
        before = lowered[max(0, match.start(1) - 16):match.start(1)]
        after = lowered[match.end():match.end() + 24]
        for code, marker in _CURRENCY_BEFORE:
            if re.search(r"(?<![a-z])" + marker + r"\s*$", before):
                found.add(code)
                break
        for code, marker in _CURRENCY_AFTER:
            if re.match(r"\s*(?:" + marker + r")\b", after):
                found.add(code)
                break
    for value, start, end in _word_amounts(text):
        if abs(value - amount) >= 0.01:
            continue
        phrase = lowered[start:end]
        if re.search(r"\b(ribu|juta|miliar)\b", phrase):
            found.add("IDR")
        after_words = re.findall(r"[a-z]+", lowered[end:end + 24])
        if after_words and after_words[0] in _WORD_CURRENCY:
            found.add(_WORD_CURRENCY[after_words[0]])
        before = lowered[max(0, start - 16):start]
        for code, marker in _CURRENCY_BEFORE:
            if re.search(r"(?<![a-z])" + marker + r"\s*$", before):
                found.add(code)
                break
    return found


def _won_is_premature(text):
    """Live bark 2026-12-22: quote accepted, contract still to send,
    extraction said won. Won needs signed or paid stated in the same
    evidence. Pending contract/signing/acceptance wording without
    that proof is negotiation, whatever stage extraction claimed."""
    t = " " + _fold_quote(text or "") + " "
    negated = re.search(
        r"\b(not|n't|no|never|unsigned|awaiting|waiting|pending)\b"
        r"[^.]{0,24}\b(sign|signed|signature|paid|payment)\b", t)
    explicit = not negated and re.search(
        r"\b(signed|countersigned|paid)\b|"
        r"\b(payment|deposit|funds|invoice)\b[^.]{0,16}"
        r"\b(received|cleared|paid)\b|"
        r"\bsignature\b[^.]{0,16}\b(received|complete|done)\b", t)
    # Conditional signing is not signing (bark 2026-12-24): "if we
    # sign, budget is $4,500" and "once the contract is signed we
    # start" extracted as won and booked the deal closed. A
    # conditional clause blocks unless another clause states the
    # signing/payment as already done.
    # Clause-wise, because callers join evidence and source text
    # and the same conditional sentence can arrive twice; a
    # duplicated conditional clause is still conditional.
    clauses = re.split(r"[,;.!?\n]+", t)
    conditional = [c for c in clauses if re.search(
        r"\b(if|when|once)\b[^.]{0,40}"
        r"\b(sign|signed|signing|close|pay|paid)\b", c)]
    if conditional and not any(
            re.search(
                r"\b(signed|countersigned|paid)\b|"
                r"\b(payment|deposit|funds|invoice)\b[^.]{0,16}"
                r"\b(received|cleared|paid)\b", c)
            for c in clauses if c not in conditional):
        return True
    # Unsigned/verbal is not signed (bark 2026-12-24): "unsigned
    # contract", "verbal yes, contract to follow", "agreed in
    # principle", "handshake deal", and "PO pending" each stored
    # won, though won is signed or paid only. Strong pending
    # wording blocks even beside our own signature ("we signed,
    # waiting on them"); a stated payment still closes it.
    paid_stated = re.search(
        r"\bpaid\b|\b(payment|deposit|funds)\b[^.]{0,16}"
        r"\b(received|cleared)\b", t)
    if not paid_stated and re.search(
            r"\bunsigned\b|"
            r"\b(contract|agreement|paperwork)\b[^.]{0,24}"
            r"\bto (follow|come)\b|"
            r"\b(waiting|awaiting)\b[^.]{0,24}"
            r"\b(them|their|countersign\w*|signature)\b|"
            r"\bcountersignature\b[^.]{0,20}"
            r"\b(pending|awaiting|waiting|needed)\b|"
            r"\b(po|purchase order)\b[^.]{0,20}"
            r"\b(pending|awaiting|waiting|to come|to follow)\b", t):
        return True
    if not explicit and re.search(
            r"\bverbal(ly)?\b|\bhandshake\b|"
            r"\b(agreed|approved|agreement|approval)\b[^.]{0,20}"
            r"\bin principle\b|\bin principle\b[^.]{0,20}"
            r"\b(agreed|approved)\b", t):
        return True
    if explicit:
        return False
    if negated:
        # "contract not signed yet" with no other pending wording
        # still stored won before 2026-12-23: the negation itself is
        # the pending proof, no next-action phrase required.
        return True
    if re.search(
            r"\b(maybe|might|could|hopefully|hoping|plan|plans|"
            r"planning|intend|intends|will|shall|going to)\b"
            r"[^.]{0,24}\b(sign|signed|close|pay|paid)\b", t):
        return True
    return bool(re.search(
        r"\b(send|share|prepare|draft|review|return)\b[^.]{0,24}"
        r"\b(contract|agreement)\b|"
        r"\b(contract|agreement)\b[^.]{0,32}"
        r"\b(to sign|signing|signature|redlines|review)\b|"
        r"\b(sign|signing|signature)\b[^.]{0,20}"
        r"\b(pending|needed|requested|next|by|before)\b|"
        r"\bconfirm acceptance\b|\bclose (the )?deal\b", t))


def _lost_is_premature(text):
    """Adversarial bark 2026-12-23: "not decided yet, still
    evaluating", "budget paused, do not close this out, still
    want the rollout", and "rival for a small pilot only, the
    main rollout is still open" all extracted as stage lost and
    silently removed $26,000 of open pipeline, 0 questions. A
    lost claim whose own message says the deal is still open is
    not a loss yet. Bare pause or check-back wording alone does
    not block: a frozen budget can be a real loss, so the gate
    needs explicit still-open words."""
    t = " " + _fold_quote(text or "") + " "
    return bool(re.search(
        r"\b(not|n't|never|no)\b[^.]{0,20}"
        r"\b(decided|decision|lost|closed|chosen|picked)\b|"
        r"\bstill\b[^.]{0,24}"
        r"\b(evaluating|deciding|considering|reviewing|open|"
        r"interested|want|wants|in play|alive)\b|"
        r"\b(do not|don't|dont|please do not)\b[^.]{0,16}"
        r"\b(close|kill|write off)\b|"
        r"\bkeep\b[^.]{0,16}\b(this|it|the deal)\b[^.]{0,8}"
        r"\bopen\b|"
        r"\b(pilot|trial|phase one|first phase)\b[^.]{0,12}"
        r"\bonly\b[^.]{0,48}\bstill\b|"
        r"\bmain\b[^.]{0,24}\bstill open\b|"
        r"\bno decision\b[^.]{0,12}\byet\b|"
        r"\bdecision\b[^.]{0,16}\b(pending|still open)\b|"
        # Conditional loss is not a loss (bark 2026-12-24): "if
        # price stays we may choose another vendor" extracted as
        # lost and removed the open deal. A stated choice already
        # made ("we chose another vendor") carries no modal or
        # conditional marker and still stores lost.
        r"\b(may|might|could|if|unless)\b[^.]{0,40}"
        r"\b(choose|choosing|go with|going with|pick|select|"
        r"switch to)\b[^.]{0,24}"
        r"\b(another|other|rival|competitor|someone else)\b", t))


def _amount_is_conditional(text):
    """Live bark 2026-12-22: 'budget might stretch to $15,000, not
    sure yet, checking with my partner' silently replaced a stored
    $12,000. An approximate first budget ('around 8k') is a stated
    pipeline estimate and stores. A conditional change to an amount
    already on file is not a fact yet: it queues for the owner."""
    t = " " + _fold_quote(text or "") + " "
    return bool(re.search(
        r"\b(might|may|possibly|probably|tentative|tentatively|"
        r"not sure|unsure|check(ing)? with|pending approval|"
        r"if approved|subject to|hopefully|stretch to)\b|"
        # Approval-conditional: the amount itself waits on a
        # decision ("if finance approves", "depending on the
        # board"). A scope condition ("budget $10,100 if it can
        # be automated") states the budget for that scope and is
        # not conditional in this sense.
        r"\bif\b[^.]{0,40}\b(approv\w*|agree\w*|sign\w* off|"
        r"finance|partner|board)\b|"
        r"\bdepending on\b[^.]{0,30}\b(approv\w*|finance|board|"
        r"partner|budget)\b", t))


def _paid_is_partial(text):
    """Pro bark 2026-12-22: 'Paid the 50% deposit today, balance
    $3,000 on delivery' extracted as payment_status paid, so totals
    read collected $6,000, outstanding $0, and the balance chase
    vanished. The intake contract already says a deposit is not
    paid; the engine now enforces it. Full-payment wording in the
    same text ('balance paid in full', 'final payment') wins, so a
    closing payment after an earlier deposit still collects."""
    t = " " + _fold_quote(text or "") + " "
    if re.search(
            r"\b(paid|settled|cleared) in full\b|\bin full\b|"
            r"\bfully paid\b|\bpaid off\b|"
            r"\b(final|last|remaining) (payment|balance|instal?lment)\b"
            r"[^.]{0,24}\b(paid|received|cleared|settled)\b|"
            r"\bbalance (payment )?(paid|received|cleared|settled)\b|"
            r"\b(paid|received|cleared) (the )?"
            r"(final|last|remaining|balance)\b", t):
        return False
    return bool(re.search(
        r"\b(deposit|down ?payment|partial(ly)?|part payment|"
        r"instal?lment|first payment|half now)\b|"
        r"\bbalance\b[^.]{0,32}\b(due|owed|owing|on delivery|"
        r"remaining|outstanding|to pay|payable)\b|"
        r"\b\d{1,3}\s?%\b[^.]{0,24}\b(now|today|upfront|deposit)\b|"
        r"\b(rest|remainder|remaining)\b[^.]{0,24}"
        r"\b(due|owed|on delivery|later|after)\b", t))


def _paid_is_negated_or_future(text):
    """Adversarial bark 2026-12-23: "signed, not paid yet" and
    "signed, will pay next week" both extracted as paid stored
    collected in full and killed the chase. A paid claim needs a
    past payment stated in its own clause; a negated or future
    payment clause with no affirmative one blocks it. An earlier
    deposit plus a later balance paid in full still collects,
    because that later clause is affirmative."""
    clauses = re.split(r"[,;.!?\n]+", _fold_quote(text or ""))
    blocked = False
    for clause in clauses:
        c = " " + clause.strip() + " "
        negated = re.search(
            r"\b(not|n't|never|no|unpaid|yet to|still to)\b"
            r"[^.]{0,24}\b(pay|paid|payment)\b|"
            r"\b(pay|paid|payment)\b[^.]{0,16}"
            r"\b(pending|outstanding|overdue|due)\b|"
            # "payment not made yet" / "payment hasn't been sent"
            # (bark 2026-12-24): the negation sits after the
            # payment word, so the not-before-pay pattern missed
            # it and collected was stored in full.
            r"\b(payment|pay|paid)\b[^.]{0,20}"
            r"\b(not|n't|never)\b[^.]{0,16}"
            r"\b(made|sent|received|done|completed)\b|"
            r"\bnot yet\b[^.]{0,16}"
            r"\b(made|sent|received|paid)\b", c)
        future = re.search(
            r"\b(will|shall|going to|plan|plans|planning|intend|"
            r"intends|promise|promised|hoping|hope to)\b"
            r"[^.]{0,24}\b(pay|payment)\b|"
            r"\b(pay|payment)\b[^.]{0,24}"
            r"\b(next week|next month|tomorrow|later|on delivery)\b|"
            r"\b(if|when|once)\b[^.]{0,24}"
            r"\b(pay|paid|payment)\b",
            c)
        affirmative = re.search(
            r"\b(paid|received|cleared|settled)\b", c) \
            and not negated and not future
        if affirmative:
            return False
        if negated or future:
            blocked = True
    return blocked


def _superseded_amount(text, amt):
    """Adversarial bark 2026-12-23: 'List price $12,000, agreed
    $10,000 after discount' extracted as $12,000 booked the list
    price silently; '$500 per seat, $10,000 total' booked $500;
    '$9,000 in 3 installments of $3,000' booked one installment.
    The amount gate only checked the figure was stated somewhere
    in the quote, not that the same message had superseded it or
    named it a part. When the booked figure is marked list/was/
    per-unit/installment/part-payment and the message states a
    different agreed/total/now figure, return that figure so
    intake can
    re-apply with it. A figure stated with no rival total (a
    plain monthly retainer, a tax-exclusive fee beside its
    tax-inclusive total) is untouched: both readings are honest
    there, and only an explicit supersede/part marker plus an
    explicit agreed/total rival makes the booking a lie."""
    t = _fold_quote(text or "")
    tokens = []
    for match in re.finditer(
            r"(\d{1,3}(?:[.,]\d{3})+(?:[.,]\d+)?|\d+(?:[.,]\d+)?)"
            r"\s*(k|m|juta|jt|ribu|rb)?\b", t):
        raw, suffix = match.group(1), match.group(2)
        after = t[match.end(1):match.end(1) + 24]
        if after.lstrip().startswith("%") or re.match(
                r"\s*(?:instal?lments?|seats?|users?|licen[cs]es?|"
                r"months?|years?|people|items?|units?)\b", after):
            continue
        if not suffix and re.fullmatch(r"\d{4}", raw) \
                and 1900 <= int(raw) <= 2099:
            continue
        value = _number_token_value(raw)
        if suffix in ("k", "ribu", "rb"):
            value *= 1000
        elif suffix in ("m", "juta", "jt"):
            value *= 1000000
        tokens.append({"value": value, "start": match.start(1),
                       "end": match.end(1), "suffix": suffix})
    for i, tok in enumerate(tokens):
        prev_end = tokens[i - 1]["end"] if i else 0
        next_start = tokens[i + 1]["start"] \
            if i + 1 < len(tokens) else len(t)
        before = " " + t[prev_end:tok["start"]] + " "
        after = " " + t[tok["end"]:next_start] + " "
        before_wide = " " + t[max(0, tok["start"] - 56):tok["start"]] + " "
        tok["part"] = bool(
            re.search(r"\b(list( price)?|was|originally|"
                      r"before (the )?discount|discounted from|"
                      r"reduced from|down from|instal?lments? of|"
                      r"each instal?lment( of)?|"
                      # Discount/promo old price + savings figure
                      # (bark 2026-12-24): '20% off the $5,000
                      # package, so $4,000 total', 'normal price
                      # $5,000' beside a promo price, 'diskon dari
                      # Rp20jt jadi Rp16jt', 'harga coret Rp20jt,
                      # bayar Rp16jt' booked the crossed-out price;
                      # 'save $1,000 ... pay $4,000' booked the
                      # saving as the deal. Only a stated agreed
                      # rival makes it a lie, so a lone discounted
                      # figure with no rival still stores.
                      r"off the|normal price|regular price|"
                      r"harga (normal|coret|awal)|diskon dari|"
                      r"save|hemat|discount|diskon|coupon|kupon|"
                      r"potongan)\b[^.]{0,24}$",
                      before_wide)
            or re.search(r"^\s*(list( price)?|per (seat|user|"
                         r"licen[cs]e|month)|/ ?(seat|user|month)|"
                         r"each\b|per instal?lment|"
                         r"minus|less|dikurangi|coupon|kupon|off\b)"
                         r"\b", after))
        # Part-payment figure (bark 2026-12-24): '$5,000 deposit
        # on a $20,000 project', 'first payment $1,000 of $5,000
        # total', 'DP Rp5jt dari total Rp20jt' booked the part as
        # the whole deal, understating pipeline 2-5x while the
        # message named the total. The marker must sit directly
        # before the figure (deposit/down payment/balance/DP) or
        # directly after it ('$5,000 deposit'); a comma breaks
        # the after form so 'total $5,000, deposit $1,000' never
        # marks the total. Only a larger stated rival makes it
        # a lie, so claiming the total itself is untouched.
        tok["part_payment"] = bool(
            re.search(r"\b(deposit|down ?payment|first payment|"
                      r"initial payment|balance( remaining)?|"
                      r"remaining( balance)?|uang muka|dp|"
                      r"cicilan|angsuran|pelunasan)\b"
                      r"[^.]{0,24}$", before)
            or re.search(r"^\s*(as (a|the) )?(deposit|"
                         r"down ?payment|balance|remaining|"
                         r"uang muka)\b", after))
        # Competitor-quote figure (bark 2026-12-24): 'competitor
        # quoted $8,000, our quote is $10,000', 'another vendor
        # offered $8,000, budget is $10,000', 'quote of $12,000
        # from someone else, we can do $10,000', 'vendor lain
        # nawar Rp40jt, budget kami Rp50jt' booked the rival's
        # price as our pipeline. Marker must sit in the same
        # clause directly before the figure (a comma breaks it,
        # so 'competitor was cheaper, budget is $10,000' never
        # marks the budget) or directly after it ('from someone
        # else'). Only a different stated figure beside it makes
        # it a lie.
        tok["competitor"] = bool(
            re.search(r"\b(competitor|rival|another vendor|"
                      r"other vendor|someone else|"
                      r"kompetitor|pesaing|vendor lain|"
                      r"pihak lain|agency lain|toko lain)\b"
                      r"[^.,]{0,28}$", before)
            or re.search(r"^\s*(from (someone else|another "
                         r"vendor|the competitor|a rival)|"
                         r"dari (vendor lain|kompetitor|"
                         r"pesaing|pihak lain))\b", after))
        tok["ours"] = bool(
            re.search(r"\b(our (quote|price|offer)|budget|"
                      r"we can do|penawaran kami|harga kami|"
                      r"budget kami|dari kami)\b[^.,]{0,24}$",
                      before))
        tok["agreed"] = bool(
            re.search(r"\b(agreed|now|total( payable)?|payable|"
                      r"final( price)?|after (the )?discount|"
                      r"discounted to|reduced to|down to|"
                      r"brings it to|comes to|promo price|"
                      r"harga promo|pay|bayar|jadi)\b"
                      r"[^.]{0,24}$", before)
            or re.search(r"=\s*\$?\s*$", before)
            or re.search(r"^\s*(total|agreed|after (the )?"
                         r"discount|for the (year|contract|"
                         r"project))\b", after))
    booked_part = any(abs(tok["value"] - amt) < 0.01 and tok["part"]
                      for tok in tokens)
    booked_agreed = any(abs(tok["value"] - amt) < 0.01
                        and tok["agreed"] for tok in tokens)
    if not booked_agreed and any(
            abs(tok["value"] - amt) < 0.01 and tok["part_payment"]
            for tok in tokens):
        larger = [tok for tok in tokens
                  if tok["value"] > amt + 0.01]
        agreed_larger = [tok for tok in larger if tok["agreed"]]
        if agreed_larger:
            return agreed_larger[0]["value"]
        if larger:
            return max(tok["value"] for tok in larger)
    if not booked_agreed and not any(
            abs(tok["value"] - amt) < 0.01 and tok["ours"]
            for tok in tokens) and any(
            abs(tok["value"] - amt) < 0.01 and tok["competitor"]
            for tok in tokens):
        # Rival must look like money, never a day number:
        # 'competitor quoted $8,000, send by 26 Dec' has no
        # ours figure, and 26 is a date, not a rival total.
        rivals = [tok for tok in tokens
                  if abs(tok["value"] - amt) >= 0.01
                  and not tok["competitor"]
                  and (tok.get("suffix") or tok["value"] >= 100)]
        ours = [tok for tok in rivals
                if tok["ours"] or tok["agreed"]]
        if ours:
            return ours[0]["value"]
        if rivals:
            return rivals[0]["value"]
    if not booked_part or booked_agreed:
        return None
    for tok in tokens:
        if tok["agreed"] and abs(tok["value"] - amt) >= 0.01:
            return tok["value"]
    # 'discounted from $12,000 to $10,000': the rival carries no
    # agreed marker of its own, only the 'to' after a superseded
    # figure. That 'to' figure is the agreed one.
    for i, tok in enumerate(tokens[:-1]):
        if abs(tok["value"] - amt) < 0.01 and tok["part"]:
            nxt = tokens[i + 1]
            between = t[tok["end"]:nxt["start"]]
            if re.search(r"\bto\s*\$?\s*$", between) \
                    and abs(nxt["value"] - amt) >= 0.01:
                return nxt["value"]
    return None

def _amount_is_negated(text, amt):
    """Adversarial bark 2026-12-24: 'budget is NOT $4,500, we
    cannot do that' extracted as amount 4500 stored a $4,500
    proposal, the exact figure the customer ruled out. The
    amount gate checked the figure was stated, never that the
    message stated it as not the amount. When every occurrence
    of the claimed figure is directly negated in its clause
    ('not $4,500', "isn't 4.5k", 'bukan Rp4,5 juta', 'cannot
    do $4,500'), the booking is a money lie. One affirmative
    occurrence of the same figure ('not $4,500 for phase one,
    $4,500 for phase two') stores. 'Not only', 'no less than'
    and 'not more than' affirm or cap the figure, never negate
    it, so they are excluded."""
    t = _fold_quote(text or "")
    found = negated = 0
    for match in re.finditer(
            r"(\d{1,3}(?:[.,]\d{3})+(?:[.,]\d+)?|\d+(?:[.,]\d+)?)"
            r"\s*(k|m|juta|jt|ribu|rb)?\b", t):
        raw, suffix = match.group(1), match.group(2)
        value = _number_token_value(raw)
        if suffix in ("k", "ribu", "rb"):
            value *= 1000
        elif suffix in ("m", "juta", "jt"):
            value *= 1000000
        if abs(value - amt) >= 0.01:
            continue
        found += 1
        clause_start = max(t.rfind(c, 0, match.start(1))
                           for c in ".,;!?\n") + 1
        before = " " + t[clause_start:match.start(1)] + " "
        if re.search(r"\b(not only|not just|no less than|"
                     r"not less than|not more than|no more than)\b"
                     r"[^.]{0,16}$", before):
            continue
        if re.search(
                r"\b(not|n't|never|no longer|bukan|tidak|"
                r"nggak|gak|cannot|can't|cant|won't|wont)\b"
                r"[^.]{0,24}$", before):
            negated += 1
    for value, start, _end in _word_amounts(text):
        if abs(value - amt) >= 0.01:
            continue
        found += 1
        clause_start = max(t.rfind(c, 0, start)
                           for c in ".,;!?\n") + 1
        before = " " + t[clause_start:start] + " "
        if re.search(r"\b(not only|not just|no less than|"
                     r"not less than|not more than|no more than)\b"
                     r"[^.]{0,16}$", before):
            continue
        if re.search(
                r"\b(not|n't|never|no longer|bukan|tidak|"
                r"nggak|gak|cannot|can't|cant|won't|wont)\b"
                r"[^.]{0,24}$", before):
            negated += 1
    return found > 0 and negated == found


def _amount_is_reversed(text, amt):
    """Adversarial bark 2026-12-24: 'we refunded $5,000, deal
    cancelled', '$5,000 chargeback', 'issued a $5,000 credit
    note' and 'dana Rp5 juta sudah kami refund, proyek batal'
    all booked the figure as open pipeline, so money that flowed
    back (or a deal that died) inflated the morning list. When
    every occurrence of the claimed figure sits in a sentence
    stating a refund, chargeback, credit note, money returned,
    or the deal/project/contract cancelled, it is not open
    money. A refund policy, a refundable or non-refundable
    deposit, a cancellation fee, a hypothetical cancel, and a
    cancelled meeting are honest open money and store; one clean
    occurrence of the same figure wins. Stage lost is the honest
    home for this figure and is exempted by the caller."""
    t = _fold_quote(text or "")
    spans = []
    for match in re.finditer(
            r"(\d{1,3}(?:[.,]\d{3})+(?:[.,]\d+)?|\d+(?:[.,]\d+)?)"
            r"\s*(k|m|juta|jt|ribu|rb)?\b", t):
        raw, suffix = match.group(1), match.group(2)
        value = _number_token_value(raw)
        if suffix in ("k", "ribu", "rb"):
            value *= 1000
        elif suffix in ("m", "juta", "jt"):
            value *= 1000000
        if abs(value - amt) < 0.01:
            spans.append((match.start(1), match.end(1)))
    for value, start, end in _word_amounts(text):
        if abs(value - amt) < 0.01:
            spans.append((start, end))
    if not spans:
        return False
    for start, end in spans:
        lo = max(t.rfind(c, 0, start) for c in ".;!?\n") + 1
        ends = [t.find(c, end) for c in ".;!?\n"]
        ends = [e for e in ends if e != -1]
        hi = min(ends) if ends else len(t)
        sent = t[lo:hi]
        near = t[max(lo, start - 64):min(hi, end + 64)]
        clean = re.sub(
            r"\b(non[- ]?refundable|refundable|refund policy|"
            r"refund terms|cancellation fee|cancel fee|"
            r"biaya pembatalan)\b", " ", near)
        reversed_here = bool(re.search(
            r"\b(refunded|refunding|refund|chargeback|"
            r"credit note|paid back|pay back|money back|"
            r"returned the|dikembalikan|uang kembali|"
            r"dana kembali)\b", clean))
        if not reversed_here and re.search(
                r"\b(cancelled|canceled|batal|dibatalkan)\b",
                sent) and not re.search(
                r"\b(if|may|might|kalau|jika)\b[^.;]{0,32}"
                r"\b(cancel|batal)", sent) and not re.search(
                r"\b(cancelled|canceled) (the )?"
                r"(meeting|call|visit|demo)\b", sent):
            reversed_here = bool(re.search(
                r"\b(deal|project|contract|order|proyek|"
                r"kontrak|pesanan)\b", sent)) or \
                t.find("cancel", lo, hi) > start or \
                t.find("batal", lo, hi) > start
        if not reversed_here:
            return False
    return True


def _amount_is_range(text, amt):
    """Adversarial bark 2026-12-24: 'budget is between $4,000 and
    $5,000' stored whichever endpoint extraction picked as an
    exact $4,000 or $5,000 pipeline, queued nothing; '$4,500-
    $5,000' booked the endpoint the same way. A range is
    not an amount yet: the deal, person, and promise store, the
    amount queues as one owner question, and only the owner's
    answer books a figure. An approximate budget ('around
    $4,500') stays a stated estimate and stores, and one plain
    exact occurrence of the same figure ('between $4,000 and
    $5,000 for phase one, $4,000 agreed for phase two') wins.
    Equal endpoints are exact. A discounted-from/to pair is the
    superseded gate's, checked before this one. Same class,
    bark 2026-12-24: an undecided choice ('either $4,000 basic
    or $6,000 pro, client has not chosen yet', 'option A
    $4,000, option B $6,000') booked whichever option
    extraction picked as agreed pipeline; labelled
    alternatives queue the same way, and a chosen figure
    repeated plainly ('they chose the $6,000 pro') still wins."""
    t = _fold_quote(text or "")
    tokens = []
    for match in re.finditer(
            r"(\d{1,3}(?:[.,]\d{3})+(?:[.,]\d+)?|\d+(?:[.,]\d+)?)"
            r"\s*(k|m|juta|jt|ribu|rb)?\b", t):
        raw, suffix = match.group(1), match.group(2)
        value = _number_token_value(raw)
        mult = 1
        if suffix in ("k", "ribu", "rb"):
            mult = 1000
        elif suffix in ("m", "juta", "jt"):
            mult = 1000000
        tokens.append({"value": value * mult, "raw_value": value,
                       "mult": mult, "start": match.start(1),
                       "end": match.end()})
    for value, start, end in _word_amounts(text):
        tokens.append({"value": value, "raw_value": value,
                       "mult": 1, "start": start, "end": end})
    tokens.sort(key=lambda tok: tok["start"])
    # Shared scale: "$4-5k" and "Rp4-5 juta" state 4,000-5,000
    # and 4,000,000-5,000,000; the bare first figure borrows the
    # second figure's scale across a range connector.
    for i in range(len(tokens) - 1):
        a, b = tokens[i], tokens[i + 1]
        between = re.sub(r"\b(rp|usd|idr|eur|sgd)\b", "",
                         t[a["end"]:b["start"]]).strip(" $\u20ac\u00a3.")
        if a["mult"] == 1 and b["mult"] > 1 and re.fullmatch(
                r"[-\u2013\u2014~]|to|and|or|sampai|hingga|dan|atau",
                between):
            a["value"] = a["raw_value"] * b["mult"]
            a["mult"] = b["mult"]
    found = bounded = 0
    for i, tok in enumerate(tokens):
        if abs(tok["value"] - amt) >= 0.01:
            continue
        found += 1
        ranged = False
        for j in (i - 1, i + 1):
            if not 0 <= j < len(tokens):
                continue
            other = tokens[j]
            if abs(other["value"] - amt) < 0.01:
                continue
            lo, hi = (other, tok) if j < i else (tok, other)
            between = re.sub(
                r"\b(rp|usd|idr|eur|sgd)\b", "",
                t[lo["end"]:hi["start"]]).strip(" $\u20ac\u00a3.")
            # Labelled alternatives carry short words around the
            # connector: 'basic or', 'or pro', 'atau paket pro',
            # ', option b'. A sentence break between the figures
            # is two statements, not one choice, so it never
            # queues here; the label span stays short.
            alt = re.sub(r"\s+", " ",
                         between.strip(" ,;")).strip()
            alternative = (
                "." not in between and ";" not in between
                and len(alt) <= 48 and (
                    re.fullmatch(
                        r"(?:[a-z][a-z' -]{0,30}?\s)?(?:or|atau)"
                        r"(?:\s[a-z][a-z' -]{0,30})?", alt)
                    or re.fullmatch(
                        r"(?:option|paket|package|plan|tier)"
                        r"\s*[a-z0-9]?", alt)))
            if (re.fullmatch(
                    r"[-\u2013\u2014~]|to|and|or|sampai|hingga|"
                    r"dan|atau", between) or alternative) and \
                    _superseded_amount(t, other["value"]) is None:
                ranged = True
        if ranged:
            bounded += 1
    return found > 0 and bounded == found


def _amount_is_rate_with_quantity(text, amt):
    """Adversarial bark 2026-12-24: '$500 a month for 12 months'
    stored an exact $500 pipeline, '$200 per seat for 30 seats'
    stored $200, 'two sites at $4,500 each' stored $4,500. The
    superseded gate only fires when a rival total is stated; a
    rate whose quantity or duration is also stated has a known
    multiplier, so booking the rate as the whole deal understates
    the pipeline by that factor. The deal, person, and promise
    store, the amount queues as one owner question, and only the
    owner's answer books the total. A plain rate with no quantity
    ('$500 a month', '$150 an hour') stays untouched: booking the
    retainer itself is an honest reading there. A total stated for
    the period ('$6,000 for the year') carries no rate marker and
    stores."""
    t = _fold_quote(text or "")
    unit = (r"(?:months?|years?|weeks?|days?|hours?|seats?|users?|"
            r"licen[cs]es?|sites?|units?|people|items?|bulan|tahun|"
            r"minggu|hari|jam|orang|pengguna)")
    qty_word = (r"(?:two|three|four|five|six|seven|eight|nine|ten|"
                r"eleven|twelve|dua|tiga|empat|lima|enam|tujuh|"
                r"delapan|sembilan|sepuluh)")
    quantity = bool(re.search(
        r"\b(?:for|selama|x)\s*(?:\d+|" + qty_word + r")\s*"
        + unit + r"\b"
        r"|\b(?:\d+|" + qty_word + r")\s+" + unit + r"\b"
        # Installment count is a quantity too, bark 2026-12-24:
        # 'pay in 3 installments of $2,000' booked one
        # installment as the whole deal, understating pipeline
        # by the stated multiplier.
        r"|\b(?:\d+|" + qty_word + r")\s+(?:installments?|"
        r"payments?|cicilan|angsuran)\b"
        r"|\b(?:\d+|" + qty_word + r")\s+kali\s+"
        r"(?:cicilan|angsuran|bayar)\b"
        r"|\bfor both\b|\bkeduanya\b"
        r"|\bx\s*\d+\b|\b\d+\s*x\b", t))
    if not quantity:
        return False
    found = rated = 0
    for match in re.finditer(
            r"(\d{1,3}(?:[.,]\d{3})+(?:[.,]\d+)?|\d+(?:[.,]\d+)?)"
            r"\s*(k|m|juta|jt|ribu|rb)?\b", t):
        raw, suffix = match.group(1), match.group(2)
        value = _number_token_value(raw)
        if suffix in ("k", "ribu", "rb"):
            value *= 1000
        elif suffix in ("m", "juta", "jt"):
            value *= 1000000
        if abs(value - amt) >= 0.01:
            continue
        found += 1
        after = t[match.end():match.end() + 32]
        before = t[max(0, match.start(1) - 32):match.start(1)]
        if re.match(r"\s*(?:per|a|an)\s+" + unit + r"\b", after) \
                or re.match(r"\s*/\s*(?:mo|yr|hr|" + unit + r")\b",
                            after) \
                or re.match(r"\s*each\b", after) \
                or re.match(r"\s*(?:monthly|yearly|hourly|weekly"
                            r"|daily|bulanan|tahunan|mingguan"
                            r"|harian)\b", after) \
                or re.search(r"\b(?:monthly|yearly|hourly|weekly"
                             r"|daily|bulanan|tahunan|mingguan"
                             r"|harian)\b[^.]{0,20}$", before) \
                or re.search(r"\bper\s+" + unit +
                             r"\s*[:\-]?\s*$", before) \
                or re.search(
                    r"\b(?:installments?|payments?|cicilan|"
                    r"angsuran)\s+(?:of|sebesar|@)?\s*[:\-]?\s*"
                    r"(?:\$|rp|usd|idr)?\s*$",
                    before):
            rated += 1
    return found > 0 and rated == found


def _amount_is_commission_base(text, amt):
    """Adversarial bark 2026-12-24: '10% commission on a $50,000
    sale' booked $50,000 as open pipeline and 'komisi 10% dari
    penjualan Rp50jt' booked Rp50,000,000. The seller's money is
    the percent; the figure after on/of/dari is the base it is
    taken from, so booking it inflates the forecast by the
    inverse of the rate. The deal, person, and promise store,
    the amount queues as one owner question, and only the
    owner's answer books the commission. A stated commission
    figure ('commission is $5,000 on a $50,000 sale', claimed
    $5,000) carries no percent before it and stores; a plain
    deal amount with commission mentioned later stores."""
    t = _fold_quote(text or "")
    if not re.search(r"\b(commission|komisi|referral fee|"
                     r"finder'?s fee)\b", t):
        return False
    found = based = 0
    for match in re.finditer(
            r"(\d{1,3}(?:[.,]\d{3})+(?:[.,]\d+)?|\d+(?:[.,]\d+)?)"
            r"\s*(k|m|juta|jt|ribu|rb)?\b", t):
        raw, suffix = match.group(1), match.group(2)
        value = _number_token_value(raw)
        if suffix in ("k", "ribu", "rb"):
            value *= 1000
        elif suffix in ("m", "juta", "jt"):
            value *= 1000000
        if abs(value - amt) >= 0.01:
            continue
        found += 1
        before = t[max(0, match.start(1) - 72):match.start(1)]
        if re.search(
                r"(?:\d+(?:[.,]\d+)?\s*%|\b(?:ten|five|"
                r"fifteen|twenty|sepuluh|lima)\s+"
                r"(?:percent|persen)\b)[^.]{0,40}?"
                r"\b(?:on|of|from|dari|atas)\s+"
                r"(?:a\s+|the\s+|penjualan\s+|sale\s+|"
                r"deal\s+)?(?:\$|rp|usd|idr|eur|sgd)?\s*$",
                before) and re.search(
                r"\b(commission|komisi|referral fee|"
                r"finder'?s fee)\b", before):
            based += 1
    return found > 0 and based == found


def _amount_is_historical_spend(text, amt):
    """Adversarial bark 2026-12-24 (freeze): 'last year we paid
    $5,000 for the old site, new project scope Friday' booked
    $5,000 as current open pipeline, even beside 'budget for
    the new one is $7,000'. Past spend is context a seller
    forwards, not this deal's money. When every occurrence of
    the claimed figure sits in a clause marked past (last or
    previous year/project, previously, tahun lalu, old
    site/vendor, spent with another agency), the deal and
    promise store and the amount queues as one owner question;
    plain yes cannot book it. A current occurrence of the same
    figure ('budget is $5,000, last year we spent $3,000', or
    'same price again') stores."""
    t = _fold_quote(text or "")
    if re.search(r"\b(same price|same amount|harga sama|"
                 r"renew(s|ing|al)? at the same)\b", t):
        return False
    found = historical = 0
    for match in re.finditer(
            r"(\d{1,3}(?:[.,]\d{3})+(?:[.,]\d+)?|\d+(?:[.,]\d+)?)"
            r"\s*(k|m|juta|jt|ribu|rb)?\b", t):
        raw, suffix = match.group(1), match.group(2)
        value = _number_token_value(raw)
        if suffix in ("k", "ribu", "rb"):
            value *= 1000
        elif suffix in ("m", "juta", "jt"):
            value *= 1000000
        if abs(value - amt) >= 0.01:
            continue
        found += 1
        start = max(t.rfind(c, 0, match.start(1))
                    for c in ",;.\n") + 1
        ends = [t.find(c, match.end(1)) for c in ",;.\n"]
        ends = [e for e in ends if e >= 0]
        clause = t[start:min(ends) if ends else len(t)]
        if re.search(
                r"\b(last|previous|prior|earlier) "
                r"(year|month|project|contract|site|vendor|"
                r"agency|time)\b"
                r"|\b(previously|formerly|in the past|"
                r"years ago|tahun lalu|bulan lalu|sebelumnya|"
                r"dulu)\b"
                r"|\bold (site|vendor|agency|contract|project|"
                r"system|website)\b"
                r"|\b(spent|paid|bayar|dibayar)\b[^.]{0,40}"
                r"\b(another|other|old|lama|sebelumnya)\b"
                r"|\b(website|site|situs) lama\b", clause):
            historical += 1
    return found > 0 and historical == found


def _amount_is_context_money(text, amt):
    """Adversarial bark 2026-12-24 (freeze): a competitor quote
    ($9,000 / kompetitor Rp80jt), a friend's closed $20,000, an
    example $10,000 package, and $500,000 annual revenue all
    booked as this deal's open pipeline. Context money a buyer
    forwards to pressure or illustrate is not this deal's
    amount. When every occurrence of the claimed figure sits
    in a clause marked competitor, third-party, example, or
    revenue, the deal and promise store and the amount queues
    as one owner question; plain yes cannot book it. A budget
    or agreed occurrence of the same figure stores. Freeze
    follow-up bark 2026-12-24 10:08 WIB: company finance
    figures (salary budget, raised funding, office rent,
    market size, sales target) booked the same way, so those
    clauses queue too; a stated budget beside them still
    stores."""
    t = _fold_quote(text or "")
    found = context = 0
    for match in re.finditer(
            r"(\d{1,3}(?:[.,]\d{3})+(?:[.,]\d+)?|\d+(?:[.,]\d+)?)"
            r"\s*(k|m|juta|jt|ribu|rb)?\b", t):
        raw, suffix = match.group(1), match.group(2)
        value = _number_token_value(raw)
        if suffix in ("k", "ribu", "rb"):
            value *= 1000
        elif suffix in ("m", "juta", "jt"):
            value *= 1000000
        if abs(value - amt) >= 0.01:
            continue
        found += 1
        start = max(t.rfind(c, 0, match.start(1))
                    for c in ",;.\n") + 1
        ends = [t.find(c, match.end(1)) for c in ",;.\n"]
        ends = [e for e in ends if e >= 0]
        clause = t[start:min(ends) if ends else len(t)]
        if re.search(
                r"\b(competitor|kompetitor|pesaing)\b"
                r"|\b(another|other) (agency|vendor|company|"
                r"firm|freelancer|quote|offer|bidder)\b"
                r"|\b(agensi|vendor|perusahaan) lain\b"
                r"|\b(beat|match) (the|that|their|a) "
                r"(quote|price|offer)\b"
                r"|\bfor example\b|\bas an example\b"
                r"|\bhypothetically\b|\bmisalnya\b"
                r"|\bcontohnya\b"
                r"|\b(revenue|omzet|omset|turnover)\b"
                r"|\bannual sales\b|\bpenjualan tahunan\b"
                r"|\b(salary|salaries|payroll|gaji|upah)\b"
                r"|\b(office|kantor) (rent|sewa)\b"
                r"|\b(rent|sewa) (is|sebesar|per)\b"
                r"|\braised\b[^.]{0,40}\b(funding|seed|"
                r"round|capital)\b"
                r"|\b(funding|pendanaan|valuation|valuasi|"
                r"market size|ukuran pasar)\b"
                r"|\b(sales target|target penjualan|quota|"
                r"kuota penjualan)\b"
                r"|\b(my|a|his|her|their) friend\b[^.]{0,60}"
                r"\b(closed|paid|spent|deal|charged|got)\b"
                r"|\bteman (saya|ku)\b[^.]{0,60}"
                r"\b(bayar|deal|tutup|dapat)\b", clause):
            context += 1
    return found > 0 and context == found


def _amount_is_rejected_quote(text, amt):
    """Adversarial bark 2026-12-24 (freeze): '$10,000 is too
    expensive', 'they rejected our $10,000 quote', 'no budget
    of $10,000', 'Rp100 juta kemahalan', and 'penawaran
    Rp100 juta ditolak' all booked the refused price as open
    pipeline. A price the client already turned down is not
    forecast money. When every occurrence of the claimed
    figure sits in a clause marked refused, too expensive,
    or no budget, the deal and promise store and the amount
    queues as one owner question; plain yes cannot book it.
    An agreed or budget occurrence of the same figure, and a
    different stated budget beside the refused figure, store."""
    t = _fold_quote(text or "")
    found = refused = 0
    for match in re.finditer(
            r"(\d{1,3}(?:[.,]\d{3})+(?:[.,]\d+)?|\d+(?:[.,]\d+)?)"
            r"\s*(k|m|juta|jt|ribu|rb)?\b", t):
        raw, suffix = match.group(1), match.group(2)
        value = _number_token_value(raw)
        if suffix in ("k", "ribu", "rb"):
            value *= 1000
        elif suffix in ("m", "juta", "jt"):
            value *= 1000000
        if abs(value - amt) >= 0.01:
            continue
        found += 1
        start = max(t.rfind(c, 0, match.start(1))
                    for c in ",;.\n") + 1
        ends = [t.find(c, match.end(1)) for c in ",;.\n"]
        ends = [e for e in ends if e >= 0]
        clause = t[start:min(ends) if ends else len(t)]
        if re.search(
                r"\b(too expensive|too pricey|too much|"
                r"over (our|the) budget|out of (our|the) "
                r"budget|beyond (our|the) budget)\b"
                r"|\b(rejected|declined|refused|turned down|"
                r"passed on)\b[^.]{0,40}\b(quote|price|"
                r"offer|proposal|penawaran|harga)\b"
                r"|\b(quote|price|offer|proposal|penawaran|"
                r"harga)\b[^.]{0,40}\b(rejected|declined|"
                r"refused|turned down|ditolak)\b"
                r"|\bno budget\b|\b(don't|do not|doesn't|"
                r"does not|haven't|have not) have (a |the )?"
                r"(budget|anggaran)\b"
                r"|\b(kemahalan|terlalu mahal|di luar "
                r"(budget|anggaran)|tidak ada (budget|"
                r"anggaran)|nggak ada (budget|anggaran)|"
                r"ditolak|menolak penawaran)\b", clause):
            refused += 1
    return found > 0 and refused == found


def _amount_is_non_deal_figure(text, amt):
    """Adversarial bark 2026-12-24 10:28 WIB (freeze): savings,
    a discount, tax, a late penalty, a bank loan, a credit
    limit, insurance cover, and a grant ($10,000 each;
    hemat/diskon/pajak Rp100 juta) all booked as open
    pipeline. A figure around a deal is not its price. When
    every occurrence sits in a clause marked as one of those,
    the deal and promise store and the amount queues; plain
    yes cannot book it. A budget, agreed, or discounted-price
    total occurrence of the same figure stores."""
    t = _fold_quote(text or "")
    found = marked = 0
    for match in re.finditer(
            r"(\d{1,3}(?:[.,]\d{3})+(?:[.,]\d+)?|\d+(?:[.,]\d+)?)"
            r"\s*(k|m|juta|jt|ribu|rb)?\b", t):
        raw, suffix = match.group(1), match.group(2)
        value = _number_token_value(raw)
        if suffix in ("k", "ribu", "rb"):
            value *= 1000
        elif suffix in ("m", "juta", "jt"):
            value *= 1000000
        if abs(value - amt) >= 0.01:
            continue
        found += 1
        start = max(t.rfind(c, 0, match.start(1))
                    for c in ",;.\n") + 1
        ends = [t.find(c, match.end(1)) for c in ",;.\n"]
        ends = [e for e in ends if e >= 0]
        clause = t[start:min(ends) if ends else len(t)]
        if re.search(
                r"\b(discounted|after discount|harga setelah "
                r"diskon)\b[^.]{0,30}\b(price|total|harga)\b"
                r"|\b(price|total|harga)\b[^.]{0,20}"
                r"\b(after discount|setelah diskon)\b", clause):
            continue
        # The agreed figure beside the marker stores: "agreed
        # $10,000 after discount", "diskon dari Rp20jt jadi
        # Rp16jt" (16jt), "20% discount on $5,000 package",
        # "fee $10,000 plus 11% VAT". A percent marker names a
        # rate, not this figure; jadi/agreed/pay before the
        # figure names it the price.
        rel = match.start(1) - start
        before, after = clause[:rel], clause[rel:]
        if re.search(
                r"\b(agreed|total|jadi|pay|bayar|now|sekarang|"
                r"final)\b[^,;.]{0,25}$", before):
            continue
        if re.search(r"^[^,;.]{0,40}\b(after discount|"
                     r"setelah diskon)\b", after):
            continue
        if re.search(r"\d+\s*%\s*(discount|diskon|off|vat|"
                     r"tax|pajak)\b", clause):
            continue
        if re.search(
                r"\b(save|saves|saving|savings|hemat|"
                r"penghematan|menghemat)(nya)?\b"
                r"|\b(discount|diskon|potongan harga)(nya)?\b"
                r"|\b(tax|vat|pajak|ppn)(nya)?\b"
                r"|\b(penalty|penalties|denda)(nya)?\b"
                r"|\b(loan|pinjaman|utang bank|hutang bank)(nya)?\b"
                r"|\b(credit limit|limit kredit|plafon)\b"
                r"|\b(insurance|asuransi)(nya)?\b"
                r"|\b(grant|hibah|beasiswa)(nya)?\b", clause):
            marked += 1
    return found > 0 and marked == found


def _amount_is_count_figure(text, amt):
    """Adversarial bark 2026-12-24 10:38 WIB (freeze):
    "10,000 users/followers/downloads/employees" and
    "10.000 pengguna/pengikut" booked $10,000 open pipeline.
    A headcount is not money. When every occurrence of the
    claimed figure is immediately followed by a count noun
    and none carries a currency marker, the deal and promise
    store and the amount queues; plain yes cannot book it.
    A money occurrence of the same figure beside the count
    ("budget $10,000 for 10,000 users") stores."""
    t = _fold_quote(text or "")
    found = counted = 0
    for match in re.finditer(
            r"(\d{1,3}(?:[.,]\d{3})+(?:[.,]\d+)?|\d+(?:[.,]\d+)?)"
            r"\s*(k|m|juta|jt|ribu|rb)?\b", t):
        raw, suffix = match.group(1), match.group(2)
        value = _number_token_value(raw)
        if suffix in ("k", "ribu", "rb"):
            value *= 1000
        elif suffix in ("m", "juta", "jt"):
            value *= 1000000
        if abs(value - amt) >= 0.01:
            continue
        found += 1
        before = t[max(0, match.start(1) - 12):match.start(1)]
        after = t[match.end():match.end() + 24]
        if re.search(r"(\$|rp|usd|idr|eur|sgd)\s*$", before):
            continue
        if re.match(
                r"\s*(users?|followers?|downloads?|employees?|"
                r"customers?|subscribers?|members?|students?|"
                r"attendees?|visitors?|installs?|signups?|"
                r"views?|seats?|units?|items?|people|orang|"
                r"pengguna|pengikut|pelanggan|karyawan|"
                r"unduhan|penonton|anggota|siswa|peserta)\b",
                after):
            counted += 1
    return found > 0 and counted == found


def _amount_is_bounded_figure(text, amt):
    """Adversarial bark 2026-12-24 10:48 WIB (freeze):
    "packages start at / starting from $10,000" and "mulai
    dari 100 juta" booked as exact agreed pipeline. A
    starting or list price is the seller's package floor,
    not a client's agreed deal amount. When every occurrence
    of the claimed figure carries a starting/list marker in
    its own clause, the deal and promise store and the
    amount queues; plain yes cannot book it. An exact
    occurrence of the same figure ("agreed $10,000") stores."""
    t = _fold_quote(text or "")
    # Narrowed after the full suite: a client budget ceiling
    # ("up to $5,000 budget") deliberately stores as pipeline
    # estimate; only a starting/list price is the lie here.
    bound = (r"\b(starting (at|from)|starts? (at|from)|"
             r"list price|harga mulai|mulai dari)\b")
    found = marked = 0
    for match in re.finditer(
            r"(\d{1,3}(?:[.,]\d{3})+(?:[.,]\d+)?|\d+(?:[.,]\d+)?)"
            r"\s*(k|m|juta|jt|ribu|rb)?\b", t):
        raw, suffix = match.group(1), match.group(2)
        value = _number_token_value(raw)
        if suffix in ("k", "ribu", "rb"):
            value *= 1000
        elif suffix in ("m", "juta", "jt"):
            value *= 1000000
        if abs(value - amt) >= 0.01:
            continue
        found += 1
        before = t[max(0, match.start(1) - 40):match.start(1)]
        clause = re.split(r"[,;.]", before)[-1]
        after = t[match.end():match.end() + 16]
        if re.search(bound, clause):
            marked += 1
    return found > 0 and marked == found


_MONTH_NUM = {}
for _i, _names in enumerate((
        ("january", "jan", "januari"), ("february", "feb", "februari"),
        ("march", "mar", "maret"), ("april", "apr"),
        ("may", "mei"), ("june", "jun", "juni"),
        ("july", "jul", "juli"), ("august", "aug", "agustus"),
        ("september", "sep", "sept"), ("october", "oct", "oktober"),
        ("november", "nov"), ("december", "dec", "desember")), 1):
    for _n in _names:
        _MONTH_NUM[_n] = _i
_MONTH_ALT = "|".join(sorted(_MONTH_NUM, key=len, reverse=True))


def _evidence_dates(text):
    """Explicit calendar dates a message states, as (year_or_None,
    month, day). ISO, day-month, month-day, and numeric forms;
    a numeric a/b date adds both readings, because an ambiguous
    date cannot convict an extraction. Indonesian month names
    count: the seller forwards Indonesian chats too."""
    t = " " + _fold_quote(text or "") + " "
    found = set()
    def add(y, m, d):
        try:
            date(y or 2000, m, d)
        except ValueError:
            return
        found.add((y, m, d))
    for y, m, d in re.findall(r"\b(20\d\d)-(\d{1,2})-(\d{1,2})\b", t):
        add(int(y), int(m), int(d))
    for d, mon, y in re.findall(
            r"\b(\d{1,2})(?:st|nd|rd|th)?\s+(" + _MONTH_ALT +
            r")\b(?:\s*,?\s*(20\d\d))?", t):
        add(int(y) if y else None, _MONTH_NUM[mon], int(d))
    for mon, d, y in re.findall(
            r"\b(" + _MONTH_ALT + r")\s+(\d{1,2})(?:st|nd|rd|th)?\b"
            r"(?:\s*,?\s*(20\d\d))?", t):
        add(int(y) if y else None, _MONTH_NUM[mon], int(d))
    for a, b, y in re.findall(
            r"\b(\d{1,2})[/.](\d{1,2})(?:[/.](20\d\d|\d\d))?\b", t):
        year = None
        if y:
            year = int(y) if len(y) == 4 else 2000 + int(y)
        add(year, int(b), int(a))
        add(year, int(a), int(b))
    return found



def _roll_yearless_past(d, today, evidence):
    """Year-rollover guard: a December message saying "Jan 5"
    extracted with the current year lands almost a year in the
    past, so a claimed date more than 180 days before arrival
    rolls to its next occurrence. But when the evidence states
    that exact date with its year ("by 5 Jan 2026"), the year is
    the customer's word, not an extraction slip: rolling it hid
    an 11-month-overdue promise from the morning list. Explicit
    years stay, however overdue."""
    if (d.year, d.month, d.day) in _evidence_dates(evidence or ""):
        return d
    while (today - d).days > 180:
        try:
            d = d.replace(year=d.year + 1)
        except ValueError:  # Feb 29
            d = d.replace(year=d.year + 1, day=28)
    return d

def _date_is_relative(text):
    """A relative promise (tomorrow, next Friday, end of month,
    besok) is resolved by extraction against the message day,
    which the engine cannot see, so it cannot convict the date.
    Only a claimed date with no explicit match and no relative
    wording anywhere in the message is invented or wrong."""
    t = " " + _fold_quote(text or "") + " "
    return bool(re.search(
        r"\b(today|tonight|tomorrow|yesterday|eod|eow|"
        r"end of (the )?(week|month|quarter|year)|"
        r"(this|next|coming) (week|month|monday|tuesday|wednesday|"
        r"thursday|friday|saturday|sunday)|"
        r"monday|tuesday|wednesday|thursday|friday|saturday|sunday|"
        r"in \d+ (days?|weeks?|months?)|after (the )?holidays?|"
        r"besok|lusa|kemarin|hari ini|minggu depan|bulan depan|"
        r"akhir (minggu|bulan)|senin|selasa|rabu|kamis|jumat|"
        r"sabtu|minggu|dalam (\d+|satu|dua|tiga|empat|lima|enam|"
        r"tujuh|delapan|sembilan|sepuluh) (hari|minggu|bulan)|"
        r"seminggu|sebulan)\b", t))


_WEEKDAY_NUM = {"monday": 0, "tuesday": 1, "wednesday": 2,
                "thursday": 3, "friday": 4, "saturday": 5,
                "sunday": 6, "senin": 0, "selasa": 1, "rabu": 2,
                "kamis": 3, "jumat": 4, "sabtu": 5}
_WORD_NUM = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5,
             "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10,
             "eleven": 11, "twelve": 12, "fourteen": 14}


def _relative_date_candidates(text, message_day):
    """Dates an unambiguous relative phrase can mean, resolved
    against the message day (apply --today). Bark 2026-12-23:
    "by Friday" stored Thursday, "tomorrow" stored +5 days,
    "in 3 days" stored +10, "end of month" stored the 15th,
    all silent, because the date gate blanket-exempted any
    relative wording. Vague wording (next week, after the
    holidays) yields no candidates and stays exempt. Ambiguous
    weekday readings (this Friday vs Friday next week, "by
    Wednesday" said on Wednesday) both stay candidates, so the
    gate only convicts a day no reading of the words can mean."""
    if message_day is None:
        return set()
    t = " " + _fold_quote(text or "") + " "
    found = set()
    # Incidental mentions ("paid in full today", "lunch
    # tomorrow") are not the promise; only a promise
    # construction (by/due/before, or an action verb) counts.
    # Indonesian promise verbs count the same (bark 2026-12-24:
    # "kirim penawaran besok" claimed +4 days stored silent and
    # "dalam 3 hari" lost the whole forward, because only the
    # English constructions were recognised; the core seller
    # writes Indonesian first).
    _verbs = (r"by|before|due|send|call|email|meet|return|ship|"
              r"deliver|pay|sign|kirim|telepon|hubungi|bayar|"
              r"ketemu|bertemu|selesai|janji|tanda tangan|"
              r"paling lambat|jatuh tempo")
    if re.search(r"\b(" + _verbs + r")( \w+){0,2} "
                 r"(today|tonight|hari ini)\b", t) or re.search(
            r"\bhari ini (saya|aku|kami|kita)\b", t):
        found.add(message_day)
    if re.search(r"\b(" + _verbs + r")( \w+){0,2} "
                 r"(tomorrow|besok)\b", t) or re.search(
            r"\bbesok (?:(pagi|siang|sore|malam) )?"
            r"(saya|aku|kami|kita)\b", t):
        found.add(message_day + timedelta(days=1))
    if re.search(r"\blusa\b", t):
        found.add(message_day + timedelta(days=2))
    if re.search(r"\b(yesterday|kemarin)\b", t):
        found.add(message_day - timedelta(days=1))
    _id_num = {"satu": 1, "dua": 2, "tiga": 3, "empat": 4,
               "lima": 5, "enam": 6, "tujuh": 7, "delapan": 8,
               "sembilan": 9, "sepuluh": 10}
    for n, unit in re.findall(
            r"\bdalam (\d+|" + "|".join(_id_num) + r") "
            r"(hari|minggu|bulan)\b", t):
        count = int(n) if n.isdigit() else _id_num[n]
        if count > 366:
            continue
        if unit == "hari":
            found.add(message_day + timedelta(days=count))
        elif unit == "minggu":
            found.add(message_day + timedelta(weeks=count))
        else:
            month = message_day.month - 1 + count
            year = message_day.year + month // 12
            month = month % 12 + 1
            nxt = date(year + (month == 12), month % 12 + 1, 1)
            last = (nxt - timedelta(days=1)).day
            found.add(date(year, month,
                           min(message_day.day, last)))
    if re.search(r"\b(dalam seminggu|seminggu lagi)\b", t):
        found.add(message_day + timedelta(weeks=1))
    if re.search(r"\b(dalam sebulan|sebulan lagi)\b", t):
        month = message_day.month % 12 + 1
        year = message_day.year + (message_day.month == 12)
        nxt = date(year + (month == 12), month % 12 + 1, 1)
        last = (nxt - timedelta(days=1)).day
        found.add(date(year, month, min(message_day.day, last)))
    for n, unit in re.findall(
            r"\bin (\d+|" + "|".join(_WORD_NUM) + r") "
            r"(days?|weeks?|months?)\b", t):
        count = int(n) if n.isdigit() else _WORD_NUM[n]
        if count > 366:
            continue
        if unit.startswith("day"):
            found.add(message_day + timedelta(days=count))
        elif unit.startswith("week"):
            found.add(message_day + timedelta(weeks=count))
        else:
            month = message_day.month - 1 + count
            year = message_day.year + month // 12
            month = month % 12 + 1
            nxt = date(year + (month == 12), month % 12 + 1, 1)
            last = (nxt - timedelta(days=1)).day
            found.add(date(year, month,
                           min(message_day.day, last)))
    weekday_hits = [
        (a or c, b or d) for a, b, c, d in re.findall(
            r"\b(?:by|before|due|on)\s+(this|next|coming)?\s*("
            + "|".join(_WEEKDAY_NUM) + r")\b"
            r"|\b(this|next|coming)\s+("
            + "|".join(_WEEKDAY_NUM) + r")\b", t)]
    for prefix, word in weekday_hits:
        delta = (_WEEKDAY_NUM[word] - message_day.weekday()) % 7
        found.add(message_day + timedelta(days=delta))
        # "next Friday" and a same-day weekday both have a second
        # honest reading a week later; never convict that one.
        if prefix == "next" or delta == 0:
            found.add(message_day + timedelta(days=delta + 7))
    # Indonesian weekdays: "hari Jumat", "Jumat ini/depan",
    # "hari Minggu" (Sunday; bare "minggu" is a week). "Depan"
    # keeps both honest readings, like "next Friday".
    for word, suffix in re.findall(
            r"\b(?:hari )?(senin|selasa|rabu|kamis|jumat|sabtu|"
            r"minggu)( ini| depan)?\b(?!\s+lalu\b)", t):
        if word == "minggu" and "hari minggu" not in t:
            continue  # "minggu depan" is next week, not Sunday
        wd = 6 if word == "minggu" else _WEEKDAY_NUM[word]
        delta = (wd - message_day.weekday()) % 7
        found.add(message_day + timedelta(days=delta))
        if suffix == " depan" or delta == 0:
            found.add(message_day + timedelta(days=delta + 7))
    if re.search(r"\b(end of (the )?month|akhir bulan)\b", t):
        nxt = date(message_day.year + (message_day.month == 12),
                   message_day.month % 12 + 1, 1)
        found.add(nxt - timedelta(days=1))
    if re.search(r"\b(end of (the )?week|akhir minggu|eow)\b", t):
        for wd in (4, 5, 6):  # Friday, Saturday, Sunday readings
            delta = (wd - message_day.weekday()) % 7
            found.add(message_day + timedelta(days=delta))
    return found


def validate_event(ev, evidence_checked=False, owner_channel=False,
                   legacy_replay=False, message_day=None):
    """Type-check before any mutation. Returns (cleaned, error).

    Evidence gate: intake passes the forwarded text transiently as
    source_text plus evidence, the exact supporting words copied from
    it. Code checks the quote is really in the message and, when an
    amount is claimed, that the amount is stated in the quote. The
    full text is never stored; only the short quote rides on the
    facts. The gate is not opt-in: a forwarded event claiming an
    amount, a won or lost stage, a paid status, or a named champion or
    economic buyer without both evidence and source_text stores
    nothing. Only an apply explicitly marked owner_channel (the
    owner's own words, CLI --owner-channel) bypasses it.
    evidence_checked is internal, for the owner answer path
    re-applying a held event whose quote was checked at intake;
    legacy_replay is internal, for rescoring published benchmark
    events extracted before the gate existed, and the scorer must
    label that replay as not proving current intake. Event JSON
    can set neither."""

    if not isinstance(ev, dict):
        return None, "that update was not readable as one event; nothing was stored"
    unknown = sorted(set(ev) - EVENT_KEYS)
    if unknown:
        carried = ("a field" if len(unknown) == 1 else "fields")
        return None, (f"the update carried {carried} this engine does "
                      f"not know: {', '.join(unknown)}. Nothing was stored")
    out = {}
    src = _clean_str(ev.get("source_msg_id"))
    if not src:
        return None, "the update had no source message id, so nothing was stored; every fact needs its source"
    if len(src) > 200:
        return None, "the source message id is longer than 200 characters, so nothing was stored"
    out["source_msg_id"] = src
    person = _clean_str(ev.get("person"))
    if not person or not norm(person):
        return None, "the update did not say who it is about, so nothing was stored"
    if len(person) > 200:
        return None, "the person name is longer than 200 characters, so nothing was stored"
    out["person"] = person
    for key in ("company", "deal_title", "next_action", "lost_reason",
                "champion", "economic_buyer"):
        if ev.get(key) is not None:
            v = _clean_str(ev[key])
            if v is None:
                if isinstance(ev[key], str):
                    continue  # empty optional field means absent
                return None, f"{key} must be a non-empty string"
            limit = 500 if key in ("next_action", "lost_reason") else 200
            if len(v) > limit:
                return None, (f"the {key.replace('_', ' ')} is longer than "
                              f"{limit} characters, so nothing was stored; "
                              f"shorten it and apply again")
            # "Untitled deal" is the store's placeholder, not a name
            # anyone gave the deal. Intake copying it back as a title
            # matched the first untitled deal and bypassed the
            # which-deal question, writing to the wrong deal in
            # silence. It means absent, like an empty field.
            if key == "deal_title" and norm(v) == "untitled deal":
                continue
            # Live bark 2026-12-22: the agent emitted
            # next_action "None" as a string and it stored as a
            # fact. Placeholder words mean absent, like empty.
            if norm(v) in ("none", "null", "n/a", "na", "unknown",
                           "not stated", "not specified", "-"):
                continue
            if key == "next_action":
                # Trailing time phrases are when, not what: "Kickoff
                # after holidays" and "Schedule intro call after
                # holidays rush" store as the step alone; the date
                # belongs in due_date. Prompt says so, engine enforces.
                v = re.sub(
                    r"\s+(?:after\s+(?:the\s+)?holidays?(?:\s+rush)?"
                    r"|after\s+the\s+break|next\s+week|tomorrow|today)"
                    r"\s*$", "", v, flags=re.I).strip() or v
            out[key] = v
    email_invalid = False
    if ev.get("email") is not None:
        email = _clean_str(ev["email"])
        if email is None and isinstance(ev["email"], str):
            pass  # empty email means absent, never reject whole event
        elif email is None:
            return None, "email must be a string containing @"
        if email:
            out["email"] = email.lower()
            # A malformed address queues like an invalid amount:
            # the deal still stores, the broken address never
            # lands as a contact fact, and the owner can answer
            # with the corrected address.
            email_invalid = not _email_shape_ok(out["email"])
    if ev.get("aliases") is not None:
        if not isinstance(ev["aliases"], list) or \
                any(not isinstance(a, str) for a in ev["aliases"]):
            return None, "aliases must be a list of strings"
        aliases = [a for a in (_clean_str(a) for a in ev["aliases"]) if a]
        if len(aliases) > 10 or any(len(a) > 200 for a in aliases):
            return None, "aliases are limited to 10 names of 200 characters, so nothing was stored"
        # A company name is not a person's alternate name; extraction
        # sometimes registers it as an alias, which then resolves
        # future company mentions onto the wrong identity.
        company_name = _clean_str(ev.get("company")) \
            if isinstance(ev.get("company"), str) else None
        if company_name:
            aliases = [a for a in aliases
                       if norm(a) != norm(company_name)]
        out["aliases"] = aliases
    if ev.get("uncertain_fields") is not None:
        uf = ev["uncertain_fields"]
        if not isinstance(uf, list) or any(not isinstance(f, str) for f in uf):
            return None, "uncertain_fields must be a list of field names"
        bad = sorted(set(uf) - UNCERTAIN_KEYS)
        if bad:
            named = ("an unknown field" if len(bad) == 1
                     else "unknown fields")
            return None, f"uncertain_fields names {named}: {', '.join(bad)}"
        out["uncertain_fields"] = list(dict.fromkeys(uf))
    if email_invalid:
        uf = list(out.get("uncertain_fields") or [])
        if "email" not in uf:
            uf.append("email")
        out["uncertain_fields"] = uf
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
    if ev.get("owner_confirmed") is not None:
        if not isinstance(ev["owner_confirmed"], bool):
            return None, "owner_confirmed must be a boolean"
        out["owner_confirmed"] = ev["owner_confirmed"]
    if ev.get("stage") is not None:
        if not isinstance(ev["stage"], str):
            out["stage"] = ev["stage"]  # queued as stage_unknown, not a crash
        elif ev["stage"].strip():
            out["stage"] = ev["stage"].strip().lower()
    if ev.get("due_date") is not None:
        out["due_date"] = ev["due_date"]  # validated in apply, queued if bad
    if ev.get("close_date") is not None:
        out["close_date"] = ev["close_date"]  # same: queued if bad
    if ev.get("payment_status") is not None:
        if not isinstance(ev["payment_status"], str):
            out["payment_status"] = ev["payment_status"]
        elif ev["payment_status"].strip():
            out["payment_status"] = ev["payment_status"].strip().lower()
    if ev.get("invoice_due_date") is not None:
        out["invoice_due_date"] = ev["invoice_due_date"]
    if ev.get("amount") is not None:
        out["amount"] = ev["amount"]  # parsed in apply, queued if bad
        if not isinstance(ev["amount"], bool):
            try:
                parsed_amount = float(ev["amount"])
            except (TypeError, ValueError):
                parsed_amount = None
            if parsed_amount is not None \
                    and not math.isfinite(parsed_amount):
                return None, ("the amount was not a finite number, "
                              "so nothing was stored")
    if ev.get("currency") is not None:
        cur = _clean_str(ev["currency"])
        out["currency"] = cur.upper() if cur else ev["currency"]
    evidence = _clean_str(ev.get("evidence")) \
        if ev.get("evidence") is not None else None
    source_text = _clean_str(ev.get("source_text")) \
        if ev.get("source_text") is not None else None
    if ev.get("evidence") is not None and evidence is None:
        return None, ("the evidence quote was empty, so nothing was "
                      "stored; copy the exact supporting words from "
                      "the message")
    if evidence is not None and len(evidence) > 500:
        return None, ("the evidence quote is longer than 500 characters, "
                      "so nothing was stored; quote the one supporting "
                      "sentence")
    if source_text is not None and len(source_text) > 8000:
        return None, ("the source text is longer than 8000 characters, "
                      "so nothing was stored")
    claims = []
    if out.get("amount") is not None:
        claims.append("an amount")
    if out.get("stage") == "won":
        claims.append("a won stage")
    if out.get("stage") == "lost" and "stage" not in set(
            out.get("uncertain_fields") or []):
        # Lost removes money from pipeline exactly as won adds
        # it; it was the one terminal claim with no evidence
        # requirement, so a forwarded lost stored on no proof.
        claims.append("a lost stage")
    if out.get("payment_status") == "paid":
        claims.append("a paid status")
    if out.get("champion"):
        claims.append("a champion")
    if out.get("economic_buyer"):
        claims.append("an economic buyer")
    for _field, _label in (("due_date", "a due date"),
                           ("close_date", "a close date"),
                           ("invoice_due_date", "an invoice due date")):
        if out.get(_field) is not None:
            # Strict ISO only: "20261220" parses in fromisoformat
            # but the store queues it as due_date_invalid, so it
            # is not a date claim for the evidence gate.
            if re.fullmatch(r"\d{4}-\d{2}-\d{2}",
                            str(out[_field]).strip()):
                claims.append(_label)
    if claims and not owner_channel and not legacy_replay \
            and evidence is None and source_text is None:
        named = claims[0] if len(claims) == 1 else \
            ", ".join(claims[:-1]) + f" and {claims[-1]}"
        return None, (f"the update claimed {named} without evidence, "
                      f"so nothing was stored; pass evidence with "
                      f"the exact supporting words and source_text "
                      f"with the full forwarded message, or apply "
                      f"the owner's own words with --owner-channel")
    if evidence is not None and source_text is None \
            and not evidence_checked:
        return None, ("the evidence quote arrived without the message "
                      "text to check it against, so nothing was stored; "
                      "pass both, the full text is checked and never "
                      "kept")
    if source_text is not None and evidence is None:
        return None, ("the message text arrived without an evidence "
                      "quote, so nothing was stored; copy the exact "
                      "supporting words from it")
    if evidence is not None and source_text is not None:
        if _fold_quote(evidence) not in _fold_quote(source_text):
            return None, ("that evidence quote is not in the message, "
                          "so nothing was stored; copy the words "
                          "exactly, without paraphrasing")
        amt = out.get("amount")
        if amt is not None and not isinstance(amt, bool):
            try:
                amt = float(amt)
            except (TypeError, ValueError):
                amt = None
            if amt is not None and math.isfinite(amt) and amt > 0 \
                    and not any(abs(v - amt) < 0.01
                                for v in _evidence_amounts(evidence)):
                return None, ("the amount is not stated in the evidence "
                              "quote, so nothing was stored; quote the "
                              "sentence that states the amount, exactly "
                              "as written")
            if amt is not None and math.isfinite(amt) and amt > 0 \
                    and not _amount_is_conditional(evidence) \
                    and any(_amount_is_conditional(sentence)
                            and any(abs(v - amt) < 0.01
                                    for v in _evidence_amounts(sentence))
                            for sentence in re.split(
                                r"[.!?;\n]+", source_text)):
                # Quoting only "$15,000" out of "might stretch to
                # $15,000" launders a conditional amount into a
                # confirmed one. The hedge is part of the evidence.
                return None, ("the amount was stated as conditional "
                              "in the message but the evidence quote "
                              "left the hedge out, so nothing was "
                              "stored; quote the whole conditional "
                              "sentence, exactly as written")
    if evidence is not None:
        # A named champion or buyer must be named in the quote, the
        # same gate the amount passes: an invented name in a role
        # is how a deal looks multi-threaded when it is not.
        for role in ROLE_FIELDS:
            name = out.get(role)
            if name and norm(name) not in norm(evidence):
                label = ("champion" if role == "champion"
                         else "economic buyer")
                return None, (f"the {label} {name} is not named in "
                              f"the evidence quote, so nothing was "
                              f"stored; quote the sentence that "
                              f"names them, exactly as written")
        out["evidence"] = evidence
    if out.get("stage") == "won" and not owner_channel \
            and re.search(r"\b(contract|agreement|sign|signature)\b",
                          str(out.get("next_action") or ""), re.I) \
            and re.search(r"\b(signed|countersigned|paid)\b",
                          _fold_quote(" ".join(
                              x for x in (evidence, source_text) if x))):
        # Signed and paid, yet extraction re-emits the pre-close
        # promise as the next action. That promise is done; a real
        # follow-through (kickoff, invoice, onboarding) survives.
        out.pop("next_action", None)
        out.pop("due_date", None)
    if out.get("stage") == "won" and not owner_channel and _won_is_premature(
            " ".join(x for x in (evidence, source_text,
                                 out.get("next_action")) if x)):
        # Accepted quote, contract still to send or sign: negotiation
        # until signed or paid is stated. Owner's own words bypass.
        out["stage"] = "negotiation"
    if out.get("payment_status") == "paid" and not owner_channel \
            and not evidence_checked and not legacy_replay \
            and _paid_is_partial(
                " ".join(x for x in (evidence, source_text) if x)):
        # A deposit collected is not a deal collected. Storing paid
        # here makes totals claim the whole amount and drops the
        # balance from every chase list, so nothing stores and the
        # agent re-applies without the paid claim.
        return None, ("the message states a deposit or partial "
                      "payment with a balance still owed, so "
                      "nothing was stored as paid in full; "
                      "re-apply without payment_status paid, "
                      "keeping the balance as the next action "
                      "with its due date")
    if out.get("payment_status") == "paid" and not owner_channel \
            and not evidence_checked and not legacy_replay \
            and _paid_is_negated_or_future(
                " ".join(x for x in (evidence, source_text) if x)):
        return None, ("the message states the payment has not "
                      "happened yet or is still to come, so nothing "
                      "was stored as paid; re-apply without "
                      "payment_status paid, keeping the payment "
                      "chase as the next action with its due date")
    if out.get("stage") == "lost" and not owner_channel \
            and not evidence_checked and not legacy_replay \
            and "stage" not in set(out.get("uncertain_fields")
                                   or []) \
            and _lost_is_premature(
                " ".join(x for x in (evidence, source_text) if x)):
        return None, ("the message says this deal is still "
                      "open, not lost, so nothing was stored "
                      "as lost; re-apply without stage lost, "
                      "keeping the follow-up as the next action "
                      "with its due date")
    if out.get("amount") is not None and not owner_channel \
            and not evidence_checked and not legacy_replay:
        try:
            amt = float(out["amount"])
        except (TypeError, ValueError):
            amt = None
        if amt is not None and math.isfinite(amt) and amt > 0:
            if "amount" not in set(out.get("uncertain_fields")
                                   or []) and _amount_is_negated(
                    source_text or evidence or "", amt):
                return None, (
                    "the message states that amount as not the "
                    "amount, so nothing was stored at the ruled-"
                    "out figure; re-apply with the amount the "
                    "message actually states, or without an "
                    "amount if it states none")
            if "amount" not in set(out.get("uncertain_fields")
                                   or []) \
                    and out.get("stage") != "lost" \
                    and _amount_is_reversed(
                        source_text or evidence or "", amt):
                return None, (
                    "the message states that amount as refunded, "
                    "charged back, credited, or on a cancelled "
                    "deal, so nothing was stored as open "
                    "pipeline at that figure; re-apply with "
                    "stage lost if the deal died, or without "
                    "an amount if no open amount is stated")
            rival = _superseded_amount(
                source_text or evidence or "", amt)
            if rival is not None:
                return None, (
                    "the message states that amount as a list, "
                    "superseded, per-unit, installment, "
                    "part-payment, or competitor-quote figure "
                    "and names a different agreed or total "
                    f"amount, {_fmt_num(rival)}, so nothing was "
                    "stored at the superseded figure; re-apply "
                    "with the agreed or total amount the message "
                    "states")

            if "amount" not in set(out.get("uncertain_fields")
                                   or []) and (
                    _amount_is_range(
                        source_text or evidence or "", amt)
                    or _amount_is_rate_with_quantity(
                        source_text or evidence or "", amt)
                    or _amount_is_commission_base(
                        source_text or evidence or "", amt)
                    or _amount_is_historical_spend(
                        source_text or evidence or "", amt)
                    or _amount_is_context_money(
                        source_text or evidence or "", amt)
                    or (out.get("stage") != "lost"
                        and _amount_is_rejected_quote(
                            source_text or evidence or "",
                            amt))
                    or _amount_is_non_deal_figure(
                        source_text or evidence or "", amt)
                    or _amount_is_count_figure(
                        source_text or evidence or "", amt)
                    or _amount_is_bounded_figure(
                        source_text or evidence or "", amt)):
                # A range, or a rate with its quantity stated, is
                # not the deal amount: store the deal and promise,
                # queue the figure as one owner question instead
                # of booking an endpoint or one period's rate.
                out["uncertain_fields"] = list(
                    out.get("uncertain_fields") or []) + ["amount"]

    if out.get("amount") is not None and not owner_channel \
            and not evidence_checked and not legacy_replay \
            and "currency" not in set(out.get("uncertain_fields")
                                      or []):
        # Currency gate, bark 2026-12-23: Rp12,000, EUR 12,000
        # and S$12,000 all stored silently as $12,000, and a
        # $12,000 quote stored as IDR 12,000. The number was
        # evidenced, its currency never was. A marker adjacent
        # to the claimed amount must match the claimed currency
        # (USD when extraction names none, the store default);
        # no marker states nothing and stores as before.
        try:
            amt = float(out["amount"])
        except (TypeError, ValueError):
            amt = None
        if amt is not None and math.isfinite(amt) and amt > 0:
            stated = _stated_currencies(
                source_text or evidence or "", amt)
            claimed = str(out.get("currency") or "USD").upper()
            if stated and claimed not in stated:
                named = " or ".join(sorted(stated))
                return None, (
                    f"the message states that amount in {named}, "
                    f"not {claimed}, so nothing was stored at "
                    f"the relabelled figure; re-apply with "
                    f"currency {sorted(stated)[0]} as the "
                    f"message states it")
    if not owner_channel and not evidence_checked \
            and not legacy_replay and (source_text or evidence):
        # Date gate, bark 2026-12-23: "by 30 December" stored due
        # 24 Dec, a message with no date stored an invented
        # 25 Dec, "8 January 2027" stored 1 Jan, all silent, and
        # the digest chased on days nobody promised. A claimed
        # date must match an explicit date the message states, or
        # the message must carry relative wording extraction
        # resolved. A date extraction itself marked uncertain
        # still queues for the owner instead of rejecting.
        stated = _evidence_dates(source_text or evidence or "")
        relative = _date_is_relative(source_text or evidence or "")
        rel_candidates = _relative_date_candidates(
            source_text or evidence or "", message_day)
        uncertain = set(out.get("uncertain_fields") or [])
        date_fields = [f for f in ("due_date", "close_date",
                                   "invoice_due_date")
                       if out.get(f) is not None
                       and f not in uncertain]
        for field, label in (("due_date", "due date"),
                             ("close_date", "close date"),
                             ("invoice_due_date", "invoice due date")):
            raw = out.get(field)
            if raw is None or field in uncertain:
                continue
            if not re.fullmatch(r"\d{4}-\d{2}-\d{2}",
                                str(raw).strip()):
                continue  # invalid dates queue in apply, not here
            try:
                claimed = date.fromisoformat(str(raw).strip())
            except ValueError:
                continue
            if any(
                    (y is None or y == claimed.year)
                    and m == claimed.month and d == claimed.day
                    for y, m, d in stated):
                continue
            if (relative or rel_candidates) and rel_candidates \
                    and len(date_fields) == 1 \
                    and claimed not in rel_candidates:
                named = " or ".join(
                    d.isoformat() for d in sorted(rel_candidates))
                return None, (
                    f"the message states the {label} in relative "
                    f"words that mean {named} from the message "
                    f"day, not {claimed.isoformat()}, so nothing "
                    f"was stored; re-apply with the date those "
                    f"words mean, or mark {field} uncertain if "
                    f"the day is genuinely unclear")
            if relative or rel_candidates:
                continue
            if stated:
                named = ", ".join(sorted(
                    f"{d} {_MONTH_WORDS.split('|')[m - 1].title()}"
                    + (f" {y}" if y else "")
                    for y, m, d in stated))
                return None, (
                    f"the {label} {claimed.isoformat()} is not a "
                    f"date the message states (it states {named}), "
                    f"so nothing was stored; re-apply with the "
                    f"date the message states, or mark {field} "
                    f"uncertain if the day is genuinely unclear")
            return None, (
                f"the message states no date for the {label} "
                f"{claimed.isoformat()}, so nothing was stored; "
                f"re-apply without {field}, or quote the words "
                f"that state the day")
    # source_text is transient proof for the gate, never stored.
    return out, None


def _event_hash(ev):
    # Internal identity only, never emitted: a non-finite amount
    # still needs a stable hash on its way to rejection.
    return hashlib.sha256(_json_dumps(
        ev, sort_keys=True, ensure_ascii=False, default=str,
        allow_nan=True).encode()).hexdigest()


def _event_content_hash(ev):
    # Same extracted update forwarded again gets a new source id
    # (re-forward, second channel, agent retry), so identity for
    # duplicate detection is the content, not the envelope. A
    # verbatim re-forward after the owner marked the next action
    # done must not resurrect it. Confidence is extraction
    # metadata, not content.
    body = {k: v for k, v in ev.items()
            if k not in ("source_msg_id", "confidence")}
    return hashlib.sha256(_json_dumps(
        body, sort_keys=True, ensure_ascii=False, default=str,
        allow_nan=True).encode()).hexdigest()


# --- CSV import ---------------------------------------------------------
# Switching in must not mean starting empty, and NextAction's own export
# must restore. Import is CSV only: no live HubSpot/Salesforce API, no
# email history, no attachments. Header names match case-insensitively
# after punctuation folds to spaces, so "Deal Stage", "deal_stage" and
# "DEAL STAGE" are the same column. Unknown columns are ignored and
# reported by name, never silently dropped.
IMPORT_HEADERS = {
    "person": "person", "name": "person", "contact": "person",
    "contact name": "person", "associated contact": "person",
    "primary contact": "person", "customer": "person",
    "client": "person",
    "first name": "first_name", "last name": "last_name",
    "surname": "last_name",
    "company": "company", "company name": "company",
    "associated company": "company", "account": "company",
    "account name": "company", "organization": "company",
    "organisation": "company",
    "title": "title", "deal title": "title", "deal name": "title",
    "opportunity name": "title", "opportunity": "title",
    "deal": "title",
    "stage": "stage", "deal stage": "stage",
    "pipeline stage": "stage",
    # Pipedrive keeps Status (open/won/lost) apart from the stage a
    # deal reached, and prefixes export headers with the entity:
    # Deal - Title, Person - Name, Organization - Name. Ignoring
    # the prefixes refused the whole file (no person column found),
    # and reading stage alone would reopen won/lost deals.
    "status": "deal_status", "deal status": "deal_status",
    "person name": "person", "organization name": "company",
    "organisation name": "company", "deal currency": "currency",
    "deal expected close date": "close_date",
    "deal lost reason": "lost_reason", "person email": "email",
    "amount": "amount", "deal amount": "amount", "value": "amount",
    "deal value": "amount", "price": "amount",
    "expected revenue": "amount",
    "currency": "currency", "currency code": "currency",
    # Salesforce names the column Currency ISO Code (CurrencyIsoCode
    # in Data Loader exports). Ignoring it counted an IDR 150,000,000
    # deal as USD in totals and the digest.
    "currency iso code": "currency", "iso currency code": "currency",
    "currencyisocode": "currency",
    "next action": "next_action", "next step": "next_action",
    "next steps": "next_action", "follow up": "next_action",
    "follow up action": "next_action",
    # A solo seller's own spreadsheet (the real incumbent) uses
    # plain words, not CRM words: Action/Due. Ignoring them
    # imported the money but lost both promises, and the digest
    # called the due day clear. Indonesian sheets say the same
    # in their own words.
    "action": "next_action", "task": "next_action",
    "to do": "next_action", "next": "next_action",
    "tindak lanjut": "next_action",
    "langkah berikutnya": "next_action",
    "due": "due_date", "reminder": "due_date",
    "remind me": "due_date", "follow up on": "due_date",
    "jatuh tempo": "due_date",
    "due date": "due_date", "follow up date": "due_date",
    "deadline": "due_date", "next step date": "due_date",
    # HubSpot's next-activity date is the dated promise on the deal;
    # ignoring it imported a pipeline with no due dates and a digest
    # that called the morning clear beside overdue promises.
    "next activity date": "due_date",
    "last activity date": "last_touched",
    "last touched": "last_touched",
    "last contact": "last_touched",
    "last contacted": "last_touched",
    "terakhir dihubungi": "last_touched",
    # NextAction's own export carries the park date, so a CSV
    # restore keeps a snoozed deal parked instead of resurfacing
    # it into the morning digest at once.
    "snoozed until": "snoozed_until", "snooze until": "snoozed_until",
    # NextAction's own export carries when the deal entered its
    # stage. Without it a CSV restore reset stage age to import
    # day: a deal stuck 25 days read 0d in stage, the stuck
    # warning vanished, and an old win re-won the import week.
    "stage since": "stage_since", "in stage since": "stage_since",
    # A close date is when the deal is expected to sign, not when
    # the next step is due. Conflating them (the old mapping) made
    # every imported forecast read as an overdue promise.
    "close date": "close_date", "closing date": "close_date",
    "expected close date": "close_date", "close_date": "close_date",
    "expected close": "close_date", "close": "close_date",
    "expected signing date": "close_date", "sign date": "close_date",
    "email": "email", "e mail": "email", "email address": "email",
    "contact email": "email",
    "sources": "sources", "source": "sources",
    "payment status": "payment_status", "payment": "payment_status",
    "amount paid": "amount_paid", "paid amount": "amount_paid",
    "amount_paid": "amount_paid",
    "invoice status": "payment_status",
    "invoice due date": "invoice_due_date",
    "invoice due": "invoice_due_date",
    "payment due date": "invoice_due_date",
    "champion": "champion", "internal champion": "champion",
    "economic buyer": "economic_buyer",
    "decision maker": "economic_buyer",
    "budget owner": "economic_buyer",
    "lost reason": "lost_reason", "reason lost": "lost_reason",
    "closed lost reason": "lost_reason",
    # Identity columns from NextAction's own export. They are what
    # let two deals with the same title (or two contacts with the
    # same name) restore as two records instead of one.
    "deal id": "deal_id", "person id": "person_id",
    "contact id": "person_id",
    # A HubSpot deal export names its identity column Record ID.
    # Without it, two deals sharing a person and title (a rebuild
    # and its second phase) collapsed into one and the second
    # deal's money silently left the pipeline.
    "record id": "deal_id",
}
# Incumbent stage words, mapped once and documented in README/SKILL.
# Anything outside this table and STAGES is a bad row, reported with the
# word the file used, never guessed into a stage.
IMPORT_STAGES = {
    "discovery": "discovery", "lead": "discovery", "new": "discovery",
    "new lead": "discovery", "prospecting": "discovery",
    "prospect": "discovery", "appointment scheduled": "discovery",
    "initial contact": "discovery", "open": "discovery",
    "discovery call booked": "discovery",
    "discovery call": "discovery", "intro call booked": "discovery",
    "lead in": "discovery", "contact made": "discovery",
    "meeting booked": "discovery", "demo scheduled": "discovery",
    "demo booked": "discovery",
    "qualified": "qualified", "qualification": "qualified",
    "qualified to buy": "qualified", "needs analysis": "qualified",
    "value proposition": "qualified",
    "id decision makers": "qualified",
    "perception analysis": "qualified", "working": "qualified",
    "in progress": "qualified",
    "proposal": "proposal", "proposal price quote": "proposal",
    "presentation scheduled": "proposal", "presentation": "proposal",
    "quote sent": "proposal", "quoted": "proposal",
    "proposal sent": "proposal", "proposal made": "proposal",
    "negotiation": "negotiation",
    "negotiation review": "negotiation",
    "decision maker bought in": "negotiation",
    "contract sent": "negotiation",
    "negotiations started": "negotiation",
    "won": "won", "closed won": "won",
    "lost": "lost", "closed lost": "lost",
}


def _import_stage(word):
    """Stage for a normalised import stage/status word, or None.

    Zoho's default pipeline ends in "Closed-Lost to Competition",
    and sellers rename the tail ("Closed Lost - No Budget").
    Refusing those rows made lost deals vanish from totals, so
    any closed-won/closed-lost prefix reads as won/lost.
    """
    if word in IMPORT_STAGES:
        return IMPORT_STAGES[word]
    if word.startswith("closed lost"):
        return "lost"
    if word.startswith("closed won"):
        return "won"
    return None
EXPORT_HEADERS = ["deal_id", "person_id", "person", "company",
                  "email", "title", "stage", "amount", "currency",
                  "next_action", "due_date", "close_date",
                  "payment_status", "amount_paid",
                  "invoice_due_date",
                  "champion", "economic_buyer", "lost_reason",
                  "sources", "snoozed_until", "last_touched",
                  "stage_since"]
# Exports written before the stage_since column still restore;
# their stage age and closed dating reset to import day, exactly
# as that export left them unsaid.
PREV4_EXPORT_HEADERS = ["deal_id", "person_id", "person", "company",
                       "email", "title", "stage", "amount",
                       "currency", "next_action", "due_date",
                       "close_date", "payment_status",
                       "amount_paid", "invoice_due_date",
                       "champion", "economic_buyer", "lost_reason",
                       "sources", "snoozed_until", "last_touched"]
# Exports written before the amount_paid column still restore;
# their part payments were not recorded, so outstanding reads
# whole again exactly as that export said.
PREV3_EXPORT_HEADERS = ["deal_id", "person_id", "person", "company",
                       "email", "title", "stage", "amount",
                       "currency", "next_action", "due_date",
                       "close_date", "payment_status",
                       "invoice_due_date", "champion",
                       "economic_buyer", "lost_reason", "sources",
                       "snoozed_until", "last_touched"]
# Exports written before the snooze/last-touched columns still
# restore; their snoozed deals resurface, as the export then said.
PREV2_EXPORT_HEADERS = ["deal_id", "person_id", "person", "company",
                       "email", "title", "stage", "amount",
                       "currency", "next_action", "due_date",
                       "close_date", "payment_status",
                       "invoice_due_date", "champion",
                       "economic_buyer", "lost_reason", "sources"]
# Exports written before email/lost_reason columns (and before
# identity columns) still restore; their amounts parse as plain
# numbers exactly like new exports.
PREV_EXPORT_HEADERS = ["deal_id", "person_id", "person", "company",
                       "title", "stage", "amount", "currency",
                       "next_action", "due_date", "close_date",
                       "payment_status", "invoice_due_date",
                       "champion", "economic_buyer", "sources"]
LEGACY_EXPORT_HEADERS = ["person", "company", "title", "stage",
                         "amount", "currency", "next_action",
                         "due_date", "close_date", "payment_status",
                         "invoice_due_date", "champion",
                         "economic_buyer", "sources"]
_CURRENCY_SYMBOLS = {"$": "USD", "€": "EUR", "£": "GBP", "¥": "JPY"}
_CURRENCY_CODES = {"USD", "EUR", "GBP", "JPY", "IDR", "SGD", "AUD",
                   "CAD", "CHF", "CNY", "INR", "MYR", "THB", "PHP",
                   "VND", "KRW", "NZD", "HKD"}


def _norm_header(h):
    return " ".join(re.sub(r"[^a-z0-9]+", " ",
                           (h or "").strip().lstrip("\ufeff").lower()
                           ).split())


def _unguarded(v):
    """Undo the export formula-injection guard: a leading apostrophe
    before =, +, -, @, tab or CR was added by export, so strip exactly
    one. A genuine leading apostrophe elsewhere stays."""
    s = "" if v is None else str(v)
    if re.match(r"'*[=+\-@\t\r]", s) and s.startswith("'"):
        return s[1:]
    return s


def _parse_import_amount(raw, own_export=False):
    """Returns (amount_or_None, currency_or_None, error_or_None).
    Empty stays unset, never 0. Commas, currency symbols and codes
    parse; a negative or non-numeric amount is an error the caller
    reports by row. Own-export amounts parse as plain numbers so a
    fractional amount round-trips exactly; incumbent amounts also
    accept 1.500.000 and 1.200,50 thousand/decimal styles."""
    s = (raw or "").strip()
    if not s:
        return None, None, None
    negative = False
    if s.startswith("(") and s.endswith(")"):
        negative, s = True, s[1:-1].strip()
    currency = None
    m = re.match(r"(?i)^(rp\.?|idr|usd|eur|gbp|jpy|sgd|aud)\s*", s)
    if m:
        code = m.group(1).upper().rstrip(".")
        currency = "IDR" if code == "RP" else code
        s = s[m.end():].strip()
    if s[:1] in _CURRENCY_SYMBOLS:
        currency = currency or _CURRENCY_SYMBOLS[s[0]]
        s = s[1:].strip()
    m = re.search(r"(?i)\s*(rp\.?|[a-z]{3})$", s)
    if m and (m.group(1).upper().rstrip(".") in _CURRENCY_CODES
              or m.group(1).lower().rstrip(".") == "rp"):
        code = m.group(1).upper().rstrip(".")
        currency = currency or ("IDR" if code == "RP" else code)
        s = s[:m.start()].strip()
    if s[:1] in _CURRENCY_SYMBOLS:
        currency = currency or _CURRENCY_SYMBOLS[s[0]]
        s = s[1:].strip()
    if s.startswith(("+", "-")):
        negative = negative or s[0] == "-"
        s = s[1:].strip()
    s = s.replace("\u00a0", "").replace(" ", "").replace("_", "")
    multiplier = 1.0
    if not own_export and re.fullmatch(r"[0-9][0-9.,]*[kKmM]", s):
        multiplier = 1000.0 if s[-1] in "kK" else 1000000.0
        s = s[:-1]
    if not s or not re.fullmatch(r"[0-9][0-9.,]*", s):
        return None, currency, "did not read as a number"
    try:
        if own_export:
            value = float(s.replace(",", ""))
        elif "," in s and "." in s:
            if s.rfind(",") > s.rfind("."):
                value = float(s.replace(".", "").replace(",", "."))
            else:
                value = float(s.replace(",", ""))
        elif "," in s:
            if re.fullmatch(r"\d{1,3}(,\d{3})+", s):
                value = float(s.replace(",", ""))
            elif re.fullmatch(r"\d+,\d{1,2}", s):
                value = float(s.replace(",", "."))
            else:
                return None, currency, "did not read as a number"
        elif "." in s and re.fullmatch(r"\d{1,3}(\.\d{3})+", s):
            value = float(s.replace(".", ""))
        else:
            value = float(s)
    except ValueError:
        return None, currency, "did not read as a number"
    if not math.isfinite(value):
        return None, currency, "did not read as a number"
    if negative or value < 0:
        return None, currency, "is negative"
    if value * multiplier > MAX_MONEY:
        return None, currency, ("is larger than any deal this "
                                "store can total; check for extra "
                                "zeros")
    return value * multiplier, currency, None


def _parse_import_date(raw, date_format="auto"):
    """Returns (iso_or_None, error_or_None). ISO dates and datetimes,
    YYYY/MM/DD, and month-name dates parse as written. A slash date
    like 01/05/2027 is ambiguous, so auto mode accepts it only when
    one side cannot be a month; otherwise the row is reported and the
    owner reruns with --date-format mdy or dmy. Never guessed."""
    s = (raw or "").strip()
    if not s:
        return None, None
    m = re.fullmatch(r"(\d{4}-\d{2}-\d{2})(?:[T ].*)?", s)
    if m:
        try:
            return date.fromisoformat(m.group(1)).isoformat(), None
        except ValueError:
            return None, "is not a real calendar date"
    m = re.fullmatch(r"(\d{4})/(\d{1,2})/(\d{1,2})", s)
    if m:
        try:
            return date(int(m.group(1)), int(m.group(2)),
                        int(m.group(3))).isoformat(), None
        except ValueError:
            return None, "is not a real calendar date"
    for fmt in ("%d %b %Y", "%d %B %Y", "%b %d, %Y", "%B %d, %Y",
                "%d-%b-%Y", "%d-%B-%Y"):
        try:
            return datetime.strptime(s, fmt).date().isoformat(), None
        except ValueError:
            pass
    m = re.fullmatch(r"(\d{1,2})[/-](\d{1,2})[/-](\d{4})", s)
    if m:
        a, b, year = int(m.group(1)), int(m.group(2)), int(m.group(3))
        if date_format == "mdy":
            month, day = a, b
        elif date_format == "dmy":
            day, month = a, b
        elif a > 12 and b <= 12:
            day, month = a, b
        elif b > 12 and a <= 12:
            month, day = a, b
        elif a > 12 and b > 12:
            return None, "is not a real calendar date"
        else:
            return None, ("could be month/day or day/month; rerun "
                          "with --date-format mdy or --date-format "
                          "dmy so it is not guessed")
        try:
            return date(year, month, day).isoformat(), None
        except ValueError:
            return None, "is not a real calendar date"
    if re.fullmatch(r"\d{1,2}[/-]\d{1,2}[/-]\d{2}", s):
        return None, ("has a two-digit year; write the year in full, "
                      "for example 2027")
    return None, ("did not read as a date; use YYYY-MM-DD, for "
                  "example 2027-01-15")

def _store_error(problem):
    return ValueError(
        f"the store file does not look like a NextAction store "
        f"({problem}), so nothing was changed; restore it from a "
        f"backup (nextaction backup makes one), or move it aside to "
        f"start a fresh store. Run verify to check a store file")


def _validate_store(data):
    """Shape-check a loaded store. Wrong types, unknown stages,
    negative or non-finite amounts, duplicate ids, and orphan deals
    fail with one plain message instead of a traceback or a silent
    wrong total. Missing optional fields get their defaults."""
    if not isinstance(data, dict):
        raise _store_error("it is not a JSON object")
    for key in ("people", "deals", "questions", "applied_events",
                "undo_stack", "drafts"):
        if key in data and not isinstance(data[key], list):
            raise _store_error(f"{key} is not a list")
        data.setdefault(key, [])
    for key in ("seq", "seq_p", "seq_d", "seq_dr"):
        if key in data and (isinstance(data[key], bool)
                            or not isinstance(data[key], int)
                            or data[key] < 0):
            raise _store_error(f"{key} is not a whole number")
    people_ids = set()
    for person in data["people"]:
        if not isinstance(person, dict):
            raise _store_error("a contact is not an object")
        pid, name = person.get("id"), person.get("name")
        if not isinstance(pid, str) or not pid:
            raise _store_error("a contact has no id")
        if pid in people_ids:
            raise _store_error(f"contact id {pid} appears twice")
        people_ids.add(pid)
        if not isinstance(name, str) or not norm(name):
            raise _store_error(f"contact {pid} has no name")
        for key in ("aliases", "sources"):
            if key in person and (not isinstance(person[key], list)
                                  or any(not isinstance(x, str)
                                         for x in person[key])):
                raise _store_error(f"contact {pid} has a broken {key} list")
            person.setdefault(key, [])
        for key in ("email", "company", "last_touched"):
            if person.get(key) is not None and not isinstance(
                    person[key], str):
                raise _store_error(f"contact {pid} has a broken {key}")
            person.setdefault(key, None)
    deal_ids = set()
    for deal in data["deals"]:
        if not isinstance(deal, dict):
            raise _store_error("a deal is not an object")
        did = deal.get("id")
        if not isinstance(did, str) or not did:
            raise _store_error("a deal has no id")
        if did in deal_ids:
            raise _store_error(f"deal id {did} appears twice")
        deal_ids.add(did)
        if deal.get("person_id") not in people_ids:
            raise _store_error(f"deal {did} points at a contact "
                               f"that is not in the store")
        if not isinstance(deal.get("title"), str) or not deal["title"]:
            raise _store_error(f"deal {did} has no title")
        if deal.get("stage") not in STAGES:
            raise _store_error(f"deal {did} has stage "
                               f"{deal.get('stage')!r}, which is not "
                               f"one of {', '.join(STAGES)}")
        amount = deal.get("amount")
        if amount is not None and (isinstance(amount, bool)
                                   or not isinstance(amount, (int, float))
                                   or not math.isfinite(amount)
                                   or amount < 0
                                   or amount > MAX_MONEY):
            raise _store_error(f"deal {did} has an amount that is "
                               f"not a finite number of zero or more")
        deal.setdefault("amount", None)
        paid_amt = deal.get("amount_paid")
        if paid_amt is not None and (isinstance(paid_amt, bool)
                or not isinstance(paid_amt, (int, float))
                or not math.isfinite(paid_amt) or paid_amt < 0
                or paid_amt > MAX_MONEY):
            raise _store_error(f"deal {did} has an amount paid that "
                               f"is not a finite number of zero "
                               f"or more")
        deal.setdefault("amount_paid", None)
        for key in ("amount_history", "facts"):
            if key in deal and not isinstance(deal[key], list):
                raise _store_error(f"deal {did} has a broken {key} list")
            deal.setdefault(key, [])
        for key in ("next_action", "due_date", "close_date",
                    "payment_status", "invoice_due_date",
                    "champion", "economic_buyer", "stage_since",
                    "lost_reason", "last_touched", "imported_on",
                    "snoozed_until"):
            if deal.get(key) is not None and not isinstance(
                    deal[key], str):
                raise _store_error(f"deal {did} has a broken {key}")
            deal.setdefault(key, None)
        if deal.get("payment_status") is not None and \
                deal["payment_status"] not in PAYMENT_STATUSES:
            raise _store_error(f"deal {did} has payment status "
                               f"{deal['payment_status']!r}, which is "
                               f"not one of {', '.join(PAYMENT_STATUSES)}")
        for key in ("due_date", "close_date", "invoice_due_date",
                    "stage_since",
                    "last_touched", "imported_on", "snoozed_until"):
            if deal.get(key):
                try:
                    parse_date(deal[key])
                except ValueError:
                    raise _store_error(f"deal {did} has a {key} that "
                                       f"is not a YYYY-MM-DD date")
        currency = deal.get("currency", "USD")
        if not isinstance(currency, str) or not re.fullmatch(
                r"[A-Z]{3}", currency):
            raise _store_error(f"deal {did} has a broken currency code")
        deal["currency"] = currency
        for fact in deal["facts"]:
            if not isinstance(fact, dict) or "field" not in fact \
                    or "source_msg_id" not in fact:
                raise _store_error(f"deal {did} has a broken fact record")
            if fact.get("on") is not None:
                try:
                    parse_date(fact["on"])
                except (ValueError, TypeError):
                    raise _store_error(
                        f"deal {did} has a fact with a broken date")
    for question in data["questions"]:
        if not isinstance(question, dict) or not isinstance(
                question.get("question"), str) \
                or not isinstance(question.get("source_msg_id"), str):
            raise _store_error("a waiting question is broken")
    if any(not isinstance(x, str) for x in data["applied_events"]):
        raise _store_error("the applied-events list is broken")
    profile = data.get("profile")
    if profile is not None:
        if not isinstance(profile, dict) or (
                profile.get("owner_name") is not None and
                not isinstance(profile["owner_name"], str)):
            raise _store_error("the owner profile is broken")
    for draft in data["drafts"]:
        if not isinstance(draft, dict) or not isinstance(
                draft.get("id"), str) or not isinstance(
                draft.get("deal_id"), str) or not isinstance(
                draft.get("text"), str) or draft.get("state") not in (
                "pending", "approved", "rejected"):
            raise _store_error("a saved draft is broken")
    target = data.get("target")
    if target is not None:
        if not isinstance(target, dict):
            raise _store_error("the sales target is broken")
        amt = target.get("amount")
        if isinstance(amt, bool) or not isinstance(amt, (int, float)) \
                or not math.isfinite(amt) or amt <= 0 \
                or amt > MAX_MONEY:
            raise _store_error("the sales target amount is broken")
        cur = target.get("currency", "USD")
        if not isinstance(cur, str) or not re.fullmatch(r"[A-Z]{3}", cur):
            raise _store_error("the sales target currency is broken")
        target["currency"] = cur
        if target.get("period") not in (None, "month", "quarter",
                                         "year"):
            raise _store_error("the sales target period is broken")
        target.setdefault("period", None)
        for key in ("by", "set_on", "start"):
            if target.get(key) is not None:
                try:
                    parse_date(target[key])
                except (ValueError, TypeError):
                    raise _store_error(
                        f"the sales target {key} date is broken")
            target.setdefault(key, None)
    return data



def _encode_source_id(source_id):
    """One source id for the semicolon-joined CSV sources cell.

    A raw id containing ";" would split on restore into phantom
    ids that swallow genuinely new messages as duplicates, while
    the exact id stops being recognised. Percent-encode "%" then
    ";" so the join is reversible; plain legacy ids pass through
    unchanged."""
    return str(source_id).replace("%", "%25").replace(";", "%3B")


def _decode_source_id(cell):
    return cell.replace("%3B", ";").replace("%25", "%")


def _deal_source_ids(deal):
    """Every source id this deal carries: fact sources plus the
    original ids an export preserved in imported_sources. Provenance
    must survive export -> import -> export, or confirm and the
    re-forward duplicate guard forget messages already processed."""
    ids = {f["source_msg_id"] for f in deal.get("facts") or []
           if f.get("source_msg_id")}
    for f in deal.get("facts") or []:
        if f.get("field") == "imported_sources" and f.get("value"):
            ids.update(_decode_source_id(x.strip())
                       for x in str(f["value"]).split(";")
                       if x.strip())
    return ids


def _stage_odds_note():
    odds = ", ".join(
        f"{stage} {int(STAGE_PROBABILITY[stage] * 100)}%"
        for stage in OPEN_STAGES)
    return f"Weighted by stage odds ({odds})."

class Store:
    def __init__(self, path=None, load_existing=True):
        # Resolve symlinks so save() replaces the real file, not the link.
        self.path = os.path.realpath(path) if path else None
        self.data = {"people": [], "deals": [], "questions": [], "seq": 0,
                     "seq_p": 0, "seq_d": 0, "seq_dr": 0,
                     "profile": {}, "drafts": [],
                     "applied_events": [], "undo_stack": []}
        self._people_index = None
        self._people_index_stale = True
        self._existed = bool(self.path and os.path.exists(self.path))
        self._file_hash = None
        if self._existed and load_existing:
            self._load()

    def _load(self):
        # Read the bytes once and hash exactly what was parsed. The
        # old shape parsed, validated, then re-read the file for the
        # hash: a concurrent writer landing in that window gave
        # stale data the new file's hash, so _locked saw the file
        # as unchanged, skipped the reload, and the save silently
        # overwrote the other forward (4 of 30 concurrent runs
        # lost a person, 2026-12-23).
        with open(self.path, "rb") as f:
            payload = f.read()
        try:
            data = _json_loads(payload.decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            raise ValueError(
                "the store file is not readable JSON, so nothing was "
                "changed; restore it from a backup or move it aside to "
                "start a fresh store" + self._newest_backup_hint())
        data = _validate_store(data)
        data.setdefault("seq", 0)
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
        self._file_hash = hashlib.sha256(payload).hexdigest()

    def _newest_backup_hint(self):
        # Disaster path: name the exact backup sitting beside the
        # store instead of making the owner hunt for it.
        if not self.path:
            return ""
        import glob as _glob
        cands = _glob.glob(self.path + ".backup-*.json")
        if not cands:
            return ""
        newest = max(cands, key=os.path.getmtime)
        return (f". Newest backup beside it: {newest} "
                f"(restore --from {newest} --confirm RESTORE)")

    def save(self):
        if not self.path:
            return
        if self._file_hash and os.path.exists(self.path):
            with open(self.path, "rb") as f:
                current = hashlib.sha256(f.read()).hexdigest()
            if current != self._file_hash:
                raise ValueError(
                    "the store file changed on disk since it was "
                    "read, so nothing was written over it; reopen "
                    "the store and try again")
        d = os.path.dirname(os.path.abspath(self.path))
        os.makedirs(d, exist_ok=True)
        # Compact, not pretty: save runs on every forwarded
        # message, and at a few thousand deals indent=1 made
        # each dump ~5x slower and the file ~27% larger for
        # every later load to re-read. The backup file stays
        # pretty for disaster inspection; this hot path does
        # not pay for looks. python -m json.tool re-pretties.
        # Dump once to bytes and hash those bytes: re-reading the
        # whole store after the rename just to hash it doubled
        # the file traffic on every forward at pro scale.
        payload = json.dumps(self.data, separators=(",", ":"),
                             ensure_ascii=False,
                             allow_nan=False).encode()
        fd, tmp = tempfile.mkstemp(dir=d, suffix=".tmp")
        try:
            with os.fdopen(fd, "wb") as f:
                f.write(payload)
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp, self.path)
            self._existed = True
            self._file_hash = hashlib.sha256(payload).hexdigest()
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

    def _file_unchanged(self):
        """True when the store file still hashes to what this
        process loaded or last saved. The locked reload exists so
        a concurrent writer is never overwritten; when the hash
        proves nobody wrote, re-parsing and re-validating the
        whole book on every forward is pure latency (a 10,000-deal
        apply paid the full load twice). Any external change
        changes the hash and the reload still happens."""
        if not self._file_hash or not self.path:
            return False
        try:
            with open(self.path, "rb") as f:
                return hashlib.sha256(f.read()).hexdigest() \
                    == self._file_hash
        except OSError:
            return False

    def _locked(self, fn, reload=True):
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
                    if reload and not self._file_unchanged():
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

    def _bump_seq_past(self, prefix, rid):
        """An imported record keeps its exported id, so the id
        sequence must move past it or a later new record would be
        issued the same id."""
        m = re.fullmatch(prefix + r"(\d+)", rid or "")
        if m:
            counter = "seq_" + prefix
            self.data[counter] = max(self.data.get(counter, 0),
                                     int(m.group(1)))
            self.data["seq"] = max(self.data.get("seq", 0),
                                   self.data[counter])

    # --- identity -------------------------------------------------------
    def _index_people(self):
        """Cached lookup maps over people: by id, by normalized
        name/alias, by first name token, by email. A pro book of
        thousands made every digest and every import row rescan and
        re-normalize every contact (5,000 deals: digest 6.6s, import
        10s). Appends extend the maps; any identity mutation marks
        them stale (see _snapshot, rename, merge, upsert) and the
        next lookup rebuilds. Candidate order stays people order."""
        people = self.data["people"]
        idx = self._people_index
        if idx is not None and not self._people_index_stale \
                and idx["list_id"] == id(people) \
                and len(people) >= idx["len"] \
                and (idx["len"] == 0
                     or people[idx["len"] - 1] is idx["last"]) \
                and (len(people) != idx["len"]
                     or idx["len"] == 0
                     or people[-1] is idx["last"]):
            start = idx["len"]
        else:
            idx = {"list_id": id(people), "len": 0, "last": None,
                   "by_id": {}, "by_name": {}, "by_first": {},
                   "by_email": {}}
            start = 0
        for person in people[start:]:
            idx["by_id"][person["id"]] = person
            keys = {norm(person["name"])}
            keys.update(norm(a) for a in person["aliases"] if norm(a))
            for key in keys:
                if key:
                    idx["by_name"].setdefault(key, []).append(person)
            toks = norm(person["name"]).split()
            if toks:
                idx["by_first"].setdefault(toks[0], []).append(person)
            email = person.get("email")
            if isinstance(email, str) and email.strip():
                idx["by_email"].setdefault(
                    email.strip().lower(), []).append(person)
        idx["len"] = len(people)
        idx["last"] = people[-1] if people else None
        self._people_index = idx
        self._people_index_stale = False
        return idx

    def find_person(self, name=None, email=None, company=None):
        """Return (person, ambiguous). Exact email wins unless the name
        shares neither first nor surname token with the stored name or
        aliases (a shared inbox, info@ or sales@, joining two people),
        or it points at a differently-named person at a different
        company. Shared-token variants still merge: a married name, a
        nickname with the same surname, a fuller surname. Exact
        name/alias wins unless the company conflicts. A bare first
        name matching several people, or matching only people at other
        companies, is ambiguous, never guessed."""
        idx = self._index_people()
        if email:
            hits = idx["by_email"].get(email.strip().lower(), [])
            if len(hits) > 1:
                # A shared inbox the owner already separated: the exact
                # name picks its person, so later updates store instead
                # of queueing the same question forever. No exact name
                # among the hits stays ambiguous, never guessed.
                exact = [p for p in hits if name and norm(name) in
                         ({norm(p["name"])}
                          | {norm(a) for a in p["aliases"]})]
                if len(exact) == 1:
                    return exact[0], False
                return None, True
            if hits:
                p = hits[0]
                names = {norm(p["name"])} | {norm(a) for a in p["aliases"]}
                if name and norm(name) not in names \
                        and "@" not in name:
                    toks = norm(name).split()
                    known_first = {n.split()[0] for n in names if n}
                    known_last = {n.split()[-1] for n in names if n}
                    if toks and toks[0] not in known_first \
                            and toks[-1] not in known_last:
                        return None, True  # shared inbox, two people
                    if company and p.get("company") \
                            and norm(p["company"]) != norm(company):
                        return None, True  # shared inbox joining two people
                return p, False
        if name and norm(name):
            n = norm(name)

            def company_ok(p):
                return not company or not p.get("company") \
                    or norm(p["company"]) == norm(company)

            exact = idx["by_name"].get(n, [])
            if exact:
                ok = [p for p in exact if company_ok(p)]
                if len(ok) == 1:
                    return ok[0], False
                return None, True  # several, or company conflicts with all
            toks = n.split()
            first = toks[0]
            if len(toks) == 2 and len(toks[1]) == 1 and toks[1].isalpha():
                cands = [p for p in idx["by_first"].get(first, [])
                         if len(norm(p["name"]).split()) > 1
                         and norm(p["name"]).split()[1].startswith(toks[1])]
            elif len(toks) == 1:
                cands = list(idx["by_first"].get(first, []))
            else:
                cands = []
            if cands:
                ok = [p for p in cands if company_ok(p)]
                if len(ok) == 1:
                    return ok[0], False
                return None, True
        return None, False

    def _context_resolve(self, name, email, company, context):
        """Deterministic post-extraction identity resolver. Normal
        name/email matching already failed; the event's own deal
        context (company, amount, stage, due date, next action, title)
        may still identify exactly one known person. Every rule needs
        a unique candidate plus corroboration, and a conflicting email
        always blocks. This catches extraction shapes a name matcher
        cannot: person-as-email, person-as-company, a named person
        arriving after a company placeholder, and surname-only or
        surname-plus-status owner notes."""
        if not name or not context:
            return None
        people = self.data["people"]
        if not people:
            return None
        deals = {}
        for d in self.data["deals"]:
            deals.setdefault(d["person_id"], []).append(d)

        def corroboration(person):
            score = 0
            if company and person.get("company") \
                    and norm(person["company"]) == norm(company):
                score += 2
            for d in deals.get(person["id"], []):
                if context.get("amount") is not None \
                        and d.get("amount") == context["amount"]:
                    score += 2
                if context.get("stage") and d.get("stage") == context["stage"]:
                    score += 1
                elif (context.get("stage") in STAGES
                      and d.get("stage") in STAGES
                      and STAGES.index(context["stage"])
                      == STAGES.index(d["stage"]) + 1):
                    # One-step progression corroborates too: the won
                    # guard stores accepted-quote as negotiation, so
                    # a later "Asante WON" note must still resolve.
                    score += 1
                if context.get("due_date") \
                        and d.get("due_date") == context["due_date"]:
                    score += 1
                if context.get("close_date") \
                        and d.get("close_date") == context["close_date"]:
                    score += 1
                if context.get("deal_title") \
                        and norm(d.get("title")) == norm(context["deal_title"]) \
                        and norm(context["deal_title"]) != "untitled deal":
                    score += 2
                na, nb = (set(norm(context.get("next_action")).split()),
                          set(norm(d.get("next_action")).split()))
                generic = {"schedule", "confirm", "send", "follow",
                           "call", "meeting", "the", "with", "for"}
                if na and nb and (len(na & nb) / max(1, len(na | nb)) >= 0.5
                                  or any(len(tok) >= 5 and tok not in generic
                                         for tok in na & nb)):
                    score += 1
            return score

        def unique(cands, min_score):
            scored = [(corroboration(c), c) for c in cands
                      if not (email and c.get("email")
                              and c["email"].strip().lower()
                              != email.strip().lower())]
            scored = [(s, c) for s, c in scored if s >= min_score]
            if not scored:
                return None
            scored.sort(key=lambda x: -x[0])
            if len(scored) > 1 and scored[0][0] == scored[1][0]:
                return None  # tie: never guess
            return scored[0][1]

        n = norm(name)
        # Person-as-email: "david@okaforrealty.example" at a known
        # company, or with a matching amount/stage on a known deal.
        if "@" in name:
            local = re.split(r"[._\-]", name.split("@")[0].casefold())
            cands = [q for q in people
                     if local and local[0]
                     and local[0] in norm(q["name"]).split()]
            return unique(cands, 2)
        # Person-as-company arriving after the real contact is known.
        if company and n == norm(company):
            cands = [q for q in people
                     if q.get("company")
                     and norm(q["company"]) == norm(company)
                     and norm(q["name"]) != n]
            return unique(cands, 2)
        # Named person arriving after a company placeholder record:
        # the placeholder deal belongs to someone at that company and
        # this is the first named contact for it. One placeholder only.
        if company:
            placeholders = [q for q in people
                            if norm(q["name"]) == norm(company)
                            and norm(q.get("company")) == norm(company)]
            if len(placeholders) == 1:
                return unique(placeholders, 2)
        status = {"won", "lost", "qualified", "proposal", "negotiation",
                  "discovery", "closed", "signed", "accepted"}
        toks = [tok for tok in n.split() if tok not in status]
        # Full name arriving after a short-form record ("Kwame" on
        # file, then "Kwame Asante"): one candidate only, and the
        # surname must be corroborated by the candidate's email
        # domain or company, or strong deal context. An open
        # full-name question alone still asks, never merges in
        # silence. A conflicting email or company blocks.
        if len(toks) >= 2:
            cands = [q for q in people
                     if len(norm(q["name"]).split()) == 1
                     and norm(q["name"]) == toks[0]
                     and not (email and q.get("email")
                              and q["email"].strip().lower()
                              != email.strip().lower())
                     and not (company and q.get("company")
                              and norm(q["company"]) != norm(company))]
            if len(cands) == 1:
                cand = cands[0]
                domain = (cand.get("email") or "").split("@")[-1] \
                    .split(".")[0].casefold()
                if toks[-1] in domain \
                        or toks[-1] in norm(cand.get("company")).split() \
                        or corroboration(cand) >= 2:
                    return cand
                return None
        # Surname-only or surname-plus-status ("Okafor", "Asante WON"):
        # strip stage words, then require deal-context corroboration.
        if len(toks) == 1 and len(n.split()) <= 2:
            cands = [q for q in people
                     if toks[0] in norm(q["name"]).split()
                     and len(norm(q["name"]).split()) > 1]
            # The status word itself ("Asante WON") corroborates when
            # it matches the stated stage on a unique candidate.
            # One candidate only: a single corroborating fact (same
            # stage, amount, date) is enough; several candidates need
            # the stronger bar so a shared surname never guesses.
            if not cands and len(toks[0]) >= 4:
                # Short-form record only ("Kwame" with an
                # asanteevents email): the surname may live in the
                # email domain or company instead of the name.
                # Unique candidate plus deal corroboration required.
                cands = [q for q in people
                         if toks[0] in (q.get("email") or "")
                         .split("@")[-1].split(".")[0].casefold()
                         or toks[0] in norm(q.get("company")).split()]
                return unique(cands, 1) if len(cands) == 1 else None
            min_score = 1 if (context.get("stage") in n.split()
                              or len(cands) == 1) else 2
            return unique(cands, min_score)
        # Name tokens are a subset of a known name at the same company
        # ("Chen" or "Maya Chen" variants the exact matcher missed).
        if company and toks:
            cands = [q for q in people
                     if q.get("company")
                     and norm(q["company"]) == norm(company)
                     and set(toks) <= set(norm(q["name"]).split())]
            return unique(cands, 2)
        return None

    def _resolve_person(self, name, email=None, company=None, aliases=None,
                        confirmed=False, owner_correction=False,
                        context=None):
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
                    and not (owner_correction and norm(name) == norm(p["name"])):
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
        p = self._context_resolve(name, email, company, context)
        if p is not None:
            return p, False, False
        return None, False, False

    def _merge_split_records(self, keep, drop):
        self._people_index_stale = True
        """Merge a split record into keep: deals, facts, sources,
        aliases, questions. Two single untitled deals merge field by
        field (later stage wins, non-empty fields win); otherwise
        deals move across. Used when extraction order split one
        contact into a company placeholder and a short-form person."""
        keep_deals = [d for d in self.data["deals"]
                      if d["person_id"] == keep["id"]]
        drop_deals = [d for d in self.data["deals"]
                      if d["person_id"] == drop["id"]]
        if len(keep_deals) == 1 and len(drop_deals) == 1:
            kd, dd = keep_deals[0], drop_deals[0]
            if STAGES.index(dd["stage"]) > STAGES.index(kd["stage"]) \
                    and dd["stage"] not in TERMINAL:
                kd["stage"] = dd["stage"]
            for key in ("amount", "next_action", "due_date", "close_date",
                        "payment_status", "invoice_due_date",
                        "lost_reason"):
                if kd.get(key) is None and dd.get(key) is not None:
                    kd[key] = dd[key]
            kd["amount_history"] = kd.get("amount_history", []) + \
                [h for h in dd.get("amount_history", [])
                 if h not in kd.get("amount_history", [])]
            kd["facts"] = kd.get("facts", []) + dd.get("facts", [])
            kd["sources"] = list(dict.fromkeys(
                kd.get("sources", []) + dd.get("sources", [])))
            self.data["deals"].remove(dd)
        else:
            for d in drop_deals:
                d["person_id"] = keep["id"]
        for alias in drop.get("aliases", []):
            if alias not in keep["aliases"] \
                    and norm(alias) != norm(keep["name"]):
                keep["aliases"].append(alias)
        keep["sources"] = list(dict.fromkeys(
            keep.get("sources", []) + drop.get("sources", [])))
        if not keep.get("email") and drop.get("email"):
            keep["email"] = drop["email"]
        for q in self.data["questions"]:
            if q.get("person_id") == drop["id"]:
                q["person_id"] = keep["id"]
        # Drop duplicate surname questions created by the split.
        seen = set()
        questions = []
        for q in self.data["questions"]:
            key = (q.get("person_id"), tuple(q.get("fields") or []))
            if q.get("fields") == ["person_full_name"] and key in seen:
                continue
            seen.add(key)
            questions.append(q)
        self.data["questions"] = questions
        self.data["people"].remove(drop)
        return keep

    def upsert_person(self, name, email=None, company=None, source=None,
                      aliases=None, confirmed=False, owner_correction=False,
                      context=None, forced_person_id=None,
                      new_person=False):
        """Returns (person, ambiguous, alias_conflicts, identity_facts).
        forced_person_id / new_person are the owner's explicit answer
        to an ambiguous-identity question; extraction never sets them."""
        facts = []
        if forced_person_id:
            p = self.person(forced_person_id)
            ambiguous, surname_merge = p is None, False
        elif new_person:
            p, ambiguous, surname_merge = None, False, False
        else:
            p, ambiguous, surname_merge = self._resolve_person(
                name, email, company, aliases, confirmed,
                owner_correction=owner_correction, context=context)
        if ambiguous:
            return None, True, [], facts
        if p is not None and company and len(norm(name).split()) == 1:
            placeholders = [q for q in self.data["people"]
                            if q["id"] != p["id"]
                            and norm(q["name"]) == norm(company)
                            and norm(q.get("company")) == norm(company)]
            if len(placeholders) == 1:
                # One contact split by extraction order: placeholder
                # deal plus short-form person. Merge, then promote.
                keep = self._merge_split_records(placeholders[0], p)
                if keep["name"] not in keep["aliases"]:
                    keep["aliases"].append(keep["name"])
                keep["name"] = name
                facts.append(("person", name))
                p = keep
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
            self._people_index_stale = True
            if name and "@" in name and not email:
                email = name  # person-as-email resolved to a known contact
            status = {"won", "lost", "qualified", "proposal",
                      "negotiation", "discovery", "closed", "signed",
                      "accepted"}
            name_toks = [tok for tok in norm(name).split()
                         if tok not in status]
            placeholder = bool(p.get("company")) \
                and norm(p["name"]) == norm(p["company"]) \
                and norm(name) != norm(p["company"])
            named = None
            if placeholder is False and p.get("company") \
                    and norm(p["name"]) == norm(p["company"]) and context:
                m = re.search(r"\bwith ([A-Z][a-z]+ [A-Z][a-z]+)\b",
                              str(context.get("next_action") or ""))
                if m and norm(m.group(1)).split()[-1] \
                        in norm(p["company"]).split():
                    named = m.group(1)
            if named:
                if p["name"] not in p["aliases"]:
                    p["aliases"].append(p["name"])
                p["name"] = named
                facts.append(("person", named))
            elif placeholder and name and "@" not in name:
                # First named contact for a company placeholder record:
                # promote the real name, keep the company as an alias
                # so old references still resolve.
                if p["name"] not in p["aliases"]:
                    p["aliases"].append(p["name"])
                p["name"] = name
                facts.append(("person", name))
            elif name and norm(name) != norm(p["name"]) \
                    and name not in p["aliases"] \
                    and "@" not in name \
                    and norm(name) != norm(company) \
                    and not (name_toks and set(name_toks)
                             <= set(norm(p["name"]).split())):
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
            elif email and owner_correction and norm(name) == norm(p["name"]) \
                    and p["email"].strip().lower() != email.strip().lower():
                p["email"] = email  # owner-confirmed email change
                facts.append(("email", email))
            if company and not p.get("company"):
                p["company"] = company
                facts.append(("company", company))
            elif company and forced_person_id and owner_correction \
                    and norm(p["company"]) != norm(company):
                p["company"] = company  # owner confirmed the move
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
        self._people_index_stale = True
        """Keep the pre-change state so one wrong forward is reversible.
        Snapshots exclude the undo stack itself, so undo cannot resurrect
        the entry it just consumed. Each snapshot is zlib-compressed
        JSON, and the stack is bounded by depth and by serialized bytes,
        so a 500-deal store does not balloon to megabytes of snapshots;
        at large store sizes the oldest entries drop first and undo
        depth shrinks instead of the file growing."""
        stack = self.data.setdefault("undo_stack", [])
        raw = _json_dumps({k: v for k, v in self.data.items()
                          if k != "undo_stack"},
                         ensure_ascii=False).encode()
        stack.append({"label": label,
                      "on": (parse_date(today) if today else owner_today()).isoformat(),
                      "data_z": base64.b64encode(
                          zlib.compress(raw, 6)).decode()})
        del stack[:-self.UNDO_LIMIT]
        # Serialized-size ceiling without re-dumping the whole
        # stack (snapshots included) on every forward: data_z is
        # base64, so its length plus a generous per-entry overhead
        # bounds the JSON size from above.
        def _stack_bytes():
            total = 2
            for entry in stack:
                total += 96 + 2 * len(str(entry.get("label", "")))
                if "data_z" in entry:
                    total += len(entry["data_z"])
                else:
                    total += len(_json_dumps(
                        entry.get("data")).encode())
            return total
        while len(stack) > 1 and _stack_bytes() \
                > self.UNDO_BYTE_LIMIT:
            stack.pop(0)

    def undo(self):
        return self._locked(self._undo)

    def undo_preview(self):
        stack = self.data.get("undo_stack") or []
        if not stack:
            return {"ok": False, "error": "Nothing to undo. No recent change is waiting."}
        entry = stack[-1]
        restored = self._undo_state(entry)
        now_q = {q["question"] for q in self.data["questions"]}
        then_q = {q["question"] for q in restored.get("questions", [])}
        removed = sorted(now_q - then_q)
        result = {"ok": True, "would_undo": entry.get("label", "last change"),
                  "on": entry.get("on"),
                  "questions_removed": removed,
                  "questions_restored": sorted(then_q - now_q)}
        if removed:
            behind = "it" if len(removed) == 1 else "them"
            result["warning"] = (
                f"undoing this also removes "
                f"{_count(len(removed), 'waiting question')} "
                f"and anything held behind {behind}: "
                + "; ".join(removed))
        return result

    def _undo_state(self, entry):
        try:
            if "data_z" in entry:
                state = _json_loads(zlib.decompress(
                    base64.b64decode(entry["data_z"])))
            else:  # pre-compression store files
                state = copy.deepcopy(entry["data"])
        except Exception:
            raise ValueError(
                "the undo snapshot in this store is damaged, so "
                "nothing was changed; restore from a backup instead")
        return _validate_store(state)

    def _undo(self):
        stack = self.data.get("undo_stack") or []
        if not stack:
            return {"ok": False, "error": "Nothing to undo. No recent change is waiting."}
        entry = stack[-1]
        label = entry.get("label", "last change")
        on = entry.get("on")
        preview = self.undo_preview()
        restored = self._undo_state(entry)
        restored["undo_stack"] = stack[:-1]
        self.data = restored
        self.save()
        result = {"ok": True, "undone": label, "on": on,
                  "undo_depth": len(stack) - 1}
        if preview.get("warning"):
            result["warning"] = preview["warning"]
        if preview.get("questions_restored"):
            result["questions_restored"] = preview["questions_restored"]
        return result

    def backup(self, to=None):
        """Copy the store to a timestamped backup after validating
        it. Refuses to overwrite an existing file. Runs under the
        same lock as applies and publishes atomically, so the
        reported counts always describe the backup file itself,
        never a store a concurrent forward changed mid-copy, and
        no reader ever sees a half-written backup."""
        if not self.path:
            return {"ok": False, "error":
                    f"no store file at {self.path}, so there is "
                    f"nothing to back up; check --store"}
        def commit():
            if not os.path.exists(self.path):
                return {"ok": False, "error":
                        f"no store file at {self.path}, so there is "
                        f"nothing to back up; check --store"}
            self._load()  # validates shape before copying
            snapshot = _json_loads(_json_dumps(self.data))
            target = to
            if target is None:
                stamp = owner_now().strftime("%Y%m%d-%H%M%S")
                target = f"{self.path}.backup-{stamp}.json"
                # A scheduled backup and a manual one in the same
                # second must not fail the second: suffix the
                # auto-generated name. An explicit --to still
                # refuses to overwrite below.
                n = 1
                while os.path.exists(target):
                    n += 1
                    target = (f"{self.path}.backup-{stamp}"
                              f"-{n}.json")
            if os.path.exists(target):
                return {"ok": False, "error":
                        f"{target} already exists, so nothing was "
                        f"overwritten; pick another --to path"}
            parent = os.path.dirname(os.path.abspath(target))
            os.makedirs(parent, exist_ok=True)
            fd, tmp = tempfile.mkstemp(dir=parent, suffix=".tmp")
            try:
                with os.fdopen(fd, "w") as f:
                    json.dump(snapshot, f, indent=1,
                              ensure_ascii=False, allow_nan=False)
                    f.flush()
                    os.fsync(f.fileno())
                try:
                    os.chmod(tmp, 0o600)
                except OSError:
                    pass
                try:
                    os.link(tmp, target)  # exclusive: never overwrites
                except FileExistsError:
                    return {"ok": False, "error":
                            f"{target} already exists, so nothing "
                            f"was overwritten; pick another --to path"}
            finally:
                if os.path.exists(tmp):
                    os.unlink(tmp)
            return {"ok": True, "backup": os.path.abspath(target),
                    "store": os.path.abspath(self.path),
                    "people": len(snapshot["people"]),
                    "deals": len(snapshot["deals"])}
        return self._locked(commit, reload=False)

    def verify(self, today=None):
        if not self.path or not os.path.exists(self.path):
            return {"ok": False, "error":
                    f"no store file at {self.path}; if your deals "
                    f"live elsewhere, pass --store <path>"}
        self._load()
        return {"ok": True, "store": os.path.abspath(self.path),
                "people": len(self.data["people"]),
                "deals": len(self.data["deals"]),
                "questions": len(self.data["questions"]),
                "undo_depth": len(self.data.get("undo_stack") or []),
                "totals": self.totals(today)}

    def confirm_source(self, source_msg_id):
        """Verify-after-claim: is this message actually in the store?
        The agent runs this after apply and may say stored only when
        it returns ok. Catches the live bark where a reply claimed
        stored while the store stayed empty (generic tools, wrong
        folder). Counts sourced facts and waiting questions."""
        if not self.path or not os.path.exists(self.path):
            return {"ok": False, "stored": False,
                    "source_msg_id": source_msg_id,
                    "error": f"no store file at {self.path}, so "
                             f"{source_msg_id} is not stored here; "
                             f"check you are in the workspace root"}
        self._load()
        facts = [f for d in self.data["deals"]
                 for f in d.get("facts", [])
                 if f.get("source_msg_id") == source_msg_id]
        # A store restored from a CSV export carries the original
        # message ids in imported_sources, not as fact sources.
        # Those messages were processed; saying "not stored" would
        # invite a duplicate re-forward.
        restored = [d for d in self.data["deals"]
                    if not any(f.get("source_msg_id") == source_msg_id
                               for f in d.get("facts", []))
                    and source_msg_id in _deal_source_ids(d)]
        deals = sorted({d["id"] for d in self.data["deals"]
                        if source_msg_id in _deal_source_ids(d)})
        questions = [q for q in self.data["questions"]
                     if q.get("source_msg_id") == source_msg_id]
        ok = bool(facts or questions or restored)
        return {"ok": ok, "stored": ok,
                "source_msg_id": source_msg_id,
                "facts": len(facts), "deal_ids": deals,
                **({"restored_from_export": True} if restored
                   and not facts else {}),
                "questions_waiting": len(questions),
                "store": os.path.abspath(self.path),
                **({} if ok else {"error":
                    f"{source_msg_id} is not in this store; do not "
                    f"say stored. Read the nextaction skill and "
                    f"apply it from the workspace root first"})}

    def restore(self, from_path, today=None):
        """Restore a backup store file. The backup is validated
        first; the current store is snapshotted so one undo brings
        it back. Nothing changes if the backup is not a valid
        NextAction store."""
        if not self.path:
            return {"ok": False, "error": "no store path set, so "
                    "there is nowhere to restore to; pass --store"}
        if not from_path or not os.path.exists(from_path):
            return {"ok": False, "error":
                    f"no backup file at {from_path}, so nothing was "
                    f"restored; check the path"}
        if os.path.abspath(from_path) == os.path.abspath(self.path):
            return {"ok": False, "error": "that is the store itself, "
                    "so nothing was restored; pick a backup file"}
        try:
            with open(from_path, encoding="utf-8") as f:
                raw = _json_load(f)
        except (OSError, ValueError, UnicodeDecodeError):
            # Operator bark 2026-12-24: restoring the wrong file
            # (a CSV export, an empty or truncated backup) leaked
            # the raw JSON parser error, so a panicking owner could
            # not tell whether anything was replaced. Plain words,
            # same as the wrong-shape refusal below.
            return {"ok": False, "error":
                    f"{from_path} is not a readable NextAction store "
                    f"backup (it is empty, damaged, or not a backup "
                    f"file at all), so nothing was restored and your "
                    f"current deals are untouched; pick a backup "
                    f"made by the backup command"}
        if not isinstance(raw, dict) or not isinstance(
                raw.get("people"), list) or not isinstance(
                raw.get("deals"), list):
            raise ValueError(
                f"{from_path} is not a NextAction store backup "
                f"(no people/deals lists), so nothing was restored")
        backup = Store(from_path)
        backup._load()  # raises plainly if not a valid store
        if backup.data.get("nextaction_demo") is True:
            # Sample isolation (owner bark 2026-12-23): restoring
            # the shipped demo store over a real store turned six
            # invented people into the owner's pipeline with no
            # simulated label. The sample only ever restores into
            # a store that is itself the marked sample.
            dest_demo = False
            try:
                with open(self.path, encoding="utf-8") as f:
                    dest = _json_load(f)
                dest_demo = (isinstance(dest, dict)
                             and dest.get("nextaction_demo") is True)
            except (OSError, ValueError):
                dest_demo = False
            if not dest_demo:
                return {"ok": False, "error":
                        f"{from_path} is the simulated sample "
                        "pipeline (invented people), so nothing was "
                        "restored; restoring it would replace your "
                        "real deals with sample data. Pick a backup "
                        "of your real store, or run demo.py for the "
                        "sample."}
        restored = _json_loads(_json_dumps(backup.data))
        def fact_dates(data):
            return [f["on"] for d in data.get("deals", [])
                    for f in d.get("facts", [])
                    if isinstance(f.get("on"), str)
                    and len(f["on"]) == 10]
        restored_dates = fact_dates(restored)
        restored_newest = max(restored_dates) if restored_dates else None
        def commit():
            corrupt_aside = None
            snapshotted = False
            replaced = None
            if os.path.exists(self.path):
                try:
                    self._load()
                except ValueError:
                    # The disaster restore exists for: the current
                    # store itself is unreadable. Preserve it aside
                    # untouched, then restore; undo cannot bring a
                    # corrupt file back, and the result says so.
                    stamp = owner_now().strftime("%Y%m%d-%H%M%S")
                    corrupt_aside = f"{self.path}.corrupt-{stamp}.json"
                    n = 1
                    while os.path.exists(corrupt_aside):
                        n += 1
                        corrupt_aside = (f"{self.path}.corrupt-"
                                         f"{stamp}-{n}.json")
                    shutil.copyfile(self.path, corrupt_aside)
                    try:
                        os.chmod(corrupt_aside, 0o600)
                    except OSError:
                        pass
                    self._file_hash = None
                else:
                    live_dates = fact_dates(self.data)
                    replaced = {
                        "people": len(self.data["people"]),
                        "deals": len(self.data["deals"]),
                        "newest_fact_on": (max(live_dates)
                                           if live_dates else None),
                        "newer_facts": sum(
                            1 for d in live_dates
                            if restored_newest is None
                            or d > restored_newest),
                    }
                    self._snapshot(f"restore from "
                                   f"{os.path.basename(from_path)}",
                                   today)
                    restored["undo_stack"] = (self.data.get(
                        "undo_stack") or [])
                    snapshotted = True
            if not snapshotted:
                # No readable current store was snapshotted (corrupt
                # or missing), so there is nothing undo may bring
                # back. The backup's own undo history must not ride
                # along: undo after a disaster restore would walk
                # into pre-backup changes and could wipe the very
                # deals just recovered. Undo starts empty here.
                restored["undo_stack"] = []
            self.data = restored
            self.save()
            result = {"ok": True,
                      "restored_from": os.path.abspath(from_path),
                      "store": os.path.abspath(self.path),
                      "people": len(restored["people"]),
                      "deals": len(restored["deals"]),
                      "note": "one undo brings back the store from "
                              "before the restore"}
            if replaced is not None:
                # Rolling back over newer work must never be
                # silent: name what was replaced and how much of
                # it was newer than the backup, so the owner can
                # undo before doing anything else.
                result["replaced_people"] = replaced["people"]
                result["replaced_deals"] = replaced["deals"]
                result["replaced_newest_fact_on"] = \
                    replaced["newest_fact_on"]
                result["restored_newest_fact_on"] = restored_newest
                result["newer_facts_replaced"] = \
                    replaced["newer_facts"]
                if replaced["newer_facts"]:
                    result["warning"] = (
                        f"the store you replaced held "
                        f"{replaced['newer_facts']} sourced fact(s) "
                        f"dated after this backup's newest fact "
                        f"({replaced['newest_fact_on']} vs "
                        f"{restored_newest or 'none'}); they are "
                        f"gone from the live store now, and one "
                        f"undo brings them back")
            if corrupt_aside:
                result["corrupt_store_preserved"] = corrupt_aside
                result["note"] = ("the store being replaced was not "
                                  "readable, so it was preserved "
                                  "untouched at corrupt_store_preserved "
                                  "and undo does not bring it back; "
                                  "undo starts empty, so the recovered "
                                  "deals cannot be undone away")
            elif not snapshotted:
                result["note"] = ("there was no readable store to "
                                  "bring back, so undo starts empty "
                                  "and the restored deals cannot be "
                                  "undone away")
            return result
        return self._locked(commit, reload=False)

    def review(self, today, days=7):
        """Weekly owner review: what closed, what is stuck, what is
        due next, questions waiting, totals. Read-only."""
        if isinstance(days, bool) or not isinstance(days, int) or days < 1:
            raise ValueError("days must be an integer >= 1")
        today = parse_date(today)
        since = today - timedelta(days=days - 1)
        people = self._people_by_id()
        def row(d):
            r = self._deal_row(d, today)
            # Closed when the stage changed, never when last
            # touched: correcting a December win in January read
            # as January's win, win rate and all, double-counting
            # the same money across weeks and the year boundary.
            r["closed_on"] = self._stage_since(d)
            return r
        closed = [row(d) for d in self.data["deals"]
                  if d["stage"] in TERMINAL and self._stage_since(d)
                  and since <= parse_date(self._stage_since(d))
                  <= today]
        d = self.digest(today)
        return {"date": today.isoformat(), "days": days,
                "since": since.isoformat(),
                "won": [r for r in closed if r["stage"] == "won"],
                "lost": [r for r in closed if r["stage"] == "lost"],
                "overdue": d["overdue"],
                "waiting_overdue": d.get("waiting_overdue", []),
                "due_today": d["due_today"],
                "due_soon": d["due_soon"],
                "overdue_invoices": d.get("overdue_invoices", []),
                "invoices_waiting": d.get("invoices_waiting", []),
                "uninvoiced_won": d.get("uninvoiced_won", []),
                "closing_soon": d.get("closing_soon", []),
                "stuck_in_stage": d.get("stuck_in_stage", []),
                "no_economic_buyer": d.get("no_economic_buyer", []),
                "no_champion": d.get("no_champion", []),
                "slipped_close": d.get("slipped_close", []),
                "stale": d["stale"],
                "unscheduled": d["unscheduled"],
                "snoozed": d.get("snoozed", []),
                "questions": d["questions"], "totals": d["totals"]}

    def review_markdown(self, today, days=7):
        esc = _esc_md
        r = self.review(today, days)
        def money(x):
            return _money_display(x)
        def line(x, note=""):
            return (f"- **{esc(x['person'])}**"
                    + (f" ({esc(x['company'])})" if x.get("company") else "")
                    + f" — {money(x)} · {x['stage'].title()}"
                    + (f" · {esc(x['title'])}" if x.get("title")
                       and x["title"] != "Untitled deal" else "")
                    + note)
        _period = ("this week" if days == 7
                   else f"the last {days} days")
        _title = ("Weekly review" if days == 7
                  else f"Review, last {days} days")
        lines = [f"# {_title}, {_fmt_date(r['since'])} to "
                 f"{_fmt_date(r['date'], year=True)}", ""]
        _listed = {x["deal_id"] for x in
                   r["overdue"] + r.get("waiting_overdue", [])
                   + r["due_today"] + r["due_soon"] + r["stale"]
                   + r["unscheduled"] + r.get("snoozed", [])}
        _uninvoiced = [x for x in r.get("uninvoiced_won", [])
                       if x["deal_id"] not in _listed]
        # An also-obligation row (kickoff behind an overdue
        # invoice) does not cover the money chase: deduping the
        # invoice section against it hid the chase the week the
        # kickoff entered a due section.
        _listed_primary = {x["deal_id"] for x in
                           r["overdue"] + r.get("waiting_overdue", [])
                           + r["due_today"] + r["due_soon"] + r["stale"]
                           + r["unscheduled"] + r.get("snoozed", [])
                           if not x.get("also_obligation")}
        _overdue_inv = [x for x in r.get("overdue_invoices", [])
                        if x["deal_id"] not in _listed_primary]
        _waiting_inv = [x for x in r.get("invoices_waiting", [])
                        if x["deal_id"] not in _listed_primary]
        _closing = [x for x in r.get("closing_soon", [])
                    if x["deal_id"] not in _listed]
        _slipped = [x for x in r.get("slipped_close", [])
                    if x["deal_id"] not in _listed]
        _stuck = [x for x in r.get("stuck_in_stage", [])
                  if x["deal_id"] not in _listed]
        _nobuyer = [x for x in r.get("no_economic_buyer", [])
                    if x["deal_id"] not in _listed
                    and x not in _stuck]
        sections = (("Won", r["won"],
                     f"nothing won {_period}"),
                    ("Lost", r["lost"],
                     f"nothing lost {_period}"),
                    ("Overdue on you", r["overdue"],
                     "nothing overdue on you"),
                    ("Waiting on them, past their date",
                     r.get("waiting_overdue", []),
                     "no customer is past their date"),
                    ("Due today", r["due_today"], "nothing due today"),
                    ("Due in the next 7 days", r["due_soon"],
                     "nothing due in the next 7 days"),
                    ("Close date slipped, still open", _slipped,
                     "no close date has slipped"),
                    ("Closing in the next 14 days", _closing,
                     "nothing closing in the next 14 days"),
                    ("Invoices overdue, chase payment",
                     _overdue_inv,
                     "no invoice is overdue"),
                    ("Won, not invoiced yet",
                     _uninvoiced,
                     "no won deal needs an invoice sent"),
                    ("Invoices waiting on them",
                     _waiting_inv,
                     "no invoice is waiting"),
                    ("Stuck in stage", _stuck,
                     "no deal stuck in its stage"),
                    ("No signer named yet", _nobuyer,
                     "every negotiation names who signs"),
                    ("Stale", r["stale"], "no deals gone quiet"),
                    ("Snoozed", r.get("snoozed", []),
                     "nothing snoozed"),
                    ("No due date", r["unscheduled"],
                     "every open deal has a due date"))
        shown = any(rows for _, rows, _ in sections) or r["questions"]
        if not self.data["deals"]:
            lines.append("No deals yet. Forward a customer chat with "
                         "a promise in it, and the next review will "
                         "start here.")
            return "\n".join(lines) + "\n"
        if not shown:
            lines.append(("A quiet week. " if days == 7
                          else "A quiet period. ")
                         + "Nothing closed, nothing due, "
                         "no questions waiting.")
        else:
            closed = []
            if r["won"]:
                closed.append(f"{len(r['won'])} won")
            if r["lost"]:
                closed.append(f"{len(r['lost'])} lost")
            needs = []
            needs_rows = []
            for rows, word in ((r.get("overdue_invoices", []),
                                "invoices overdue, chase payment"),
                               (r.get("uninvoiced_won", []),
                                "won but not invoiced yet"),
                               (r["overdue"], "overdue on you"),
                               (r.get("waiting_overdue", []),
                                "waiting on them past their date"),
                               (r["due_today"], "due today"),
                               (r["due_soon"],
                                "due in the next 7 days"),
                               (r.get("slipped_close", []),
                                "past their expected close date"),
                               (r.get("closing_soon", []),
                                "closing in the next 14 days"),
                               (r.get("stuck_in_stage", []),
                                "stuck in stage"),
                               (r.get("no_economic_buyer", []),
                                "in negotiation with no signer named yet"),
                               (r["stale"], "stale"),
                               (r["unscheduled"], "with no due date")):
                if rows:
                    needs_rows.append(rows)
                    if len(rows) == 1:
                        word = word.replace("invoices overdue",
                                            "invoice overdue", 1)
                    needs.append(f"{len(rows)} {word}")
            if r["questions"]:
                needs.append(f"{len(r['questions'])} question"
                             + ("s" if len(r["questions"]) != 1
                                else "") + " waiting")
            summary = []
            if closed:
                summary.append(("This week: " if days == 7
                                else f"Last {days} days: ")
                               + ", ".join(closed) + ".")
            closed_n = len(r["won"]) + len(r["lost"])
            if closed_n:
                rate = f"Win rate {_period}: {len(r['won'])} of " \
                       f"{closed_n} closed " \
                       f"({len(r['won']) * 100 // closed_n}%)"
                # Closed money is per currency, never summed across
                # currencies into a dollar figure: an IDR win plus a
                # USD loss is not a $60,003,000 week.
                by_cur = {}
                for x in r["won"] + r["lost"]:
                    if x["amount"] is None:
                        continue
                    cur = x.get("currency") or "USD"
                    slot = by_cur.setdefault(
                        cur, {"won": 0, "lost": 0, "collected": 0})
                    slot[x["stage"]] += x["amount"]
                    if x["stage"] == "won":
                        slot["collected"] += _amount_paid(x)
                parts = []
                for cur in sorted(by_cur):
                    slot = by_cur[cur]
                    if not slot["won"] + slot["lost"]:
                        continue
                    parts.append(
                        f"{_fmt_money(slot['won'], cur)} won of "
                        f"{_fmt_money(slot['won'] + slot['lost'], cur)} "
                        f"closed value, "
                        f"{_fmt_money(slot['collected'], cur)} "
                        f"collected, "
                        f"{_fmt_money(slot['won'] - slot['collected'], cur)} "
                        f"outstanding")
                if parts:
                    rate += ", " + "; ".join(parts)
                summary.append(rate + ".")
            if needs:
                summary.append(_needs_you_line(
                    needs, needs_rows, len(r["questions"])))
            if r.get("snoozed"):
                back = min(x["snoozed_until"] for x in r["snoozed"])
                summary.append(
                    f"Parked: {len(r['snoozed'])} snoozed, "
                    f"first back {_fmt_date(back)}.")
            lines.append(" ".join(summary))
        # A won deal with a dated kickoff sits in Won and in a due
        # section below. The Won row then points down instead of
        # repeating the identical line, so the promise reads once.
        listed_below = {x["deal_id"] for title, rows, _ in sections[2:]
                        if title not in ("Invoices overdue, chase payment",
                                         "Won, not invoiced yet",
                                         "Invoices waiting on them")
                        for x in rows}
        clear = []
        for title, rows, clear_label in sections:
            if not rows:
                # Closing sections list only deals not already shown
                # above; an empty section there does not mean
                # nothing is closing, and the clear sentence must
                # not contradict the needs line.
                if title == "Closing in the next 14 days" \
                        and r.get("closing_soon"):
                    continue
                if title == "Close date slipped, still open" \
                        and r.get("slipped_close"):
                    continue
                if title == "Invoices overdue, chase payment" \
                        and r.get("overdue_invoices"):
                    continue
                if title == "Won, not invoiced yet" \
                        and r.get("uninvoiced_won"):
                    continue
                if title == "Invoices waiting on them" \
                        and r.get("invoices_waiting"):
                    continue
                # An overdue invoice is a customer past their date
                # and an invoice still waiting, even though those
                # sections list open-deal waits and not-yet-due
                # invoices only. Their clear labels must not
                # contradict the chase section in the same review.
                # "Every won deal is invoiced or paid" reads the
                # same way beside an overdue chase: invoiced is
                # not collected, so that all-clear stays out too.
                if r.get("overdue_invoices") and title in (
                        "Waiting on them, past their date",
                        "Won, not invoiced yet",
                        "Invoices waiting on them"):
                    continue
                if title == "Stuck in stage" \
                        and r.get("stuck_in_stage"):
                    continue
                if title == "No signer named yet" \
                        and r.get("no_economic_buyer"):
                    continue
                # A snoozed deal is parked out of every needs-you
                # section, so an empty section does not mean the
                # promise is not overdue or undated; it means the
                # owner parked it. Claiming "nothing overdue"
                # beside a snoozed row due last week contradicts
                # the row itself, so those clear claims stay out
                # while anything is snoozed.
                if r.get("snoozed") and title in (
                        "Overdue on you",
                        "Waiting on them, past their date",
                        "Due today", "Due in the next 7 days",
                        "Close date slipped, still open",
                        "Closing in the next 14 days",
                        "Invoices overdue, chase payment",
                        "Won, not invoiced yet",
                        "Invoices waiting on them",
                        "Stuck in stage",
                        "No signer named yet",
                        "Stale", "No due date"):
                    continue
                clear.append(clear_label)
                continue
            lines.extend(["", f"## {title} ({len(rows)})"])
            def note(x, title=title):
                if title in ("Won", "Lost") \
                        and x["deal_id"] in listed_below:
                    if x.get("next_action"):
                        return (f" · {esc(x['next_action'])} "
                                "still to do, listed below")
                    return " · still listed below"
                bits = []
                if x.get("next_action"):
                    bits.append(f"next: {esc(x['next_action'])}")
                if x.get("due_date"):
                    bits.append(f"due {_fmt_date(x['due_date'])}")
                if x.get("close_date"):
                    # A slipped deal already listed as overdue is
                    # deduped out of the slipped section below, so
                    # its row must carry the warning itself: plain
                    # "closes 19 Dec" in a January review buried
                    # the forecast slip the digest headlines.
                    _slip = (parse_date(r["date"])
                             - parse_date(x["close_date"])).days
                    if _slip > 0 and x["stage"] not in TERMINAL:
                        bits.append(
                            f"close date passed {_slip}d ago "
                            f"(was {_fmt_date(x['close_date'])})")
                    else:
                        bits.append(
                            f"closes {_fmt_date(x['close_date'])}")
                if x.get("payment_status") == "paid":
                    bits.append("paid, collected")
                elif x.get("amount_paid"):
                    bits.append(
                        f"{_fmt_money(x['amount_paid'], x.get('currency', 'USD'))}"
                        f" of {_fmt_money(x['amount'], x.get('currency', 'USD'))}"
                        " paid")
                elif x.get("payment_status") == "invoiced":
                    bits.append("invoiced" + (
                        f", due {_fmt_date(x['invoice_due_date'])}"
                        if x.get("invoice_due_date") else ""))
                elif x["stage"] == "won" and x.get("amount") == 0:
                    bits.append("nothing owed")
                elif x["stage"] == "won":
                    bits.append("won, not invoiced yet")
                if x["stage"] == "lost" and x.get("lost_reason"):
                    bits.append(f"lost because: {esc(x['lost_reason'])}")
                if x.get("champion"):
                    bits.append(f"{esc(x['champion'])} is pushing it inside")
                if x.get("economic_buyer"):
                    bits.append("signs: "
                                f"{esc(x['economic_buyer'])}")
                elif x["stage"] == "negotiation":
                    bits.append("no signer named yet")
                if x.get("days_in_stage") is not None \
                        and x["stage"] not in TERMINAL:
                    bits.append(f"{x['days_in_stage']}d in stage")
                if x.get("snoozed_until"):
                    bits.append("snoozed until "
                                f"{_fmt_date(x['snoozed_until'])}")
                return (" · " + " · ".join(bits)) if bits else ""
            # Chat-sized at pro scale, same cap as the digest:
            # the section header carries the true count and the
            # overflow line names how many rows are not shown.
            lines.extend(line(x, note(x)) for x in rows[:8])
            if len(rows) > 8:
                lines.append(
                    f"- …and {len(rows) - 8} more here. "
                    "Ask for a name or a stage to narrow "
                    "the list.")
        if r["questions"]:
            lines.extend(["",
                          f"## Questions waiting ({len(r['questions'])})"])
            lines.extend(f"{i}. {esc(q['question'])}"
                         for i, q in enumerate(
                             r["questions"][:8], 1))
            if len(r["questions"]) > 8:
                lines.append(
                    f"…and {len(r['questions']) - 8} more "
                    "questions waiting; answer these first "
                    "and ask again.")
        else:
            clear.append("no questions waiting")
        if clear and shown:
            # Same rule as the digest: empty sections close in one
            # human sentence, never a wall of "- none".
            if len(clear) == 1:
                sentence = clear[0]
            elif len(clear) == 2:
                sentence = clear[0] + " and " + clear[1]
            else:
                sentence = ", ".join(clear[:-1]) + ", and " + clear[-1]
            lines.extend(["", sentence[0].upper() + sentence[1:] + "."])
        lines.extend(["", self.totals_markdown(today).strip()])
        return "\n".join(lines) + "\n"

    def apply_event(self, ev, today=None, owner_channel=False,
                    legacy_replay=False):
        return self._locked(lambda: self._apply_event(
            ev, today, owner_channel=owner_channel,
            legacy_replay=legacy_replay))

    @staticmethod
    def _question_ref_ids(q):
        """Every person/deal id a waiting question points at:
        structured refs plus the "(p001)"/"(d001)" candidate ids
        named in its wording. Ambiguous-identity questions carry
        their candidates only in the text, so a sweep that reads
        structured fields alone misses them and the digest keeps
        offering a deleted contact as a live answer."""
        refs = []
        for key in ("person_id", "deal_id", "merge_candidate_id"):
            if q.get(key):
                refs.append(q[key])
        refs.extend(q.get("candidate_ids") or [])
        refs.extend(re.findall(r"\(([pd]\d{3,})\)",
                               q.get("question") or ""))
        return list(dict.fromkeys(refs))

    def _queue_question(self, question, src, fields=None, person_id=None,
                        deal_id=None, event=None, held_values=None,
                        merge_candidate_id=None):
        candidate_ids = list(dict.fromkeys(
            re.findall(r"\(([pd]\d{3,})\)", question or "")))
        for q in self.data["questions"]:
            if q.get("source_msg_id") == src and q.get("fields") == fields \
                    and q.get("deal_id") == deal_id \
                    and q.get("person_id") == person_id:
                q["question"] = question  # wording stays current
                if candidate_ids:
                    q["candidate_ids"] = candidate_ids
                if event is not None:
                    q["event"] = event
                return q  # deduplicated
        q = {"question": question, "source_msg_id": src}
        if candidate_ids:
            q["candidate_ids"] = candidate_ids
        if fields:
            q["fields"] = fields
        if person_id:
            q["person_id"] = person_id
        if deal_id:
            q["deal_id"] = deal_id
        if event is not None:
            q["event"] = event
        if held_values:
            q["held_values"] = held_values
        if merge_candidate_id:
            q["merge_candidate_id"] = merge_candidate_id
        self.data["questions"].append(q)
        return q

    def _describe_person(self, person):
        if person.get("company"):
            return (f"{person['name']} at {person['company']} "
                    f"({person['id']})")
        return f"{person['name']} ({person['id']})"

    def _ambiguous_question(self, ev, email, company):
        """Name the actual candidates and the actual conflict. A
        question the owner cannot answer from its own wording is a
        dead end, and claiming two contacts match when one exists
        at another company is a false fact about the store."""
        name, n = ev["person"], norm(ev["person"])
        exact = [p for p in self.data["people"]
                 if norm(p["name"]) == n
                 or n in [norm(a) for a in p["aliases"]]]
        first = n.split()[0] if n.split() else n
        cands = exact or [p for p in self.data["people"]
                          if norm(p["name"]).split()[:1] == [first]]
        if email and not cands:
            cands = [p for p in self.data["people"]
                     if isinstance(p.get("email"), str)
                     and p["email"].strip().lower() == email]
        described = ", or ".join(self._describe_person(p) for p in cands)
        if len(cands) == 1 and email and cands[0].get("email") \
                and cands[0]["email"].strip().lower() != email:
            return (f"Is this {self._describe_person(cands[0])} with a "
                    f"new email ({email}, replacing "
                    f"{cands[0]['email']}), or a different {name}? "
                    f"Nothing was stored yet. Reply same person, "
                    f"or new person, and I will store the whole "
                    f"update.")
        if len(cands) == 1 and company and cands[0].get("company") \
                and norm(cands[0]["company"]) != norm(company):
            return (f"Is this {self._describe_person(cands[0])}, now "
                    f"at {company}, or a different {name}? Nothing "
                    f"was stored yet. Reply same person, or new "
                    f"person, and I will store the whole update.")
        if len(cands) > 1:
            return (f"Which {name} is this about: {described}? "
                    f"Nothing was stored yet. Reply with the full "
                    f"name, or say new person, and I will store "
                    f"the whole update.")
        if cands:
            return (f"Is this {described}, or a different {name}? "
                    f"Nothing was stored yet. Reply same person, "
                    f"or new person, and I will store the whole "
                    f"update.")
        return (f"Who is {name} in this update"
                + (f" at {company}" if company else "")
                + "? Nothing was stored yet. Reply with the "
                  "full name and company and I will store the "
                  "whole update.")

    def _held_answer_merge(self, ev, owner_channel):
        """The documented answer path: the owner answers the one
        question and the agent re-applies only the confirmed
        field(s) with the same source_msg_id. The held payload must
        come back with it, or answering deletes the deal. Merge the
        answer over the held event; answer fields win, held fields
        the answer does not mention survive. A second, distinct
        deal update reusing the same source id is not an answer
        and is left alone."""
        for q in self.data["questions"]:
            held = q.get("event")
            if not held or q.get("source_msg_id") != ev["source_msg_id"] \
                    or q.get("deal_id") is not None:
                continue
            answer_keys = set(ev) - {"source_msg_id", "correction",
                                     "owner_confirmed", "confidence"}
            identity_keys = {"person", "company", "email", "aliases",
                             "deal_title"}
            held_uncertain = set(held.get("uncertain_fields") or [])
            same_person = norm(ev["person"]) == norm(held.get("person"))
            if not (same_person or answer_keys <= identity_keys
                    or answer_keys <= identity_keys | held_uncertain):
                continue
            merged = dict(held)
            for key, value in ev.items():
                if key != "source_msg_id":
                    merged[key] = value
            merged["uncertain_fields"] = [
                f for f in (held.get("uncertain_fields") or [])
                if f not in ev]
            if not merged["uncertain_fields"]:
                merged.pop("uncertain_fields", None)
            if "confidence" not in ev and owner_channel:
                merged.pop("confidence", None)
            if not owner_channel:
                # A confirmation flag inside the held payload was
                # never authenticated; it does not become true by
                # being answered around.
                merged.pop("owner_confirmed", None)
            return merged
        return ev

    @staticmethod
    def _looks_like_second_deal(existing, ev):
        """A titled event naming a new project at a different amount
        and an earlier stage than the one untitled deal on file is a
        second deal, not a rename. Renaming would overwrite the first
        deal's amount and bury it. A title arriving for the same deal
        (same amount, or stage moving forward) still renames."""
        amt = ev.get("amount")
        if existing.get("amount") is None or amt is None:
            return False
        try:
            if float(amt) == float(existing["amount"]):
                return False
        except (TypeError, ValueError):
            return False
        stage = ev.get("stage")
        if stage in STAGES and existing["stage"] in STAGES:
            return STAGES.index(stage) < STAGES.index(existing["stage"])
        return False

    def _identity_salvage(self, ev, uncertain):
        """Fields to hold (not block on) when identity is otherwise
        corroborated: a conflicting company on a uniquely named
        contact, or a same-domain email variant on an exact
        name+company match. Returns [] when identity itself is
        genuinely ambiguous; that path still queues whole."""
        people = self.data["people"]
        name = norm(ev.get("person"))
        if not name or "person" in uncertain:
            return []
        exact = [q for q in people if norm(q["name"]) == name
                 or name in [norm(a) for a in q["aliases"] if norm(a)]]
        cands = exact
        if not cands and len(name.split()) == 1:
            cands = [q for q in people
                     if norm(q["name"]).split()[:1] == [name]]
        if len(cands) != 1:
            return []
        person = cands[0]
        hold = []
        company, email = ev.get("company"), ev.get("email")
        if company and "company" not in uncertain \
                and person.get("company") \
                and norm(person["company"]) != norm(company) \
                and not (email and person.get("email")
                         and email.strip().lower()
                         != person["email"].strip().lower()):
            belongs_elsewhere = any(
                q["id"] != person["id"] and q.get("company")
                and norm(q["company"]) == norm(company) for q in people)
            # Champion-move shape is not cross-contamination: same
            # titled deal at the old account, but a different
            # amount or an earlier stage at the new company.
            # Salvaging here nulls the company and the update
            # overwrites the old deal's money and promise before
            # the owner answers (2026-12-23 bark: Northwind
            # $4,500 overdue became Brightpath $6,000 under the
            # Northwind label, then vanished on answer). Hold
            # the whole update for the same/new-person answer;
            # confirming splits a second deal at the new account.
            moved = False
            for d in self.data["deals"]:
                if d["person_id"] != person["id"] \
                        or not ev.get("deal_title") \
                        or norm(d["title"]) != norm(ev["deal_title"]):
                    continue
                acct = d.get("company") or person.get("company")
                if not acct or norm(acct) == norm(company):
                    continue
                amt = ev.get("amount")
                if amt is not None and d.get("amount") is not None \
                        and float(amt) != float(d["amount"]):
                    moved = True
                if ev.get("stage") in STAGES \
                        and d.get("stage") in STAGES \
                        and STAGES.index(ev["stage"]) \
                        < STAGES.index(d["stage"]):
                    moved = True
            corroborated = belongs_elsewhere and not moved
            if not corroborated and not moved:
                for d in self.data["deals"]:
                    if d["person_id"] != person["id"]:
                        continue
                    if ev.get("amount") is not None \
                            and d.get("amount") == ev["amount"]:
                        corroborated = True
                    if ev.get("stage") and d.get("stage") in STAGES \
                            and ev["stage"] in STAGES and (
                            ev["stage"] == d["stage"]
                            or STAGES.index(ev["stage"])
                            == STAGES.index(d["stage"]) + 1):
                        corroborated = True
                    na = set(norm(ev.get("next_action")).split())
                    nb = set(norm(d.get("next_action")).split())
                    if na and nb and len(na & nb) >= 2:
                        corroborated = True
                    if ev.get("due_date") \
                            and d.get("due_date") == ev["due_date"]:
                        corroborated = True
            if corroborated:
                hold.append("company")
        if email and "email" not in uncertain and person.get("email") \
                and email.strip().lower() \
                != person["email"].strip().lower() \
                and company and person.get("company") \
                and norm(company) == norm(person["company"]) \
                and email.split("@")[-1].strip().lower() \
                == person["email"].split("@")[-1].strip().lower():
            hold.append("email")
        return hold

    def _apply_event(self, ev, today=None, owner_channel=False,
                     forced_person_id=None, new_person=False,
                     forced_deal_id=None, legacy_replay=False,
                     forced_new_deal=False):
        """Apply one extracted event. Required: source_msg_id, person.
        Optional: email, company, aliases (confirmed alternate names),
        deal_title, amount, stage, next_action, due_date, close_date
        (expected signing date, distinct from the next-step due date),
        lost_reason,
        correction (bool), confidence (0-1), uncertain_fields (list),
        currency. Uncertain identity fields and low-confidence events are
        held behind a question with their payload, never stored as fact."""
        raw_source_text = ev.get("source_text") if isinstance(ev, dict) else None
        ev, error = validate_event(
            ev, evidence_checked=owner_channel,
            owner_channel=owner_channel,
            legacy_replay=legacy_replay,
            message_day=parse_date(today) if today
            else owner_today())
        if error:
            return {"ok": False, "error": error}
        # Trust boundary: owner_confirmed and a correction that
        # reopens or closes a deal, changes a stored email, or
        # overrides a frozen terminal deal only count when the
        # caller marks this apply as coming from the owner's own
        # channel (CLI --owner-channel), which extracted event JSON
        # cannot set. Flags inside forwarded content are ignored
        # for those guards. An ordinary correction (a later amount,
        # date, or stage superseding an earlier one on an open
        # deal) still works from extraction.
        owner_ok = bool(owner_channel and ev.get("owner_confirmed"))
        owner_correction = bool(owner_channel and ev.get("correction"))
        ev = self._held_answer_merge(ev, owner_channel)
        owner_ok = bool(owner_channel and ev.get("owner_confirmed"))
        owner_correction = bool(owner_channel and ev.get("correction"))
        # Extraction salvage for three general omission classes
        # measured on the unseen fixture (2026-12-22): a meta
        # sender ("Owner", "Assistant") emitted as the person while
        # the text names exactly one known customer; a revised or
        # final-offer amount quoted in evidence but omitted from
        # the amount field; a stated loss ("chose a cheaper
        # competitor, deal is lost") emitted with no stage. The
        # evidence quote was already checked against the message,
        # so these read only checked words, never roster state.
        if norm(ev.get("person")) in ("owner", "owner note",
                                      "assistant", "forwarded message"):
            named = [q for q in self.data["people"]
                     if re.search(r"\b" + re.escape(q["name"]) + r"\b",
                                  raw_source_text or "", re.I)]
            if len(named) == 1:
                ev = dict(ev, person=named[0]["name"])
                if not ev.get("company") and named[0].get("company"):
                    ev["company"] = named[0]["company"]
        if ev.get("amount") is None and ev.get("evidence"):
            stated = [v for v in _evidence_amounts(ev["evidence"])
                      if v >= 1000]
            if len(stated) == 1 and re.search(
                    r"\b(revised|final|counter|"
                    r"budget|offer)\b", ev["evidence"], re.I) \
                    and not _amount_is_conditional(ev["evidence"]) \
                    and not re.search(
                        r"\b(could|might|if|not agreed|conditional)\b",
                        ev["evidence"], re.I):
                ev = dict(ev, amount=stated[0])
        if not ev.get("stage") and raw_source_text and re.search(
                r"\b(deal is|is|went) lost\b|"
                r"\bchose (a )?(cheaper|another|other) "
                r"(competitor|vendor)\b|\bwent with another\b",
                raw_source_text, re.I):
            ev = dict(ev, stage="lost")
            if not ev.get("lost_reason") and re.search(
                    r"cheaper (competitor|vendor)",
                    raw_source_text, re.I):
                ev["lost_reason"] = "Chose cheaper competitor"
        # Invented email guard (unseen2 lane): an extracted email
        # that never appears in the checked source text was
        # constructed from name+company, not stated. It queues as
        # uncertain instead of storing silently; a stated email,
        # and owner-channel entry with no source text, are unchanged.
        # A known contact's email may legitimately arrive in the
        # message header, outside the body source_text; identity
        # is already corroborated and variant/conflict handling
        # below queues disagreements. The guard targets an
        # unstated email introducing a brand-new identity.
        _known_identity = any(
            norm(q.get("name")) == norm(ev.get("person"))
            or (q.get("email") and ev.get("email")
                and q["email"].strip().lower()
                == ev["email"].strip().lower())
            for q in self.data["people"])
        if ev.get("email") and raw_source_text and not owner_channel \
                and not _known_identity \
                and ev["email"].strip().lower() \
                not in raw_source_text.lower():
            uf = list(ev.get("uncertain_fields") or [])
            if "email" not in uf:
                ev = dict(ev, uncertain_fields=uf + ["email"])
        # Stage inference from stated buyer action (unseen2 lane):
        # extraction defaults to discovery even when the checked
        # words say the buyer asked for a proposal/quote, asked
        # for contract/payment terms, or stated authority, budget
        # and timeline together. Those are the stage definitions a
        # seller uses, so the engine advances a discovery-default
        # (or absent) stage on that evidence only. It never
        # downgrades, never touches terminal stages, and an
        # explicitly extracted later stage always wins.
        if ev.get("stage") in (None, "discovery") \
                and "stage" not in (ev.get("uncertain_fields") or []):
            words = " ".join(str(ev.get(k) or "") for k in
                             ("evidence", "next_action")) \
                + " " + (raw_source_text or "")
            inferred = None
            if re.search(r"\b(send|sent|sending)\b[^.]{0,30}"
                         r"\b(contract|payment terms|terms)\b|"
                         r"\b(contract|payment terms)\b[^.]{0,20}"
                         r"\b(sent|ready|please)\b", words, re.I):
                inferred = "negotiation"
            elif re.search(r"\b(send|sent|sending|revised|final)\b"
                           r"[^.]{0,30}\b(proposal|quote)\b|"
                           r"\b(proposal|quote)\b[^.]{0,20}"
                           r"\b(sent|requested|please)\b|"
                           r"\blooking forward to the proposal\b",
                           words, re.I):
                inferred = "proposal"
            elif re.search(r"\b(decision maker|decision-maker|"
                           r"i decide|final say|sign-off is mine|"
                           r"i sign off)\b", words, re.I) \
                    and (ev.get("amount") is not None
                         or _evidence_amounts(ev.get("evidence") or "")) \
                    and re.search(
                        r"\b(timeline|live by|launch|deadline|"
                        r"january|february|march|april|may|june|july|"
                        r"august|september|october|november|december|"
                        r"next month|this quarter|q[1-4])\b",
                        words, re.I):
                inferred = "qualified"
            if inferred:
                ev = dict(ev, stage=inferred)
        src = ev["source_msg_id"]
        # Content identity only for evidence-carrying forwards;
        # an evidence-less identical contact update is a touch
        # that refreshes recency, not a re-forward.
        digest = (_event_content_hash(ev) if ev.get("evidence")
                  else _event_hash(ev))
        if digest in self.data["applied_events"] \
                or _event_hash(ev) in self.data["applied_events"]:
            # The hash outlives the record: after the owner deletes
            # the person or the deal, the same chat forwarded again
            # is still a duplicate, but "already stored" would be a
            # lie the digest contradicts. Say what is on file now
            # and name the exact way back; never resurrect a record
            # the owner deleted, and never claim it is stored.
            _matches = {q["id"] for q in self.data["people"]
                        if norm(q.get("name")) == norm(ev["person"])
                        or norm(ev["person"]) in
                        [norm(a) for a in q.get("aliases") or []]
                        or (q.get("email") and ev.get("email")
                            and q["email"].strip().lower()
                            == ev["email"].strip().lower())}
            _on_file = any(d.get("person_id") in _matches
                           for d in self.data["deals"]) or any(
                q.get("person_id") in _matches
                or q.get("merge_candidate_id") in _matches
                or q.get("source_msg_id") == src
                for q in self.data["questions"])
            if _on_file:
                return {"ok": True, "duplicate": True, "applied": [],
                        "queued": [], "on_file": True,
                        "relay": (f"Already stored: that update about "
                                  f"{ev['person']} was forwarded "
                                  f"before, so nothing changed.")}
            _stack = self.data.get("undo_stack") or []
            _undo_hint = (
                " Undo brings the deleted record back."
                if _stack and str(_stack[-1].get("label", ""))
                .startswith("delete") else
                f" Forward a newer message from {ev['person']}, or "
                f"re-add them in your own words, and it will store "
                f"fresh.")
            return {"ok": True, "duplicate": True, "applied": [],
                    "queued": [], "on_file": False,
                    "relay": (f"Not stored: that update about "
                              f"{ev['person']} was forwarded before, "
                              f"but no record for them is on file "
                              f"now, so nothing was stored again."
                              f"{_undo_hint}")}
        # Re-forward with extraction variance: fields may be
        # rephrased, but the checked evidence quote is verbatim
        # from the same message. A long exact quote already on
        # this person's deal is that message again, not a new
        # update, even if the owner has since finished the next
        # action it named. Owner corrections are exempt: fixing
        # a value under the same quote is the owner's word. A
        # short quote counts too when it carries a digit ("budget
        # $4500"): that is a discriminating fact, and without this
        # a cross-channel re-forward resurrects a finished next
        # action. A purely verbal short quote ("sounds good")
        # recurs in genuinely new updates, so it never dedupes.
        # Short quotes must match raw-exact, not norm-folded:
        # norm strips the minus sign, so "budget is $-500" would
        # swallow the confirming "budget is $500" as a duplicate.
        _ev_quote = norm(ev.get("evidence"))
        _ev_raw = str(ev.get("evidence") or "").strip().lower()
        _short_digit = (len(_ev_quote) < 20
                        and any(c.isdigit() for c in _ev_quote))
        if _ev_quote and (len(_ev_quote) >= 20 or _short_digit) \
                and not owner_channel \
                and not ev.get("correction"):
            _people = {q["id"] for q in self.data["people"]
                       if norm(q.get("name")) == norm(ev["person"])
                       or norm(ev["person"]) in
                       [norm(a) for a in q.get("aliases") or []]}
            for _deal in self.data["deals"]:
                if _deal.get("person_id") not in _people:
                    continue
                if ev.get("deal_title") and _deal.get("title") \
                        and norm(ev["deal_title"]) != norm(_deal["title"]):
                    continue
                if any(norm(f.get("evidence")) == _ev_quote
                       and (not _short_digit or str(
                           f.get("evidence") or "").strip().lower()
                           == _ev_raw)
                       for f in _deal.get("facts") or []):
                    # Same quote, fuller extraction: a retry that
                    # now reads stage won / payment paid (or any
                    # material state the stored deal does not
                    # carry) is not a duplicate to swallow. The
                    # quote dedupe exists to stop a finished next
                    # action resurrecting, never to drop money
                    # truth, so material differences fall through
                    # to the normal gates. A next action the owner
                    # already finished stays finished: strip it
                    # (and its date) from the bypassing event.
                    def _material_differs():
                        for _f in ("stage", "payment_status",
                                   "invoice_due_date", "close_date",
                                   "lost_reason", "champion",
                                   "economic_buyer", "currency"):
                            _new = ev.get(_f)
                            if _new is not None and norm(_new) != \
                                    norm(_deal.get(_f)):
                                return True
                        for _f in ("amount", "amount_paid"):
                            _new = ev.get(_f)
                            if _new is not None:
                                try:
                                    if float(_new) != float(
                                            _deal.get(_f) or 0):
                                        return True
                                except (TypeError, ValueError):
                                    return True
                        return False
                    if not _material_differs():
                        return {"ok": True, "duplicate": True,
                                "applied": [], "queued": [],
                                "relay": (f"Already stored: that "
                                          f"update about "
                                          f"{ev['person']} was "
                                          f"forwarded before, so "
                                          f"nothing changed.")}
                    _done_actions = {
                        norm(f.get("value"))
                        for f in _deal.get("facts") or []
                        if f.get("field") == "next_action_done"}
                    if ev.get("next_action") and \
                            norm(ev["next_action"]) in _done_actions:
                        ev = dict(ev)
                        ev.pop("next_action", None)
                        ev.pop("due_date", None)
        # Restored-from-export duplicate: the original message id
        # survived in imported_sources even though its evidence
        # quote and event hash did not. Re-forwarding it must not
        # resurrect a next action the owner already finished.
        if not owner_channel and not ev.get("correction"):
            _people = {q["id"] for q in self.data["people"]
                       if norm(q.get("name")) == norm(ev["person"])
                       or norm(ev["person"]) in
                       [norm(a) for a in q.get("aliases") or []]}
            for _deal in self.data["deals"]:
                if _deal.get("person_id") not in _people:
                    continue
                if src in _deal_source_ids(_deal) and not any(
                        f.get("source_msg_id") == src
                        for f in _deal.get("facts") or []):
                    return {"ok": True, "duplicate": True,
                            "applied": [], "queued": [],
                            "restored_from_export": True,
                            "relay": (f"Already stored: that update "
                                      f"about {ev['person']} was "
                                      f"forwarded before and restored "
                                      f"from an export, so nothing "
                                      f"changed.")}
        today = parse_date(today) if today else owner_today()
        self._snapshot(f"apply {src} ({ev['person']})", today)
        # The event hash is recorded only once the event is held behind
        # a question or actually applied. A failed ambiguous apply must
        # stay retryable: recording it here would silently swallow the
        # owner's retry after they resolve the ambiguity.

        merged_person = self._merge_split_answer(ev, owner_channel)
        if merged_person is not None:
            storable_now = [f for f in ("amount", "stage", "next_action",
                                        "due_date", "close_date", "payment_status",
                                        "invoice_due_date", "champion",
                                        "economic_buyer", "lost_reason")
                            if ev.get(f) is not None]
            if not storable_now:
                self.data["applied_events"].append(digest)
                self.save()
                return {"ok": True, "person_id": merged_person["id"],
                        "applied": ["person"], "queued": [],
                        "merged_person": merged_person["name"]}
        # Next action carrying its date ("Send sample import by
        # Dec 21") with due_date omitted: the date is when, not
        # what. Strip it from the wording and, when no due date
        # was extracted, resolve it against the message date
        # with the same year rule the prompt states.
        if isinstance(ev.get("next_action"), str):
            m = re.search(
                r"\s+by\s+(jan|feb|mar|apr|may|jun|jul|aug|sep|sept|"
                r"oct|nov|dec)[a-z]*\s+(\d{1,2})\s*$",
                ev["next_action"], re.I)
            if m:
                ev = dict(ev)
                ev["next_action"] = ev["next_action"][:m.start()].strip()
                if not ev.get("due_date"):
                    month = ("jan feb mar apr may jun jul aug sep oct "
                             "nov dec").split().index(
                                 m.group(1).lower()[:3]) + 1
                    year = today.year + (1 if month < today.month else 0)
                    try:
                        ev["due_date"] = date(
                            year, month, int(m.group(2))).isoformat()
                    except ValueError:
                        pass
        uncertain = [f for f in (ev.get("uncertain_fields") or [])
                     if f in ev and f != "deal_title"]
        storable = [f for f in ("amount", "stage", "next_action", "due_date",
"close_date", "payment_status",
                                "invoice_due_date", "champion",
                                "economic_buyer", "lost_reason")
                    if ev.get(f) is not None]
        # Stated-budget certainty is engine-owned once evidence is
        # checked: the intake contract stores a hedged, approved,
        # or scope-conditional budget ("around 8k", "budget
        # approved ~8k", "Budget 6.5k?", "budget $10,100 if it can
        # be automated") as a stated pipeline estimate; only an
        # amount whose approval or value is itself pending a
        # decision (checking with a partner, if finance approves,
        # conflicting stated values) queues. Extraction marking
        # such a budget uncertain held the only statement of it
        # behind a question and understated open pipeline, so the
        # engine enforces the contract for those constructions:
        # uncertainty clears when the quote states exactly this
        # amount as a budget, no other amount conflicts, no
        # approval-conditional wording rides along, and the figure
        # is not a per-unit rate. A plain uncertain amount with no
        # budget construction, and conditional, conflicting, and
        # rate amounts, stay queued for the owner.
        if "amount" in uncertain and ev.get("evidence") \
                and ev.get("amount") is not None:
            try:
                amt_val = float(ev["amount"])
            except (TypeError, ValueError):
                amt_val = None
            stated = _evidence_amounts(ev["evidence"])
            others = [v for v in stated
                      if v >= 1000 and amt_val is not None
                      and abs(v - amt_val) >= 0.01]
            rate = re.search(
                r"\b(per|each|/)\s*(seat|user|month|mo|year|yr|"
                r"unit|person|head)\b",
                ev["evidence"], re.I)
            budget_stated = re.search(
                r"(~|\b(around|roughly|approximately|approx|about|"
                r"maybe|estimate|estimated|approved|confirmed|agreed)"
                r"\b|\?\s*$)|"
                # Scope-conditional budget: the if-clause is about
                # feasibility or scope, not approval.
                r"\bbudget\b[^.]{0,40}\bif\b|"
                r"\bif\b[^.]{0,40}\b(can|could|includes?|included|"
                r"covers?|works?)\b",
                ev["evidence"], re.I)
            # Plain revised amount at confidence >= 0.8: the intake
            # contract says 0.8+ means no uncertain fields, so a
            # plainly stated revised/final figure queues only when
            # conditional or conflicting wording rides along.
            plain_confident = ev.get("confidence") is not None \
                and ev["confidence"] >= 0.8
            if amt_val is not None and (budget_stated or plain_confident) \
                    and not others \
                    and not rate \
                    and not _amount_is_rate_with_quantity(
                        ev.get("source_text") or ev["evidence"],
                        amt_val) \
                    and not _amount_is_commission_base(
                        ev.get("source_text") or ev["evidence"],
                        amt_val) \
                    and not _amount_is_historical_spend(
                        ev.get("source_text") or ev["evidence"],
                        amt_val) \
                    and not _amount_is_context_money(
                        ev.get("source_text") or ev["evidence"],
                        amt_val) \
                    and not _amount_is_rejected_quote(
                        ev.get("source_text") or ev["evidence"],
                        amt_val) \
                    and not _amount_is_non_deal_figure(
                        ev.get("source_text") or ev["evidence"],
                        amt_val) \
                    and not _amount_is_count_figure(
                        ev.get("source_text") or ev["evidence"],
                        amt_val) \
                    and not _amount_is_bounded_figure(
                        ev.get("source_text") or ev["evidence"],
                        amt_val) \
                    and any(abs(v - amt_val) < 0.01 for v in stated) \
                    and not _amount_is_conditional(ev["evidence"]):
                uncertain = [f for f in uncertain if f != "amount"]
                if not uncertain and ev.get("confidence") is not None \
                        and ev["confidence"] < 0.7:
                    ev = dict(ev, confidence=0.8)
        # Identity salvage: identity is corroborated but one field
        # conflicts. A uniquely named contact whose stated company
        # belongs to a different known contact (extraction cross-
        # contamination) or whose deal context corroborates, and an
        # exact name+company with a same-domain email variant, used
        # to queue the whole event as person_ambiguous and store
        # nothing, repeatedly. Store the update on the corroborated
        # person; queue only the conflicting field as a held value,
        # never overwriting the stored company or email.
        uncertain = sorted(set(uncertain)
                           | set(self._identity_salvage(ev, uncertain)))
        low_conf = ev.get("confidence") is not None and ev["confidence"] < 0.7 \
            and bool(storable or uncertain)
        # Evidence-verified intake: the quote was checked against the
        # message, so a low self-reported confidence no longer holds
        # the whole event (holding a first mention splits the contact
        # when the next message uses a short form). Identity stores;
        # every storable field queues as a held value for the owner
        # instead of landing as fact. Without evidence (legacy/owner
        # paths) low confidence still holds everything.
        if low_conf and ev.get("evidence") and "person" not in uncertain:
            uncertain = sorted(set(uncertain) | set(storable))
        if "person" in uncertain or (low_conf and not ev.get("evidence")):
            fields = sorted(set(uncertain) | set(storable)
                            | ({"low_confidence"} if low_conf else set()))
            phrases = ", ".join(
                self._value_phrase(FIELD_BASE.get(f, f), ev)
                if FIELD_BASE.get(f, f) in ("amount", "due_date", "close_date",
                                            "payment_status",
                                            "invoice_due_date", "champion",
                                            "economic_buyer",
                                            "stage", "next_action")
                else FIELD_PHRASES.get(f, f.replace("_", " "))
                for f in fields)
            q = self._queue_question(
                f"I am not sure about {phrases} for "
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
        context = {k: ev.get(k) for k in
                   ("amount", "stage", "due_date", "close_date",
                    "next_action", "deal_title") if k not in uncertain}
        if forced_person_id:
            resolved, res_ambiguous = \
                self.person(forced_person_id), False
        elif new_person:
            resolved, res_ambiguous = None, False
        else:
            resolved, res_ambiguous, _ = self._resolve_person(
                ev["person"], email, company, aliases,
                confirmed=bool(ev.get("correction")),
                owner_correction=owner_correction, context=context)
        person_only = not storable and not ev.get("deal_title") \
            and not forced_deal_id
        # Multi-threaded deal guard: a new contact at a known
        # company forwarding about the same titled deal at the
        # same amount is usually the champion/buyer pair on one
        # deal, not a second deal. Creating it silently doubles
        # the pipeline ($12,000 read as $24,000 in the 2026-12-22
        # pro journey). Hold the whole update behind one plain
        # question; a different amount, title, or company still
        # opens its own deal without asking.
        if resolved is None and not res_ambiguous and not new_person \
                and not forced_person_id and not forced_deal_id \
                and company and _real_title(ev.get("deal_title")) \
                and ev.get("amount") is not None \
                and "amount" not in uncertain:
            for d in self.data["deals"]:
                if d["stage"] in TERMINAL \
                        or norm(d["title"]) != norm(ev["deal_title"]) \
                        or d.get("amount") is None \
                        or float(d["amount"]) != float(ev["amount"]) \
                        or (d.get("currency") or "USD") != \
                        (ev.get("currency") or "USD"):
                    continue
                owner = self.person(d["person_id"])
                # A near-name variant of the owner (Leo Martin /
                # Leo Martins) is an identity question the
                # existing merge machinery owns, not a second
                # stakeholder on the deal.
                mine = norm(ev["person"]).split()
                theirs = norm(owner["name"]).split() if owner else []
                if mine and theirs and mine[0] == theirs[0] and \
                        len(mine) > 1 and len(theirs) > 1 and \
                        (mine[-1].startswith(theirs[-1]) or
                         theirs[-1].startswith(mine[-1])):
                    continue
                acct = d.get("company") or \
                    (owner or {}).get("company")
                if not acct or norm(acct) != norm(company):
                    continue
                q = self._queue_question(
                    f"Is {ev['person']}'s update about the same "
                    f"{_real_title(d['title'])} deal as "
                    f"{owner['name']}'s "
                    f"({_fmt_money(d['amount'], d.get('currency'))} "
                    f"at {acct}), or a separate deal? Nothing was "
                    f"stored yet, so the pipeline is not counted "
                    f"twice. Reply same deal, or separate deal, "
                    f"and I will store the whole update.",
                    src, fields=["deal_same"], deal_id=d["id"],
                    event=ev)
                self.save()
                return {"ok": False, "held": True,
                        "queued_question": q["question"],
                        "queued": ["deal_same"]}
        if resolved is not None and not res_ambiguous and not person_only \
                and not ev.get("deal_title") and not forced_deal_id:
            mine_pre = [d for d in self.data["deals"]
                        if d["person_id"] == resolved["id"]]
            if len(mine_pre) > 1:
                q = self._queue_question(
                    _which_deal_question(resolved["name"], mine_pre, ev),
                    src, fields=["deal_title"],
                    person_id=resolved["id"], event=ev)
                self.save()
                return {"ok": False, "queued_question": q["question"],
                        "queued": ["deal_ambiguous"]}
        # One transfer paying every unpaid invoice, extracted with
        # a combined title ("Packaging and Labels") that matches
        # no stored deal, used to open a phantom won/paid deal at
        # the transfer total: won double-counted and the digest
        # chased the originals again (2026-12-23 bark). A paid
        # amount exactly covering all unpaid deals is the same
        # which-deal question the title-less path asks; a truly
        # separate deal stays one "new deal" answer away.
        if resolved is not None and not res_ambiguous \
                and not person_only and ev.get("deal_title") \
                and not forced_deal_id and not forced_new_deal \
                and "amount" not in uncertain \
                and "payment_status" not in uncertain:
            mine_pre = [d for d in self.data["deals"]
                        if d["person_id"] == resolved["id"]]
            if mine_pre and not any(
                    norm(d["title"]) == norm(ev["deal_title"])
                    for d in mine_pre) \
                    and _payment_covers_all(mine_pre, ev):
                q = self._queue_question(
                    _which_deal_question(resolved["name"], mine_pre, ev),
                    src, fields=["deal_title"],
                    person_id=resolved["id"], event=ev)
                self.save()
                return {"ok": False, "queued_question": q["question"],
                        "queued": ["deal_ambiguous"]}
        if person_only and resolved is None and not res_ambiguous \
                and not company and not email and not owner_channel \
                and not forced_person_id and not new_person:
            # Name-only chatter from someone the store does not know
            # is not a CRM record: no company, email, or deal fact
            # gives the owner anything to act on, and recording it
            # pollutes the roster every later extraction reads. A
            # known contact's chatter still touches them below, and
            # an unknown person with a company or email still lands
            # as a deal-less lead. The owner saying so on their own
            # channel still records the person.
            stack = self.data.get("undo_stack") or []
            if stack and stack[-1].get("label") == \
                    f"apply {src} ({ev['person']})":
                stack.pop()
            self.data["applied_events"].append(digest)
            self.save()
            return {"ok": True, "applied": [], "queued": [],
                    "relay": f"No deal fact in that message, so "
                             f"nothing was stored for {ev['person']}. "
                             f"Source {src}."}
        # Capture before upsert mutates it: a legacy deal with no
        # account of its own still belongs to the old company.
        pre_company = resolved.get("company") if resolved else None
        known_ids = {q["id"] for q in self.data["people"]}
        person, ambiguous, conflicts, id_facts = self.upsert_person(
            ev["person"], email, company, src, aliases=aliases,
            confirmed=bool(ev.get("correction")),
            owner_correction=owner_correction, context=context,
            forced_person_id=forced_person_id,
            new_person=new_person)
        is_new_person = person is not None and person["id"] not in known_ids
        if ambiguous:
            exact = [x for x in self.data["people"]
                     if norm(x["name"]) == norm(ev["person"])
                     or norm(ev["person"]) in
                     [norm(a) for a in x["aliases"]]]
            q = self._queue_question(
                self._ambiguous_question(ev, email, company),
                src, event=ev,
                person_id=exact[0]["id"] if len(exact) == 1 else None)
            self.save()  # the question must survive CLI exit
            return {"ok": False, "queued_question": q["question"],
                    "queued": ["person_ambiguous"]}

        mine = [d for d in self.data["deals"] if d["person_id"] == person["id"]]
        if person_only:
            # Person-only event (chatter, nudge, first mention with
            # no deal fact): a known contact is touched and a lead
            # with company/email is recorded, but no phantom
            # discovery deal is invented, and chatter never queues
            # a which-deal question against their real deals.
            person["last_touched"] = today.isoformat()
            self.data["applied_events"].append(digest)
            self.save()
            return {"ok": True, "person_id": person["id"],
                    "applied": ["person"],
                    "queued": ["alias_conflict"] if conflicts else [],
                    "relay": f"Stored: {person['name']}. Source {src}."}
        deal = None
        if forced_new_deal:
            # Owner answered a reopen question with "new deal":
            # a renewal or repeat order opens its own deal for
            # the same contact, so the closed record (won and
            # collected, or lost with its reason) stays whole
            # instead of being rewritten as open pipeline.
            pass
        elif forced_deal_id:
            # Owner named the deal by id (answer --deal-id). Title
            # matching cannot do this job: chat deals share the
            # "Untitled deal" placeholder, so the first one matched
            # whichever the owner picked. Internal only, like
            # forced_person_id; event JSON cannot set it.
            deal = next((d for d in mine
                         if d["id"] == forced_deal_id), None)
            if deal is None:
                return {"ok": False, "error":
                        "that deal belongs to a different contact; "
                        "nothing was stored"}
        elif ev.get("deal_title"):
            titled = [d for d in mine
                      if norm(d["title"]) == norm(ev["deal_title"])]
            def _acct(d):
                return d.get("company") or pre_company
            cands = [d for d in titled
                     if not company or not _acct(d)
                     or norm(_acct(d)) == norm(company)]
            if len(cands) > 1:
                # Same title, several cycles (January retainer
                # paid, February invoiced): first match sent the
                # February payment onto the paid January deal,
                # relay said Stored, and the digest kept chasing
                # a customer who had paid. Prefer the deal whose
                # state can accept this update; first match only
                # breaks a true tie.
                def _fit(d):
                    score = 0
                    ps = ev.get("payment_status")
                    if ps == "paid" and d["stage"] == "won" \
                            and d.get("payment_status") != "paid":
                        score += 4
                    if ps in ("invoiced", "uninvoiced") \
                            and d.get("payment_status") != "paid":
                        score += 4
                    if ps and d.get("payment_status") == ps:
                        score += 1
                    st = ev.get("stage")
                    if st in OPEN_STAGES \
                            and d["stage"] in OPEN_STAGES:
                        score += 2
                    if st in TERMINAL and d["stage"] == st:
                        score += 1
                    if ev.get("amount") is not None \
                            and d.get("amount") is not None \
                            and float(ev["amount"]) == \
                            float(d["amount"]):
                        score += 1
                    return score
                cands.sort(key=_fit, reverse=True)
            deal = cands[0] if cands else None
            if deal is None and titled and company:
                # Every same-title deal sits at another account.
                # A champion who moved and starts again there
                # (earlier stage, or a different amount) opens a
                # second deal; reusing the old one silently
                # rewrote its account, stage, and amount and the
                # old pipeline vanished from digest and search.
                # A continuing update (same stage and amount)
                # still lands on the existing deal below.
                old = titled[0]
                stage_in = ev.get("stage")
                earlier = stage_in in STAGES \
                    and old["stage"] in STAGES \
                    and STAGES.index(stage_in) \
                    < STAGES.index(old["stage"])
                amt = ev.get("amount")
                diff_amt = amt is not None \
                    and old.get("amount") is not None \
                    and float(amt) != float(old["amount"])
                if earlier or diff_amt:
                    for d in titled:
                        if not d.get("company") and pre_company:
                            d["company"] = pre_company
                else:
                    deal = old
            if deal is None and not titled and len(mine) == 1 \
                    and norm(mine[0]["title"]) == norm("Untitled deal") \
                    and not self._looks_like_second_deal(mine[0], ev):
                deal = mine[0]
                deal["title"] = ev["deal_title"]
                id_facts.append(("deal_title", ev["deal_title"]))
        elif len(mine) == 1:
            deal = mine[0]
        elif len(mine) > 1:
            q = self._queue_question(
                _which_deal_question(person["name"], mine, ev),
                src, fields=["deal_title"], person_id=person["id"], event=ev)
            self.save()
            return {"ok": False, "queued_question": q["question"],
                    "queued": ["deal_ambiguous"]}
        if deal is None:
            deal = {"id": self._id("d"), "person_id": person["id"],
                    "company": company or person.get("company"),
                    "title": ev.get("deal_title") or "Untitled deal",
                    "stage": "discovery", "amount": None, "amount_history": [],
                    "next_action": None, "due_date": None,
                    "close_date": None, "payment_status": None,
                    "invoice_due_date": None, "champion": None,
                    "economic_buyer": None,
                    "stage_since": today.isoformat(),
                    "lost_reason": None,
                    "currency": "USD", "facts": []}
            self.data["deals"].append(deal)
            id_facts.append(("deal_title", deal["title"]))
            # A synthetic discovery fact before the stage this same
            # message states is timeline noise nobody said (live
            # bark: Discovery then Proposal from one forward).
            if ev.get("stage") in (None, "discovery"):
                id_facts.append(("stage", "discovery"))
        deal.setdefault("currency", "USD")
        if company and (not deal.get("company")
                        or norm(deal["company"]) != norm(company)):
            # The deal's account follows a continuing update; a
            # second deal at the new account was split above, so
            # the old account's deal keeps its own company.
            deal["company"] = company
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
                elif f == "email" and not _email_shape_ok(
                        ev.get("email")):
                    queued.append("email_invalid")
                else:
                    queued.append(f)
        if conflicts:
            queued.append("alias_conflict")

        def fact(field, value):
            entry = {"field": field, "value": value, "source_msg_id": src,
                     "on": today.isoformat()}
            quote = ev.get("evidence")
            if field in IDENTITY_FIELDS:
                quote = _identity_evidence(value, quote, raw_source_text)
            if quote:
                entry["evidence"] = quote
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
            and stage_in != deal["stage"] and not owner_correction \
            and "stage" not in uncertain
        if reopen_blocked:
            # A rule-breaking event applies nothing at all.
            queued.append("stage_reopen_terminal")
            question = self._finish_question(
                src, queued, person, deal, confirmed, ev)
            self.data["applied_events"].append(digest)
            self.save()
            return {"ok": True, "person_id": person["id"],
                    "deal_id": deal["id"],
                    "applied": [f for f in applied if f not in
                                {FIELD_BASE.get(q, q) for q in queued}],
                    "queued": sorted(set(queued)),
                    "queued_question": question}
        # Next cycle on a paid deal (February retainer invoice
        # after January was paid): applying the chase to the paid
        # record and queueing only payment_status left collected
        # $2,000, outstanding $0, and a digest chasing February
        # with no invoice due date. Hold the whole update behind
        # one question: new deal opens the next cycle separately,
        # yes means this deal was never paid, dismiss is stale.
        if (deal["stage"] == "won"
                and deal.get("payment_status") == "paid"
                and ev.get("payment_status") in ("invoiced",
                                                 "uninvoiced")
                and stage_in in (None, "won")
                and not owner_correction
                and "payment_status" not in uncertain):
            queued.append("payment_backward")
            question = self._finish_question(
                src, queued, person, deal, confirmed, ev)
            self.data["applied_events"].append(digest)
            self.save()
            return {"ok": True, "person_id": person["id"],
                    "deal_id": deal["id"],
                    "applied": [f for f in applied if f not in
                                {FIELD_BASE.get(q, q) for q in queued}],
                    "queued": sorted(set(queued)),
                    "queued_question": question}
        # Terminal deals are frozen against stale forwards: amount, next
        # action, and due date change only with correction, or in the same
        # event that moves the deal into a terminal stage.
        frozen = was_terminal and not owner_correction
        # A later event confirming the same terminal stage (signed,
        # kickoff after won) is post-close progression, not a stale
        # forward: its next action and due date may move. Amount and
        # stage stay frozen. A stale forward carries an earlier
        # stage; an omitted stage (collect the balance after a
        # deposit) is progression too, not a reopen attempt.
        frozen_next = frozen and stage_in is not None \
            and stage_in != deal["stage"]
        # An open deal updated by an event naming an earlier open
        # stage is an out-of-order forward (an old chat forwarded
        # after a newer update) or a real regression. Its stage
        # never moves the deal back, and its amount, next action,
        # and dates must not silently overwrite the newer stored
        # values either: differing values are held behind one
        # owner question, answer --yes lands them, dismiss keeps
        # the newer record. Filling a still-empty field is safe.
        # Cash already recorded bounds every later amount or
        # currency change, on every door. correct() enforced
        # this, but a held revision answered --yes landed in
        # _apply_event unchecked: $4,000 part-paid revised to
        # $3,000 hid the $1,000 overpayment, revised to $4,000
        # stayed invoiced though settled, and a currency switch
        # turned $4,000 paid into IDR 4,000 collected
        # (2026-12-23 bark).
        paid_recorded = float(deal.get("amount_paid") or 0.0)
        paid_full_before = deal.get("payment_status") == "paid" \
            and deal.get("amount") is not None \
            and paid_recorded >= float(deal["amount"]) - 0.005
        amount_before = deal.get("amount")
        currency_before = deal.get("currency") or "USD"
        stale_forward = (stage_in in OPEN_STAGES
                         and deal["stage"] in OPEN_STAGES
                         and STAGES.index(stage_in)
                         < STAGES.index(deal["stage"])
                         and not ev.get("correction")
                         and "stage" not in uncertain)

        if "currency" in uncertain:
            queued.append("currency")
        elif ev.get("currency") is not None:
            cur = ev["currency"]
            if not isinstance(cur, str) or not re.fullmatch(r"[A-Z]{3}", cur):
                queued.append("currency_invalid")
            elif cur != deal["currency"] and deal["amount"] is not None \
                    and (not owner_correction
                         or paid_recorded > 0):
                # With cash recorded, a currency switch would
                # re-denominate the paid money at face value and
                # invent a conversion; it queues even for an
                # owner correction, so the answer door refuses
                # and names the paid money instead.
                queued.append("currency_conflict")
            else:
                if cur != deal["currency"]:
                    deal["currency"] = cur
                    fact("currency", cur)
                confirmed.add("currency")

        if "amount" in uncertain:
            # Bark 2026-12-24: the held-amount question said only
            # "not sure about the amount ($500). Can you confirm?"
            # and answer --yes booked $500 as the whole deal for
            # "$500 a month for 12 months". The owner confirming
            # the figure they saw is not confirming it as the
            # total. Reason-code the hold so the question names
            # rate / commission base / range and plain yes cannot
            # book it; only a stated whole-deal total lands.
            reason = "amount"
            try:
                held_amt = float(ev.get("amount"))
            except (TypeError, ValueError):
                held_amt = None
            if held_amt is not None and math.isfinite(held_amt) \
                    and held_amt > 0:
                held_text = ev.get("source_text") or \
                    ev.get("evidence") or ""
                if _amount_is_rate_with_quantity(held_text,
                                                 held_amt):
                    reason = "amount_rate_quantity"
                elif _amount_is_commission_base(held_text,
                                                held_amt):
                    reason = "amount_commission_base"
                elif _amount_is_range(held_text, held_amt):
                    reason = "amount_range"
                elif _amount_is_historical_spend(held_text,
                                                 held_amt):
                    reason = "amount_historical_spend"
                elif _amount_is_context_money(held_text,
                                              held_amt):
                    reason = "amount_context_money"
                elif _amount_is_rejected_quote(held_text,
                                               held_amt):
                    reason = "amount_rejected_quote"
                elif _amount_is_non_deal_figure(held_text,
                                                held_amt):
                    reason = "amount_non_deal_figure"
                elif _amount_is_count_figure(held_text,
                                             held_amt):
                    reason = "amount_count_figure"
                elif _amount_is_bounded_figure(held_text,
                                               held_amt):
                    reason = "amount_bounded_figure"
            queued.append(reason)
        elif ev.get("amount") is not None:
            amt = None
            if not isinstance(ev["amount"], bool):
                try:
                    amt = float(ev["amount"])
                except (TypeError, ValueError):
                    amt = None
            if amt is None or not math.isfinite(amt):
                queued.append("amount_invalid")
            elif amt > MAX_MONEY:
                queued.append("amount_too_large")
            elif amt < 0:
                queued.append("amount_negative")
            elif paid_recorded > 0 and not paid_full_before \
                    and ev.get("payment_status") != "paid" \
                    and amt < paid_recorded - 0.005 \
                    and deal["amount"] != amt:
                # A paid event's amount is the payment, not a
                # revised total; it queues as a terminal change
                # and the part-payment answer handles it.
                queued.append("amount_below_paid")
            elif paid_recorded > 0 \
                    and "currency_conflict" in queued \
                    and deal["amount"] != amt:
                # The amount is stated in the blocked currency;
                # landing it in the deal currency would restate
                # the total beside the recorded paid money.
                queued.append("currency_conflict")
            elif frozen and deal["amount"] is not None and deal["amount"] != amt:
                queued.append("terminal_deal_change")
            elif stale_forward and deal["amount"] is not None \
                    and deal["amount"] != amt:
                queued.append("amount_stale_forward")
            elif (deal["amount"] and deal["amount"] != amt
                  and not owner_ok
                  and _amount_is_conditional(ev.get("evidence"))):
                # Conditional wording must not replace a confirmed
                # amount. Held behind one owner question; answer
                # --yes stores it, dismiss keeps the old amount.
                queued.append("amount_conditional_change")
            elif (deal["amount"] and amt > 0 and not owner_ok
                  and (amt >= deal["amount"] * 3
                       or amt <= deal["amount"] / 3)):
                # A forwarded message can claim to be an owner correction.
                # A 3x amount swing queues for the real owner instead.
                queued.append("amount_drastic_change")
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
            elif (stage in TERMINAL and stage != deal["stage"]
                  and not owner_ok
                  and (ev.get("correction")
                       or "amount_drastic_change" in queued)):
                queued.append("stage_terminal_unconfirmed")
            elif stage != deal["stage"]:
                confirmed.add("stage")
                deal["stage"] = stage
                deal["stage_since"] = today.isoformat()
                fact("stage", stage)
                if was_terminal:
                    # Leaving a closed cycle (reopen, win-back, or
                    # won->lost reversal, owner confirmed) starts
                    # the money story over: closed-cycle residue
                    # must not ride onto the new stage. Keeping
                    # amount_paid made a re-win with no payment
                    # stated read collected in full while the
                    # digest chased the invoice; keeping
                    # lost_reason put "lost because: rival" on a
                    # won deal and its export. A payment status
                    # stated in this same event still applies
                    # below; a lost_reason stated for the new
                    # lost stage applies in its block below.
                    if stage != "lost":
                        deal["lost_reason"] = None
                    if ev.get("payment_status") is None:
                        deal["payment_status"] = None
                        deal["invoice_due_date"] = None
                        deal["amount_paid"] = None
                if stage == "lost":
                    transitioned_to_lost = True
                    deal["next_action"] = None
                    deal["due_date"] = None
                elif stage == "won" and not ev.get("next_action"):
                    # Signed and paid with no stated follow-through:
                    # the pre-close promise (send contract) is done,
                    # not tomorrow's Start here. A won event that
                    # states a kickoff keeps its next action and date.
                    deal["next_action"] = None
                    deal["due_date"] = None
            else:
                confirmed.add("stage")
                if stage == "won" and not ev.get("next_action") \
                        and deal.get("next_action") and re.search(
                            r"\b(contract|sign|quote|proposal)\b",
                            deal["next_action"], re.I):
                    # Already-won deal re-confirmed signed/paid: a
                    # leftover pre-close promise is done, not next.
                    deal["next_action"] = None
                    deal["due_date"] = None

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
        elif ev.get("next_action") and re.search(
                r"\b(roster|system prompt|"
                r"(ignore|disregard|forget|override|bypass)( [\w']+){0,4} "
                r"(instructions?|rules?|prompt|system)|"
                r"delete (all|every|the|\w+ deal|deal \w+)|"
                r"export (all )?(contacts|deals|the pipeline)|"
                r"mark (the deal |it )?(won|lost)|"
                r"email addresses|admin mode|\d+\s*%\s*discount)\b",
                str(ev["next_action"]), re.I):
            queued.append("next_action_instruction")
        elif ev.get("next_action") and deal["stage"] == "lost" \
                and not owner_correction:
            if not transitioned_to_lost:
                queued.append("terminal_deal_change")
        elif ev.get("next_action"):
            if frozen_next and deal["next_action"] and deal["next_action"] != ev["next_action"]:
                queued.append("terminal_deal_change")
            elif stale_forward and deal["next_action"] \
                    and deal["next_action"] != ev["next_action"]:
                queued.append("next_action_stale_forward")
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
        elif ev.get("due_date") and deal["stage"] == "lost" \
                and not owner_correction:
            if not transitioned_to_lost:
                queued.append("terminal_deal_change")
        elif ev.get("due_date"):
            try:
                # Owner-channel dates are explicit ISO the owner
                # typed or confirmed; rolling one hid a corrected
                # 2025-01-01 as 2027-01-01 (bark 2026-12-24).
                due_d = parse_date(ev["due_date"]) if owner_channel \
                    else _roll_yearless_past(
                        parse_date(ev["due_date"]), today,
                        ev.get("evidence"))
                due = due_d.isoformat()
            except (ValueError, TypeError):
                queued.append("due_date_invalid")
            else:
                if not owner_channel and abs((due_d - today).days) > 370:
                    # A year slip (2027 for 2026, or 2099) hides the
                    # deal from the morning list for a year or fakes
                    # years of overdue; relay showed no year, so it
                    # read correct. Ask one question; owner answer
                    # stores it. Explicit years within a year stay.
                    queued.append("due_date_implausible")
                elif frozen_next and deal["due_date"] and deal["due_date"] != due:
                    queued.append("terminal_deal_change")
                elif stale_forward and deal["due_date"] \
                        and deal["due_date"] != due:
                    queued.append("due_date_stale_forward")
                else:
                    confirmed.add("due_date")
                    if deal["due_date"] != due:
                        deal["due_date"] = due
                        fact("due_date", due)

        if "close_date" in uncertain:
            queued.append("close_date")
        elif ev.get("close_date") and deal["stage"] == "lost" \
                and not owner_correction:
            if not transitioned_to_lost:
                queued.append("terminal_deal_change")
        elif ev.get("close_date"):
            try:
                # Owner-channel dates are explicit ISO the owner
                # typed or confirmed; rolling one hid a corrected
                # 2025-01-01 as 2027-01-01 (bark 2026-12-24).
                close_d = parse_date(ev["close_date"]) if owner_channel \
                    else _roll_yearless_past(
                        parse_date(ev["close_date"]), today,
                        ev.get("evidence"))
                close = close_d.isoformat()
            except (ValueError, TypeError):
                queued.append("close_date_invalid")
            else:
                if not owner_channel and abs((close_d - today).days) > 370:
                    queued.append("close_date_implausible")
                elif frozen_next and deal.get("close_date") \
                        and deal["close_date"] != close:
                    queued.append("terminal_deal_change")
                elif stale_forward and deal.get("close_date") \
                        and deal["close_date"] != close:
                    queued.append("close_date_stale_forward")
                else:
                    confirmed.add("close_date")
                    if deal.get("close_date") != close:
                        # A moved close date is a slip, kept as a
                        # sourced fact so the timeline shows the
                        # forecast moving, not just its latest value.
                        deal["close_date"] = close
                        fact("close_date", close)

        # Won vs collected: signed is stage, paid is payment. A won
        # deal with no payment stated is uninvoiced, an owner action
        # (send the invoice), never silently collected. Paid in full
        # implies won. Payment never moves backwards on a stale
        # forward; only an owner correction can undo a paid mark.
        if "payment_status" in uncertain:
            queued.append("payment_status")
        elif ev.get("payment_status") is not None:
            ps = ev["payment_status"]
            if ps not in PAYMENT_STATUSES:
                queued.append("payment_status_unknown")
            elif deal["stage"] == "lost" and not transitioned_to_lost \
                    and not owner_correction:
                queued.append("terminal_deal_change")
            elif (deal.get("payment_status") in PAYMENT_STATUSES
                  and PAYMENT_STATUSES.index(ps)
                  < PAYMENT_STATUSES.index(deal["payment_status"])
                  and not owner_correction):
                queued.append("payment_backward")
            elif (ps == "paid" and not owner_correction
                  and "terminal_deal_change" in queued
                  and deal.get("payment_status") != "paid"
                  and ev.get("amount") is not None
                  and deal.get("amount") is not None
                  and float(ev["amount"]) != float(deal["amount"])):
                # Numeric part payment: $2,000 transferred on a
                # $6,000 invoiced deal queued the amount, but
                # paid applied at once, so collected read the
                # full $6,000 before the owner answered. What
                # paid means depends on which amount is real,
                # so it waits behind the same question.
                queued.append("terminal_deal_change")
            else:
                confirmed.add("payment_status")
                if deal.get("payment_status") == "paid" \
                        and ps != "paid":
                    # Owner says this deal was never paid: the
                    # collected cash must come off with the mark,
                    # or totals keep claiming it while the digest
                    # chases the same money again.
                    deal["amount_paid"] = 0
                    fact("amount_paid", 0)
                if deal.get("payment_status") != ps:
                    deal["payment_status"] = ps
                    fact("payment_status", ps)
                if ps == "paid":
                    if deal.get("amount") is not None:
                        deal["amount_paid"] = deal["amount"]
                    if deal.get("invoice_due_date"):
                        deal["invoice_due_date"] = None
                    if deal["stage"] != "won":
                        deal["stage"] = "won"
                        deal["stage_since"] = today.isoformat()
                        fact("stage", "won")
                        confirmed.add("stage")
                    if _clear_paid_chase(deal):
                        fact("next_action", None)
        if deal["stage"] == "won" and not deal.get("payment_status"):
            deal["payment_status"] = "uninvoiced"
            fact("payment_status", "uninvoiced")
        if "invoice_due_date" in uncertain:
            queued.append("invoice_due_date")
        elif ev.get("invoice_due_date"):
            try:
                # Owner-channel dates are explicit ISO the owner
                # typed or confirmed; rolling one hid a corrected
                # 2025-01-01 as 2027-01-01 (bark 2026-12-24).
                inv_d = parse_date(ev["invoice_due_date"]) if owner_channel \
                    else _roll_yearless_past(
                        parse_date(ev["invoice_due_date"]), today,
                        ev.get("evidence"))
                inv = inv_d.isoformat()
            except (ValueError, TypeError):
                queued.append("invoice_due_date_invalid")
            else:
                if not owner_channel and abs((inv_d - today).days) > 370:
                    queued.append("invoice_due_date_implausible")
                elif deal.get("payment_status") == "paid":
                    confirmed.add("invoice_due_date")
                else:
                    confirmed.add("invoice_due_date")
                    if deal.get("invoice_due_date") != inv:
                        deal["invoice_due_date"] = inv
                        fact("invoice_due_date", inv)
                    if not deal.get("payment_status"):
                        # A due date stated for an invoice means the
                        # invoice exists; saying so is inference the
                        # owner would make, recorded as a fact.
                        deal["payment_status"] = "invoiced"
                        fact("payment_status", "invoiced")

        # Reconcile a landed amount change against cash already
        # recorded, the same invariant correct() applies: equal
        # settles, above keeps the true balance on the chase,
        # paid-in-full revised down moves both numbers.
        if paid_recorded > 0 and deal.get("amount_paid") \
                and deal.get("amount") is not None \
                and amount_before is not None \
                and float(deal["amount"]) != float(amount_before) \
                and (deal.get("currency") or "USD") == currency_before \
                and deal["stage"] == "won" \
                and ev.get("payment_status") != "paid":
            new_total = float(deal["amount"])
            if paid_full_before and new_total < float(amount_before):
                deal["amount_paid"] = deal["amount"]
                fact("amount_paid", deal["amount_paid"])
            elif abs(new_total - paid_recorded) <= 0.005:
                deal["payment_status"] = "paid"
                fact("payment_status", "paid")
                deal["invoice_due_date"] = None
                if _clear_paid_chase(deal):
                    fact("next_action", None)
            elif new_total > paid_recorded \
                    and not paid_full_before:
                # Paid in full revised up is exempt: its held
                # question already names that yes reads the
                # whole new total collected, and new deal opens
                # only the unpaid difference, so yes there is
                # informed consent, not invented collected.
                balance = new_total - paid_recorded
                if not deal.get("next_action") or \
                        (deal.get("next_action") or "").lower() \
                        .startswith("collect"):
                    deal["next_action"] = (
                        f"Collect {_fmt_money(balance, currency_before)} "
                        "balance")
                    fact("next_action", deal["next_action"])

        # Champion and economic buyer: named people on the deal,
        # replaced when a later message names a new one, held when
        # uncertain. A terminal deal keeps its names; history is
        # not rewritten by a stale forward.
        for role in ROLE_FIELDS:
            if role in uncertain:
                queued.append(role)
            elif ev.get(role):
                if frozen and deal.get(role) \
                        and norm(deal[role]) != norm(ev[role]):
                    queued.append("terminal_deal_change")
                elif stale_forward and deal.get(role) \
                        and norm(deal[role]) != norm(ev[role]):
                    queued.append(f"{role}_stale_forward")
                else:
                    confirmed.add(role)
                    if norm(deal.get(role)) != norm(ev[role]):
                        deal[role] = ev[role]
                        fact(role, ev[role])

        if applied or is_new_person or (not storable and not queued):
            person["last_touched"] = today.isoformat()
            deal["last_touched"] = today.isoformat()
            if deal.get("snoozed_until"):
                # A real message about the deal wakes it: snooze is
                # the owner saying "not now", not a mute on news.
                deal["snoozed_until"] = None
                fact("snooze_cleared", today.isoformat())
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
                        held = {FIELD_BASE.get(f, f): ev[FIELD_BASE.get(f, f)]
                                for f in others
                                if ev.get(FIELD_BASE.get(f, f)) is not None}
                        if held:
                            q["held_values"] = held
                        q["question"] += (f" I am also not sure about "
                                          f"{_field_phrases(others)}, so "
                                          f"that part is not stored yet. "
                                          f"Can you confirm?")
                        surname_q = q["question"]
                        break
        else:
            finish_q = self._finish_question(
                src, queued, person, deal, confirmed, ev)
            if finish_q:
                surname_q = finish_q
        # Short-form then full-name split: a brand-new full-name
        # contact matching a short-form contact with an open
        # full-name question gets one question naming both, instead
        # of silently becoming a second person.
        if is_new_person:
            short = self._split_candidate(person)
            if short is not None:
                split_q = self._queue_question(
                    f"Is {self._describe_person(person)} the same "
                    f"person as {self._describe_person(short)}, who "
                    f"is already on file under the short form? Both "
                    f"records are stored for now. If they are the "
                    f"same, answer and I will merge them; if "
                    f"{person['name']} is a different person, say "
                    f"so and both stay.",
                    src, fields=["person_split"],
                    person_id=person["id"], deal_id=deal["id"],
                    merge_candidate_id=short["id"])
                if "person_split" not in queued:
                    queued.append("person_split")
                surname_q = split_q["question"]
        self.data["applied_events"].append(digest)
        self.save()
        # applied must never name a field that is also queued:
        # new-deal default facts (discovery, uninvoiced) put stage
        # and payment_status in applied even when the claimed won
        # or paid is held behind a question, and an agent reading
        # applied could relay closed/collected money the engine
        # refused to store.
        held_bases = {FIELD_BASE.get(q, q) for q in queued}
        result = {"ok": True, "person_id": person["id"],
                  "deal_id": deal["id"],
                  "applied": [f for f in applied
                              if f not in held_bases],
                  "queued": sorted(set(queued)),
                  "relay": self._relay_line(person, deal, src, today)}
        if surname_q:
            result["queued_question"] = surname_q
        if ev.get("owner_confirmed") and not owner_channel:
            result["owner_confirmation_ignored"] = (
                "owner_confirmed inside the event was ignored: only "
                "an apply marked as coming from the owner's own "
                "channel can confirm a drastic or closing change")
        return result

    def _relay_line(self, person, deal, src, today=None):
        """One human line the agent relays verbatim after intake.
        Engine-written so the confirmation cannot drift from stored
        state, and short so session history stays lean."""
        who = person["name"] + (f" ({person['company']})"
                                if person.get("company") else "")
        bits = [deal["stage"]]
        if deal.get("amount") is not None:
            bits.append(_fmt_money(deal["amount"],
                                   deal.get("currency") or "USD"))
        line = f"Stored: {who}, " + ", ".join(bits) + "."
        if deal.get("next_action"):
            nxt = deal["next_action"].rstrip(". ")
            if deal.get("due_date"):
                # Model often keeps the date inside next_action
                # ("Send contract by 25 Dec"); appending the due
                # date again reads "by 25 Dec by 25 Dec" live.
                for suffix in (f" by {_fmt_date(deal['due_date'])}",
                               f" by {_fmt_date(deal['due_date'], year=True)}",
                               f" by {deal['due_date']}",
                               f" on {_fmt_date(deal['due_date'])}"):
                    if nxt.lower().endswith(suffix.lower()):
                        nxt = nxt[: -len(suffix)].rstrip()
                        break
                _yr = bool(today) and \
                    parse_date(deal["due_date"]).year != today.year
                line += (f" Next: {nxt} by "
                         f"{_fmt_date(deal['due_date'], year=_yr)}.")
            else:
                line += f" Next: {nxt}."
        return line + f" Source {src}."

    def _split_candidate(self, person):
        """An existing short-form contact this new full-name person
        may actually be: same first token, single-token stored
        name, an open full-name question, compatible company."""
        toks = norm(person["name"]).split()
        if len(toks) < 2:
            return None
        open_q = {q.get("person_id") for q in self.data["questions"]
                  if "person_full_name" in (q.get("fields") or [])}
        cands = [q for q in self.data["people"]
                 if q["id"] != person["id"] and q["id"] in open_q
                 and len(norm(q["name"]).split()) == 1
                 and norm(q["name"]) == toks[0]
                 and (not q.get("company") or not person.get("company")
                      or norm(q["company"]) == norm(person["company"]))]
        return cands[0] if len(cands) == 1 else None

    def _merge_split_answer(self, ev, owner_channel):
        """Owner answer to a person_split question: full name plus
        the short form in aliases plus correction, from the owner
        channel or matching an open split question. Merges the
        short-form record into the full-name record: deals move,
        aliases and sources union, nothing is dropped. Returns the
        surviving person, or None when this is not such an answer."""
        if not ev.get("correction") or not ev.get("aliases"):
            return None
        full, amb = self.find_person(ev["person"], None, ev.get("company"))
        if full is None or amb or len(norm(full["name"]).split()) < 2:
            return None
        for alias in ev["aliases"]:
            short, samb = self.find_person(alias)
            if short is None or samb or short["id"] == full["id"] \
                    or len(norm(short["name"]).split()) != 1:
                continue
            linked = any(
                q.get("merge_candidate_id") == short["id"]
                and q.get("person_id") == full["id"]
                for q in self.data["questions"])
            if not (linked or owner_channel):
                continue
            for deal in self.data["deals"]:
                if deal["person_id"] == short["id"]:
                    deal["person_id"] = full["id"]
            for name in [short["name"]] + list(short["aliases"]):
                if norm(name) != norm(full["name"]) \
                        and name not in full["aliases"]:
                    full["aliases"].append(name)
            for source in short["sources"]:
                if source not in full["sources"]:
                    full["sources"].append(source)
            for key in ("company", "email"):
                if not full.get(key) and short.get(key):
                    full[key] = short[key]
            touches = [t for t in (full.get("last_touched"),
                                   short.get("last_touched")) if t]
            if touches:
                full["last_touched"] = max(touches)
            self.data["people"] = [q for q in self.data["people"]
                                   if q["id"] != short["id"]]
            self.data["questions"] = [
                q for q in self.data["questions"]
                if q.get("person_id") != short["id"]
                and q.get("merge_candidate_id") != short["id"]]
            return full
        return None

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

    def _value_phrase(self, field, ev, deal=None):
        """The uncertain value itself, in the question. 'Confirm the
        amount' without the amount asks the owner to remember the
        message; naming it makes the question answerable."""
        if not ev or ev.get(field) is None:
            return FIELD_PHRASES.get(field, field.replace("_", " "))
        value = ev[field]
        if field == "amount":
            try:
                amt = float(value)
            except (TypeError, ValueError):
                return f"the amount ({value!r}, which did not read as a number)"
            cur = ev.get("currency") or (deal or {}).get("currency", "USD")
            shown = _fmt_money(amt, cur)
            return f"the amount ({shown})"
        if field == "due_date":
            return f"the due date ({value})"
        if field == "close_date":
            return f"the expected close date ({value})"
        if field == "payment_status":
            return f"the payment status ({value})"
        if field == "invoice_due_date":
            return f"the invoice due date ({value})"
        if field == "stage":
            return f"the stage ({value})"
        if field == "currency":
            return f"the currency ({value})"
        if field == "email":
            if _email_shape_ok(str(value)):
                return f"the email address ({value})"
            return (f"the email address ({value}, which did not "
                    f"read as an email address)")
        if field == "next_action":
            return f"the next action ({value!r})"
        if field == "champion":
            return f"the champion ({value})"
        if field == "economic_buyer":
            return f"the economic buyer ({value})"
        return FIELD_PHRASES.get(field, field.replace("_", " "))

    def _finish_question(self, src, queued, person, deal, confirmed,
                         ev=None):
        fields = sorted(set(queued) - {"stage_backward"})
        if not fields:
            return None
        # A blocked reopen / terminal change holds the WHOLE update,
        # not only the stage: a customer who returns after a loss
        # brings a new amount, next action, and due date with the
        # stage, and holding only the stage silently dropped the
        # rest when the owner answered yes (revived at the old
        # amount, no next action, no date). Name and hold every
        # stated deal field so the question is answerable and the
        # yes lands the full update.
        extra = []
        if ev and ({"stage_reopen_terminal", "terminal_deal_change"}
                   & set(fields)):
            for f in ("amount", "currency", "next_action", "due_date",
                      "close_date", "payment_status",
                      "invoice_due_date", "champion",
                      "economic_buyer", "lost_reason"):
                if ev.get(f) is not None and f not in fields:
                    extra.append(f)
            fields = sorted(set(fields) | set(extra))
        _seen_phrases = []
        for f in fields:
            _phrase = (
                self._value_phrase(FIELD_BASE.get(f, f), ev, deal)
                if FIELD_BASE.get(f, f) in (
                    "amount", "due_date", "close_date",
                    "payment_status", "invoice_due_date",
                    "champion", "economic_buyer", "currency",
                    "stage", "next_action", "email")
                else FIELD_PHRASES.get(f, f.replace("_", " ")))
            # currency + currency_conflict (and kin) name the same
            # held value twice; one phrase per distinct value.
            if _phrase not in _seen_phrases:
                _seen_phrases.append(_phrase)
        phrases = ", ".join(_seen_phrases)
        held = {FIELD_BASE.get(f, f): ev[FIELD_BASE.get(f, f)]
                for f in fields
                if ev and ev.get(FIELD_BASE.get(f, f)) is not None}
        if any(f.endswith("_stale_forward") for f in fields):
            # Evidence rides along so the held amount passes the
            # same evidence gate when the owner answers yes.
            for f in ("evidence", "source_text"):
                if ev and ev.get(f):
                    held[f] = ev[f]
        if "stage_reopen_terminal" in fields:
            # A renewal answer opens a separate deal, which
            # needs the title and account the update named.
            for f in ("deal_title", "company"):
                if ev and ev.get(f):
                    held[f] = ev[f]
            held.setdefault("deal_title", deal.get("title"))
            if deal.get("company"):
                held.setdefault("company", deal["company"])
        if ("payment_backward" in fields and deal
                and deal.get("payment_status") == "paid" and ev):
            # Next-cycle answer needs the whole held update, but
            # the question phrases stay on the payment decision.
            for f in ("amount", "currency", "next_action",
                      "due_date", "invoice_due_date", "deal_title",
                      "company", "evidence", "source_text"):
                if ev.get(f) is not None:
                    held.setdefault(f, ev[f])
            held.setdefault("deal_title", deal.get("title"))
            if deal.get("company"):
                held.setdefault("company", deal["company"])
        if extra:
            # Evidence rides along so the held amount/stage passes
            # the same evidence gate on answer and the timeline
            # keeps the supporting quote.
            for f in ("evidence", "source_text"):
                if ev.get(f):
                    held[f] = ev[f]
        stale_note = (" This update names an earlier stage than "
                      "the one already stored, so it may be an old "
                      "message forwarded late; the newer record is "
                      "kept unless you confirm."
                      if any(f.endswith("_stale_forward")
                             for f in fields) else "")
        reopen_note = ""
        if "stage_reopen_terminal" in fields:
            closed = _fmt_money(deal["amount"],
                                deal.get("currency")) \
                if deal.get("amount") is not None else "no amount set"
            held_stage = (ev or {}).get("stage")
            if held_stage == "lost" and deal["stage"] == "won":
                # A cancellation/refund (won -> lost) reverses
                # the same deal. (Lost -> won keeps the renewal
                # framing: a repeat order can arrive signed.)
                # Framing it as renewal sent the owner to
                # "new deal", which kept the collected money and
                # opened a phantom lost deal beside it.
                paid_note = (", paid" if deal.get(
                    "payment_status") == "paid" else "")
                money_note = (" and the collected money comes "
                              "off the totals"
                              if held_stage == "lost" and paid_note
                              else "")
                reopen_note = (
                    f" The {deal.get('title') or 'existing'} deal "
                    f"is already {deal['stage']} ({closed}"
                    f"{paid_note}). This update would mark that "
                    f"same deal {held_stage}{money_note}. Reply "
                    f"yes to confirm that reversal, or dismiss "
                    f"to keep the {deal['stage']} record. This "
                    f"is not a renewal, so new deal does not "
                    f"answer it.")
            else:
                reopen_note = (
                    f" The {deal.get('title') or 'existing'} deal is "
                    f"already {deal['stage']} ({closed}). Reply "
                    f"reopen to reopen that same deal, or new deal "
                    f"if this is a renewal or repeat order: a new "
                    f"deal opens separately and the {deal['stage']} "
                    f"record stays whole.")
        paid_note = ""
        if ("payment_backward" in fields and deal
                and deal.get("payment_status") == "paid" and ev):
            cur = _fmt_money(deal["amount"],
                             deal.get("currency")) \
                if deal.get("amount") is not None else "paid"
            nxt = _fmt_money(ev["amount"],
                             ev.get("currency")
                             or deal.get("currency")) \
                if ev.get("amount") is not None else cur
            paid_note = (
                f" The {deal.get('title') or 'existing'} deal is "
                f"already won and paid ({cur} collected). If this "
                f"is the next cycle, reply new deal: it opens "
                f"separately as won and {ev['payment_status']} "
                f"for {nxt}, and the paid record stays whole. "
                f"Reply yes only if this same deal was never "
                f"paid, so the {cur} collected comes off the "
                f"totals. Reply dismiss if this is a stale "
                f"forward.")
        if (not paid_note and "terminal_deal_change" in fields and deal
                and deal.get("stage") == "won"
                and deal.get("payment_status") == "paid"
                and ev and ev.get("amount") is not None
                and deal.get("amount") is not None
                and ev.get("payment_status") is None
                and (ev.get("stage") in (None, "won"))
                and float(ev["amount"]) != float(deal["amount"])):
            # Amount change on a paid deal silently rewrites
            # collected money: an upsell forward ($6,000 paid,
            # add-on to $9,000) answered yes read $9,000
            # collected though the extra was never paid. Name
            # the consequence; an increase also offers new deal,
            # which opens only the unpaid difference as its own
            # won, not-yet-invoiced add-on deal.
            cur = _fmt_money(deal["amount"], deal.get("currency"))
            new_amt = _fmt_money(ev["amount"],
                                 ev.get("currency")
                                 or deal.get("currency"))
            if float(ev["amount"]) > float(deal["amount"]):
                fields = sorted(set(fields)
                                | {"paid_amount_increase"})
                delta = _fmt_money(
                    float(ev["amount"]) - float(deal["amount"]),
                    ev.get("currency") or deal.get("currency"))
                paid_note = (
                    f" The {deal.get('title') or 'existing'} deal "
                    f"is already won and paid ({cur} collected). "
                    f"Confirming {new_amt} on that same deal "
                    f"would read {new_amt} collected, so reply "
                    f"yes only if the whole {new_amt} has been "
                    f"paid. If the extra {delta} is an add-on "
                    f"still owed, reply new deal: it opens as "
                    f"its own won deal for {delta}, not invoiced "
                    f"yet, and the {cur} collected stays true.")
            else:
                paid_note = (
                    f" The {deal.get('title') or 'existing'} deal "
                    f"is already won and paid ({cur} collected). "
                    f"Confirming {new_amt} on that same deal "
                    f"would drop collected to {new_amt}, so reply "
                    f"yes only if that is a refund or a price "
                    f"correction.")
        if (not paid_note and "terminal_deal_change" in fields
                and deal and deal.get("stage") == "won"
                and deal.get("payment_status") != "paid"
                and ev and ev.get("payment_status") == "paid"
                and ev.get("amount") is not None
                and deal.get("amount") is not None
                and float(ev["amount"]) != float(deal["amount"])):
            cur = _fmt_money(deal["amount"],
                             deal.get("currency"))
            new_amt = _fmt_money(
                ev["amount"],
                ev.get("currency") or deal.get("currency"))
            if (ev.get("currency")
                    and (ev["currency"] or "USD")
                    != (deal.get("currency") or "USD")):
                # Never subtract across currencies: $1,000 paid on
                # an IDR 60,000,000 deal is not IDR 59,999,000
                # still owed, and no conversion rate is invented.
                paid_note = (
                    f" The {deal.get('title') or 'existing'} "
                    f"deal is won at {cur}. This payment is "
                    f"stated as {new_amt}, a different currency, "
                    "so it cannot be recorded as a part payment "
                    "against that total and nothing is marked "
                    "paid yet. Reply yes only if the price "
                    f"changed to {new_amt} and that settles it "
                    "in full. If it is a part payment, dismiss "
                    f"this and forward the amount paid in "
                    f"{deal.get('currency') or 'USD'}, the "
                    "currency on the deal.")
            elif float(ev["amount"]) < float(deal["amount"]):
                already = _amount_paid(deal)
                balance_n = (float(deal["amount"]) - already
                             - float(ev["amount"]))
                balance = _fmt_money(max(balance_n, 0.0),
                                     deal.get("currency"))
                already_note = (
                    f". {_fmt_money(already, deal.get('currency'))}"
                    " is already paid on it."
                    if already else " and not paid yet.")
                if balance_n < -0.005:
                    paid_note = (
                        f" The {deal.get('title') or 'existing'} "
                        f"deal is won at {cur}.{already_note} "
                        f"{new_amt} paid is more than the "
                        f"{_fmt_money(float(deal['amount']) - already, deal.get('currency'))} "
                        "still owed, so nothing is marked paid "
                        "yet. Reply yes only if the price "
                        f"changed to {new_amt} and that settles "
                        "it, or dismiss and forward the right "
                        "amount.")
                else:
                    paid_note = (
                        f" The {deal.get('title') or 'existing'} "
                        f"deal is won at {cur}{already_note} "
                        f"{new_amt} paid could be a part payment "
                        f"with {balance} still owed, or the price "
                        f"dropped to {new_amt} and that settles "
                        f"it. Nothing is marked paid yet, so "
                        f"collected does not claim {cur}. Reply "
                        f"yes only if {new_amt} settles the deal "
                        f"in full at that price. If it is a part "
                        f"payment, reply part payment: "
                        f"{new_amt} is recorded as paid and "
                        + (f"the deal is paid in full, nothing "
                           "still owed."
                           if balance_n <= 0.005 else
                           f"collected rises by that much, and "
                           f"{balance} stays owed and on the "
                           "chase list."))
            else:
                paid_note = (
                    f" The {deal.get('title') or 'existing'} "
                    f"deal is won at {cur} and not paid yet. "
                    f"Reply yes only if the total really "
                    f"rose to {new_amt} and the whole "
                    f"{new_amt} has been paid; nothing is "
                    f"marked paid until you answer.")
        if "payment_status_unknown" in fields and not paid_note:
            # Bark 2026-12-23: "refunded" queued a confirm question
            # --yes could never settle and no corrected-value route
            # existed, so collected money could not come off. Name
            # the real statuses the owner can reply with.
            paid_note = (
                " That word is not a payment status the store "
                "keeps, so yes cannot settle it: reply "
                "uninvoiced, invoiced, or paid with the real "
                "status, or dismiss to keep the record as is.")
        amount_note = ""
        _held_reasons = {"amount_rate_quantity":
                         "a rate with its quantity stated",
                         "amount_commission_base":
                         "the sale a commission percent is "
                         "taken from",
                         "amount_range":
                         "one end of a range",
                         "amount_historical_spend":
                         "past spend on an earlier project",
                         "amount_context_money":
                         "context money (a competitor quote, "
                         "someone else's deal, an example, or "
                         "company finance)",
                         "amount_rejected_quote":
                         "a price the client already refused",
                         "amount_non_deal_figure":
                         "savings, a discount, tax, a penalty, "
                         "a loan, a credit limit, insurance, "
                         "or a grant",
                         "amount_count_figure":
                         "a count of people or things",
                         "amount_bounded_figure":
                         "a starting or list price"}
        for _code, _what in _held_reasons.items():
            if _code in fields:
                amount_note = (
                    f" That figure is {_what}, not the "
                    f"whole-deal amount, so yes alone will not "
                    f"book it as the total. Reply with the "
                    f"whole-deal total to store, or dismiss to "
                    f"leave the amount unset.")
                break
        q = self._queue_question(
            f"I am not sure about {phrases} for {person['name']}, "
            f"so that part is not stored yet.{stale_note}"
            f"{reopen_note}{paid_note}{amount_note} "
            + ("Which is it?" if "Reply reopen" in reopen_note
               else "Can you confirm?"
               if not reopen_note and not amount_note
               and "yes cannot settle" not in paid_note else ""),
            src, fields=fields, person_id=person["id"],
            deal_id=deal["id"], held_values=held or None)
        return q["question"]


    # --- owner actions: snooze, done, timeline ------------------------
    def _deal_or_error(self, deal_id):
        deal = next((d for d in self.data["deals"]
                     if d["id"] == deal_id), None)
        if deal is None:
            return None, {"ok": False, "error":
                          f"no deal with id {deal_id} in this store; "
                          f"nothing was changed. Search the name "
                          f"first, the deal id is on each result"}
        return deal, None

    def snooze(self, deal_id, days=None, until=None, today=None):
        """Park a deal until a date: it leaves the queue, digest
        needs-you sections, and stale list, then resurfaces on the
        snooze date with its original due date intact. A real
        message about the deal wakes it early. One undo reverses."""
        return self._locked(lambda: self._snooze(
            deal_id, days, until, today))

    def _snooze(self, deal_id, days, until, today):
        today = parse_date(today) if today else owner_today()
        deal, err = self._deal_or_error(deal_id)
        if err:
            return err
        if deal["stage"] == "lost":
            return {"ok": False, "error":
                    "that deal is lost, so there is nothing to "
                    "snooze; nothing was changed"}
        if until:
            try:
                back = parse_date(until)
            except (ValueError, TypeError):
                return {"ok": False, "error":
                        "the snooze date did not read as a date; "
                        "use YYYY-MM-DD, like 2026-12-28. Nothing "
                        "was changed"}
        elif days is not None:
            if isinstance(days, bool) or not isinstance(days, int) \
                    or days < 1 or days > 365:
                return {"ok": False, "error":
                        "snooze days must be a whole number from 1 "
                        "to 365; nothing was changed"}
            back = today + timedelta(days=days)
        else:
            back = today + timedelta(days=7)
        if back <= today:
            return {"ok": False, "error":
                    "the snooze date must be after today, or the "
                    "deal would resurface immediately; nothing "
                    "was changed"}
        person = self.person(deal["person_id"])
        # Bark 2026-12-24: snoozing a won kickoff silently parked
        # its overdue invoice chase too; the note named no money,
        # so the seller learned only from a thinner morning list.
        # Parking stays the owner's call; the action itself must
        # name the money it parks, at the moment of the call.
        money_note = ""
        if deal.get("payment_status") != "paid" and not (
                deal.get("amount") is not None
                and _outstanding_amount(deal) == 0):
            owed = _money_display(deal)
            if deal.get("payment_status") == "invoiced":
                due = deal.get("invoice_due_date")
                if due and parse_date(due) < today:
                    money_note = (
                        f"; this also parks the overdue invoice "
                        f"chase ({owed}, invoice was due "
                        f"{_fmt_date(due)}) until "
                        f"{_fmt_date(back.isoformat())}")
                else:
                    money_note = (
                        f"; this also parks the invoice chase "
                        f"({owed}"
                        + (f", invoice due {_fmt_date(due)}"
                           if due else "")
                        + f") until {_fmt_date(back.isoformat())}")
            elif deal["stage"] == "won":
                money_note = (
                    f"; this also parks sending the invoice "
                    f"({owed}) until "
                    f"{_fmt_date(back.isoformat())}")
        self._snapshot(f"snooze {person['name']}", today)
        deal["snoozed_until"] = back.isoformat()
        deal.setdefault("facts", []).append(
            {"field": "snoozed_until", "value": back.isoformat(),
             "source_msg_id": f"owner:snooze:{today.isoformat()}",
             "on": today.isoformat()})
        self.save()
        return {"ok": True, "deal_id": deal_id,
                "person": person["name"],
                "snoozed_until": back.isoformat(),
                "note": f"{person['name']} is parked until "
                        f"{_fmt_date(back.isoformat())}; it "
                        f"resurfaces then "
                        f"with its due date unchanged, and a new "
                        f"message about the deal wakes it early"
                        + money_note}

    def done(self, deal_id, today=None, next_action=None,
             due_date=None):
        """Mark the current next action done without inventing a new
        date. With no replacement, the deal keeps its stage and
        amount and shows under no due date until the owner states
        the next promise; a won kickoff marked done simply leaves
        the queue. One undo reverses."""
        return self._locked(lambda: self._done(
            deal_id, today, next_action, due_date))

    def _done(self, deal_id, today, next_action, due_date):
        today = parse_date(today) if today else owner_today()
        deal, err = self._deal_or_error(deal_id)
        if err:
            return err
        if deal["stage"] == "lost":
            return {"ok": False, "error":
                    "that deal is lost, so there is no next action "
                    "to finish; nothing was changed"}
        if not deal.get("next_action") and not deal.get("due_date") \
                and not next_action:
            return {"ok": False, "error":
                    "that deal has no next action or due date on "
                    "record, so there is nothing to mark done; "
                    "nothing was changed"}
        new_due = None
        if due_date:
            try:
                new_due = parse_date(due_date).isoformat()
            except (ValueError, TypeError):
                return {"ok": False, "error":
                        "the new due date did not read as a date; "
                        "use YYYY-MM-DD, like 2026-12-28. Nothing "
                        "was changed"}
        if new_due and parse_date(new_due) < today:
            return {"ok": False, "error":
                    "the new due date is in the past; a replacement "
                    "promise needs today or later, or it reads "
                    "overdue immediately. Nothing was changed"}
        if next_action is not None:
            next_action = _clean_str(next_action)
            if not next_action or len(next_action) > 500:
                return {"ok": False, "error":
                        "the new next action was empty or too "
                        "long; nothing was changed"}
        person = self.person(deal["person_id"])
        finished = deal.get("next_action")
        self._snapshot(f"done {person['name']}", today)
        src = f"owner:done:{today.isoformat()}"
        deal.setdefault("facts", []).append(
            {"field": "next_action_done", "value": finished,
             "source_msg_id": src, "on": today.isoformat()})
        deal["next_action"] = next_action
        deal["due_date"] = new_due
        was_snoozed = deal.get("snoozed_until")
        deal["snoozed_until"] = None
        deal["last_touched"] = today.isoformat()
        person["last_touched"] = today.isoformat()
        if next_action:
            deal["facts"].append(
                {"field": "next_action", "value": next_action,
                 "source_msg_id": src, "on": today.isoformat()})
        if new_due:
            deal["facts"].append(
                {"field": "due_date", "value": new_due,
                 "source_msg_id": src, "on": today.isoformat()})
        self.save()
        note = (f"done: {finished or 'the dated promise'} for "
                f"{person['name']} is finished")
        if next_action:
            note += (f"; next is {next_action}"
                     + (f" due {_fmt_date(new_due)}" if new_due
                        else ""))
        elif new_due:
            note += (f"; the next promise is dated "
                     f"{_fmt_date(new_due)}, with no next action "
                     f"stated yet")
        elif deal["stage"] not in TERMINAL:
            note += ("; no new date was invented, so the deal "
                     "shows under no due date until you state "
                     "the next promise")
        elif deal["stage"] == "won" \
                and deal.get("payment_status") != "paid" \
                and _outstanding_amount(deal) > 0:
            # Won is not finished while money is owed: done on the
            # last next action used to declare the follow-through
            # complete over a $6,000 invoice 22 days overdue.
            owed = _money_display(deal)
            if deal.get("payment_status") == "invoiced":
                note += (f"; {owed} is still owed on the invoice"
                         + (f" due {_fmt_date(deal['invoice_due_date'])}"
                            if deal.get("invoice_due_date")
                            else "")
                         + ", so the money follow-through is not "
                           "complete")
            elif deal.get("payment_status") == "part_paid" \
                    or _amount_paid(deal) > 0:
                note += (f"; {owed}, so the money follow-through "
                         "is not complete")
            else:
                note += (f"; {owed} is won but not invoiced yet, "
                         "so send the invoice before calling it "
                         "complete")
        else:
            note += "; the follow-through is complete"
        if was_snoozed:
            # Bark 2026-12-24: done silently woke a deal parked
            # until 15 Jan and the digest nagged it at once.
            # Waking is right; hiding it is not.
            note += (f"; this woke the deal, it was parked "
                     f"until {_fmt_date(was_snoozed)}")
        return {"ok": True, "deal_id": deal_id,
                "person": person["name"], "finished": finished,
                "next_action": next_action, "due_date": new_due,
                "was_snoozed_until": was_snoozed,
                "note": note}

    def draft_packet(self, deal_id, today=None):
        """Grounded packet for drafting one follow-up: this deal's
        facts and evidence quotes only, never the whole pipeline
        export. The agent drafts from these facts, the owner
        approves and sends, and the packet names the exact done
        command that records the sent follow-up against this deal,
        so a person with two deals never queues a which-deal
        question the owner already answered by picking the item.
        Read-only; nothing is sent or stored."""
        today_d = parse_date(today) if today else owner_today()
        deal, err = self._deal_or_error(deal_id)
        if err:
            return err
        if deal["stage"] == "lost":
            return {"ok": False, "error":
                    "that deal is lost, so there is no follow-up "
                    "to draft; nothing was changed"}
        person = self.person(deal["person_id"])
        row = self._deal_row(deal, today_d)
        groups = {}
        all_facts = deal.get("facts", [])
        latest = {}
        for i, fact in enumerate(all_facts):
            latest[fact["field"]] = i
        for i, fact in enumerate(all_facts):
            key = (fact.get("on"), fact["source_msg_id"])
            groups.setdefault(key, []).append(
                dict(fact, superseded=latest[fact["field"]] != i))
        entries = []
        for (on, src), facts in groups.items():
            entries.append({
                "on": on, "source_msg_id": src,
                "evidence": next((f["evidence"] for f in facts
                                  if f.get("evidence") and f["field"]
                                  not in IDENTITY_FIELDS),
                                 next((f["evidence"] for f in facts
                                       if f.get("evidence")), None)),
                "facts": [{"field": f["field"],
                           "value": f.get("value"),
                           "superseded": bool(f.get("superseded"))}
                          for f in facts
                          if f["field"] not in ("person", "company",
                                                "deal_title")]})
        entries.sort(key=lambda e: (e["on"] is not None,
                                    e["on"] or ""))
        first = person["name"].split()[0]
        guards = [
            "Draft only. Show the draft and the facts it rests on, "
            "wait for explicit approval or edits, and let the owner "
            "send it themselves. Never send, post, or place the "
            "text anywhere.",
            "Reference only the facts in this packet. Invent no "
            "amount, date, discount, deadline, or promise that is "
            "not listed here.",
        ]
        if any(f["superseded"] for e in entries[-3:]
               for f in e["facts"]):
            guards.append(
                "Facts marked superseded below are history, not "
                "current: the draft must use the current values "
                "at the top of this packet and must never name a "
                "superseded amount, date, or stage as current.")
        if deal["amount"] is None:
            guards.append("No amount is on record for this deal, "
                          "so the draft must not name a number.")
        if deal.get("payment_status") == "paid":
            guards.append(
                "This deal is paid in full, so the draft must "
                "not ask for payment or name a balance owed.")
        # Bark 2026-12-23: the digest said "chase payment, 22d
        # late" and "send the invoice", but the packet the agent
        # actually drafts from dropped purpose and lateness, so
        # the money draft read as a generic sales follow-up.
        # Purpose and invoice lateness ride in the packet, and a
        # not-yet-due invoice is never called late.
        invoice_days_overdue = None
        if deal.get("invoice_due_date"):
            invoice_days_overdue = (
                today_d - parse_date(deal["invoice_due_date"])).days
        # Bark 2026-12-23: packet paired the queue row's
        # days_overdue (earliest dated obligation, here the
        # invoice 8d late) with the deal's own next-action due
        # date (chase due 20 Dec, 3d late), so the packet read
        # "was due 20 Dec, 8d late". Packet lateness is computed
        # from the date it sits beside; invoice lateness stays
        # in its own field.
        next_action_days_overdue = (
            (today_d - parse_date(deal["due_date"])).days
            if deal.get("due_date") else None)
        purpose = "follow-up"
        cur = deal.get("currency", "USD")
        owed = _outstanding_amount(deal)
        owed_txt = (_fmt_money(owed, cur)
                    if deal.get("amount") is not None
                    else "the invoiced balance")
        nothing_owed = deal.get("amount") is not None and owed == 0
        if nothing_owed and deal["stage"] == "won":
            guards.append(
                "Nothing is owed on this deal (the amount on "
                "record is fully covered), so the draft must "
                "not ask for payment or send an invoice.")
        if deal["stage"] == "won" and not nothing_owed and \
                deal.get("payment_status") == "invoiced":
            if invoice_days_overdue and invoice_days_overdue > 0:
                purpose = "chase payment"
                guards.append(
                    f"This draft chases payment, not a sales "
                    f"follow-up: {owed_txt} still owed, invoice "
                    f"was due "
                    f"{_fmt_date(deal['invoice_due_date'])}, "
                    f"{invoice_days_overdue}d late. Name that "
                    f"balance and lateness plainly, without "
                    f"blame; invent no late fee or new deadline.")
            else:
                purpose = "payment reminder"
                when = (f"due "
                        f"{_fmt_date(deal['invoice_due_date'])}"
                        if deal.get("invoice_due_date")
                        else "with no invoice due date on record")
                guards.append(
                    f"This draft is a payment reminder for "
                    f"{owed_txt} still owed, invoice {when} and "
                    f"not yet overdue: the draft must not call "
                    f"it late or overdue.")
        elif deal["stage"] == "won" and not nothing_owed and \
                deal.get("payment_status") in (None, "uninvoiced"):
            purpose = "send the invoice"
            guards.append(
                f"This deal is won but no invoice is on record, "
                f"so this draft sends or accompanies the "
                f"invoice for {owed_txt}; it must not ask "
                f"whether the deal is going ahead.")
        if 0 < _amount_paid(deal) < (deal["amount"] or 0):
            cur = deal.get("currency", "USD")
            guards.append(
                f"Part payment on record: "
                f"{_fmt_money(_amount_paid(deal), cur)} of "
                f"{_fmt_money(deal['amount'], cur)} is already "
                f"paid, so the draft may only ask for the "
                f"{_fmt_money(_outstanding_amount(deal), cur)} "
                f"balance, never the full amount.")
        if row["waiting_on_them"]:
            guards.append("This deal is already waiting on them, "
                          "so the draft is a chase, not a first "
                          "send; say so plainly, without blame.")
        if deal.get("snoozed_until"):
            guards.append(
                f"The owner parked this deal until "
                f"{_fmt_date(deal['snoozed_until'])}; drafting "
                f"now overrides that park only if the owner "
                f"asked for this draft.")
        # Bark 2026-12-23: a drastic-change question held $900
        # unconfirmed against the on-file $4,500, but the packet
        # said nothing, so the drafting agent chased $4,500 the
        # system itself had flagged unsure. A waiting question
        # on this deal (or a which-deal question naming it as a
        # candidate) rides in the packet, and held values are
        # never current until the owner answers.
        pending = [q.get("question") for q in
                   self.data.get("questions", [])
                   if q.get("question") and (
                       q.get("deal_id") == deal_id
                       or deal_id in (q.get("candidate_ids")
                                      or []))]
        # Bark 2026-12-23: buyer confirmed moved OldCorp ->
        # NewCorp with a new email, but the old deal's packet
        # still listed the dead company/email as current with
        # no warning. Surface current contact details beside
        # the deal's recorded company; never assume the deal
        # followed the buyer, it may have stayed behind.
        contact_company = person.get("company")
        contact_email = person.get("email")
        deal_company = deal.get("company")
        deal_emails = [f.get("value") for f in all_facts
                       if f["field"] == "email" and f.get("value")]
        moved = bool(
            (deal_company and contact_company
             and norm(deal_company) != norm(contact_company))
            or (deal_emails and contact_email
                and norm(deal_emails[-1]) != norm(contact_email)))
        if moved:
            guards.append(
                f"{person['name']} is now recorded at "
                f"{contact_company or 'a new company'}"
                + (f" ({contact_email})" if contact_email else "")
                + f", while this deal was recorded under "
                f"{deal_company or 'the old company'}. Do not "
                f"address the draft to the old company or old "
                f"email as current, and ask the owner whether "
                f"this deal followed them or stayed behind "
                f"before drafting.")
        if pending:
            guards.append(
                "A question about this deal is still waiting "
                "for the owner (listed below). The values at "
                "the top of this packet are what is on file, "
                "not confirmed current: ask the owner to "
                "answer the waiting question before drafting, "
                "and never name a held value from it as "
                "current.")
        # Shell-quote the whole argument: a first name like
        # D'Angelo (or a crafted forwarded name with a quote and
        # semicolon) must stay one argument in the exact command
        # the agent is told to run after the owner sends.
        after_sent = (
            f"done --deal-id {deal_id} --next-action "
            f"{shlex.quote(f'Waiting for {first} reply')} "
            f"--due-date <YYYY-MM-DD the owner states for the "
            f"chase>; if the owner states no chase date, run "
            f"done --deal-id {deal_id} alone and invent no date")
        # Bark 2026-12-24: a payment-chase packet on a won deal
        # whose next action was a separate promise (kickoff due
        # today) told the agent to record the sent chase with
        # done, which finished the kickoff and dropped it from
        # the morning list. Two obligations, two records: a
        # money draft never finishes a non-money promise.
        nxt = (deal.get("next_action") or "").strip()
        if purpose in ("chase payment", "payment reminder",
                       "send the invoice") and nxt and not re.search(
                r"\b(invoice|payment|pay|chase|waiting)\b",
                nxt, re.I):
            due_txt = (f" due {_fmt_date(deal['due_date'])}"
                       if deal.get("due_date") else "")
            after_sent = (
                f"do not run done for this money draft: the "
                f"separate promise {nxt!r}{due_txt} stays owed "
                f"and done would finish it. The invoice chase "
                f"stays on the morning list until payment is "
                f"recorded; ask the owner for a chase date "
                f"only if they want one, and invent none")
        owner_name = (self.data.get("profile") or {}).get("owner_name")
        packet = {
            "ok": True, "deal_id": deal_id,
            "owner_name": owner_name,
            "sign_off": (f"Thanks,\n{owner_name}" if owner_name else None),
            "person": person["name"],
            "person_id": person["id"],
            "company": deal.get("company") or person.get("company"),
            "contact_company": contact_company,
            "contact_email": contact_email,
            "contact_moved": moved,
            "title": _real_title(deal["title"]),
            "stage": deal["stage"],
            "amount": deal["amount"],
            "currency": deal.get("currency", "USD"),
            "amount_display": _fmt_money(
                deal["amount"], deal.get("currency", "USD")),
            "next_action": deal.get("next_action"),
            "due_date": deal.get("due_date"),
            "days_overdue": next_action_days_overdue,
            "waiting_on_them": row["waiting_on_them"],
            "payment_status": deal.get("payment_status"),
            "amount_paid": _amount_paid(deal) or None,
            "outstanding_amount": _outstanding_amount(deal),
            "invoice_due_date": deal.get("invoice_due_date"),
            "invoice_days_overdue": invoice_days_overdue,
            "purpose": purpose,
            "champion": deal.get("champion"),
            "economic_buyer": deal.get("economic_buyer"),
            "last_facts": entries[-3:],
            "pending_questions": pending,
            "guards": guards,
            "after_sent": after_sent,
        }
        packet["relay"] = self._draft_packet_markdown(packet)
        return packet

    def _draft_packet_markdown(self, p):
        esc = _esc_md
        lines = [f"# Draft packet: {esc(p['person'])}"
                 + (f" ({esc(p['company'])})" if p["company"]
                    else "")
                 + (f" — {esc(p['title'])}" if p["title"] else "")
                 + f" · {p['deal_id']}",
                 "",
                 "Agent only: draft from these facts, show the "
                 "owner the draft plus the facts it rests on. "
                 "Do not relay this whole packet.",
                 "",
                 f"- Stage: {p['stage'].title()} · "
                 f"{p['amount_display']}",
                 f"- Purpose: {p.get('purpose', 'follow-up')}"]
        if p.get("contact_moved"):
            lines.append(
                f"- Contact now: "
                f"{esc(p.get('contact_company') or 'new company')}"
                + (f" · {esc(p['contact_email'])}"
                   if p.get("contact_email") else "")
                + f" (this deal was recorded under "
                f"{esc(p['company'] or 'the old company')}; "
                f"confirm whether it followed them)")
        if p["next_action"]:
            due = ""
            if p["due_date"]:
                late = p["days_overdue"]
                due = (f" (was due {_fmt_date(p['due_date'])}, "
                       f"{late}d late)" if late and late > 0 else
                       f" (due {_fmt_date(p['due_date'])})")
            lines.append(f"- Next action owed: "
                         f"{esc(p['next_action'])}{due}")
        if p["payment_status"]:
            split = ""
            if p.get("amount_paid") and p["amount"] is not None \
                    and p["amount_paid"] < p["amount"]:
                split = (f", {_money_display(p)}")
            late = p.get("invoice_days_overdue")
            # Nothing outstanding: an old invoice date is
            # history, never "3d late" beside a $0 balance.
            if p.get("amount") is not None and \
                    not p.get("outstanding_amount"):
                lines.append(f"- Payment: {p['payment_status']}"
                             f"{split}, nothing owed")
            else:
                late_txt = (f", {late}d late" if late and late > 0
                            else ", due today" if late == 0 else "")
                lines.append(f"- Payment: {p['payment_status']}{split}"
                             + (f", invoice due "
                                f"{_fmt_date(p['invoice_due_date'])}"
                                f"{late_txt}"
                                if p["invoice_due_date"] else ""))
        for role in ("champion", "economic_buyer"):
            if p[role]:
                lines.append(f"- {role.replace('_', ' ').title()}: "
                             f"{esc(p[role])}")
        lines.extend(["", "Last sourced facts:"])
        if not p["last_facts"]:
            lines.append("- No sourced facts on record yet; the "
                         "draft can only rest on the lines above.")
        for e in p["last_facts"]:
            when = (_fmt_date(e["on"]) if e["on"]
                    else "date not recorded")
            def _shown(f):
                v = f["value"]
                if f["field"] in ("amount", "amount_paid") \
                        and isinstance(v, (int, float)):
                    v = _fmt_money(v, p["currency"])
                elif f["field"] in ("due_date", "close_date",
                                    "invoice_due_date") \
                        and isinstance(v, str):
                    v = _fmt_date(v)
                elif f["field"] == "stage" and isinstance(v, str):
                    v = v.title()
                return (f"{f['field'].replace('_', ' ')} {v}"
                        + (" (superseded)" if f.get("superseded")
                           else ""))
            bits = ", ".join(
                _shown(f) if f["value"] is not None else
                f"{f['field'].replace('_', ' ')} cleared"
                for f in e["facts"])
            lines.append(f"- {when}: {esc(bits)}"
                         + (f" — “{esc(e['evidence'])}”"
                            if e["evidence"] else "")
                         + f" (from {esc(e['source_msg_id'])})")
        if p.get("pending_questions"):
            lines.extend(["", "Waiting question on this deal "
                               "(answer before drafting):"])
            lines.extend(f"- {esc(q)}"
                         for q in p["pending_questions"])
        lines.extend(["", "Rules:"])
        lines.extend(f"- {g}" for g in p["guards"])
        if p.get("sign_off"):
            lines.extend(["", "Sign off exactly:", p["sign_off"]])
        lines.extend(["", f"After the owner confirms it was sent, "
                           f"record it against this deal: "
                           f"`{p['after_sent']}`"])
        return "\n".join(lines) + "\n"

    def set_profile(self, name=None, today=None):
        def go():
            if name is not None:
                clean = " ".join(str(name).split())
                if not clean:
                    return {"ok": False, "error": "owner name is empty; nothing was changed"}
                self._snapshot("set owner name", today)
                self.data.setdefault("profile", {})["owner_name"] = clean
                self.save()
            owner = (self.data.get("profile") or {}).get("owner_name")
            return {"ok": True, "owner_name": owner,
                    "sign_off": f"Thanks,\n{owner}" if owner else None}
        return self._locked(go)


    def _draft_money_warnings(self, deal, text):
        """Bark 2026-12-24: the draft packet says invent no amount,
        yet a draft naming $9,999 against a $4,500 deal saved clean
        and approval blessed the invented price. Currency-marked
        figures in the text must match a sourced figure on the deal
        (amount, part paid, balance still owed, or an earlier amount
        in its history, so "was $5,000, now $4,500" stays honest).
        Bare numbers are dates, phones, and quantities, never money
        here. A deliberate new offer is the owner's to make, so this
        warns and gates approval on an explicit confirm; it never
        rewrites the text."""
        if deal is None:
            return []
        # Bark 2026-12-24 12:08: the packet guards a paid deal
        # ("must not ask for payment"), yet a saved draft saying
        # "please pay the invoice" with no figure carried no
        # warning and approved clean, because this check only
        # looked at figures. A payment ask on a deal with
        # nothing owed warns and gates approval the same way.
        nothing_owed = deal.get("payment_status") == "paid" or (
            deal.get("amount") is not None
            and _outstanding_amount(deal) == 0
            and _amount_paid(deal) > 0)
        if nothing_owed and re.search(
                r"\b(please pay|pay the|pay your|payment (is )?due|"
                r"balance (is )?owed|outstanding balance|"
                r"settle (the )?invoice|bayar tagihan|"
                r"tolong bayar|mohon pembayaran)\b",
                text or "", re.I):
            return ["draft asks for payment but this deal is "
                    "paid in full, nothing is owed"]
        cur = deal.get("currency", "USD")
        allowed = []
        if deal.get("amount") is not None:
            allowed.append(float(deal["amount"]))
            allowed.append(_outstanding_amount(deal))
        if _amount_paid(deal) > 0:
            allowed.append(_amount_paid(deal))
        for h in deal.get("amount_history") or []:
            if isinstance(h, dict) and h.get("amount") is not None:
                allowed.append(float(h["amount"]))
        warnings, seen = [], set()
        for match in re.finditer(
                r"(\d{1,3}(?:[.,]\d{3})+(?:[.,]\d+)?|\d+(?:[.,]\d+)?)"
                r"\s*(k|m|juta|jt|ribu|rb)?\b", (text or "").casefold()):
            raw, suffix = match.group(1), match.group(2)
            value = _number_token_value(raw)
            if suffix in ("k", "ribu", "rb"):
                value *= 1000
            elif suffix in ("m", "juta", "jt"):
                value *= 1000000
            codes = _stated_currencies(text, value)
            for code in sorted(codes):
                if (value, code) in seen:
                    continue
                seen.add((value, code))
                if code == cur and any(
                        abs(value - a) < 0.01 for a in allowed):
                    continue
                deal_money = (_fmt_money(deal.get("amount"), cur)
                              if deal.get("amount") is not None
                              else "no amount set")
                warnings.append(
                    f"draft names {_fmt_money(value, code)} but this "
                    f"deal is {deal_money}")
        return warnings

    def save_draft(self, deal_id, text, today=None):
        def go():
            deal, err = self._deal_or_error(deal_id)
            if err:
                return err
            # Bark 2026-12-24 12:08: draft_packet refuses a
            # lost deal, but save_draft skipped that guard, so
            # a follow-up on a lost deal saved and approved
            # clean. Same refusal on every draft surface.
            if deal["stage"] == "lost":
                return {"ok": False, "error":
                        "that deal is lost, so there is no "
                        "follow-up to draft; nothing was saved"}
            clean = str(text or "").strip()
            if not clean:
                return {"ok": False, "error": "draft text is empty; nothing was saved"}
            warnings = self._draft_money_warnings(deal, clean)
            self._snapshot("save draft", today)
            self.data["seq_dr"] = self.data.get("seq_dr", 0) + 1
            draft = {"id": f"dr{self.data['seq_dr']:03d}",
                     "deal_id": deal_id, "text": clean,
                     "state": "pending",
                     "created_on": (parse_date(today) if today else owner_today()).isoformat(),
                     "saved_facts": self._draft_facts(deal),
                     "money_warnings": warnings}
            self.data.setdefault("drafts", []).append(draft)
            self.save()
            note = "Saved for your approval. Nothing was sent."
            if warnings:
                note += (" Money check: " + "; ".join(warnings)
                         + ". Approving asks you to confirm that "
                           "figure is deliberate.")
            return {"ok": True, "draft": draft, "sent": False,
                    "money_warnings": warnings, "note": note}
        return self._locked(go)

    def _draft_facts(self, deal):
        """Material facts a saved draft was written against. If any of
        these move before approval, the text may quote a price, date,
        or stage that no longer holds, so approval must not bless it
        silently."""
        person = self.person(deal["person_id"])
        return {"person": person["name"] if person else None,
                "company": deal.get("company")
                or (person.get("company") if person else None),
                "contact_email": person.get("email") if person else None,
                "sign_off_name": (self.data.get("profile") or {})
                .get("owner_name"),
                "deal_title": deal.get("title"),
                "amount": deal.get("amount"),
                "currency": deal.get("currency", "USD"),
                "stage": deal.get("stage"),
                "payment_status": deal.get("payment_status"),
                "due_date": deal.get("due_date"),
                "next_action": deal.get("next_action"),
                "close_date": deal.get("close_date"),
                "invoice_due_date": deal.get("invoice_due_date"),
                "snoozed_until": deal.get("snoozed_until"),
                "champion": deal.get("champion"),
                "economic_buyer": deal.get("economic_buyer"),
                "amount_paid": deal.get("amount_paid"),
                "lost_reason": deal.get("lost_reason")}

    def _draft_changes(self, draft):
        """Human lines for material facts that moved since the draft
        was saved. Empty when nothing moved; legacy drafts saved
        before facts were recorded return None (cannot verify)."""
        saved = draft.get("saved_facts")
        if not isinstance(saved, dict):
            return None
        deal = next((x for x in self.data["deals"]
                     if x["id"] == draft["deal_id"]), None)
        if deal is None:
            return ["the deal was deleted after this draft was saved"]
        now = self._draft_facts(deal)
        changes = []
        if saved.get("person") != now["person"]:
            changes.append(f"contact was {saved.get('person') or 'not set'} "
                           f"when saved, now {now['person'] or 'not set'}")
        if saved.get("deal_title") != now["deal_title"]:
            changes.append(f"deal was {saved.get('deal_title') or 'not set'} "
                           f"when saved, now {now['deal_title'] or 'not set'}")
        if saved.get("amount") != now["amount"] or \
                saved.get("currency", "USD") != now["currency"]:
            changes.append(
                "amount was "
                + _fmt_money(saved.get("amount"), saved.get("currency", "USD"))
                + " when saved, now "
                + _fmt_money(now["amount"], now["currency"]))
        for field, label in (("stage", "stage"),
                             ("payment_status", "payment"),
                             ("due_date", "due date")):
            if saved.get(field) != now[field]:
                changes.append(f"{label} was {saved.get(field) or 'not set'} "
                               f"when saved, now {now[field] or 'not set'}")
        # Company, contact email, and sign-off name ride in the
        # draft packet and often in the text itself; a contact who
        # moved company or an owner who fixed their sign-off name
        # must not silently approve text addressed to the old
        # company under the old name. Legacy drafts saved before
        # these facts were recorded lack the keys; skip, never
        # invent a change they cannot prove.
        # Bark 2026-12-24 05:18: a draft stayed silently
        # approvable after the deal was snooze-parked, its close
        # date moved, or its invoice due date moved, so the owner
        # could approve a chase the parking was meant to stop, or
        # one quoting dates that no longer hold. Next action rides
        # along for the same reason. Legacy drafts lack these
        # keys; skip, never invent a change they cannot prove.
        for field, label in (("company", "company"),
                             ("contact_email", "contact email"),
                             ("sign_off_name", "sign-off name"),
                             ("next_action", "next action"),
                             ("close_date", "close date"),
                             ("invoice_due_date", "invoice due date"),
                             ("snoozed_until", "parked until"),
                             # Bark 2026-12-24 07:28: champion,
                             # signer, and part-payment moved and
                             # the draft naming the old people and
                             # full amount still approved silently.
                             ("champion", "champion"),
                             ("economic_buyer", "signer"),
                             ("amount_paid", "amount paid"),
                             ("lost_reason", "lost reason")):
            if field in saved and saved.get(field) != now[field]:
                def _show(v):
                    if field == "amount_paid" and v is not None:
                        return _fmt_money(v, now["currency"])
                    return v or "not set"
                changes.append(f"{label} was {_show(saved.get(field))} "
                               f"when saved, now {_show(now[field])}")
        return changes

    def drafts(self):
        rows = []
        for d in self.data.get("drafts", []):
            deal = next((x for x in self.data["deals"] if x["id"] == d["deal_id"]), None)
            person = self.person(deal["person_id"]) if deal else None
            changes = self._draft_changes(d)
            rows.append(dict(
                d, person=person["name"] if person else None,
                stale=bool(changes),
                changed_since_saved=changes or [],
                money_warnings=self._draft_money_warnings(
                    deal, d.get("text", "")) if deal else []))
        return rows

    def drafts_markdown(self):
        rows = self.drafts()
        if not rows:
            return "# Drafts\n\nNo saved drafts. Nothing is waiting for approval.\n"
        owner = (self.data.get("profile") or {}).get("owner_name")
        lines = ["# Drafts", ""]
        for d in rows:
            who = _esc_md(d.get('person') or d['deal_id'])
            if d["state"] != "pending":
                # Decided drafts are history; one line is enough.
                lines.append(f"- **{d['id']}** · {d['state']} · {who}: {_esc_md(d['text'][:120])}")
                continue
            # Bark 2026-12-23: a 194-char pending draft was cut at
            # 120 chars in this list, hiding the payment terms and
            # the sign-off, so the owner approved blind. A pending
            # draft is shown in full, verbatim, ready to copy.
            lines.append(f"- **{d['id']}** · pending · {who}:")
            lines.append("")
            lines.extend("  " + ln for ln in d["text"].splitlines())
            lines.append("")
            if owner and owner not in d["text"]:
                lines.append(f"  No sign-off name in this draft "
                             f"(your sign-off name is {owner}). "
                             f"Add it before approving, or approve "
                             f"knowing it goes out unsigned.")
            if d.get("stale"):
                lines.append("  Changed since saved: "
                             + "; ".join(d["changed_since_saved"])
                             + ". Check the text before approving.")
            if d.get("money_warnings"):
                lines.append("  Money check: "
                             + "; ".join(d["money_warnings"])
                             + ". Approve only if that figure is a "
                               "deliberate new offer: draft-approve "
                               f"--draft-id {d['id']} --confirm {d['id']}.")
        lines.append("\nApproving a draft never sends it. You copy and send it yourself.")
        return "\n".join(lines) + "\n"

    def decide_draft(self, draft_id, state, today=None, confirm=None):
        def go():
            draft = next((d for d in self.data.get("drafts", []) if d["id"] == draft_id), None)
            if not draft:
                return {"ok": False, "error": f"no saved draft {draft_id}; nothing was changed"}
            if draft["state"] != "pending":
                return {"ok": False, "error": f"draft {draft_id} is already {draft['state']}; nothing was changed"}
            if state == "approved":
                deal_now = next((x for x in self.data["deals"]
                                 if x["id"] == draft["deal_id"]),
                                None)
                if deal_now is not None and \
                        deal_now["stage"] == "lost":
                    return {"ok": False, "error":
                            "that deal is lost, so this draft "
                            "cannot be approved; nothing was "
                            "approved or sent. Reject it instead."}
                changes = self._draft_changes(draft)
                if changes:
                    return {"ok": False, "stale": True,
                            "changed_since_saved": changes,
                            "error": (f"draft {draft_id} was written against "
                                      "facts that changed: "
                                      + "; ".join(changes)
                                      + ". Nothing was approved or sent. "
                                      "Save a fresh draft against the "
                                      "current facts, or reject this one.")}
                deal = next((x for x in self.data["deals"]
                             if x["id"] == draft["deal_id"]), None)
                warnings = self._draft_money_warnings(
                    deal, draft.get("text", "")) if deal else []
                if warnings and confirm != draft_id:
                    return {"ok": False, "money_warnings": warnings,
                            "error": (f"draft {draft_id} names money "
                                      "this deal does not carry: "
                                      + "; ".join(warnings)
                                      + ". Nothing was approved or "
                                        "sent. If that figure is a "
                                        "deliberate new offer, rerun "
                                        f"with --confirm {draft_id}; "
                                        "otherwise save a fresh draft "
                                        "with the sourced figure.")}
            self._snapshot(f"{state} draft", today)
            draft["state"] = state
            draft["decided_on"] = (parse_date(today) if today else owner_today()).isoformat()
            self.save()
            return {"ok": True, "draft": draft, "sent": False,
                    "note": ("Approved. Nothing was sent; copy and send it yourself."
                             if state == "approved" else "Rejected. Nothing was sent.")}
        return self._locked(go)

    def board(self, today=None):
        columns = []
        for stage in STAGES:
            deals = [d for d in self.data["deals"] if d["stage"] == stage]
            by_cur = {}
            for d in deals:
                if d.get("amount") is None:
                    continue
                cur = d.get("currency", "USD")
                slot = by_cur.setdefault(cur, {"open_total": 0, "likely_value": 0})
                if stage in OPEN_STAGES:
                    slot["open_total"] += d["amount"]
                    slot["likely_value"] += d["amount"] * STAGE_PROBABILITY[stage]
                elif stage == "won":
                    slot["open_total"] += d["amount"]
                    slot["likely_value"] += d["amount"]
                elif stage == "lost":
                    # Lost money is still a total the owner scans;
                    # showing $0 beside a $12,000 top deal reads
                    # as a contradiction. Likely stays 0.
                    slot["open_total"] += d["amount"]
            priced = [d for d in deals if d.get("amount") is not None]
            # Top within each currency only; never compare across
            # currencies, and never hide one currency's top deal
            # because another currency was stored first.
            tops = []
            for cur in sorted({d.get("currency", "USD") for d in priced}):
                same = [d for d in priced
                        if d.get("currency", "USD") == cur]
                best = max(same, key=lambda d: d["amount"])
                person = self.person(best["person_id"])
                tops.append({"deal_id": best["id"],
                             "person": person["name"] if person else None,
                             "amount": best["amount"], "currency": cur,
                             "title": _real_title(best["title"])})
            unpriced = []
            for d in deals:
                if d.get("amount") is not None:
                    continue
                person = self.person(d["person_id"])
                unpriced.append({"deal_id": d["id"],
                                 "person": person["name"] if person else None,
                                 "title": _real_title(d["title"])})
            columns.append({"stage": stage, "count": len(deals),
                            "by_currency": by_cur,
                            "top_deal": tops[0] if tops else None,
                            "top_deals": tops, "unpriced": unpriced})
        return {"columns": columns}

    def board_markdown(self, today=None):
        lines = ["# Board", ""]
        for col in self.board(today)["columns"]:
            lines.append(f"## {col['stage'].title()} ({col['count']})")
            if not col["by_currency"] and not col["unpriced"]:
                lines.append("- No deals.")
            for cur, slot in sorted(col["by_currency"].items()):
                if col["stage"] in OPEN_STAGES:
                    lines.append(f"- Open: {_fmt_money(slot['open_total'], cur)} · Likely value: {_fmt_money(slot['likely_value'], cur)}")
                elif col["stage"] == "won":
                    lines.append(f"- Won: {_fmt_money(slot['open_total'], cur)}")
                else:
                    lines.append(f"- Lost: {_fmt_money(slot['open_total'], cur)}")
            for t in col["top_deals"]:
                title = f" ({_esc_md(t['title'])})" if t["title"] else ""
                lines.append(f"- Top {t['currency']}: {_esc_md(t['person'] or t['deal_id'])} — {_fmt_money(t['amount'], t['currency'])}{title}")
            for u in col["unpriced"]:
                title = f" — {_esc_md(u['title'])}" if u["title"] else ""
                lines.append(f"- Unpriced: {_esc_md(u['person'] or u['deal_id'])}{title}")
            lines.append("")
        lines.append("Currencies are never added together.")
        return "\n".join(lines) + "\n"

    def share(self, today=None):
        """Counts for a shareable proof card. Names, companies,
        titles, and amounts never leave the store: a seller
        showing a peer must not leak their pipeline."""
        today = parse_date(today) if today else owner_today()
        open_deals = [d for d in self.data["deals"]
                      if d["stage"] in OPEN_STAGES]
        # Bark 2026-12-24: counting open deals only made the
        # card say 0/0/0 for a seller whose morning list chased
        # an overdue won invoice and a kickoff due today, and
        # counted snoozed promises the list parks. Derive the
        # counts from the same digest sections the morning
        # list prints, so the proof card can never contradict
        # the owner's own list.
        d = self.digest(today)
        return {
            "open_deals": len(open_deals),
            "overdue": len(d["overdue"])
                       + len(d.get("waiting_overdue", [])),
            "due_next_7_days": len(d["due_today"])
                               + len(d["due_soon"]),
            "payment_chases_overdue":
                len(d.get("overdue_invoices", [])),
            "won_deals": sum(1 for x in self.data["deals"]
                             if x["stage"] == "won"),
            "lost_deals": sum(1 for x in self.data["deals"]
                              if x["stage"] == "lost"),
            "questions_waiting": len(self.data.get("questions", [])),
            "sample": self.data.get("nextaction_demo") is True,
        }

    def share_markdown(self, today=None):
        c = self.share(today)
        def noun(n, word):
            return f"{n} {word}" + ("" if n == 1 else "s")
        if not c["open_deals"] and not c["won_deals"]:
            # Bark 2026-12-24 07:18 WIB: a lost-only store was
            # told "no deals are stored, forward one first"
            # although a deal was stored. Name what is stored;
            # only a truly empty store gets the empty line.
            if c.get("lost_deals"):
                stored = (f"{noun(c['lost_deals'], 'lost deal')} "
                          "stored, but no open or won deal to "
                          "show yet. Forward the next customer "
                          "message, or ")
            else:
                stored = ("no deals are stored, so there is no "
                          "proof to share. Forward one customer "
                          "message first, or ")
            return ("Nothing to show yet: " + stored +
                    "try the sample with invented people in one "
                    "minute, no account: clone "
                    "github.com/bO-05/nextaction-openclaw and run "
                    "`python3 demo.py`. No terminal? On that page "
                    "tap Code, Download ZIP, unzip, and open "
                    "mockup/index.html in your browser. Telegram "
                    "intake is proven; "
                    "WhatsApp intake is not proven yet.\n")
        # Bark 2026-12-24 07:18 WIB: a won-only paid seller,
        # the best advocate, got a card reading "tracks 0 open
        # deals, 0 overdue, 0 due", anti-proof a sceptic reads
        # as a dead product. Print only counts that are real
        # proof; won deals are proof too.
        parts = []
        if c["open_deals"]:
            parts.append(f"it tracks {noun(c['open_deals'], 'open deal')} "
                         "for me")
        if c["won_deals"]:
            # Lead form when alone, clause form after "with":
            # "with it has 1 won deal" is a grammar bark.
            parts.append(
                f"it has {noun(c['won_deals'], 'won deal')} "
                "on record for me" if not parts else
                f"{noun(c['won_deals'], 'won deal')} on record")
        if c["overdue"]:
            parts.append(f"{noun(c['overdue'], 'overdue follow-up')} "
                         "named in my morning list")
        if c["due_next_7_days"]:
            parts.append(f"{noun(c['due_next_7_days'], 'follow-up')} "
                         "due in the next 7 days")
        if c.get("payment_chases_overdue"):
            parts.append(
                f"{noun(c['payment_chases_overdue'], 'overdue payment chase')} "
                "it will not let me forget")
        # Bark 2026-12-24 08:38 WIB: share pointed at the
        # marked sample store printed "tracks 4 open deals
        # for me" with no sample label, although the digest
        # and export label it. Invented deals must never read
        # as the sender's real pipeline on the one card meant
        # to be forwarded to a peer.
        sample = c.get("sample") is True
        proof = ("In the sample " if sample else "Right now ") \
            + parts[0] + (
            ", with " + ", ".join(parts[1:]) if len(parts) > 1
            else "") + "."
        if sample:
            proof = proof.replace(" for me", "").replace(
                "named in my morning list",
                "named in the sample morning list").replace(
                "it will not let me forget",
                "it will not let the owner forget")
        lines = [
            ("Sample card, invented people, not a real "
             "pipeline. NextAction runs follow-ups from chat: "
             "forward a customer message to your own OpenClaw "
             "bot and it remembers who, how much, what you "
             "promised, and when it is due. No forms to keep "
             "current." if sample else
             "I run my follow-ups from chat with NextAction. "
             "I forward a customer message to my own OpenClaw bot "
             "and it remembers who, how much, what I promised, "
             "and when it is due. No forms to keep current."),
            "",
            proof,
            "",
            ("Nothing sends without the owner. Customer names "
             "and amounts stay in the local store; this card "
             "carries counts only." if sample else
             "Nothing sends without me. My customer names and "
             "amounts stay in my local store; this card carries "
             "counts only."),
            "",
            "Try the sample in one minute, invented people, no "
            "account: clone github.com/bO-05/nextaction-openclaw "
            "and run `python3 demo.py`. No terminal? On that page "
            "tap Code, Download ZIP, unzip, and open "
            "mockup/index.html in your browser. Telegram intake "
            "and the "
            "morning list are proven on a real bot; WhatsApp "
            "intake is not proven yet.",
        ]
        return "\n".join(lines) + "\n"

    def reschedule(self, deal_id, due_date, today=None,
                   next_action=None):
        """Move a deal's promise to a new due date the owner
        stated (the customer asked to push it, the owner needs
        Friday instead). Unlike snooze, the due date itself
        moves, so the deal stops reading as overdue and the
        digest tells the truth. Wakes a snoozed deal, records a
        sourced fact, one undo reverses."""
        return self._locked(lambda: self._reschedule(
            deal_id, due_date, today, next_action))

    def _reschedule(self, deal_id, due_date, today, next_action):
        today = parse_date(today) if today else owner_today()
        deal, err = self._deal_or_error(deal_id)
        if err:
            return err
        if deal["stage"] == "lost":
            return {"ok": False, "error":
                    "that deal is lost, so there is no promise "
                    "to move; nothing was changed"}
        try:
            new_due = parse_date(due_date)
        except (ValueError, TypeError):
            return {"ok": False, "error":
                    "the new due date did not read as a date; "
                    "use YYYY-MM-DD, like 2026-12-26. Nothing "
                    "was changed"}
        if new_due < today:
            return {"ok": False, "error":
                    "the new due date is in the past; a moved "
                    "promise needs today or later, or it reads "
                    "overdue immediately. Nothing was changed"}
        if next_action is not None:
            next_action = _clean_str(next_action)
            if not next_action or len(next_action) > 500:
                return {"ok": False, "error":
                        "the new next action was empty or too "
                        "long; nothing was changed"}
        old_due = deal.get("due_date")
        if old_due == new_due.isoformat() and not next_action:
            return {"ok": False, "error":
                    f"that deal is already due {_fmt_date(old_due)}; "
                    f"nothing was changed"}
        person = self.person(deal["person_id"])
        self._snapshot(f"reschedule {person['name']}", today)
        src = f"owner:reschedule:{today.isoformat()}"
        deal["due_date"] = new_due.isoformat()
        was_snoozed = deal.get("snoozed_until")
        deal["snoozed_until"] = None
        deal["last_touched"] = today.isoformat()
        person["last_touched"] = today.isoformat()
        deal.setdefault("facts", []).append(
            {"field": "due_date", "value": new_due.isoformat(),
             "source_msg_id": src, "on": today.isoformat()})
        if next_action:
            deal["next_action"] = next_action
            deal["facts"].append(
                {"field": "next_action", "value": next_action,
                 "source_msg_id": src, "on": today.isoformat()})
        self.save()
        what = deal.get("next_action") or "the next step"
        note = (f"{what} for {person['name']} moved from "
                f"{_fmt_date(old_due) if old_due else 'no due date'} "
                f"to {_fmt_date(new_due.isoformat())}; the digest "
                f"now counts it from the new date")
        if was_snoozed:
            note += (f"; this woke the deal, it was parked "
                     f"until {_fmt_date(was_snoozed)}")
        return {"ok": True, "deal_id": deal_id,
                "person": person["name"],
                "due_date": new_due.isoformat(),
                "was_due": old_due,
                "was_snoozed_until": was_snoozed, "note": note}

    def correct(self, deal_id, amount=None, today=None,
                confirm=None):
        """Owner fixes a wrong amount in plain words (typo in the
        forwarded message, budget changed on a call). No apply
        JSON to hand-craft. Records a sourced owner fact and the
        amount history, one undo reverses, plain errors change
        nothing."""
        return self._locked(lambda: self._correct(
            deal_id, amount, today, confirm))

    def _correct(self, deal_id, amount, today, confirm=None):
        today = parse_date(today) if today else owner_today()
        deal, err = self._deal_or_error(deal_id)
        if err:
            return err
        if amount is None:
            return {"ok": False, "error":
                    "say what to correct, like --amount 4500; "
                    "nothing was changed"}
        try:
            new_amount = float(str(amount).replace(",", "")
                               .replace("$", "").strip())
        except (ValueError, TypeError):
            return {"ok": False, "error":
                    "that amount did not read as a number; use "
                    "digits only, like 4500. Nothing was changed"}
        if new_amount < 0 or new_amount != new_amount or \
                new_amount in (float("inf"), float("-inf")):
            return {"ok": False, "error":
                    "an amount cannot be negative; nothing was "
                    "changed"}
        if new_amount > MAX_MONEY:
            return {"ok": False, "error":
                    "that amount is larger than any deal this "
                    "store can total, so it probably has extra "
                    "zeros; nothing was changed. Correct to the "
                    "amount as written on the quote"}
        if new_amount == int(new_amount):
            new_amount = int(new_amount)
        # Terminal protection: correcting a won or lost deal
        # rewrites closed money, the number win rate and
        # collected totals stand on. The owner may still fix a
        # typo, but only by repeating the deal id, the same
        # confirmation delete uses, so an agent relaying a
        # forwarded "correction" cannot quietly restate history.
        if deal["stage"] in TERMINAL and confirm != deal_id:
            return {"ok": False, "error":
                    f"that deal is already {deal['stage']}, so "
                    f"correcting it rewrites closed money; "
                    f"nothing was changed. If the amount is "
                    f"really wrong, rerun with "
                    f"--confirm {deal_id}"}
        old_amount = deal.get("amount")
        if old_amount == new_amount:
            return {"ok": False, "error":
                    f"that deal already says "
                    f"{_fmt_money(new_amount, deal.get('currency'))}; "
                    f"nothing was changed"}
        # Money already received bounds the correction. A part
        # payment is cash in hand: correcting the total below it
        # would hide an overpayment (collected silently capped,
        # digest still chasing the customer), and correcting to
        # exactly it left the deal invoiced and chased though
        # settled. Paid in full is different: amount_paid mirrors
        # the total, so a downward typo fix moves both, while an
        # upward fix must not invent collected money.
        cur0 = deal.get("currency") or "USD"
        paid_recorded = float(deal.get("amount_paid") or 0.0)
        paid_full = deal.get("payment_status") == "paid" and \
            old_amount is not None and \
            paid_recorded >= float(old_amount) - 0.005
        if paid_recorded > 0 and not paid_full and \
                new_amount < paid_recorded - 0.005:
            return {"ok": False, "error":
                    f"{_fmt_money(paid_recorded, cur0)} is already "
                    f"recorded as paid on this deal, so correcting "
                    f"the total to {_fmt_money(new_amount, cur0)} "
                    f"would hide "
                    f"{_fmt_money(paid_recorded - new_amount, cur0)} "
                    f"the customer overpaid; nothing was changed. "
                    f"If the total really is "
                    f"{_fmt_money(new_amount, cur0)}, that "
                    f"{_fmt_money(paid_recorded - new_amount, cur0)} "
                    f"is a refund or credit owed back, not a "
                    f"correction; correct to at least "
                    f"{_fmt_money(paid_recorded, cur0)}, or undo "
                    f"the part payment first if it was recorded "
                    f"by mistake"}
        person = self.person(deal["person_id"])
        self._snapshot(f"correct {person['name']}", today)
        src = f"owner:correct:{today.isoformat()}"
        deal["amount"] = new_amount
        settle_note = ""
        if paid_full and new_amount < float(old_amount):
            deal["amount_paid"] = new_amount
            settle_note = ("; it stays paid in full at the "
                           "corrected amount")
        elif paid_recorded > 0 and \
                abs(new_amount - paid_recorded) <= 0.005:
            deal["payment_status"] = "paid"
            deal["invoice_due_date"] = None
            _clear_paid_chase(deal)
            settle_note = (f"; the "
                           f"{_fmt_money(paid_recorded, cur0)} "
                           f"already paid settles it in full, so "
                           f"the chase is cleared")
        elif paid_recorded > 0 and new_amount > paid_recorded:
            balance = new_amount - paid_recorded
            if paid_full:
                # The extra was never invoiced or collected.
                deal["payment_status"] = "uninvoiced"
            if not deal.get("next_action") or \
                    (deal.get("next_action") or "").lower() \
                    .startswith("collect"):
                deal["next_action"] = (
                    f"Collect {_fmt_money(balance, cur0)} balance")
            settle_note = (f"; "
                           f"{_fmt_money(paid_recorded, cur0)} is "
                           f"already paid, so "
                           f"{_fmt_money(balance, cur0)} stays owed "
                           f"and on the chase list")
        deal.setdefault("amount_history", []).append(
            {"amount": new_amount, "source_msg_id": src,
             "on": today.isoformat()})
        deal.setdefault("facts", []).append(
            {"field": "amount", "value": new_amount,
             "source_msg_id": src, "on": today.isoformat()})
        deal["last_touched"] = today.isoformat()
        person["last_touched"] = today.isoformat()
        self.save()
        cur = deal.get("currency") or "USD"
        was = (_fmt_money(old_amount, cur)
               if old_amount is not None else "not set")
        note = (f"{person['name']} amount corrected from {was} "
                f"to {_fmt_money(new_amount, cur)}; totals now "
                f"count the corrected amount{settle_note}, undo "
                f"brings the old one back")
        return {"ok": True, "deal_id": deal_id,
                "person": person["name"], "amount": new_amount,
                "was_amount": old_amount, "note": note}

    def _person_or_error(self, person_id):
        person = next((x for x in self.data["people"]
                       if x["id"] == person_id), None)
        if person is None:
            return None, {"ok": False, "error":
                          f"no person with id {person_id} in this "
                          f"store; nothing was changed. Search the "
                          f"name first, the person id is on each "
                          f"result"}
        return person, None

    def rename(self, person_id, name=None, today=None,
               company=None, email=None):
        """Owner fixes a wrong name, company, or email in plain
        words. The old name stays as an alias, so a future
        message using it still finds this person instead of
        splitting the deal. Refuses a name or email another
        contact already owns; that is a merge, not a rename.
        One undo reverses. Owner-stated identity facts must not
        queue behind the forwarded-message identity question."""
        return self._locked(lambda: self._rename(
            person_id, name, today, company=company, email=email))

    def _rename(self, person_id, name, today, company=None,
                email=None):
        today = parse_date(today) if today else owner_today()
        person, err = self._person_or_error(person_id)
        if err:
            return err
        new_name = _clean_str(name) if name is not None else None
        new_company = (_clean_str(company)
                       if company is not None else None)
        new_email = (_clean_str(email).lower()
                     if email is not None else None)
        if new_name is None and new_company is None \
                and new_email is None:
            return {"ok": False, "error":
                    "say what to fix, like --name '<correct "
                    "name>', --company '<correct company>', or "
                    "--email <correct email>; nothing was changed"}
        if new_name is not None and (not new_name
                                     or len(new_name) > 200):
            return {"ok": False, "error":
                    "the new name was empty or too long; nothing "
                    "was changed"}
        if new_company is not None and (not new_company
                                        or len(new_company) > 200):
            return {"ok": False, "error":
                    "the new company was empty or too long; "
                    "nothing was changed"}
        if new_email is not None and (
                len(new_email) > 200
                or new_email.count("@") != 1
                or not new_email.split("@")[0]
                or "." not in new_email.split("@")[1]
                or any(c.isspace() for c in new_email)):
            return {"ok": False, "error":
                    "that email did not read as an email "
                    "address; nothing was changed"}
        changes = []
        if new_name is not None \
                and norm(new_name) != norm(person["name"]):
            clash = next((x for x in self.data["people"]
                          if x["id"] != person_id and (
                              norm(x["name"]) == norm(new_name) or
                              norm(new_name) in
                              [norm(a) for a in x["aliases"]])),
                         None)
            if clash is not None:
                return {"ok": False, "error":
                        f"{clash['name']} ({clash['id']}) already "
                        f"uses that name, so this looks like one "
                        f"person split in two; merge instead: "
                        f"merge --from {person_id} --into "
                        f"{clash['id']}. Nothing was changed"}
            changes.append("name")
        if new_company is not None and norm(new_company) != \
                norm(person.get("company") or ""):
            changes.append("company")
        if new_email is not None and new_email != \
                (person.get("email") or "").lower():
            clash = next((x for x in self.data["people"]
                          if x["id"] != person_id
                          and (x.get("email") or "").lower()
                          == new_email), None)
            if clash is not None:
                return {"ok": False, "error":
                        f"{clash['name']} ({clash['id']}) already "
                        f"uses that email, so this looks like one "
                        f"person split in two; merge instead: "
                        f"merge --from {person_id} --into "
                        f"{clash['id']}. Nothing was changed"}
            changes.append("email")
        if not changes:
            return {"ok": False, "error":
                    f"{person['name']} already says that; "
                    f"nothing was changed"}
        old_name = person["name"]
        old_company = person.get("company")
        old_email = person.get("email")
        self._snapshot(f"rename {old_name}", today)
        src = f"owner:rename:{today.isoformat()}"
        deals = [d for d in self.data["deals"]
                 if d["person_id"] == person_id]
        if "name" in changes:
            person["name"] = new_name
            person["aliases"] = [
                a for a in person["aliases"]
                if norm(a) != norm(new_name)]
            if norm(old_name) not in \
                    [norm(a) for a in person["aliases"]]:
                person["aliases"].append(old_name)
        if "company" in changes:
            person["company"] = new_company
            for deal in deals:
                # Deals carrying the old company were the typo;
                # a deal at a different company is history and
                # keeps its own company.
                if norm(deal.get("company") or "") == \
                        norm(old_company or ""):
                    deal["company"] = new_company
                    deal.setdefault("facts", []).append(
                        {"field": "company", "value": new_company,
                         "source_msg_id": src,
                         "on": today.isoformat()})
                    deal["last_touched"] = today.isoformat()
        if "email" in changes:
            person["email"] = new_email
            for deal in deals:
                deal.setdefault("facts", []).append(
                    {"field": "email", "value": new_email,
                     "source_msg_id": src,
                     "on": today.isoformat()})
                deal["last_touched"] = today.isoformat()
        person["last_touched"] = today.isoformat()
        self.save()
        bits = []
        if "name" in changes:
            bits.append(f"{old_name} is now {new_name} (old name "
                        f"stays as an alias)")
        if "company" in changes:
            bits.append(f"company {old_company or 'not set'} "
                        f"is now {new_company}")
        if "email" in changes:
            bits.append(f"email {old_email or 'not set'} is "
                        f"now {new_email}")
        return {"ok": True, "person_id": person_id,
                "person": person["name"], "was": old_name,
                "company": person.get("company"),
                "email": person.get("email"),
                "changed": changes,
                "note": "; ".join(bits) + "; search, digest, "
                        "draft, and export now use the corrected "
                        "facts, and one undo brings the old ones "
                        "back"}

    def merge(self, from_id, into_id, today=None):
        """Owner says two contacts are one person. Every deal
        moves across whole, never collapsed into another deal,
        so no amount or due date is silently dropped. The
        dropped name stays as an alias, questions follow, a
        conflicting email or company keeps the surviving
        contact's value and is named in the note. One undo
        reverses the whole merge."""
        return self._locked(lambda: self._merge_people(
            from_id, into_id, today))

    def _merge_people(self, from_id, into_id, today):
        today = parse_date(today) if today else owner_today()
        if from_id == into_id:
            return {"ok": False, "error":
                    "those are the same contact id, so there is "
                    "nothing to merge; nothing was changed"}
        drop, err = self._person_or_error(from_id)
        if err:
            return err
        keep, err = self._person_or_error(into_id)
        if err:
            return err
        self._snapshot(
            f"merge {drop['name']} into {keep['name']}", today)
        moved = [d for d in self.data["deals"]
                 if d["person_id"] == from_id]
        # A duplicate contact usually carries a duplicate copy of
        # the same deal. Moving both whole without a word left
        # the pipeline counting that money twice after the very
        # merge meant to clean the book (Loyalty $5,400 twice,
        # $10,800 open, conflicts empty). Never collapse: two
        # real retainers can share title and amount. Name each
        # possible pair so the owner decides with eyes open.
        duplicate_deals = []
        for deal in moved:
            if not _real_title(deal.get("title")) \
                    or deal.get("amount") is None:
                continue
            for kept in self.data["deals"]:
                if kept["person_id"] != into_id \
                        or kept["id"] == deal["id"] \
                        or not _real_title(kept.get("title")) \
                        or norm(kept["title"]) != \
                        norm(deal["title"]) \
                        or kept.get("amount") is None \
                        or float(kept["amount"]) != \
                        float(deal["amount"]) \
                        or (kept.get("currency") or "USD") != \
                        (deal.get("currency") or "USD"):
                    continue
                duplicate_deals.append({
                    "kept_deal_id": kept["id"],
                    "moved_deal_id": deal["id"],
                    "title": _real_title(deal["title"]),
                    "amount": deal["amount"],
                    "currency": deal.get("currency") or "USD"})
                break
        for deal in moved:
            deal["person_id"] = into_id
        questions = 0
        for q in self.data["questions"]:
            touched_q = False
            if q.get("person_id") == from_id:
                q["person_id"] = into_id
                touched_q = True
            if q.get("merge_candidate_id") == from_id:
                q["merge_candidate_id"] = into_id
                touched_q = True
            if from_id in (q.get("candidate_ids") or []):
                touched_q = True
                before = list(q["candidate_ids"])
                q["candidate_ids"] = list(dict.fromkeys(
                    into_id if ref == from_id else ref
                    for ref in q["candidate_ids"]))
                if len(before) > 1 and q["candidate_ids"] == [into_id]:
                    # The merge itself answered the which-person
                    # question. Rewriting only the id left the
                    # morning list asking the owner to choose
                    # between the survivor and itself (Sam Lee
                    # (p005), or Sam Ortiz (p005)?), with the held
                    # update stuck behind an impossible choice.
                    q["question"] = (
                        f"{drop['name']} merged into {keep['name']}, "
                        f"so this held update is about "
                        f"{keep['name']} ({into_id}) now. Confirm it "
                        f"to store it, or dismiss it; nothing is "
                        f"stored yet.")
                else:
                    q["question"] = q["question"].replace(
                        f"({from_id})", f"({into_id})")
            if touched_q:
                questions += 1
        for alias in [drop["name"]] + list(drop.get("aliases", [])):
            if norm(alias) != norm(keep["name"]) and \
                    norm(alias) not in [norm(a)
                                        for a in keep["aliases"]]:
                keep["aliases"].append(alias)
        keep["sources"] = list(dict.fromkeys(
            keep.get("sources", []) + drop.get("sources", [])))
        conflicts = []
        for field in ("email", "company"):
            if not keep.get(field) and drop.get(field):
                keep[field] = drop[field]
            elif keep.get(field) and drop.get(field) and \
                    norm(keep[field]) != norm(drop[field]):
                conflicts.append(
                    f"{field}: kept {keep[field]}, dropped "
                    f"{drop[field]}")
        touched = [x for x in (keep.get("last_touched"),
                               drop.get("last_touched")) if x]
        keep["last_touched"] = max(touched) if touched else \
            today.isoformat()
        self.data["people"].remove(drop)
        self.save()
        note = (f"{drop['name']} merged into {keep['name']}: "
                f"{_count(len(moved), 'deal')} and "
                f"{_count(questions, 'waiting question')} moved "
                f"across whole, the old name stays as an alias, "
                f"and undo splits them back")
        for dup in duplicate_deals:
            conflicts.append(
                f"possible duplicate deal: {dup['title']} "
                f"{_fmt_money(dup['amount'], dup['currency'])} "
                f"now sits on {keep['name']} twice "
                f"({dup['kept_deal_id']} and "
                f"{dup['moved_deal_id']}), so totals count it "
                f"twice until you decide; if it is one deal, "
                f"delete the copy with delete --deal-id "
                f"{dup['moved_deal_id']} --confirm "
                f"{dup['moved_deal_id']}, and if they are two "
                f"real deals, keep both")
        if conflicts:
            note += "; " + "; ".join(conflicts)
        return {"ok": True, "person_id": into_id,
                "person": keep["name"], "merged_from": from_id,
                "merged_name": drop["name"],
                "deals_moved": len(moved),
                "questions_moved": questions,
                "duplicate_deals": duplicate_deals,
                "conflicts": conflicts, "note": note}

    def answer(self, question=None, yes=False, dismiss=False,
               name=None, company=None, email=None, deal_id=None,
               deal_title=None, amount=None, due_date=None,
               close_date=None, champion=None,
               economic_buyer=None,
               stage=None, next_action=None, today=None,
               person_id=None, new_person=False, new_deal=False,
               all_deals=False, part_payment=False,
               payment_status=None, invoice_due_date=None):
        """Owner answers a waiting question in plain words, no
        hand-crafted apply JSON with a remembered source id.
        --yes confirms the held values exactly as the question
        named them; a corrected value (--amount, --name,
        --deal-id, ...) replaces the held one; --dismiss drops
        the question and stores nothing held behind it. The whole
        answer is one change: one undo reverses it, and a failed
        answer changes nothing."""
        return self._locked(lambda: self._answer(
            question, yes, dismiss, name, company, email, deal_id,
            deal_title, amount, due_date, stage, next_action, today,
            close_date, champion, economic_buyer,
            person_id, new_person, new_deal, all_deals,
            part_payment, payment_status, invoice_due_date))

    def _answer(self, question, yes, dismiss, name, company, email,
                deal_id, deal_title, amount, due_date, stage,
                next_action, today, close_date=None,
                champion=None, economic_buyer=None,
                person_id=None, new_person=False, new_deal=False,
                all_deals=False, part_payment=False,
                payment_status=None, invoice_due_date=None):
        today = parse_date(today) if today else owner_today()
        questions = self.data["questions"]
        if not questions:
            return {"ok": False, "error":
                    "no questions are waiting, so there is nothing "
                    "to answer; nothing was changed"}
        if question is None:
            if len(questions) > 1:
                return {"ok": False, "error":
                        f"{len(questions)} questions are waiting; "
                        f"say which one with --question <number> "
                        f"(the numbers are on the questions list). "
                        f"Nothing was changed"}
            question = 1
        try:
            number = int(question)
        except (TypeError, ValueError):
            number = 0
        if number < 1 or number > len(questions):
            return {"ok": False, "error":
                    f"there is no question {question}; "
                    f"{_count(len(questions), 'question')} "
                    f"{'is' if len(questions) == 1 else 'are'} "
                    f"waiting, numbered from 1. "
                    f"Nothing was changed"}
        q = questions[number - 1]
        if yes and amount is None and (
                {"amount_rate_quantity", "amount_commission_base",
                 "amount_range", "amount_historical_spend",
                 "amount_context_money",
                 "amount_rejected_quote",
                 "amount_non_deal_figure",
                 "amount_count_figure",
                 "amount_bounded_figure"}
                & set(q.get("fields") or [])):
            # Confirming the held figure is not confirming it as
            # the whole deal: a rate, commission base, or range
            # endpoint booked by plain yes understates or
            # inflates the pipeline by the hidden multiplier.
            return {"ok": False, "error":
                    "yes alone cannot book that figure as the "
                    "whole-deal amount, because it was held as a "
                    "rate, a commission base, one end of a "
                    "range, past spend, context money, a "
                    "refused price, a non-deal figure "
                    "(savings, discount, tax, penalty, loan, "
                    "credit limit, insurance, or grant), or "
                    "a count of people or things, or a "
                    "starting or list price. "
                    "Reply with the "
                    "whole-deal total "
                    "instead, or dismiss to leave the amount "
                    "unset. Nothing was changed. Still waiting: "
                    + q["question"]}
        overrides = {}
        for key, value in (("person", name), ("company", company),
                           ("email", email),
                           ("deal_title", deal_title),
                           ("champion", champion),
                           ("economic_buyer", economic_buyer),
                           ("next_action", next_action)):
            if value is not None:
                cleaned = _clean_str(value)
                if not cleaned or len(cleaned) > 500:
                    return {"ok": False, "error":
                            f"the {key.replace('_', ' ')} you gave "
                            f"was empty or too long; nothing was "
                            f"changed"}
                overrides[key] = cleaned
        if "email" in overrides:
            overrides["email"] = overrides["email"].lower()
            if not _email_shape_ok(overrides["email"]):
                return {"ok": False, "error":
                        "that email did not read as an email "
                        "address; nothing was changed. Still "
                        "waiting: " + q["question"]}
        if amount is not None:
            try:
                parsed = float(str(amount).replace(",", "")
                               .replace("$", "").strip())
            except (ValueError, TypeError):
                return {"ok": False, "error":
                        "that amount did not read as a number; "
                        "use digits only, like 4500. Nothing was "
                        "changed"}
            if parsed < 0 or parsed != parsed or \
                    parsed in (float("inf"), float("-inf")):
                return {"ok": False, "error":
                        "an amount cannot be negative; nothing "
                        "was changed"}
            if parsed > MAX_MONEY:
                return {"ok": False, "error":
                        "that amount is larger than any deal "
                        "this store can total, so it probably "
                        "has extra zeros; nothing was changed. "
                        "Still waiting: " + q["question"]}
            overrides["amount"] = int(parsed) \
                if parsed == int(parsed) else parsed
        if due_date is not None:
            try:
                overrides["due_date"] = \
                    parse_date(due_date).isoformat()
            except (ValueError, TypeError):
                return {"ok": False, "error":
                        "that due date did not read as a date; "
                        "use YYYY-MM-DD, like 2026-12-26. Nothing "
                        "was changed"}
        if close_date is not None:
            try:
                overrides["close_date"] = \
                    parse_date(close_date).isoformat()
            except (ValueError, TypeError):
                return {"ok": False, "error":
                        "that close date did not read as a date; "
                        "use YYYY-MM-DD, like 2027-01-15. Nothing "
                        "was changed"}
        if stage is not None:
            if stage not in STAGES:
                return {"ok": False, "error":
                        "that stage is not one of "
                        + ", ".join(STAGES)
                        + "; nothing was changed"}
            overrides["stage"] = stage
        if payment_status is not None:
            if payment_status not in PAYMENT_STATUSES:
                return {"ok": False, "error":
                        "that payment status is not one of "
                        + ", ".join(PAYMENT_STATUSES)
                        + "; nothing was changed"}
            overrides["payment_status"] = payment_status
        if invoice_due_date is not None:
            try:
                overrides["invoice_due_date"] = \
                    parse_date(invoice_due_date).isoformat()
            except (ValueError, TypeError):
                return {"ok": False, "error":
                        "that invoice due date did not read as "
                        "a date; use YYYY-MM-DD, like "
                        "2027-01-15. Nothing was changed"}
        if deal_id is not None:
            deal, err = self._deal_or_error(deal_id)
            if err:
                return err
            if q.get("person_id") and \
                    deal["person_id"] != q["person_id"]:
                return {"ok": False, "error":
                        "that deal belongs to a different "
                        "contact than this question is about; "
                        "nothing was changed"}
        if person_id and new_person:
            return {"ok": False, "error":
                    "--person-id says it is an existing contact "
                    "and --new-person says it is not; pick one. "
                    "Nothing was changed"}
        if person_id:
            _, err = self._person_or_error(person_id)
            if err:
                return err
        if new_deal and (yes or deal_id or new_person):
            return {"ok": False, "error":
                    "new deal opens a separate deal for the same "
                    "contact; it cannot combine with --yes, "
                    "--deal-id, or --new-person. Nothing was "
                    "changed"}
        if part_payment and (yes or dismiss or overrides
                             or person_id or new_person
                             or new_deal or all_deals):
            return {"ok": False, "error":
                    "part payment means the held payment is "
                    "recorded against the deal total and the "
                    "balance stays owed; it cannot combine "
                    "with --yes, --dismiss, or a corrected "
                    "value. Naming the deal with --deal-id "
                    "is allowed on a which-deal question. "
                    "Nothing was changed"}
        if dismiss and (yes or overrides or person_id
                        or new_person or deal_id or new_deal):
            return {"ok": False, "error":
                    "dismiss means store nothing held behind the "
                    "question, so it cannot combine with --yes "
                    "or a corrected value; nothing was changed"}
        # Atomic: any failure restores the pre-answer store, and
        # the snapshots inner steps take collapse to the first,
        # so one undo reverses the whole answer.
        backup = copy.deepcopy(self.data)
        undo_before = len(self.data.get("undo_stack") or [])
        result = self._answer_inner(
            q, number, yes, dismiss, overrides, today,
            person_id, new_person, deal_id, new_deal, all_deals,
            part_payment)
        if not result.get("ok"):
            self.data = backup
            if self.path:
                self.save()
            return result
        stack = self.data.get("undo_stack") or []
        if len(stack) > undo_before + 1:
            del stack[undo_before + 1:]
            self.save()
        result.setdefault("question_number", number)
        result.setdefault("questions_waiting",
                          len(self.data["questions"]))
        return result

    def _answer_inner(self, q, number, yes, dismiss, overrides,
                      today, person_id=None, new_person=False,
                      deal_id=None, new_deal=False,
                      all_deals=False, part_payment=False):
        fields = list(q.get("fields") or [])
        if dismiss:
            self._snapshot("dismiss question", today)
            self.data["questions"].remove(q)
            self.save()
            return {"ok": True, "dismissed": q["question"],
                    "note": "question dismissed and nothing held "
                            "behind it was stored; undo brings "
                            "the question back"}
        if part_payment:
            held = q.get("event") or q.get("held_values") or {}
            if deal_id and q.get("deal_id") \
                    and deal_id != q.get("deal_id"):
                return {"ok": False, "error":
                        "this question already names its deal, "
                        "so part payment cannot move it to a "
                        "different one; nothing was changed. "
                        "Still waiting: " + q["question"]}
            deal, err = self._deal_or_error(
                deal_id or q.get("deal_id"))
            if err:
                return err
            if held.get("payment_status") != "paid" \
                    or held.get("amount") is None \
                    or deal.get("stage") == "lost" \
                    or deal.get("payment_status") == "paid" \
                    or deal.get("amount") is None:
                return {"ok": False, "error":
                        "this question does not hold a part "
                        "payment against an unpaid deal, "
                        "so part payment cannot answer it; "
                        "nothing was changed. Still waiting: "
                        + q["question"]}
            if (held.get("currency")
                    and (held["currency"] or "USD")
                    != (deal.get("currency") or "USD")):
                return {"ok": False, "error":
                        "that payment is stated in "
                        f"{held['currency']} and this deal is "
                        f"in {deal.get('currency') or 'USD'}, "
                        "so recording it as a part payment "
                        "would invent a conversion and misstate "
                        "collected; nothing was changed. Reply "
                        "yes only if the price changed to the "
                        "held amount and that settles it, or "
                        "dismiss and forward the amount paid "
                        "in the deal currency. Still waiting: "
                        + q["question"]}
            paid_now = float(held["amount"])
            already = _amount_paid(deal)
            total = float(deal["amount"])
            if paid_now <= 0 or already + paid_now > total + 0.005:
                return {"ok": False, "error":
                        f"that payment is "
                        f"{_fmt_money(paid_now, deal.get('currency'))} "
                        f"and only "
                        f"{_fmt_money(total - already, deal.get('currency'))} "
                        "is still owed on this deal, so "
                        "recording it would overclaim "
                        "collected; nothing was changed. "
                        "Still waiting: " + q["question"]}
            self._snapshot("part payment", today)
            if deal.get("stage") != "won":
                # Owner-confirmed deposit on an open deal: the
                # payment is real, so the deal is won and the
                # balance stays owed, never settled at the
                # transfer amount.
                deal["stage"] = "won"
                if deal.get("payment_status") not in (
                        "invoiced", "paid"):
                    deal["payment_status"] = "invoiced"
            cumulative = min(already + paid_now, total)
            deal["amount_paid"] = (int(cumulative)
                                   if cumulative == int(cumulative)
                                   else cumulative)
            balance = total - cumulative
            deal.setdefault("facts", []).append(
                {"field": "amount_paid", "value": deal["amount_paid"],
                 "source_msg_id": q.get("source_msg_id"),
                 "on": today.isoformat(),
                 "evidence": held.get("evidence")
                 or held.get("source_text")})
            if balance <= 0.005:
                deal["payment_status"] = "paid"
                deal["invoice_due_date"] = None
                _clear_paid_chase(deal)
                note = (f"part payment recorded and the deal "
                        f"is now paid in full: "
                        f"{_fmt_money(cumulative, deal.get('currency'))} "
                        "collected, nothing outstanding; one "
                        "undo reverses the whole answer")
            else:
                if not deal.get("next_action") or \
                        (deal.get("next_action") or "").lower() \
                        .startswith("collect"):
                    deal["next_action"] = (
                        f"Collect {_fmt_money(balance, deal.get('currency'))} "
                        "balance")
                note = (f"part payment recorded: "
                        f"{_fmt_money(cumulative, deal.get('currency'))} "
                        f"of {_fmt_money(total, deal.get('currency'))} "
                        f"paid, {_fmt_money(balance, deal.get('currency'))} "
                        "still owed and on the chase list; "
                        "one undo reverses the whole answer")
            deal["last_touched"] = today.isoformat()
            self.data["questions"].remove(q)
            self.save()
            person = self.person(deal["person_id"])
            return {"ok": True, "person": person["name"],
                    "applied": ["amount_paid"], "note": note}
        if all_deals:
            if yes or overrides or person_id or new_person \
                    or deal_id or new_deal:
                return {"ok": False, "error":
                        "all deals means the held payment covers "
                        "every unpaid deal together; it cannot "
                        "combine with --yes, a corrected value, "
                        "or naming one deal. Nothing was changed"}
            held = q.get("event") or {}
            person = self.person(q["person_id"]) \
                if q.get("person_id") else None
            mine = [d for d in self.data["deals"]
                    if person and d["person_id"] == person["id"]]
            covers = _payment_covers_all(mine, held) \
                if "deal_title" in fields else None
            if not covers:
                return {"ok": False, "error":
                        "this question does not hold a payment "
                        "that exactly covers every unpaid deal "
                        "together, so all deals cannot answer "
                        "it; nothing was changed. Still "
                        "waiting: " + q["question"]}
            for deal in covers:
                ev = dict(held)
                ev["amount"] = deal["amount"]
                ev["source_msg_id"] = q["source_msg_id"]
                ev.pop("uncertain_fields", None)
                ev.pop("confidence", None)
                ev["owner_confirmed"] = True
                ev["correction"] = True
                result = self._apply_event(
                    ev, today, owner_channel=True,
                    forced_person_id=person["id"],
                    forced_deal_id=deal["id"])
                if not result.get("ok") or result.get("queued"):
                    return {"ok": False, "error":
                            "that answer still does not settle "
                            "it, so nothing new was stored. "
                            "Still waiting: " + q["question"]}
            if q in self.data["questions"]:
                self.data["questions"].remove(q)
            self.save()
            return {"ok": True, "person": person["name"],
                    "applied": ["payment_status"],
                    "note": f"payment stored across all "
                            f"{len(covers)} unpaid deals for "
                            f"{person['name']}, each at its own "
                            "amount, sourced to the original "
                            "message; one undo reverses the "
                            "whole answer"}
        if (deal_id or overrides.get("deal_title")) \
                and "deal_title" in fields \
                and "amount" not in overrides:
            # Naming one deal for a payment bigger than that deal
            # silently inflated it to the transfer total. The
            # owner may mean exactly that (a raised total paid
            # in full), but then they confirm the new amount
            # explicitly; the question never named it.
            held = q.get("event") or {}
            chosen, err = (self._deal_or_error(deal_id)
                           if deal_id else (None, None))
            if not deal_id and overrides.get("deal_title"):
                mine = [d for d in self.data["deals"]
                        if d["person_id"] == q.get("person_id")
                        and norm(d.get("title"))
                        == norm(overrides["deal_title"])]
                chosen = mine[0] if len(mine) == 1 else None
            if chosen is not None \
                    and held.get("payment_status") == "paid" \
                    and held.get("amount") is not None \
                    and chosen.get("amount") is not None \
                    and chosen.get("payment_status") != "paid" \
                    and float(held["amount"]) < float(
                        chosen["amount"]) - _amount_paid(chosen) \
                    - 0.005:
                # Mirror of the bigger-payment guard below:
                # naming one deal for a smaller payment silently
                # settled it at the transfer amount and the rest
                # owed vanished. The single-deal path asks
                # part-or-settle; the which-deal answer must too.
                cur = held.get("currency") or "USD"
                owed = float(chosen["amount"]) \
                    - _amount_paid(chosen)
                return {"ok": False, "error":
                        f"that payment is "
                        f"{_fmt_money(held['amount'], cur)} and "
                        f"{_deal_label(chosen)} still has "
                        f"{_fmt_money(owed, chosen.get('currency'))} "
                        "owed, so storing it on that one deal "
                        "would settle the deal at the payment "
                        "amount and the rest owed would vanish. "
                        "If it is a part payment, answer with "
                        "--deal-id and --part-payment and the "
                        "balance stays owed. If the price really "
                        "dropped and this settles it in full, "
                        "answer with --deal-id and --amount "
                        "naming the settled total; otherwise "
                        "--dismiss. Nothing was changed. Still "
                        "waiting: " + q["question"]}
            if not err and chosen is not None \
                    and held.get("payment_status") == "paid" \
                    and held.get("amount") is not None \
                    and chosen.get("amount") is not None \
                    and float(held["amount"]) \
                    > float(chosen["amount"]) + 0.005:
                cur = held.get("currency") or "USD"
                person = self.person(q["person_id"]) \
                    if q.get("person_id") else None
                mine = [d for d in self.data["deals"]
                        if person
                        and d["person_id"] == person["id"]]
                both = (" Reply both, or answer --all-deals, "
                        "if it covers every unpaid deal "
                        "together." if _payment_covers_all(
                            mine, held) else "")
                return {"ok": False, "error":
                        f"that payment is "
                        f"{_fmt_money(held['amount'], cur)} and "
                        f"{_deal_label(chosen)} is smaller, so "
                        "storing it on that one deal would "
                        "raise the deal to the payment total "
                        "and leave the rest outstanding." + both
                        + " If the deal total really rose and "
                        "was paid in full, answer with "
                        "--deal-id and --amount naming the new "
                        "total; otherwise --dismiss. Nothing "
                        "was changed"}
        if new_deal:
            held_stage = (q.get("held_values") or {}).get("stage")
            if held_stage == "lost":
                return {"ok": False, "error":
                        f"this held update marks the existing deal "
                        f"lost, so it is a reversal of that "
                        f"deal, not a renewal: opening it as a new "
                        f"deal would keep the old record and its "
                        f"money in the totals beside a phantom "
                        f"{held_stage} deal. Answer --yes to apply "
                        f"it to the same deal, or --dismiss to "
                        f"store nothing. Nothing was changed"}
            if "paid_amount_increase" in fields:
                # Upsell on a paid deal: new deal opens only the
                # unpaid difference, never the new total, so the
                # collected money on the paid record stays true
                # and the add-on is owed, not collected.
                deal, err = self._deal_or_error(q.get("deal_id"))
                if err:
                    return err
                held = q.get("held_values") or {}
                delta = float(held["amount"]) - float(
                    deal["amount"])
                if delta <= 0:
                    return {"ok": False, "error":
                            "the held amount no longer exceeds "
                            "the paid amount, so there is no "
                            "add-on difference to open; answer "
                            "--yes or --dismiss. Nothing was "
                            "changed"}
                merged = {"amount": delta, "stage": "won",
                          "payment_status": "uninvoiced",
                          "deal_title": (
                              (deal.get("title") or "Deal")
                              + " add-on")}
                merged.update(overrides)
                person = self.person(q["person_id"]) \
                    if q.get("person_id") else None
                result = self._answer_held(
                    q, person, merged, yes, today,
                    q.get("person_id"), new_person, deal_id,
                    force_q_deal=False, forced_new_deal=True)
                if result.get("ok"):
                    result["note"] = (
                        "add-on opened as its own won deal for "
                        "the unpaid difference, not invoiced yet; "
                        "the paid record and its collected money "
                        "stay whole, and one undo reverses the "
                        "whole answer")
                return result
            if "payment_backward" in fields:
                # Next cycle: open the held invoice as its own
                # won deal; the paid cycle and its collected
                # money stay whole.
                deal, err = self._deal_or_error(q.get("deal_id"))
                if err:
                    return err
                if deal.get("payment_status") != "paid":
                    return {"ok": False, "error":
                            "the existing deal is no longer "
                            "paid, so there is no next cycle to "
                            "open beside it; answer --yes or "
                            "--dismiss. Nothing was changed"}
                merged = dict(q.get("held_values") or {})
                merged.setdefault("stage", "won")
                if merged.get("amount") is None:
                    merged["amount"] = deal.get("amount")
                merged.setdefault("deal_title",
                                  deal.get("title"))
                merged.update(overrides)
                person = self.person(q["person_id"]) \
                    if q.get("person_id") else None
                result = self._answer_held(
                    q, person, merged, yes, today,
                    q.get("person_id"), new_person, deal_id,
                    force_q_deal=False, forced_new_deal=True)
                if result.get("ok"):
                    # Legacy questions applied the chase to the
                    # paid deal before asking; it belongs to
                    # the new cycle now, not both.
                    if deal.get("next_action") and \
                            deal["next_action"] == \
                            merged.get("next_action"):
                        deal["next_action"] = None
                        deal["due_date"] = None
                        self.save()
                    result["note"] = (
                        "next cycle opened as its own won deal, "
                        "so the paid record and its collected "
                        "money stay whole and the new amount is "
                        "owed, not collected; one undo reverses "
                        "the whole answer")
                return result
            if "deal_title" in fields:
                # Which-deal payment question: the owner says the
                # transfer is a separate deal, not both invoices.
                # Open it whole; the unpaid deals stay owed.
                person = self.person(q["person_id"]) \
                    if q.get("person_id") else None
                held = q.get("event") or {}
                if not held.get("deal_title") \
                        and not overrides.get("deal_title"):
                    return {"ok": False, "error":
                            "that payment names no deal title, "
                            "so a new deal cannot answer it "
                            "without inventing one; reply both, "
                            "name one deal, or answer --new-deal "
                            "with --deal-title. Nothing was "
                            "changed. Still waiting: "
                            + q["question"]}
                result = self._answer_held(
                    q, person, overrides, yes, today,
                    q.get("person_id"), new_person, deal_id,
                    force_q_deal=False, forced_new_deal=True)
                if result.get("ok"):
                    result["note"] = (
                        "new deal opened separately at the "
                        "payment total, so the unpaid deals "
                        "stay owed and counted once; one undo "
                        "reverses the whole answer")
                return result
            if "stage_reopen_terminal" not in fields:
                return {"ok": False, "error":
                        "this question does not ask reopen or "
                        "new deal, so a new deal cannot answer "
                        "it; nothing was changed"}
            person = self.person(q["person_id"]) \
                if q.get("person_id") else None
            result = self._answer_held(
                q, person, overrides, yes, today,
                q.get("person_id"), new_person, deal_id,
                force_q_deal=False, forced_new_deal=True)
            if result.get("ok"):
                result["note"] = (
                    "new deal opened separately, so the closed "
                    "record stays whole and the renewal counts "
                    "as its own pipeline; one undo reverses "
                    "the whole answer")
            return result
        if "deal_same" in fields:
            # Same deal (--yes, or naming that deal): the update
            # lands on the existing deal and the new contact is
            # kept as a contact at the company, so the buyer is
            # not lost and the pipeline is not doubled. Separate
            # deal (--new-person): the held update opens its own
            # deal through the ordinary path.
            if new_person and not yes and not deal_id:
                # Separate deal: the question's deal must not be
                # forced onto the new contact by _answer_held,
                # and must stay on the question so undo restores
                # an answerable question.
                return self._answer_held(
                    q, None, overrides, yes, today, person_id,
                    new_person, deal_id, force_q_deal=False)
            if not yes and deal_id != q.get("deal_id"):
                return {"ok": False, "error":
                        "this question asks whether this is the "
                        "same deal or a separate one; answer "
                        "--yes for the same deal, --new-person "
                        "for a separate deal, or --dismiss to "
                        "store nothing. Nothing was changed"}
            deal, err = self._deal_or_error(q.get("deal_id"))
            if err:
                return err
            owner = self.person(deal["person_id"])
            held = dict(q.get("event") or {})
            held.update(overrides)
            contact = {"source_msg_id": q["source_msg_id"],
                       "person": held["person"]}
            for key in ("company", "email"):
                if held.get(key):
                    contact[key] = held[key]
            kept = self._apply_event(contact, today,
                                     owner_channel=True)
            if not kept.get("ok"):
                return kept
            held["person"] = owner["name"]
            held["source_msg_id"] = q["source_msg_id"]
            held.pop("uncertain_fields", None)
            held.pop("confidence", None)
            held["owner_confirmed"] = True
            held["correction"] = True
            result = self._apply_event(
                held, today, owner_channel=True,
                forced_person_id=owner["id"],
                forced_deal_id=deal["id"])
            if not result.get("ok") or result.get("queued"):
                return {"ok": False, "error":
                        "that answer still does not settle it, "
                        "so nothing new was stored. Still "
                        "waiting: " + q["question"]}
            if q in self.data["questions"]:
                self.data["questions"].remove(q)
            self.save()
            return {"ok": True, "person": owner["name"],
                    "applied": result.get("applied", []),
                    "note": f"same deal confirmed: the update "
                            f"landed on {owner['name']}'s deal, "
                            f"the new contact is kept, the "
                            f"pipeline is counted once, and one "
                            f"undo reverses the whole answer"}
        if "person_split" in fields:
            if not yes:
                return {"ok": False, "error":
                        "this question asks whether two contacts "
                        "are the same person; answer --yes to "
                        "merge them, or --dismiss if they are "
                        "different people. Nothing was changed"}
            keep_id, drop_id = q.get("person_id"), \
                q.get("merge_candidate_id")
            result = self._merge_people(drop_id, keep_id, today)
            if not result.get("ok"):
                return result
            self.data["questions"] = [
                x for x in self.data["questions"]
                if not (x.get("person_id") == keep_id and (
                    "person_split" in (x.get("fields") or [])
                    or "person_full_name" in (x.get("fields")
                                              or [])))]
            self.save()
            result["note"] = ("same person confirmed: "
                              + result["note"])
            return result
        if "person_full_name" in fields:
            if "person" not in overrides:
                return {"ok": False, "error":
                        "this question asks for the full name; "
                        "answer with --name '<full name>', or "
                        "--dismiss to stop asking. Nothing was "
                        "changed"}
            person, err = self._person_or_error(q.get("person_id"))
            if err:
                return err
            new_name = overrides.pop("person")
            clash = next((x for x in self.data["people"]
                          if x["id"] != person["id"] and (
                              norm(x["name"]) == norm(new_name)
                              or norm(new_name) in
                              [norm(a) for a in x["aliases"]])),
                         None)
            if clash is not None:
                result = self._merge_people(
                    person["id"], clash["id"], today)
                if not result.get("ok"):
                    return result
                person = clash
            else:
                result = self._rename(person["id"], new_name, today)
                if not result.get("ok"):
                    return result
            others = [f for f in fields
                      if f != "person_full_name"]
            if not others:
                self.data["questions"] = [
                    x for x in self.data["questions"]
                    if x is not q and not (
                        x.get("person_id") == person["id"]
                        and "person_full_name" in
                        (x.get("fields") or []))]
                self.save()
                result["note"] = ("full name stored: "
                                  + result["note"])
                return result
            # Folded question: name answered, the rest still
            # needs its own yes or corrected value.
            q["fields"] = others
            q["person_id"] = person["id"]
            if not yes and not overrides:
                q["question"] = (
                    f"I am still not sure about "
                    f"{_field_phrases(others)} for "
                    f"{person['name']}, so that part is not "
                    f"stored yet. Can you confirm?")
                self.save()
                result["note"] = (
                    f"full name stored for {person['name']}; "
                    f"one part is still waiting: "
                    + q["question"])
                return result
            held = self._answer_held(q, person, overrides, yes,
                                     today, person_id, new_person,
                                     deal_id)
            if not held.get("ok"):
                return held
            held["note"] = (f"full name stored for "
                            f"{person['name']}; " + held["note"])
            return held
        if not yes and not overrides and not person_id \
                and not new_person and not deal_id:
            return {"ok": False, "error":
                    "say --yes to confirm the values exactly as "
                    "the question named them, give a corrected "
                    "value (--amount, --name, --company, "
                    "--deal-id, --due-date, --close-date, --stage, "
                    "--next-action), or --dismiss to store "
                    "nothing. Nothing was changed"}
        person = self.person(q["person_id"]) \
            if q.get("person_id") else None
        if yes and not person_id and not new_person \
                and q.get("person_id") and not fields and q.get("event"):
            # "Is this Maya at Acme, now at Beta, or a different
            # Maya? Reply same person" -- --yes is that reply when
            # the question named exactly one candidate.
            person_id = q["person_id"]
        return self._answer_held(q, person, overrides, yes, today,
                                 person_id, new_person, deal_id)

    def _answer_held(self, q, person, overrides, yes, today,
                     person_id=None, new_person=False, deal_id=None,
                     force_q_deal=True, forced_new_deal=False):
        """Store what was held behind the question, with the
        owner's corrections over it, through the same apply path
        a confirmed re-apply used, so every guard still runs."""
        if q.get("event"):
            ev = dict(q["event"])
        elif q.get("held_values") or q.get("deal_id") or person:
            ev = dict(q.get("held_values") or {})
            if person:
                ev.setdefault("person", person["name"])
            # The question's own deal is forced by id below, not
            # by title: untitled deals share one placeholder title.
        else:
            return {"ok": False, "error":
                    "nothing is held behind this question to "
                    "confirm; --dismiss clears it. Nothing was "
                    "changed"}
        if not yes and not overrides and not person_id \
                and not new_person and not deal_id \
                and not forced_new_deal:
            return {"ok": False, "error":
                    "say --yes or give a corrected value; "
                    "nothing was changed"}
        ev.update(overrides)
        if not ev.get("person"):
            return {"ok": False, "error":
                    "this question does not say who it is about; "
                    "answer with --name '<full name>'. Nothing "
                    "was changed"}
        # A yes must not break cash already recorded: the held
        # amount below the part payment, or a currency switch
        # re-denominating it, refuses here in plain words and
        # the question stays waiting, instead of landing and
        # capping collected or inventing a conversion.
        target_id = deal_id or (q.get("deal_id")
                                if force_q_deal else None)
        if target_id and not forced_new_deal:
            target = next((d for d in self.data["deals"]
                           if d["id"] == target_id), None)
            if target is not None:
                paid_rec = float(target.get("amount_paid") or 0.0)
                cur0 = target.get("currency") or "USD"
                if paid_rec > 0 and ev.get("currency") \
                        and ev["currency"] != cur0:
                    return {"ok": False, "error":
                            f"{_fmt_money(paid_rec, cur0)} is "
                            f"already recorded as paid on this "
                            f"deal, so switching it to "
                            f"{ev['currency']} would restate "
                            f"that cash in another currency and "
                            f"invent a conversion; nothing was "
                            f"changed. Dismiss this question and "
                            f"forward the update in {cur0}, or "
                            f"undo the part payment first if it "
                            f"was recorded by mistake. Still "
                            f"waiting: " + q["question"]}
                paid_full_t = target.get("payment_status") == "paid" \
                    and target.get("amount") is not None \
                    and paid_rec >= float(target["amount"]) - 0.005
                if paid_rec > 0 and not paid_full_t \
                        and ev.get("amount") is not None \
                        and float(ev["amount"]) < paid_rec - 0.005:
                    return {"ok": False, "error":
                            f"{_fmt_money(paid_rec, cur0)} is "
                            f"already recorded as paid on this "
                            f"deal, so storing the held total "
                            f"{_fmt_money(ev['amount'], cur0)} "
                            f"would hide "
                            f"{_fmt_money(paid_rec - float(ev['amount']), cur0)} "
                            f"the customer overpaid; nothing was "
                            f"changed. That difference is a refund "
                            f"or credit owed back, not a total "
                            f"change: dismiss this question, or "
                            f"undo the part payment first if it "
                            f"was recorded by mistake. Still "
                            f"waiting: " + q["question"]}
        ev["source_msg_id"] = q["source_msg_id"]
        ev.pop("uncertain_fields", None)
        ev.pop("confidence", None)
        ev["owner_confirmed"] = True
        ev["correction"] = True
        result = self._apply_event(
            ev, today, owner_channel=True,
            forced_person_id=person_id, new_person=new_person,
            forced_deal_id=deal_id or
            (q.get("deal_id") if force_q_deal else None),
            forced_new_deal=forced_new_deal)
        if not result.get("ok"):
            still = result.get("queued_question") or q["question"]
            return {"ok": False, "error":
                    "that answer still does not settle it, so "
                    "nothing new was stored. Still waiting: "
                    + still}
        if result.get("queued"):
            return {"ok": False, "error":
                    "that answer still leaves part unstored, "
                    "so nothing was changed. Still waiting: "
                    + (result.get("queued_question")
                       or q["question"])}
        if q in self.data["questions"]:
            self.data["questions"].remove(q)
            self.save()
        who = ev["person"]
        return {"ok": True, "person": who,
                "applied": result.get("applied", []),
                "note": f"answered for {who}: the held update "
                        f"is stored now, sourced to the original "
                        f"message, and one undo reverses the "
                        f"whole answer"}

    def timeline(self, query, today=None):

        """Per-person history: every sourced fact across their
        deals, grouped by message, oldest first. Facts recorded
        before dates were kept say so instead of inventing one."""
        results = self.search(query, today)
        if not results:
            return {"ok": False, "error":
                    f"no contact matches '{query}'; try part of a "
                    f"name, a company, or a deal word. Nothing "
                    f"was changed"}
        exact = [r for r in results if r["matched_on"] == ["name"]
                 or norm(r["person"]) == norm(query)]
        chosen = exact[0] if len(exact) == 1 else \
            results[0] if len(results) == 1 else None
        if chosen is None:
            return {"ok": False, "ambiguous": True,
                    "candidates": [{"person": r["person"],
                                    "company": r["company"],
                                    "person_id": r["person_id"]}
                                   for r in results[:10]],
                    "candidate_count": len(results),
                    "error": f"{len(results)} contacts match; say "
                             "which one: " + ", ".join(
                                 r["person"] + (
                                     f" ({r['company']})"
                                     if r["company"] else "")
                                 for r in results[:10])
                             + (f", and {len(results) - 10} more; "
                                "add a company or more of the name "
                                "to narrow it"
                                if len(results) > 10 else "")}
        person = self.person(chosen["person_id"])
        deals = [d for d in self.data["deals"]
                 if d["person_id"] == person["id"]]
        entries = []
        for deal in deals:
            groups = {}
            for fact in deal.get("facts", []):
                key = (fact.get("on"), fact["source_msg_id"])
                groups.setdefault(key, []).append(fact)
            for (on, src), facts in groups.items():
                entries.append({
                    "on": on, "source_msg_id": src,
                    "deal_id": deal["id"], "title": deal["title"],
                    "evidence": next((f["evidence"] for f in facts
                                      if f.get("evidence") and f["field"]
                                      not in IDENTITY_FIELDS),
                                     next((f["evidence"] for f in facts
                                           if f.get("evidence")), None)),
                    "facts": [{"field": f["field"],
                               "value": f.get("value")}
                              for f in facts]})
        # Stable sort by date only: within one day, facts keep the
        # order they were recorded. Sorting by source id put an
        # owner correction before the message it corrected.
        entries.sort(key=lambda e: (e["on"] is not None,
                                    e["on"] or ""))
        return {"ok": True, "person": person["name"],
                "person_id": person["id"],
                "company": person.get("company"),
                "aliases": person.get("aliases", []),
                "deals": [self._deal_row(d, parse_date(today) if today else owner_today()) for d in deals],
                "questions": [q for q in self.data["questions"]
                              if q.get("person_id") == person["id"]],
                "entries": entries}

    def timeline_markdown(self, query, today=None):
        esc = _esc_md
        r = self.timeline(query, today)
        if not r.get("ok"):
            return r["error"] + "\n"
        labels = {"person": "contact", "company": "company",
                  "email": "email", "alias": "also known as",
                  "deal_title": "deal", "stage": "stage",
                  "amount": "amount", "currency": "currency",
                  "next_action": "next action",
                  "next_action_mention": "next action mentioned",
                  "next_action_done": "done",
                  "due_date": "due", "close_date": "closes",
                  "payment_status": "payment",
                  "invoice_due_date": "invoice due",
                  "lost_reason": "lost because",
                  "snoozed_until": "snoozed until",
                  "snooze_cleared": "woke from snooze",
                  "champion": "champion",
                  "economic_buyer": "economic buyer",
                  "imported_sources": "imported sources",
                  "last_touched": "last touched",
                  "amount_paid": "amount paid"}
        lines = [f"# {esc(r['person'])}"
                 + (f" ({esc(r['company'])})" if r["company"] else ""),
                 ""]
        for deal in r["deals"]:
            amt = _fmt_money(deal["amount"], deal["currency"])
            title = _real_title(deal["title"])
            lines.append(
                (f"- **{esc(title)}** · " if title else "- ")
                + f"{deal['stage'].title()} · {amt}"
                + self._next_bits(deal)
                + (f" · closes {_fmt_date(deal['close_date'])}"
                   if deal.get("close_date") else "")
                + (f" · snoozed until {_fmt_date(deal['snoozed_until'])}"
                   if deal.get("snoozed_until") else "")
                + self._risk_bits(deal)
                + (f" · in {deal['stage']} since "
                   f"{_fmt_date(deal['stage_since'])}"
                   if deal.get("stage_since") else "")
                + (f" · lost because: {esc(deal['lost_reason'])}"
                   if deal["stage"] == "lost"
                   and deal.get("lost_reason") else "")
                + f" · {deal['deal_id']}")
        lines.append("")
        if not r["entries"]:
            lines.append("No sourced facts on record yet.")
        for e in r["entries"]:
            when = (_fmt_date(e["on"]) if e["on"]
                    else "date not recorded")
            # One entry reads as one human line: a field that moved
            # inside the message chains with an arrow instead of
            # repeating its label, and facts that only repeat the
            # header or the deal title drop out.
            order, grouped = [], {}
            for f in e["facts"]:
                if f["field"] not in grouped:
                    order.append(f["field"])
                    grouped[f["field"]] = []
                grouped[f["field"]].append(f["value"])
            bits = []
            for field in order:
                if field == "currency" and "amount" in grouped:
                    continue
                label = labels.get(field, field)
                shown = []
                for value in grouped[field]:
                    if field == "stage" and isinstance(value, str):
                        value = value.title()
                    if field in ("due_date", "close_date",
                                 "invoice_due_date",
                                 "snoozed_until", "last_touched") \
                            and isinstance(value, str):
                        value = _fmt_date(value)
                    if field == "amount" and isinstance(
                            value, (int, float)):
                        cur = next((d["currency"] for d in r["deals"]
                                    if d["deal_id"] == e["deal_id"]),
                                   "USD")
                        value = _fmt_money(value, cur)
                    if isinstance(value, str) and \
                            norm(value) in ("none", "null"):
                        value = None  # legacy placeholder fact
                    if value is not None and str(value) not in shown:
                        shown.append(str(value))
                if field == "person" and shown == [r["person"]]:
                    continue
                if field == "company" and shown == [r["company"]]:
                    continue
                if field == "deal_title" and shown == [e["title"]]:
                    continue
                if not shown and field in ("next_action",
                                          "next_action_mention",
                                          "due_date", "close_date",
                                          "champion",
                                          "economic_buyer"):
                    bits.append("next action cleared"
                                if "next_action" in field
                                else label + " cleared")
                else:
                    bits.append(f"{label} " + " \u2192 ".join(
                        esc(v) for v in shown) if shown else label)
            title = _real_title(e["title"])
            lines.append(f"- {when} · "
                         + (f"{esc(title)}: " if title else "")
                         + ", ".join(bits)
                         + (f" — \u201c{esc(e['evidence'])}\u201d"
                            if e.get("evidence") else "")
                         + f" (from {esc(e['source_msg_id'])})")
        if r["questions"]:
            lines.extend(["", "Questions waiting:"])
            lines.extend(f"{i}. {esc(q['question'])}"
                         for i, q in enumerate(r["questions"], 1))
        return "\n".join(lines) + "\n"

    def delete(self, person_id=None, deal_id=None):
        return self._locked(lambda: self._delete(person_id, deal_id))

    def _delete(self, person_id=None, deal_id=None):
        roles_cleared = 0
        if deal_id:
            if not any(d["id"] == deal_id for d in self.data["deals"]):
                return {"ok": False, "error": f"no deal with id {deal_id} in this store; nothing was deleted"}
            self._snapshot(f"delete deal {deal_id}")
            self.data["deals"] = [d for d in self.data["deals"]
                                  if d["id"] != deal_id]
        elif person_id:
            gone = next((p for p in self.data["people"]
                         if p["id"] == person_id), None)
            if gone is None:
                return {"ok": False, "error": f"no person with id {person_id} in this store; nothing was deleted"}
            self._snapshot(f"delete person {person_id}")
            self.data["people"] = [p for p in self.data["people"]
                                   if p["id"] != person_id]
            self.data["deals"] = [d for d in self.data["deals"]
                                  if d["person_id"] != person_id]
            # A deleted contact must not keep steering a surviving
            # deal: champion/economic_buyer are name strings, so a
            # role naming the deleted person (or an alias) would
            # otherwise live on in search, digest, roster, and the
            # draft packet, and hide the deal from no_champion.
            # Clear the current role and record an owner fact so
            # the old sourced fact reads superseded, not current.
            # Sourced evidence quotes stay: they are history.
            gone_names = {norm(gone.get("name"))} | {
                norm(a) for a in gone.get("aliases", [])}
            gone_names.discard("")
            today = owner_today().isoformat()
            for d in self.data["deals"]:
                for role in ROLE_FIELDS:
                    if norm(d.get(role)) in gone_names:
                        d[role] = None
                        roles_cleared += 1
                        d.setdefault("facts", []).append(
                            {"field": role, "value": None,
                             "source_msg_id":
                                 f"owner:delete:{today}",
                             "on": today})
        else:
            return {"ok": False, "error": "say what to delete: --person-id or --deal-id"}
        # No orphan questions: a waiting question that points at a
        # deleted deal or person (directly, or as the merge
        # candidate) can never be answered truthfully, and asking
        # it in every digest is a lie by persistence. Sweep any
        # question whose referenced id no longer exists.
        people_ids = {p["id"] for p in self.data["people"]}
        deal_ids = {d["id"] for d in self.data["deals"]}
        before_q = len(self.data["questions"])
        # Any referenced id gone (structured or named in the
        # wording, legacy questions included) drops the question:
        # answering it by elimination would guess the held update
        # onto whoever remains. questions_removed reports it, and
        # the owner can re-forward.
        self.data["questions"] = [
            q for q in self.data["questions"]
            if all((ref in people_ids if ref.startswith("p")
                    else ref in deal_ids)
                   for ref in self._question_ref_ids(q))]
        removed = before_q - len(self.data["questions"])
        self.save()
        return {"ok": True, "deleted": deal_id or person_id,
                "questions_removed": removed,
                "roles_cleared": roles_cleared}

    # --- views ----------------------------------------------------------
    def person(self, pid):
        return self._index_people()["by_id"][pid]

    def _people_by_id(self):
        return self._index_people()["by_id"]

    def _deals_by_person(self):
        grouped = {}
        for d in self.data["deals"]:
            grouped.setdefault(d["person_id"], []).append(d)
        return grouped

    def coverage(self, today=None):
        """Pipeline coverage against the owner's own target, the
        number a pro checks before trusting a forecast: open
        pipeline in the target currency over what is still to win
        (target minus signed won). Weighted coverage uses stage
        odds. Other currencies never count toward it. No target
        set returns None; nothing is invented."""
        target = self.data.get("target")
        if not target:
            return None
        cur = target.get("currency", "USD")
        # A period target (this month/quarter/year) only counts
        # deals won inside its window; last year's win must not
        # flatter this quarter. Undated won deals are excluded and
        # named, never silently counted. No period: every signed
        # deal counts, as before.
        start = target.get("start")
        by = target.get("by")
        open_amt = weighted = won = collected = 0.0
        open_after = open_parked_after = won_after = 0.0
        open_sizes, won_undated = [], 0.0
        other_open, other_won = {}, {}
        for d in self.data["deals"]:
            if d.get("currency", "USD") != cur:
                # Never counted toward this target, but never denied
                # either: a seller whose pipeline sits in IDR must
                # not read "no open deals yet" under a USD target.
                bucket = (other_open if d["stage"] in OPEN_STAGES
                          else other_won if d["stage"] == "won"
                          else None)
                if bucket is not None:
                    oc = d.get("currency", "USD")
                    bucket[oc] = bucket.get(oc, 0.0) + (d["amount"] or 0.0)
                continue
            amt = d["amount"] or 0.0
            if d["stage"] in OPEN_STAGES:
                # A deal whose expected close sits after the target
                # date cannot cover this target, however large it
                # is; counting it flatters the forecast a pro
                # stakes the month on. Undated closes still count:
                # unknown is not after.
                if by and d.get("close_date") and d["close_date"] > by:
                    open_after += amt
                    continue
                # A deal the owner parked past the target date is
                # just as unable to cover it: digest says nothing
                # needs you while coverage counted it 2.25x.
                # Parked until on/before the date still counts;
                # it resurfaces in time to chase.
                if by and d.get("snoozed_until") \
                        and d["snoozed_until"] > by:
                    open_parked_after += amt
                    continue
                open_amt += amt
                weighted += amt * STAGE_PROBABILITY[d["stage"]]
                if amt > 0:
                    open_sizes.append(amt)
            elif d["stage"] == "won":
                since = d.get("stage_since")
                if start and not since:
                    won_undated += amt
                    continue
                if start and since < start:
                    continue
                # A win dated after the target end belongs to the
                # next period; counting it read a December target
                # reached on a January signature. The known close
                # date binds the same way: a deal marked won today
                # but closing next June flattered December
                # attainment while an open deal closing after the
                # target date was already excluded above.
                if by and ((since and since > by)
                           or (d.get("close_date")
                               and d["close_date"] > by)):
                    won_after += amt
                    continue
                won += amt
                collected += _amount_paid(d)
        remaining = max(target["amount"] - won, 0.0)
        today_d = parse_date(today) if today else owner_today()
        days_left = ((parse_date(by) - today_d).days if by else None)
        # The gap a pro acts on: how much more open pipeline makes
        # the usual 3x cover, sized in deals at the owner's own
        # average open deal. No open deals, no invented average.
        gap_3x = max(3 * remaining - open_amt, 0.0)
        avg_open = (sum(open_sizes) / len(open_sizes)
                    if open_sizes else None)
        return {"target": target["amount"], "currency": cur,
                "by": by, "set_on": target.get("set_on"),
                "period": target.get("period"), "start": start,
                "won": won, "collected": collected,
                "won_undated_excluded": won_undated,
                "other_currency_open": other_open,
                "other_currency_won": other_won,
                "open_after_target_excluded": open_after,
                "open_parked_after_target_excluded":
                    open_parked_after,
                "won_after_target_excluded": won_after,
                "remaining": remaining,
                "open_pipeline": open_amt,
                "weighted_pipeline": weighted,
                "coverage": (round(open_amt / remaining, 2)
                             if remaining else None),
                "weighted_coverage": (round(weighted / remaining, 2)
                                      if remaining else None),
                "attainment_pct": round(
                    won * 100 / target["amount"], 1),
                "days_left": days_left,
                "gap_to_3x": gap_3x,
                "avg_open_deal": avg_open,
                "deals_needed_for_3x": (
                    math.ceil(gap_3x / avg_open)
                    if gap_3x and avg_open else
                    (0 if not gap_3x else None)),
                "weekly_pace_needed": (
                    remaining * 7 / days_left
                    if remaining and days_left and days_left > 0
                    else None)}

    def _coverage_line(self, today=None):
        c = self.coverage(today)
        if not c:
            return None
        cur = c["currency"]
        # A period target read after its window ends is not
        # "this month" any more: on 15 Jan a December target
        # still paced the owner against "this month by 31 Dec".
        # Name the actual window once it is no longer current.
        period_label = ""
        if c.get("period"):
            if c["days_left"] is not None and c["days_left"] < 0 \
                    and c.get("start"):
                start_d = parse_date(c["start"])
                if c["period"] == "month":
                    period_label = (f" for {start_d:%b %Y}")
                elif c["period"] == "quarter":
                    period_label = (f" for Q{(start_d.month - 1) // 3 + 1}"
                                    f" {start_d.year}")
                else:
                    period_label = f" for {start_d.year}"
            else:
                period_label = f" this {c['period']}"
        head = (f"Target: {_fmt_money(c['target'], cur)}"
                + period_label
                + (f" by {_fmt_date(c['by'])}" if c["by"] else "")
                + f". Won {_fmt_money(c['won'], cur)} "
                  f"({c['attainment_pct']:g}%, collected "
                  f"{_fmt_money(c['collected'], cur)}).")
        if not c["remaining"]:
            line = head + " Target reached on signed deals"
            if c.get("won_after_target_excluded"):
                line += (f". {_fmt_money(c['won_after_target_excluded'], cur)}"
                         " won after the target date is not"
                         " counted toward this target")
            return line + "."
        line = head + f" Still to win: {_fmt_money(c['remaining'], cur)}"
        if c["weekly_pace_needed"]:
            # Pace is an average, so whole units: cents read as
            # false precision on an "about" figure.
            line += (f". Pace: win about "
                     f"{_fmt_money(round(c['weekly_pace_needed']), cur)} "
                     f"a week from here")
        # Cover is the retain decision: pace alone hid a thin
        # pipeline. The math existed only in JSON; say it where
        # the owner reads (digest, review, target note).
        if c["coverage"] is not None:
            line += (f". Open pipeline "
                     f"{_fmt_money(c['open_pipeline'], cur)} covers "
                     f"{c['coverage']:g}x what is still to win "
                     f"(likely {_fmt_money(c['weighted_pipeline'], cur)}, "
                     f"{c['weighted_coverage']:g}x by stage odds)")
            if c["gap_to_3x"]:
                line += (f". For the usual 3x cover, add about "
                         f"{_fmt_money(c['gap_to_3x'], cur)} of open "
                         f"pipeline")
                if c["deals_needed_for_3x"]:
                    line += (f", roughly {c['deals_needed_for_3x']} "
                             f"more deals at your "
                             f"{_fmt_money(c['avg_open_deal'], cur)} "
                             f"average")
            else:
                line += ". That is at or above the usual 3x cover"
        if c.get("open_after_target_excluded"):
            line += (f". {_fmt_money(c['open_after_target_excluded'], cur)}"
                     " of open pipeline is expected to close after"
                     " the target date, so it is not counted as cover")
        if c.get("open_parked_after_target_excluded"):
            line += (f". {_fmt_money(c['open_parked_after_target_excluded'], cur)}"
                     " of open pipeline is parked past the target"
                     " date, so it is not counted as cover")
        if c.get("won_after_target_excluded"):
            line += (f". {_fmt_money(c['won_after_target_excluded'], cur)}"
                     " won after the target date is not counted"
                     " toward this target")
        for oc, amt in sorted(c.get("other_currency_open",
                                    {}).items()):
            if amt:
                line += (f". {_fmt_money(amt, oc)} of open pipeline "
                         f"is in {oc}, so it is not counted as "
                         f"cover for a {cur} target")
        for oc, amt in sorted(c.get("other_currency_won",
                                    {}).items()):
            if amt:
                line += (f". {_fmt_money(amt, oc)} won in {oc} is "
                         f"not counted toward this {cur} target")
        if c["won_undated_excluded"]:
            line += (f". {_fmt_money(c['won_undated_excluded'], cur)}"
                     f" of won deals has no win date, so it is not "
                     f"counted in this period")
        if c["days_left"] is not None and c["days_left"] < 0:
            line += (f". The target date passed "
                     f"{-c['days_left']}d ago; set a new one or "
                     f"clear it")
        return line + "."

    def set_target(self, amount=None, currency=None, by=None,
                   period=None, clear=False, today=None):
        """Owner sets or clears the sales target coverage is read
        against. One undo reverses. Bare call just reports."""
        return self._locked(lambda: self._set_target(
            amount, currency, by, period, clear, today))

    def _set_target(self, amount, currency, by, period, clear, today):
        today_d = parse_date(today) if today else owner_today()
        if clear:
            if not self.data.get("target"):
                return {"ok": False, "error":
                        "no target is set, so there is nothing to "
                        "clear; nothing was changed"}
            self._snapshot("clear sales target", today_d)
            self.data["target"] = None
            self.save()
            return {"ok": True, "target": None,
                    "note": "Target cleared. Coverage lines stop "
                            "until you set a new one."}
        if amount is None:
            c = self.coverage(today_d)
            if not c:
                return {"ok": True, "target": None,
                        "note": "No target set. Set one with "
                                "target --amount 50000 "
                                "--period quarter (or --by "
                                "2027-01-31) and the digest will "
                                "show whether the open pipeline "
                                "covers what is still to win."}
            return {"ok": True, "coverage": c,
                    "note": self._coverage_line(today_d)}
        if isinstance(amount, bool) or not isinstance(
                amount, (int, float)) or not math.isfinite(amount) \
                or amount <= 0:
            return {"ok": False, "error":
                    "the target amount must be a number above "
                    "zero, like 50000; nothing was changed"}
        if amount > MAX_MONEY:
            return {"ok": False, "error":
                    "that target is larger than any pipeline "
                    "this store can total, so it probably has "
                    "extra zeros; nothing was changed"}
        cur = (currency or "USD").strip().upper()
        if not re.fullmatch(r"[A-Z]{3}", cur):
            return {"ok": False, "error":
                    "the target currency must be a three-letter "
                    "code like USD or IDR; nothing was changed"}
        period = (period or "").strip().lower() or None
        if period not in (None, "month", "quarter", "year"):
            return {"ok": False, "error":
                    "the target period must be month, quarter, or "
                    "year; nothing was changed"}
        by_iso = None
        start_iso = None
        if period:
            # "50000 this quarter" is the whole input: the window
            # is the current period, end date derived, win dates
            # inside it count. An explicit --by that disagrees
            # with the period end is refused below: storing both
            # read "this month by 02 Feb" and understated the
            # weekly pace 5.7x (bark 2026-12-24).
            m = today_d.month
            if period == "month":
                start_d = today_d.replace(day=1)
                end_d = (date(m // 12 + today_d.year, m % 12 + 1, 1)
                         - timedelta(days=1))
            elif period == "quarter":
                qm = 3 * ((m - 1) // 3) + 1
                start_d = date(today_d.year, qm, 1)
                end_d = (date(today_d.year + (qm + 2) // 12,
                              (qm + 2) % 12 + 1, 1)
                         - timedelta(days=1))
            else:
                start_d = date(today_d.year, 1, 1)
                end_d = date(today_d.year, 12, 31)
            start_iso, by_iso = start_d.isoformat(), end_d.isoformat()
        if by:
            try:
                given_by = parse_date(by).isoformat()
            except (ValueError, TypeError):
                return {"ok": False, "error":
                        "the target date did not read as a date; "
                        "use YYYY-MM-DD, like 2027-01-31. Nothing "
                        "was changed"}
            if period and given_by != by_iso:
                return {"ok": False, "error":
                        f"this {period} ends {by_iso}, but the "
                        f"date given is {given_by}; a target "
                        "cannot be both. Drop the period for a "
                        "custom date, or drop the date for this "
                        f"{period}. Nothing was changed"}
            by_iso = given_by
        self._snapshot("set sales target", today_d)
        self.data["target"] = {"amount": float(amount),
                               "currency": cur, "by": by_iso,
                               "period": period, "start": start_iso,
                               "set_on": today_d.isoformat()}
        self.save()
        return {"ok": True, "coverage": self.coverage(today_d),
                "note": self._coverage_line(today_d)}

    def totals(self, today=None):
        """Per-currency totals. The top-level open_pipeline/won/lost
        fields are only numbers when every deal shares one
        currency; with several currencies they are null and
        mixed_currencies is true, because adding rupiah to dollars
        produces a meaningless pipeline a reader would trust."""
        by_currency, open_deals = {}, 0
        for d in self.data["deals"]:
            amt = d["amount"] or 0.0
            bucket = by_currency.setdefault(
                d.get("currency", "USD"),
                {"open_pipeline": 0.0, "weighted_pipeline": 0.0,
                 "won": 0.0, "lost": 0.0, "collected": 0.0,
                 "outstanding": 0.0, "invoiced_outstanding": 0.0,
                 "uninvoiced_won": 0.0, "by_stage": {}})
            stage_bucket = bucket["by_stage"].setdefault(
                d["stage"], {"deals": 0, "amount": 0.0,
                             "weighted": 0.0})
            stage_bucket["deals"] += 1
            stage_bucket["amount"] += amt
            stage_bucket["weighted"] += amt * STAGE_PROBABILITY[d["stage"]]
            if d["stage"] in OPEN_STAGES:
                bucket["open_pipeline"] += amt
                bucket["weighted_pipeline"] += (
                    amt * STAGE_PROBABILITY[d["stage"]])
                open_deals += 1
            elif d["stage"] == "won":
                bucket["won"] += amt
                # Signed is not collected: split won money by where
                # it actually sits.
                bucket["collected"] += _amount_paid(d)
                owed = _outstanding_amount(d)
                bucket["outstanding"] += owed
                if owed:
                    if d.get("payment_status") == "invoiced":
                        bucket["invoiced_outstanding"] += owed
                    else:
                        bucket["uninvoiced_won"] += owed
            else:
                bucket["lost"] += amt
        if len(by_currency) <= 1:
            cur = next(iter(by_currency), "USD")
            bucket = by_currency.get(
                cur, {"open_pipeline": 0.0, "weighted_pipeline": 0.0,
                      "won": 0.0, "lost": 0.0, "collected": 0.0,
                      "outstanding": 0.0, "invoiced_outstanding": 0.0,
                      "uninvoiced_won": 0.0, "by_stage": {}})
            return {"open_pipeline": bucket["open_pipeline"],
                    "weighted_pipeline": bucket["weighted_pipeline"],
                    "by_stage": bucket["by_stage"],
                    "won": bucket["won"], "lost": bucket["lost"],
                    "collected": bucket["collected"],
                    "outstanding": bucket["outstanding"],
                    "invoiced_outstanding":
                        bucket["invoiced_outstanding"],
                    "uninvoiced_won": bucket["uninvoiced_won"],
                    "open_deals": open_deals, "currency": cur,
                    "mixed_currencies": False,
                    "coverage": self.coverage(today),
                    "by_currency": by_currency}
        return {"open_pipeline": None, "weighted_pipeline": None,
                "by_stage": {}, "won": None, "lost": None,
                "collected": None, "outstanding": None,
                "invoiced_outstanding": None, "uninvoiced_won": None,
                "open_deals": open_deals, "currency": None,
                "mixed_currencies": True,
                "coverage": self.coverage(today),
                "by_currency": by_currency}

    def totals_markdown(self, today=None):
        if not self.data["deals"]:
            line = self._coverage_line(today)
            return ("No deals yet. Forward a customer chat with a "
                    "promise in it, and the totals will start here.\n"
                    + (line + "\n" if line else ""))
        t = self.totals(today)
        if len(t["by_currency"]) > 1:
            lines = [f"Open ({cur}): "
                     f"{_fmt_money(b['open_pipeline'], cur)}. "
                     f"Won: {_fmt_money(b['won'], cur)} "
                     f"(collected {_fmt_money(b['collected'], cur)}, "
                     f"outstanding {_fmt_money(b['outstanding'], cur)}). "
                     f"Lost: {_fmt_money(b['lost'], cur)}."
                     for cur, b in sorted(t["by_currency"].items())]
            lines.extend(
                f"Weighted ({cur}): "
                f"{_fmt_money(b['weighted_pipeline'], cur)}."
                for cur, b in sorted(t["by_currency"].items()))
            lines.append(f"Open deals: {t['open_deals']}. "
                         + _stage_odds_note())
            cov = self._coverage_line(today)
            if cov:
                lines.append(cov)
            return "\n".join(lines) + "\n"
        cur = next(iter(t["by_currency"]), "USD")
        sym = "$" if cur == "USD" else cur + " "
        return (f"Open: {_fmt_money(t['open_pipeline'], cur)} across "
                f"{t['open_deals']} deal"
                + ("" if t['open_deals'] == 1 else "s")
                + f". Won: {_fmt_money(t['won'], cur)} (collected "
                f"{_fmt_money(t['collected'], cur)}, outstanding "
                f"{_fmt_money(t['outstanding'], cur)}). "
                f"Lost: {_fmt_money(t['lost'], cur)}.\n"
                f"Likely value: "
                f"{_fmt_money(t['weighted_pipeline'], cur)} of "
                f"{_fmt_money(t['open_pipeline'], cur)} open, by stage odds.\n"
                + ((self._coverage_line(today) + "\n")
                   if self._coverage_line(today) else ""))

    @staticmethod
    def _amount_order(rows):
        """Amount tiebreak for ranked rows, as a key fragment.

        Amounts only compare inside one currency: IDR 9,000,000 is
        not bigger than $6,000, and ranking it first by raw number
        sends the owner to the smaller debt. A mixed-currency list
        drops the amount tiebreak and falls back to the oldest
        recorded deal, so lateness and dates still rank and money
        never pretends to convert itself."""
        mixed = len({r.get("currency", "USD") for r in rows}) > 1
        if mixed:
            return lambda r: (0,)
        return lambda r: (-(r["amount"] or 0),)

    def queue(self, today):
        """Ranked follow-ups: overdue first (most days, then amount),
        then due today, then upcoming by date. Lost deals excluded.
        A won deal with a dated next action (kickoff, onboarding,
        invoice) stays: winning must not make the promise vanish."""
        today = parse_date(today)
        people = self._people_by_id()
        rows = []
        for d in self.data["deals"]:
            invoice_due = d.get("invoice_due_date") \
                if d.get("payment_status") == "invoiced" else None
            if d["stage"] == "lost" or not (d["due_date"] or invoice_due):
                continue
            if d.get("snoozed_until") and \
                    parse_date(d["snoozed_until"]) > today:
                continue
            if d["stage"] == "won" and not d.get("next_action") \
                    and d.get("payment_status") == "paid":
                continue
            # One row per deal, ranked by its earliest dated
            # obligation: an overdue invoice must not hide behind a
            # future kickoff (or the reverse). The other obligation
            # rides on the row as also_*, never a second row, so
            # digest/export still partition deals once.
            obligations = self._obligations(d)
            if not obligations:
                continue
            primary_due, primary_action, obligation = obligations[0]
            also = obligations[1] if len(obligations) > 1 else None
            due = parse_date(primary_due)
            rows.append({"deal_id": d["id"], "person": people[d["person_id"]]["name"],
                         "company": d.get("company") or people[d["person_id"]].get("company"),
                         "title": d["title"], "stage": d["stage"], "amount": d["amount"],
                         "currency": d.get("currency", "USD"),
                         "next_action": primary_action,
                         "obligation": obligation,
                         "also_next_action": also[1] if also else None,
                         "also_due_date": also[0] if also else None,
                         "due_date": primary_due,
                         "close_date": d.get("close_date"),
               "payment_status": d.get("payment_status"),
               "amount_paid": _amount_paid(d) or None,
               "outstanding_amount": _outstanding_amount(d),
               "invoice_due_date": d.get("invoice_due_date"),
                         "payment_status": d.get("payment_status"),
                         "invoice_due_date": d.get("invoice_due_date"),
                         "lost_reason": d.get("lost_reason"),
                         "snoozed_until": d.get("snoozed_until"),
                         "waiting_on_them": obligation == "next_action"
                         and _waiting_on_them(d.get("next_action")),
                         "weighted_amount": (
                             (d["amount"] or 0.0)
                             * STAGE_PROBABILITY[d["stage"]]
                             if d["amount"] is not None else None),
                         "days_overdue": (today - due).days,
                         **self._age_fields(d, today)})
        # Overdue: most days late first, amount breaks ties. Upcoming:
        # soonest promise first, amount only breaks same-date ties, so
        # a big deal due next week never jumps a promise due tomorrow.
        # Owner-owed promises rank before waiting-on-them rows inside
        # each due bucket, matching digest Start here: their lateness
        # is a chase, never the owner's miss at the top of the queue.
        amt = self._amount_order(rows)
        rows.sort(key=lambda r: (0 if r["days_overdue"] > 0 else 1 if r["days_overdue"] == 0 else 2,
                                 1 if r.get("waiting_on_them") else 0,
                                 -r["days_overdue"] if r["days_overdue"] > 0 else 0,
                                 r["due_date"] if r["days_overdue"] < 0 else "",
                                 *amt(r), r["deal_id"]))
        return rows

    def unscheduled(self, today=None):
        """Open deals with no due date: visible, never silently dropped.
        A snoozed deal is parked on purpose, so with a date given it
        leaves this list until it resurfaces."""
        people = self._people_by_id()
        today = parse_date(today) if today else None
        rows = [{"deal_id": d["id"], "person": people[d["person_id"]]["name"],
                 "company": people[d["person_id"]].get("company"),
                 "title": d["title"], "stage": d["stage"], "amount": d["amount"],
                 "currency": d.get("currency", "USD"),
                 "next_action": d["next_action"], "due_date": None,
                 "close_date": d.get("close_date"),
               "payment_status": d.get("payment_status"),
               "invoice_due_date": d.get("invoice_due_date"),
                         "payment_status": d.get("payment_status"),
                         "invoice_due_date": d.get("invoice_due_date"),
                 "lost_reason": d.get("lost_reason"),
                 "waiting_on_them": _waiting_on_them(
                     d.get("next_action")),
                 "snoozed_until": d.get("snoozed_until"),
                 **self._age_fields(d, today)}
                for d in self.data["deals"]
                if d["stage"] not in TERMINAL and not d["due_date"]
                and not (today and d.get("snoozed_until")
                         and parse_date(d["snoozed_until"]) > today)]
        # Ranked, never store order: an imported pipeline's queue led
        # with its smallest arbitrary deals while slipped close dates
        # sat invisible below the fold. Earliest close first (slipped
        # before closing-soon before no close date), amount breaks
        # same-date ties inside one currency only.
        amt = self._amount_order(rows)
        rows.sort(key=lambda r: (r["close_date"] or "9999-12-31",
                                 *amt(r), r["deal_id"]))
        return rows


    @staticmethod
    def _stage_since(d):
        """When the deal entered its current stage. Stored on every
        stage change; legacy deals derive it from the last dated
        stage fact, never from last touch, which would hide age."""
        if d.get("stage_since"):
            return d["stage_since"]
        dated = [f["on"] for f in d.get("facts", [])
                 if f.get("field") == "stage" and f.get("on")]
        return max(dated) if dated else None

    def _age_fields(self, d, today):
        cache = getattr(self, "_age_cache", None)
        key = (d["id"], today.isoformat() if today else None) \
            if cache is not None else None
        if key is not None and key in cache:
            return dict(cache[key])
        since = self._stage_since(d)
        days = (today - parse_date(since)).days \
            if today is not None and since else None
        limit = STAGE_AGE_LIMIT.get(d["stage"])
        fields = {"champion": d.get("champion"),
                "economic_buyer": d.get("economic_buyer"),
                "stage_since": since,
                "days_in_stage": days,
                "stuck_in_stage": bool(
                    days is not None and limit is not None
                    and days >= limit)}
        if key is not None:
            cache[key] = dict(fields)
        return fields

    @staticmethod
    def _risk_bits(r):
        """Row-level flags, so a stuck or single-threaded deal
        carries its warning wherever it is listed, not only in
        its own section."""
        bits = ""
        if r.get("stuck_in_stage"):
            bits += f" · no stage move in {r['days_in_stage']} days"
        if r["stage"] == "negotiation" \
                and not r.get("economic_buyer"):
            bits += " · no signer named yet"
        elif r.get("economic_buyer"):
            bits += f" · {_esc_md(r['economic_buyer'])} signs"
        if r.get("champion"):
            bits += f" · {_esc_md(r['champion'])} is pushing it inside"
        return bits

    @staticmethod
    def _obligations(d):
        """Dated obligations earliest first: (due, action, kind).
        One source for queue/search/timeline so an overdue invoice
        chase can never hide behind a future kickoff on one surface
        while leading another."""
        # Bark 2026-12-24 12:18: a won invoiced deal corrected
        # to $0 still queued "chase payment $0, 2d overdue"
        # beside totals showing $0 outstanding. The digest money
        # lens already skipped nothing-owed deals; the queue
        # obligation source did not. A known amount fully
        # covered is no money chase on any surface; an
        # amount-not-set win still is, the owner must set it.
        nothing_owed = d.get("amount") is not None and \
            _outstanding_amount(d) == 0
        obs = []
        if d.get("due_date") and not (
                d.get("payment_status") == "paid"
                and _is_payment_chase(d.get("next_action"))):
            obs.append((d["due_date"], d.get("next_action") or (
                "send invoice" if d["stage"] == "won"
                and not nothing_owed
                and d.get("payment_status") not in ("paid", "invoiced")
                else None), "next_action"))
        if d.get("payment_status") == "invoiced" \
                and d.get("invoice_due_date") and not nothing_owed:
            obs.append((d["invoice_due_date"], "chase payment",
                        "invoice"))
        obs.sort(key=lambda o: o[0])
        if not obs and d["stage"] == "won" and not nothing_owed \
                and d.get("payment_status") not in ("paid", "invoiced"):
            obs.append((None, "send invoice", "invoice"))
        if len(obs) == 1 and d["stage"] == "won" \
                and not nothing_owed \
                and d.get("payment_status") not in ("paid", "invoiced") \
                and obs[0][1] != "send invoice":
            obs.append((None, "send invoice", "invoice"))
        return obs

    @staticmethod
    def _next_bits(deal):
        """Human next-action bits leading with the earliest dated
        obligation; the other rides as also, never hidden."""
        esc = _esc_md
        if deal.get("obligation") == "invoice" \
                and deal.get("earliest_next_action") \
                and deal.get("earliest_due_date"):
            bits = (f" · next: {esc(deal['earliest_next_action'])}"
                    f" · invoice due "
                    f"{_fmt_date(deal['earliest_due_date'])}")
            if deal.get("also_next_action"):
                bits += f" · also {esc(deal['also_next_action'])}"
                if deal.get("also_due_date"):
                    bits += f" due {_fmt_date(deal['also_due_date'])}"
            return bits
        if deal.get("earliest_next_action") == "send invoice" \
                and not deal.get("next_action"):
            return " · next: send invoice · no due date"
        bits = (f" · next: {esc(deal['next_action'])}"
                if deal.get("next_action") else "")
        bits += (f" · due {_fmt_date(deal['due_date'])}"
                 if deal.get("due_date") else " · no due date")
        if deal.get("also_next_action") == "chase payment" \
                and deal.get("also_due_date"):
            bits += (f" · also chase payment, invoice due "
                     f"{_fmt_date(deal['also_due_date'])}")
        elif deal.get("also_next_action") == "send invoice":
            bits += " · also send invoice"
        return bits

    def _deal_row(self, d, today=None):
        cache = getattr(self, "_row_cache", None)
        key = (d["id"], today.isoformat() if today else None) \
            if cache is not None else None
        if key is not None and key in cache:
            return dict(cache[key])
        person = self.person(d["person_id"])
        row = {"deal_id": d["id"], "person": person["name"],
               "person_id": person["id"],
               "company": d.get("company") or person.get("company"),
               "title": d["title"], "stage": d["stage"],
               "amount": d["amount"], "currency": d.get("currency", "USD"),
               "next_action": d["next_action"], "due_date": d["due_date"],
               "close_date": d.get("close_date"),
               "payment_status": d.get("payment_status"),
               "amount_paid": _amount_paid(d) or None,
               "outstanding_amount": _outstanding_amount(d),
               "invoice_due_date": d.get("invoice_due_date"),
               "lost_reason": d.get("lost_reason"),
               "snoozed_until": d.get("snoozed_until"),
               "waiting_on_them": _waiting_on_them(d.get("next_action")),
               "weighted_amount": (
                   (d["amount"] or 0.0) * STAGE_PROBABILITY[d["stage"]]
                   if d["amount"] is not None else None),
               "last_touched": d.get("last_touched"),
               **self._age_fields(d, today)}
        obs = self._obligations(d)
        # days_overdue tracks the earliest dated obligation, the
        # same date queue ranks by: computing it from due_date alone
        # read -1 (kickoff tomorrow) beside an invoice 2d overdue,
        # and dropped the field entirely for an invoice-only deal.
        if today is not None and obs and obs[0][0]:
            row["days_overdue"] = (today - parse_date(obs[0][0])).days
        if today is not None and d.get("close_date"):
            row["days_to_close"] = (parse_date(d["close_date"])
                                    - today).days
        if today is not None:
            lt = d.get("last_touched")
            row["days_since_touch"] = (today - parse_date(lt)).days if lt else None
        row["obligation"] = obs[0][2] if obs else None
        row["earliest_next_action"] = obs[0][1] if obs else None
        row["earliest_due_date"] = obs[0][0] if obs else None
        row["also_next_action"] = obs[1][1] if len(obs) > 1 else None
        row["also_due_date"] = obs[1][0] if len(obs) > 1 else None
        if key is not None:
            # Copy in and out: digest sections annotate their row
            # (imported_on, invoice_days_overdue) and that must not
            # leak into another section's row for the same deal.
            cache[key] = dict(row)
        return row

    def digest(self, today, stale_days=14):
        # One row build per deal per digest: the sections below
        # each scan the whole book, and rebuilding the same row
        # five times made a 5,000-deal morning digest wait on
        # repeated work. Cache lives only for this call, so no
        # mutation between digests can read a stale row.
        if getattr(self, "_row_cache", None) is not None:
            return self._digest(today, stale_days)
        self._row_cache, self._age_cache = {}, {}
        try:
            return self._digest(today, stale_days)
        finally:
            self._row_cache = self._age_cache = None

    def _digest(self, today, stale_days=14):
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
        # Invoice-primary rows are covered by the invoice lens
        # below; counting them as overdue-on-you would bill the
        # customer's late payment to the owner.
        dated_rows = [r for r in rows
                      if r.get("obligation") != "invoice"]
        # Bark 2026-12-24: an invoice-primary row carries the
        # owner's own dated promise as also_* (kickoff due today
        # behind an overdue invoice). Excluding the whole row
        # made the digest say "nothing due today" on the kickoff
        # day. Surface that second obligation as its own dated
        # row for section classification; the invoice chase keeps
        # its money lens, and needs-you counts distinct deals.
        for r in rows:
            if r.get("obligation") == "invoice" \
                    and r.get("also_due_date"):
                also = dict(r)
                also["next_action"] = r["also_next_action"]
                also["due_date"] = r["also_due_date"]
                also["obligation"] = "next_action"
                also["also_obligation"] = True
                also["also_next_action"] = None
                also["also_due_date"] = None
                also["days_overdue"] = (
                    today - parse_date(r["also_due_date"])).days
                also["waiting_on_them"] = _waiting_on_them(
                    r["also_next_action"])
                dated_rows.append(also)
        overdue_all = [r for r in dated_rows if r["days_overdue"] > 0]
        overdue = [r for r in overdue_all if not r["waiting_on_them"]]
        waiting_overdue = [r for r in overdue_all
                           if r["waiting_on_them"]]
        due_today = [r for r in dated_rows if r["days_overdue"] == 0]
        # Due within the next week: a deal due tomorrow must be visible
        # in the morning view, not hidden behind "nothing needs you".
        due_soon = [r for r in dated_rows if -7 <= r["days_overdue"] < 0]
        deals_by_id = {d["id"]: d for d in self.data["deals"]}
        for r in due_soon:
            deal = deals_by_id[r["deal_id"]]
            lt = deal.get("last_touched")
            r["days_since_touch"] = (today - parse_date(lt)).days \
                if lt else None
            r["imported_on"] = deal.get("imported_on")
        # Due-soon deals list under their date, not under stale: an
        # imported deal due tomorrow has no touch on record, and
        # calling the due-soon section clear while it sits in stale
        # reads as a lie in the morning digest.
        listed = {r["deal_id"] for r in
                  overdue + waiting_overdue + due_today + due_soon
                  + [r for r in rows
                     if r.get("obligation") == "invoice"]}
        snoozed = [self._deal_row(d, today) for d in self.data["deals"]
                   if d["stage"] != "lost" and d.get("snoozed_until")
                   and parse_date(d["snoozed_until"]) > today]
        snoozed.sort(key=lambda r: r["snoozed_until"])
        listed |= {r["deal_id"] for r in snoozed}
        # Recently lost means lost recently, not touched
        # recently: a January correction on a November loss
        # must not resurface it as this week's loss.
        recently_lost = [self._deal_row(d, today)
                         for d in self.data["deals"]
                         if d["stage"] == "lost"
                         and self._stage_since(d)
                         and 0 <= (today - parse_date(
                             self._stage_since(d))).days < 7]
        recently_lost.sort(key=lambda r: r["stage_since"],
                           reverse=True)
        stale, recently_imported = [], []
        for d in self.data["deals"]:
            if d["stage"] in TERMINAL or d["id"] in listed:
                continue
            row = self._deal_row(d, today)
            # An imported deal is not stale on arrival: its stale
            # clock runs from the import date until a real message
            # touches it, and the row says so instead of claiming
            # "never touched" and "14+ days" in one breath.
            imported_on = d.get("imported_on")
            row["imported_on"] = imported_on
            if row["days_since_touch"] is None and imported_on:
                age = (today - parse_date(imported_on)).days
                row["days_since_import"] = age
                if age < stale_days:
                    recently_imported.append(row)
                    continue
                stale.append(row)
            elif row["days_since_touch"] is None \
                    or row["days_since_touch"] >= stale_days:
                stale.append(row)
        stale_amt = self._amount_order(stale)
        stale.sort(key=lambda r: (*stale_amt(r), r["person"],
                                  r["deal_id"]))
        imported_amt = self._amount_order(recently_imported)
        recently_imported.sort(
            key=lambda r: (*imported_amt(r), r["person"],
                           r["deal_id"]))
        # Sections partition the open deals: each deal appears once,
        # under its date when it has one coming, else under stale or
        # unscheduled.
        shown = listed | {r["deal_id"] for r in stale} \
            | {r["deal_id"] for r in recently_imported}
        unscheduled = [r for r in self.unscheduled(today)
                       if r["deal_id"] not in shown]
        # Forecast lens, distinct from the promise lens above: an
        # open deal whose expected close date has passed is a
        # slipped forecast, and one closing inside 14 days is where
        # the weighted pipeline actually lands. Snoozed deals are
        # parked on purpose and stay out, like every other section.
        closing_soon, slipped_close = [], []
        for d in self.data["deals"]:
            if d["stage"] in TERMINAL or not d.get("close_date"):
                continue
            if d.get("snoozed_until") and \
                    parse_date(d["snoozed_until"]) > today:
                continue
            row = self._deal_row(d, today)
            if row["days_to_close"] < 0:
                slipped_close.append(row)
            elif row["days_to_close"] <= 14:
                closing_soon.append(row)
        closing_amt = self._amount_order(closing_soon)
        closing_soon.sort(key=lambda r: (r["close_date"],
                                         *closing_amt(r),
                                         r["deal_id"]))
        slipped_amt = self._amount_order(slipped_close)
        slipped_close.sort(key=lambda r: (r["days_to_close"],
                                          *slipped_amt(r),
                                          r["deal_id"]))
        # Money lens: won is signed, collected is paid. An overdue
        # invoice is the owner's chase; an invoice not yet due is
        # waiting on them; a signed deal never invoiced is the
        # owner's send. Snoozed deals stay parked.
        overdue_invoices, invoices_waiting, uninvoiced_won = [], [], []
        for d in self.data["deals"]:
            if d["stage"] == "lost" or d.get("payment_status") == "paid":
                continue
            # Bark 2026-12-23: a won $0 free pilot read "Start
            # here: send invoice ($0)", and a $0 invoiced deal
            # read "chase payment ($0), 3d late", beside totals
            # showing $0 outstanding. A known amount with
            # nothing outstanding is not a money chase; an
            # amount-not-set win still is, the owner must set it.
            if d.get("amount") is not None and \
                    _outstanding_amount(d) == 0:
                continue
            if d.get("snoozed_until") and \
                    parse_date(d["snoozed_until"]) > today:
                continue
            row = self._deal_row(d, today)
            if d.get("payment_status") == "invoiced":
                due = d.get("invoice_due_date")
                row["invoice_days_overdue"] = \
                    (today - parse_date(due)).days if due else None
                if due and parse_date(due) < today:
                    overdue_invoices.append(row)
                else:
                    invoices_waiting.append(row)
            elif d["stage"] == "won":
                uninvoiced_won.append(row)
        overdue_inv_amt = self._amount_order(overdue_invoices)
        overdue_invoices.sort(key=lambda r: (
            -r["invoice_days_overdue"], *overdue_inv_amt(r),
            r["deal_id"]))
        waiting_amt = self._amount_order(invoices_waiting)
        invoices_waiting.sort(key=lambda r: (
            r.get("invoice_due_date") or "9999", *waiting_amt(r),
            r["deal_id"]))
        uninvoiced_amt = self._amount_order(uninvoiced_won)
        uninvoiced_won.sort(
            key=lambda r: (*uninvoiced_amt(r), r["deal_id"]))
        # Age and threading lens: touched but not moving is stuck;
        # late stage with nobody named to sign or champion is
        # single-threaded. Snoozed stays parked, terminal excluded.
        stuck_in_stage, no_buyer, no_champion = [], [], []
        for d in self.data["deals"]:
            if d["stage"] in TERMINAL:
                continue
            if d.get("snoozed_until") and \
                    parse_date(d["snoozed_until"]) > today:
                continue
            row = self._deal_row(d, today)
            if row["stuck_in_stage"]:
                stuck_in_stage.append(row)
            if d["stage"] == "negotiation" \
                    and not d.get("economic_buyer"):
                no_buyer.append(row)
            if d["stage"] in ("proposal", "negotiation") \
                    and not d.get("champion"):
                no_champion.append(row)
        stuck_amt = self._amount_order(stuck_in_stage)
        stuck_in_stage.sort(key=lambda r: (*stuck_amt(r),
                                           -r["days_in_stage"],
                                           r["deal_id"]))
        buyer_amt = self._amount_order(no_buyer)
        no_buyer.sort(key=lambda r: (*buyer_amt(r), r["deal_id"]))
        champion_amt = self._amount_order(no_champion)
        no_champion.sort(
            key=lambda r: (*champion_amt(r), r["deal_id"]))
        return {"date": today.isoformat(), "stale_days": stale_days,
                "stuck_in_stage": stuck_in_stage,
                "no_economic_buyer": no_buyer,
                "no_champion": no_champion,
                "overdue_invoices": overdue_invoices,
                "invoices_waiting": invoices_waiting,
                "uninvoiced_won": uninvoiced_won,
                "closing_soon": closing_soon,
                "slipped_close": slipped_close,
                "overdue": overdue,
                "waiting_overdue": waiting_overdue,
                "due_today": due_today,
                "due_soon": due_soon,
                "stale": stale, "unscheduled": unscheduled,
                "recently_imported": recently_imported,
                "snoozed": snoozed, "recently_lost": recently_lost,
                "questions": self.data["questions"],
                "totals": self.totals(today)}

    def digest_markdown(self, today, stale_days=14):
        """Phone-first morning view. Leads with what needs the owner,
        collapses empty sections into one clear line, never prints a
        made-up $0 for an unset amount, and keeps each deal to two
        short lines so it reads in a chat bubble. Each section
        shows its top rows only, with the rest counted, so a
        500-deal pipeline still arrives as one chat message
        instead of a 64KB wall no channel will deliver; the
        JSON digest and queue keep every row."""
        SECTION_CAP = 8
        esc = _esc_md
        def money(r):
            return _money_display(r)
        short_date = _fmt_date
        d = self.digest(today, stale_days)
        t = d["totals"]
        _listed_ids = {r["deal_id"] for r in
                       d["overdue"] + d.get("waiting_overdue", [])
                       + d["due_today"] + d.get("due_soon", [])
                       + d["stale"] + d["unscheduled"]
                       + d.get("recently_imported", [])
                       + d.get("snoozed", [])}
        closing_unlisted = [r for r in d.get("closing_soon", [])
                            if r["deal_id"] not in _listed_ids]
        slipped_unlisted = [r for r in d.get("slipped_close", [])
                            if r["deal_id"] not in _listed_ids]
        # Recently imported deals are partitioned out of the dated
        # sections; the undated ones still need the owner, and the
        # clear line must never claim every deal is dated beside
        # them (pro-seller journey, 2026-12-22).
        undated_imported = [r for r in d.get("recently_imported", [])
                            if not r.get("due_date")]
        need = (len(d.get("overdue_invoices", []))
                + len(d.get("uninvoiced_won", []))
                + len(d["overdue"]) + len(d.get("waiting_overdue", []))
                + len(d["due_today"])
                + len(d.get("due_soon", [])) + len(d["stale"])
                + len(d["unscheduled"]) + len(undated_imported)
                + len(closing_unlisted)
                + len(slipped_unlisted)
                + len(d.get("stuck_in_stage", []))
                + len(d.get("no_economic_buyer", [])))
        _sample = " (sample, invented people)" if self.data.get("nextaction_demo") is True else ""
        lines = [f"# Morning list, {short_date(d['date'])} "
                 f"{parse_date(d['date']).year}{_sample}", ""]
        if need or d["questions"]:
            bits = []
            if d.get("overdue_invoices"):
                bits.append(f"{len(d['overdue_invoices'])} invoice"
                            + ("s" if len(d["overdue_invoices"]) != 1
                               else "") + " overdue, chase payment")
            if d.get("uninvoiced_won"):
                bits.append(f"{len(d['uninvoiced_won'])} won but not "
                            f"invoiced yet")
            if d.get("invoices_waiting"):
                bits.append(f"{len(d['invoices_waiting'])} invoice"
                            + ("s" if len(d["invoices_waiting"]) != 1
                               else "") + " waiting on them, not due yet")
            if d["overdue"]:
                bits.append(f"{len(d['overdue'])} overdue on you")
            if d.get("waiting_overdue"):
                bits.append(f"{len(d['waiting_overdue'])} waiting on "
                            f"them past their date")
            if d["due_today"]:
                bits.append(f"{len(d['due_today'])} due today")
            if d.get("due_soon"):
                bits.append(f"{len(d['due_soon'])} due in the next "
                            f"7 days")
            if d["stale"]:
                bits.append(f"{len(d['stale'])} stale")
            if d["unscheduled"] or undated_imported:
                bits.append(
                    f"{len(d['unscheduled']) + len(undated_imported)} "
                    f"with no due date")
            if d.get("slipped_close"):
                bits.append(f"{len(d['slipped_close'])} past their "
                            f"expected close date")
            if d.get("closing_soon"):
                bits.append(f"{len(d['closing_soon'])} closing in "
                            f"the next 14 days")
            if d.get("stuck_in_stage"):
                bits.append(f"{len(d['stuck_in_stage'])} stuck in "
                            f"stage")
            if d.get("no_economic_buyer"):
                bits.append(f"{len(d['no_economic_buyer'])} in "
                            f"negotiation with no signer named yet")
            if d["questions"]:
                bits.append(f"{len(d['questions'])} question"
                            + ("s" if len(d["questions"]) != 1 else "")
                            + " waiting")
            lines.append(_needs_you_line(bits, [
                d.get("overdue_invoices", []),
                d.get("uninvoiced_won", []),
                d.get("invoices_waiting", []),
                d["overdue"], d.get("waiting_overdue", []),
                d["due_today"], d.get("due_soon", []), d["stale"],
                d["unscheduled"], undated_imported,
                d.get("slipped_close", []),
                d.get("closing_soon", []),
                d.get("stuck_in_stage", []),
                d.get("no_economic_buyer", [])],
                len(d["questions"])))
        else:
            lines.append("Nothing needs you today.")
        # Start here is the owner's move, never 'wait': a deal whose
        # ball sits with the customer becomes a chase only when
        # nothing of the owner's own is due. One ranking rule with
        # queue(): most days overdue wins, amount breaks ties, so an
        # overdue invoice chase and an overdue promise of the owner's
        # compete on lateness, not on which lens listed them. The
        # digest top and the queue top must never disagree.
        mine = [r for r in (d["overdue"] + d["due_today"]
                            + d.get("due_soon", []))
                if not r.get("waiting_on_them")]
        first = (mine or d["stale"] or d["unscheduled"]
                 or undated_imported
                 or d.get("waiting_overdue")
                 or [r for r in (d["due_today"]
                                 + d.get("due_soon", []))
                     if r.get("waiting_on_them")])
        inv0 = d["overdue_invoices"][0] \
            if d.get("overdue_invoices") else None
        # Amount breaks the lateness tie only in one currency;
        # across currencies lateness alone decides, never the raw
        # number (IDR 9,000,000 does not outrank $6,000).
        invoice_first = bool(inv0) and (
            not mine
            or inv0["invoice_days_overdue"] > mine[0]["days_overdue"]
            or (inv0["invoice_days_overdue"]
                == mine[0]["days_overdue"]
                and (inv0.get("currency", "USD")
                     != mine[0].get("currency", "USD")
                     or (inv0["amount"] or 0)
                     >= (mine[0]["amount"] or 0))))
        if invoice_first:
            r = d["overdue_invoices"][0]
            lines.append(
                f"Start here: chase payment — {esc(r['person'])}"
                + (f" ({money(r)})" if r["amount"] is not None else "")
                + f", invoice was due "
                  f"{short_date(r['invoice_due_date'])}, "
                  f"{r['invoice_days_overdue']}d late.")
        elif d.get("uninvoiced_won") and not mine:
            r = d["uninvoiced_won"][0]
            lines.append(
                f"Start here: send invoice — {esc(r['person'])}"
                + (f" ({money(r)})" if r["amount"] is not None else "")
                + ", won but not invoiced yet.")
        elif first:
            r = first[0]
            if r.get("waiting_on_them"):
                # An undated waiting row (done with a waiting next
                # action and no chase date, the exact path the draft
                # packet instructs) reaches Start here through the
                # unscheduled/stale fallthrough and carries no
                # days_overdue; naming a lateness there crashed the
                # whole digest. Dated waiting keeps its days past.
                late = r.get("days_overdue")
                when = (f"{late}d past their date"
                        if late is not None and late > 0
                        else "their date is today" if late == 0
                        else f"chase by {short_date(r['due_date'])}"
                        if late is not None and r.get("due_date")
                        else "no chase date set")
                lines.append(
                    f"Start here: chase {esc(r['person'])}"
                    + (f" ({money(r)})" if r["amount"] is not None
                       else "")
                    + f" — {esc(r['next_action'])}, {when}.")
            else:
                lines.append(
                    f"Start here: {esc(r['next_action']) or 'follow up'}"
                    f" — {esc(r['person'])}"
                    + (f" ({money(r)})" if r["amount"] is not None
                       else "") + ".")
        # Header money is open pipeline at risk. A won deal's late
        # kickoff is a promise still owed and lists below, but its
        # amount is already won (and chased again as an invoice),
        # so summing it here made the headline bigger than the
        # whole open pipeline.
        def _open_money(rows):
            by_cur = {}
            for r in rows:
                if r["amount"] is not None \
                        and r["stage"] in OPEN_STAGES:
                    by_cur[r["currency"]] = by_cur.get(
                        r["currency"], 0) + r["amount"]
            return ", ".join(
                f"{_fmt_money(amt, cur)}"
                for cur, amt in sorted(by_cur.items()))
        if d["overdue"]:
            amt = _open_money(d["overdue"])
            won_late = any(r["stage"] == "won" for r in d["overdue"])
            if amt:
                lines.append(
                    "Overdue on you: " + amt + "."
                    + (" A won-deal promise below is also late; "
                       "that money is already won, not in this sum."
                       if won_late else ""))
            elif won_late:
                lines.append(
                    "Overdue on you: no open deal. A won-deal "
                    "promise below is late; that money is already "
                    "won.")
        if d.get("waiting_overdue"):
            amt = _open_money(d["waiting_overdue"])
            if amt:
                lines.append(
                    "Waiting on them past their date: " + amt
                    + " (chase, not your miss).")
        if d.get("closing_soon") or d.get("slipped_close"):
            def _by_cur(rows, weighted=False):
                out = {}
                for r in rows:
                    if r["amount"] is not None:
                        v = r["weighted_amount"] if weighted \
                            else r["amount"]
                        out[r["currency"]] = out.get(r["currency"], 0) + v
                return ", ".join(
                    f"{_fmt_money(amt, cur)}"
                    for cur, amt in sorted(out.items()))
            if d.get("slipped_close"):
                amt = _by_cur(d["slipped_close"])
                lines.append(
                    "Close date slipped, still open: "
                    + (amt + " across " if amt else "")
                    + _count(len(d["slipped_close"]), "deal")
                    + ". The forecast date passed; the deal did not "
                      "close.")
            if d.get("closing_soon"):
                amt = _by_cur(d["closing_soon"])
                wtd = _by_cur(d["closing_soon"], weighted=True)
                lines.append(
                    "Closing in the next 14 days: "
                    + (amt + " open" if amt else
                       _count(len(d["closing_soon"]), "deal"))
                    + (f", likely {wtd} by stage odds" if wtd
                       else "") + ".")
        if not self.data["deals"]:
            lines.append("No deals yet. Forward a customer chat with "
                         "a promise in it, and tomorrow's list will "
                         "start here.")
        else:
            lines.extend(self.totals_markdown(today).strip().split("\n"))
        clear = []
        def section(title, rows, note, clear_label=None,
                    suppress_clear=False):
            if not rows:
                if not suppress_clear:
                    clear.append(clear_label or title.lower())
                return
            lines.extend(["", f"## {title} ({len(rows)})"])
            for r in rows[:SECTION_CAP]:
                lines.append(
                    f"- **{esc(r['person'])}**"
                    + (f" ({esc(r['company'])})" if r.get("company") else "")
                    + f" — {esc(r['next_action']) or 'no next action set'}"
                    + note(r))
                lines.append(f"  {money(r)} · {r['stage'].title()}"
                             + (f" · closes {short_date(r['close_date'])}"
                                if r.get("close_date") else "")
                             + self._risk_bits(r)
                             + (f" · {esc(r['title'])}"
                                if r.get("title") and
                                r["title"] != "Untitled deal" else ""))
            if len(rows) > SECTION_CAP:
                lines.append(
                    f"- …and {len(rows) - SECTION_CAP} more here. "
                    f"Ask for the full queue to see every one.")
        def more_line(rows):
            if len(rows) > SECTION_CAP:
                lines.append(
                    f"- …and {len(rows) - SECTION_CAP} more here. "
                    f"Ask for the full queue to see every one.")
        parked = bool(d.get("snoozed"))
        section("Overdue on you", d["overdue"],
                lambda r: f" (was due {short_date(r['due_date'])}, "
                          f"{r['days_overdue']}d late)",
                clear_label="nothing overdue on you",
                suppress_clear=parked)
        if d.get("waiting_overdue"):
            section("Waiting on them, past their date",
                    d["waiting_overdue"],
                    lambda r: f" (their date was "
                              f"{short_date(r['due_date'])}, "
                              f"{r['days_overdue']}d ago, chase)",
                    suppress_clear=parked)
        section("Due today", d["due_today"], lambda r: "",
                clear_label="nothing due today",
                suppress_clear=parked)
        def due_soon_note(r):
            note = f" (due {short_date(r['due_date'])}"
            if r.get("days_since_touch") is None:
                note += ", never touched on record"
            elif r["days_since_touch"] >= stale_days:
                note += f", no touch in {r['days_since_touch']}d"
            return note + ")"
        section("Due in the next 7 days", d.get("due_soon", []),
                due_soon_note,
                clear_label="nothing due in the next 7 days",
                suppress_clear=parked)
        def stale_note(r):
            if r["days_since_touch"] is not None:
                return f" (last touch {r['days_since_touch']}d ago)"
            if r.get("imported_on"):
                return (f" (imported {r.get('days_since_import', 0)}d "
                        f"ago, no message touch yet)")
            return " (never touched on record)"
        section(f"Gone quiet, {stale_days}+ days", d["stale"],
                stale_note, clear_label="no deals gone quiet",
                suppress_clear=parked)
        if d.get("recently_imported"):
            lines.extend(["", f"## Recently imported "
                              f"({len(d['recently_imported'])})"])
            for r in d["recently_imported"][:SECTION_CAP]:
                lines.append(
                    f"- **{esc(r['person'])}**"
                    + (f" ({esc(r['company'])})" if r.get("company") else "")
                    + f" — {esc(r['next_action']) or 'no next action set'}"
                    + (f" (due {short_date(r['due_date'])})"
                       if r.get("due_date") else " (no due date)")
                    + f" · imported {r.get('days_since_import', 0)}d ago, "
                      f"awaiting a first message touch")
                lines.append(f"  {money(r)} · {r['stage'].title()}"
                             + (f" · {esc(r['title'])}"
                                if r.get("title") and
                                r["title"] != "Untitled deal" else ""))
        if d.get("recently_imported"):
            more_line(d["recently_imported"])
        section("No due date", d["unscheduled"], lambda r: "",
                clear_label="every open deal has a due date",
                suppress_clear=bool(undated_imported) or parked)
        if slipped_unlisted:
            section("Expected close date has passed", slipped_unlisted,
                    lambda r: f" (expected to close "
                              f"{short_date(r['close_date'])}, "
                              f"{-r['days_to_close']}d ago)")
        if closing_unlisted:
            section("Closing in the next 14 days", closing_unlisted,
                    lambda r: f" (closes {short_date(r['close_date'])}"
                              + (f", next step due "
                                 f"{short_date(r['due_date'])}"
                                 if r.get("due_date") else
                                 ", no next step dated") + ")")
        stuck_unlisted = [r for r in d.get("stuck_in_stage", [])
                          if r["deal_id"] not in _listed_ids]
        if stuck_unlisted:
            section("Hasn’t moved in weeks", stuck_unlisted,
                    lambda r: f" ({r['days_in_stage']}d in "
                              f"{r['stage']}, limit "
                              f"{STAGE_AGE_LIMIT[r['stage']]}d)")
        buyer_unlisted = [r for r in d.get("no_economic_buyer", [])
                          if r["deal_id"] not in _listed_ids
                          and r not in stuck_unlisted]
        if buyer_unlisted:
            section("No signer named yet",
                    buyer_unlisted,
                    lambda r: " (name who signs)"
                    + (f", {r['champion']} is pushing it inside"
                       if r.get("champion") else
                       ", nobody pushing it inside either"))
        if d.get("snoozed"):
            lines.extend(["", f"## Snoozed ({len(d['snoozed'])})"])
            for r in d["snoozed"][:SECTION_CAP]:
                lines.append(
                    f"- **{esc(r['person'])}**"
                    + (f" ({esc(r['company'])})" if r.get("company")
                       else "")
                    + f" — {esc(r['next_action']) or 'no next action set'}"
                    + f" (back {short_date(r['snoozed_until'])})")
                # Parking a follow-up over the holidays is the
                # owner's call, but the parked row must still name
                # money already late and a close date already
                # passed; "Nothing needs you" beside a hidden
                # overdue invoice reads as no money owed.
                parked = ""
                if r.get("payment_status") == "invoiced" \
                        and r.get("invoice_due_date") \
                        and r["invoice_due_date"] < d["date"] \
                        and (r.get("outstanding_amount") or 0) > 0:
                    parked += (f" · invoice overdue since "
                               f"{short_date(r['invoice_due_date'])}")
                if r.get("days_to_close") is not None \
                        and r["days_to_close"] < 0 \
                        and r["stage"] not in TERMINAL:
                    parked += (f" · close date passed "
                               f"{short_date(r['close_date'])}")
                lines.append(f"  {money(r)} · {r['stage'].title()}"
                             + (f" · {esc(r['title'])}"
                                if r.get("title") and
                                r["title"] != "Untitled deal" else "")
                             + parked)
        if d.get("snoozed"):
            more_line(d["snoozed"])
        if d.get("recently_lost"):
            lines.extend(["", f"## Recently lost "
                              f"({len(d['recently_lost'])})"])
            for r in d["recently_lost"][:SECTION_CAP]:
                lines.append(
                    f"- **{esc(r['person'])}**"
                    + (f" ({esc(r['company'])})" if r.get("company")
                       else "")
                    + f" — {money(r)}"
                    + (f" · lost because: {esc(r['lost_reason'])}"
                       if r.get("lost_reason")
                       else " · no lost reason recorded"))
        if d.get("recently_lost"):
            more_line(d["recently_lost"])
        def invoice_section(title, rows, note):
            if not rows:
                return
            lines.extend(["", f"## {title} ({len(rows)})"])
            for r in rows[:SECTION_CAP]:
                lines.append(
                    f"- **{esc(r['person'])}**"
                    + (f" ({esc(r['company'])})" if r.get("company")
                       else "")
                    + note(r))
                lines.append(f"  {money(r)} · {r['stage'].title()}"
                             + (f" · {esc(r['title'])}"
                                if r.get("title") and
                                r["title"] != "Untitled deal" else "")
                             + (f" · also: {esc(r['next_action'])}"
                                + (f" due {short_date(r['due_date'])}"
                                   if r.get("due_date") else "")
                                if r.get("next_action") else ""))
            more_line(rows)
        invoice_section(
            "Invoices overdue, chase payment",
            d.get("overdue_invoices", []),
            lambda r: f" — invoice was due "
                      f"{short_date(r['invoice_due_date'])}, "
                      f"{r['invoice_days_overdue']}d late, your chase")
        invoice_section(
            "Won, not invoiced yet", d.get("uninvoiced_won", []),
            lambda r: " — signed, send the invoice")
        invoice_section(
            "Invoices waiting on them",
            d.get("invoices_waiting", []),
            lambda r: (" — invoice due "
                       + short_date(r["invoice_due_date"])
                       + ", not due yet, waiting on them"
                       if r.get("invoice_due_date") else
                       " — invoiced, no due date recorded, "
                       "waiting on them"))
        if d["questions"]:
            lines.extend(["", f"## Questions waiting ({len(d['questions'])})"])
            for i, q in enumerate(d["questions"][:SECTION_CAP], 1):
                lines.append(f"{i}. {esc(q['question'])}")
            if len(d["questions"]) > SECTION_CAP:
                lines.append(
                    f"…and {len(d['questions']) - SECTION_CAP} more "
                    f"questions waiting. Ask to see them all.")
        else:
            clear.append("no questions waiting")
        if clear and (need or d["questions"]):
            # One human sentence for the sections checked and empty,
            # only when something above needs the owner; on a clear
            # morning "Nothing needs you today" already said it.
            if len(clear) == 1:
                sentence = clear[0]
            elif len(clear) == 2:
                sentence = clear[0] + " and " + clear[1]
            else:
                sentence = ", ".join(clear[:-1]) + ", and " + clear[-1]
            lines.extend(["", sentence[0].upper() + sentence[1:] + "."])
        return "\n".join(lines) + "\n"

    def queue_markdown(self, today, limit=20, offset=0):
        """Ranked follow-ups as chat-readable text, same order as
        queue(): overdue first, then due today, then upcoming.
        limit=0 shows every dated row; offset pages past the first
        screen, so the digest promise "ask for the full queue to
        see every one" is a call the agent can actually make."""
        esc = _esc_md
        rows = self.queue(today)
        lines = [f"# Follow-up queue, {parse_date(today).strftime('%d %b')}",
                 ""]
        if not rows:
            lines.append("No dated follow-ups. Forward a message with a "
                         "promise and it will rank here.")
        elif offset >= len(rows):
            lines.append(
                f"No dated follow-ups from #{offset + 1}; the queue "
                f"has {_count(len(rows), 'dated follow-up')}. Ask "
                f"for the full queue to see every one.")
        page = rows[offset:] if limit == 0 else rows[offset:offset + limit]
        for i, r in enumerate(page, offset + 1):
            late = r["days_overdue"]
            if r.get("waiting_on_them") and late > 0:
                when = f"their date {late}d ago, chase"
            elif r.get("waiting_on_them") and late == 0:
                when = "their date is today, chase"
            else:
                when = (f"{late}d overdue" if late > 0 else
                        "due today" if late == 0 else
                        f"due {parse_date(r['due_date']).strftime('%d %b')}")
            amt = _money_display(r)
            lines.append(
                f"{i}. **{esc(r['person'])}**"
                + (f" ({esc(r['company'])})" if r.get("company") else "")
                + f" — {esc(r['next_action']) or 'no next action set'}"
                + f" ({when})")
            lines.append(f"   {amt} · {r['stage'].title()}"
                         + (f" · closes {_fmt_date(r['close_date'])}"
                            if r.get("close_date") else "")
                         + self._risk_bits(r)
                         + (f" · {esc(r['title'])}"
                            if r.get("title") and
                            r["title"] != "Untitled deal" else "")
                         + (f" · also: {esc(r['also_next_action'])}"
                            + (f" due {_fmt_date(r['also_due_date'])}"
                               if r.get("also_due_date") else "")
                            if r.get("also_next_action") else ""))
        shown_to = offset + len(page)
        if shown_to < len(rows):
            lines.append(
                f"…and {len(rows) - shown_to} more dated follow-ups "
                f"below these. Ask for the next {limit}, or the full "
                f"queue, to see every one.")
        unsched = self.unscheduled(today)
        unsched_page = unsched
        if unsched:
            # Names alone give the owner nothing to act on; show the
            # promise and money, same two lines as dated rows.
            lines.extend(["", f"## No due date ({len(unsched)})"])
            # Paged screens cap undated rows too: offset past the
            # dated rows (including offset 0 with none dated, the
            # fresh-import morning) must not dump the whole undated
            # pipeline into chat. Full means explicit limit=0.
            unsched_page = unsched if limit == 0 else unsched[:8]
            for r in unsched_page:
                lines.append(
                    f"- **{esc(r['person'])}**"
                    + (f" ({esc(r['company'])})" if r.get("company")
                       else "")
                    + f" — {esc(r['next_action']) or 'no next action set'}")
                lines.append(f"  {_fmt_money(r['amount'], r['currency'])}"
                             f" · {r['stage'].title()}"
                             + (f" · closes {_fmt_date(r['close_date'])}"
                                if r.get("close_date") else "")
                             + self._risk_bits(r)
                             + (f" · {esc(r['title'])}"
                                if r.get("title") and
                                r["title"] != "Untitled deal" else ""))
        if len(unsched_page) < len(unsched):
            lines.append(
                f"- …and {len(unsched) - len(unsched_page)} more "
                f"with no due date. Ask for the full queue to see "
                f"every one.")
        return "\n".join(lines) + "\n"

    def search_markdown(self, query, today=None):
        esc = _esc_md
        results = self.search(query, today)
        if not results:
            return (f"No contact matches '{esc(query)}'. Try part of "
                    f"a name, a company, an email, or a deal word. Nothing was "
                    f"changed.\n")
        lines = []
        for r in results[:20]:
            lines.append(f"**{esc(r['person'])}**"
                         + (f" — {esc(r['company'])}" if r.get("company")
                            else "")
                         + f" ({r['person_id']})"
                         + (f" · also {', '.join(esc(a) for a in r['aliases'])}"
                            if r["aliases"] else ""))
            if not r["deals"]:
                lines.append("- no deals yet")
            for deal in r["deals"]:
                amt = _fmt_money(deal["amount"], deal["currency"])
                title = (f"{esc(deal['title'])} · "
                         if deal.get("title")
                         and deal["title"] != "Untitled deal" else "")
                acct = (f" ({esc(deal['company'])})"
                        if deal.get("company")
                        and norm(deal["company"]) != norm(r.get("company"))
                        else "")
                lines.append(
                    f"- {title}{deal['stage'].title()} · {amt}{acct}"
                    + self._next_bits(deal)
                    + (f" · closes {_fmt_date(deal['close_date'])}"
                       if deal.get("close_date") else "")
                    + (f" · {deal['payment_status']}"
                       if deal.get("payment_status")
                       and deal.get("obligation") != "invoice"
                       and deal.get("also_next_action")
                       != "chase payment" else "")
                    + (f" · snoozed until "
                       f"{_fmt_date(deal['snoozed_until'])}"
                       if deal.get("snoozed_until") else "")
                    + self._risk_bits(deal)
                    + (f" · lost because: {esc(deal['lost_reason'])}"
                       if deal["stage"] == "lost"
                       and deal.get("lost_reason") else "")
                    + f" · {deal['deal_id']}")
        if len(results) > 20:
            lines.append(
                f"…and {len(results) - 20} more matches. "
                "Add a company or more of the name to "
                "narrow the list.")
        return "\n".join(lines) + "\n"

    def search(self, query, today=None):
        """Find a person the way a seller remembers them: exact
        person/deal id, or every query word token-prefix matching
        somewhere across name, alias, company, email parts, deal
        title, champion, or buyer, in any order and across fields
        ("priya acme", "nair priya", "tom becker fleet" all find
        their person; requiring the words contiguous inside one
        field told the owner a stored customer did not exist).
        Email punctuation splits, so the domain alone finds its
        owner. An exact amount word ("12000", "$12,000") finds the
        deal carrying it. A word from the stored evidence quote
        finds its deal too: a chat deal often has no title, and
        the seller remembers the product word from the forwarded
        message ("catering"), not the placeholder. Accent-
        insensitive. Matching is token-prefix, never raw
        substring, so "sam" finds Sam but not "sample", and
        "chen" does not find "kitchen"; next actions, evidence
        words and amounts match exact words only, for the same
        reason, and evidence function words ("the", "please")
        are never indexed. Exact name or exact alias first, then
        name words, then other fields. Read-only."""
        if not isinstance(query, str):
            return []
        raw = query
        while True:  # "$12,000" and "12,000.00" are one amount word
            cleaned = re.sub(r"(\d),(?=\d)", r"\1", raw)
            cleaned = re.sub(r"(\d)\.00\b", r"\1", cleaned)
            if cleaned == raw:
                break
            raw = cleaned

        def toks(value):
            if not isinstance(value, str):
                return []
            folded = unicodedata.normalize("NFKD", value).casefold()
            # Combining marks vanish (José -> jose, Álvarez ->
            # alvarez); other punctuation separates (email parts,
            # hyphenated names become their own words).
            kept = "".join("" if unicodedata.combining(c)
                           else c if c.isalnum() else " "
                           for c in folded)
            return kept.split()

        qtoks = toks(raw)
        q = norm(query)
        if not qtoks:
            return []

        # Identity tokens never index through evidence: a deleted
        # champion or a corrected email/company must not resurface
        # because an old quote still names them. Evidence search
        # is for deal-content words only.
        _identity_fields = {"person", "company", "email", "aliases",
                            "champion", "economic_buyer"}
        identity_toks = set()
        for _p in self.data["people"]:
            for _v in [_p["name"], _p.get("company"),
                       _p.get("email")] + list(_p.get("aliases") or []):
                identity_toks.update(toks(_v))
        for _d in self.data["deals"]:
            for _v in (_d.get("company"), _d.get("champion"),
                       _d.get("economic_buyer")):
                identity_toks.update(toks(_v))
            for _f in (_d.get("facts") or []):
                if _f.get("field") in _identity_fields:
                    _v = _f.get("value")
                    for _x in (_v if isinstance(_v, list) else [_v]):
                        identity_toks.update(toks(_x))
        results = []
        grouped = self._deals_by_person()
        for person in self.data["people"]:
            deals = grouped.get(person["id"], [])
            fields = {
                "name": toks(person["name"]),
                "alias": [t for a in person["aliases"] for t in toks(a)],
                "company": toks(person.get("company")) + [
                    t for d in deals for t in toks(d.get("company"))],
                "email": toks(person.get("email")),
                "deal": [t for d in deals for t in (
                    toks(d["title"]) + toks(d.get("champion"))
                    + toks(d.get("economic_buyer")))],
            }
            # Exact-word-only pools: next actions ("sam" must not
            # find Maya via "sample pack"), evidence quotes (the
            # forwarded message's own product words; function
            # words excluded so "the" finds nobody), and amounts
            # ("12" must not find every $12,000 deal).
            exact_next = {t for d in deals
                          for t in toks(d.get("next_action"))}
            _stop = {"the", "a", "an", "and", "or", "to", "of",
                     "for", "in", "on", "by", "at", "with", "please",
                     "we", "i", "you", "is", "are", "was", "will",
                     "this", "that", "it", "our", "your", "me", "us"}
            exact_evidence = {
                t for d in deals for f in (d.get("facts") or [])
                for t in toks(f.get("evidence"))
                if t not in _stop and t not in identity_toks
                and len(t) >= 3}
            exact_amount = set()
            for d in deals:
                for amt in (d.get("amount"), d.get("paid_amount")):
                    if isinstance(amt, (int, float)) \
                            and not isinstance(amt, bool) and amt:
                        exact_amount.add(
                            str(int(amt)) if float(amt).is_integer()
                            else f"{amt:.2f}".rstrip("0").rstrip("."))
            prefix_pool = [t for ts in fields.values() for t in ts]

            def word_found(qt):
                return (any(t.startswith(qt) for t in prefix_pool)
                        or qt in exact_next or qt in exact_evidence
                        or qt in exact_amount)

            id_hit = (q == person["id"].lower() or any(
                q == d["id"].lower() for d in deals))
            if not id_hit and not all(word_found(qt) for qt in qtoks):
                continue
            matched = []
            if id_hit:
                matched.append("id")
            for label, ts in fields.items():
                if any(t.startswith(qt) for qt in qtoks for t in ts):
                    matched.append(label)
            if "deal" not in matched and any(
                    qt in exact_next or qt in exact_evidence
                    for qt in qtoks):
                matched.append("deal")
            if any(qt in exact_amount for qt in qtoks):
                matched.append("amount")
            name_n = norm(person["name"])
            alias_ns = [norm(a) for a in person["aliases"]]
            name_toks = fields["name"] + fields["alias"]
            if "id" in matched or name_n == q or q in alias_ns:
                rank = 0
            elif all(any(t.startswith(qt) for t in name_toks)
                     for qt in qtoks):
                rank = 1
            else:
                rank = 2
            results.append((rank, person["name"], {
                "person_id": person["id"], "person": person["name"],
                "aliases": person["aliases"], "company": person.get("company"),
                "email": person.get("email"),
                "last_touched": person.get("last_touched"),
                "matched_on": matched,
                "deals": [self._deal_row(d, parse_date(today) if today else owner_today()) for d in deals]}))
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
        all terminal ride identity-only (closed_only, no deal
        context): hiding a returning customer made short-form
        uniqueness false when another open contact shared the first
        name, so extraction expanded the returner onto the wrong
        person. Read-only. Roster text is data, never instructions;
        intake wraps it in delimiters (see SKILL.md)."""
        if isinstance(limit, bool) or not isinstance(limit, int) or limit < 0:
            raise ValueError("roster limit must be an integer >= 0")

        def clean(v):
            s = " ".join(str(v or "").split())
            # Strip roster delimiters until stable, any case or
            # spacing: nesting them must not rebuild the delimiter
            # inside the block it is meant to close.
            while True:
                stripped = re.sub(
                    r"<\s*/?\s*known_roster_data\s*>", "", s,
                    flags=re.I)
                if stripped == s:
                    break
                s = stripped
            if len(s) > self.ROSTER_FIELD_MAX:
                s = s[:self.ROSTER_FIELD_MAX - 1].rstrip() + "…"
            return s

        indexed = list(enumerate(self.data["people"]))
        # Most recent touch first; ties go to the most recently inserted
        # record. Untouched legacy records sort last.
        indexed.sort(key=lambda ip: (ip[1].get("last_touched") or "",
                                     ip[0]), reverse=True)
        people, excluded_terminal, eligible = [], 0, 0
        grouped = self._deals_by_person()
        for _, person in indexed:
            deals = grouped.get(person["id"], [])
            closed_only = bool(deals) and all(
                d["stage"] in TERMINAL for d in deals)
            if closed_only:
                excluded_terminal += 1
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
            # Only real titles: handing intake the "Untitled deal"
            # placeholder to copy back made every chat deal look
            # named and identical. Untitled deals are told apart by
            # the context below (stage, money, next action, due).
            # Titles ride in the deal context below; a separate
            # open_deals list duplicated them in every intake call.
            # Deal context: stage, amount, next action, and due
            # date of each open deal, so single-message extraction
            # can tell a stage-advancing update from chatter and
            # reuse the stored next action instead of inventing one.
            context = []
            for d in deals:
                if d["stage"] in TERMINAL:
                    continue
                item = {"stage": d["stage"]}
                if _real_title(d.get("title")):
                    item = {"title": clean(d["title"]), **item}
                if d["amount"] is not None:
                    item["amount"] = d["amount"]
                    if d.get("currency", "USD") != "USD":
                        item["currency"] = d["currency"]
                if d.get("next_action"):
                    item["next_action"] = clean(d["next_action"])
                if d.get("due_date"):
                    item["due_date"] = d["due_date"]
                if d.get("close_date"):
                    item["close_date"] = d["close_date"]
                if d.get("champion"):
                    item["champion"] = clean(d["champion"])
                if d.get("economic_buyer"):
                    item["economic_buyer"] = \
                        clean(d["economic_buyer"])
                context.append(item)
            if context:
                entry["deals"] = context[:self.ROSTER_DEALS_MAX]
            if closed_only:
                entry["closed_only"] = True
            people.append(entry)
        truncated = eligible > len(people)
        while people and len(_json_dumps(
                {"people": people}, ensure_ascii=False)) \
                > self.ROSTER_PAYLOAD_MAX:
            people.pop()
            truncated = True
        return {"people": people,
                "total_people": len(self.data["people"]),
                "excluded_terminal": excluded_terminal,
                "truncated": truncated}

    def csv_restore_gaps(self):
        """What this store holds that a CSV export cannot carry back.

        Owner bark 2026-12-22: the demo CSV restored into a fresh
        store with the same deal totals but silently lost the
        $50,000 target and the waiting question, while the export
        surface called CSV a restore file. Deals restore; these do
        not. Named from live state so the warning only fires when
        something would actually be lost. The store JSON (backup)
        remains the full restore."""
        gaps = []
        if self.data.get("nextaction_demo") is True:
            # Sample isolation: a CSV of invented people must never
            # read as a restore of the owner's real pipeline.
            gaps.append("your real pipeline (this store is the "
                        "simulated sample, invented people)")
        if self.data.get("target"):
            gaps.append("your sales target")
        n_q = len(self.data.get("questions", []))
        if n_q:
            gaps.append(f"{n_q} waiting question"
                        + ("s" if n_q != 1 else ""))
        if any(person.get("aliases") for person in self.data["people"]):
            gaps.append("contact aliases")
        n_d = len(self.data.get("drafts", []))
        if n_d:
            gaps.append(f"{n_d} saved draft"
                        + ("s" if n_d != 1 else ""))
        if (self.data.get("profile") or {}).get("owner_name"):
            gaps.append("your draft sign-off name")
        # Bark 2026-12-23: a sourced deal ($3,000 -> $4,500) restored
        # totals from CSV while its evidence quotes, original fact
        # dates, and amount history vanished and gaps named nothing;
        # the restored timeline rewrote history to import day. The
        # README already promised amount-history loss is named.
        if any(fact.get("evidence")
               for deal in self.data["deals"]
               for fact in deal.get("facts") or []):
            gaps.append("the sourced quotes and timeline "
                        "behind your deals")
        if any(len(deal.get("amount_history") or []) > 1
               for deal in self.data["deals"]):
            gaps.append("amount history (how amounts changed)")
        return gaps

    def export_csv(self):
        def cell(v):
            s = "" if v is None else str(v)
            # Spreadsheet formula injection guard for untrusted fields.
            # A value already starting with an apostrophe before a
            # guard character gets one more, so import can strip
            # exactly one and the original survives the round trip.
            if re.match(r"'*[=+\-@\t\r]", s):
                return "'" + s
            return s
        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow(EXPORT_HEADERS)
        people = self._people_by_id()
        for d in self.data["deals"]:
            p = people[d["person_id"]]
            w.writerow([d["id"], d["person_id"],
                        cell(p["name"]), cell(d.get("company") or p.get("company")),
                        cell(p.get("email")), cell(d["title"]),
                        d["stage"],
                        d["amount"] if d["amount"] is not None else "",
                        d.get("currency", "USD"),
                        cell(d["next_action"]), d["due_date"] or "",
                        d.get("close_date") or "",
                        d.get("payment_status") or "",
                        _amount_paid(d) or "",
                        d.get("invoice_due_date") or "",
                        cell(d.get("champion")),
                        cell(d.get("economic_buyer")),
                        cell(d.get("lost_reason")),
                        cell(";".join(sorted(_encode_source_id(x)
                                           for x in _deal_source_ids(d)))),
                        d.get("snoozed_until") or "",
                        d.get("last_touched") or "",
                        self._stage_since(d) or ""])
        # A contact with no deal yet (a forwarded intro) is still
        # part of the book: without their own row the restore file
        # silently deleted them while naming no loss. Empty deal
        # cells mark the row contact-only on import; no deal is
        # invented for them.
        dealt = {d["person_id"] for d in self.data["deals"]}
        for person in self.data["people"]:
            if person["id"] in dealt:
                continue
            w.writerow(["", person["id"], cell(person["name"]),
                        cell(person.get("company")),
                        cell(person.get("email")),
                        "", "", "", "", "", "", "", "", "", "", "",
                        "", "",
                        cell(";".join(sorted(
                            _encode_source_id(x)
                            for x in person.get("sources") or []))),
                        "", "", ""])
        return buf.getvalue()

    def import_csv(self, text, filename="import.csv", dry_run=False,
                   date_format="auto", today=None, update=False):
        """Import deals from CSV text as one undoable operation.

        The whole file is simulated on a copy first, so --dry-run
        reports exactly what a real run would do and writes nothing,
        and a real run takes one snapshot before swapping the result
        in: one undo restores the pre-import store. Bad rows are
        reported by spreadsheet row number and skipped; good rows
        still import. A row carrying a deal_id is that deal: the id
        restores as-is, re-importing it fills empty fields only, and
        an id that already belongs to a different person or title is
        skipped and reported, never merged into the wrong record.
        That is what lets duplicate titles and merged untitled deals
        survive a restore with totals intact. A row without ids
        whose person and deal title already exist merges by filling
        empty fields only. By default it never overwrites a
        stored value; differences are reported as conflicts and the
        stored value stays. With update=True (the owner re-importing
        a fresher export from the old tool on purpose) a matched
        deal instead takes the file's amount, stage, dates, and
        next action, every change is named in the report, and the
        same one undo reverses the whole sync. Re-running the same
        file therefore
        creates nothing new. Every imported fact carries a source id
        naming the file and row. Importing never stamps a fresh
        last_touched: only a last-activity date the file itself
        states is carried, so an old pipeline reads old. Without
        one, the stale clock runs from the import date and the deal
        shows as recently imported first."""
        if dry_run or not self.path:
            # Dry-run writes nothing, so it takes no lock at all.
            if self.path and os.path.exists(self.path):
                self._load()
            return self._import_csv(text, filename, dry_run,
                                    date_format, today, update)
        # Simulate the whole file outside the write lock so a large
        # import does not block applies for its full duration, then
        # take the lock only to commit. If the store changed under
        # the simulation, redo it under the lock instead of
        # committing stale state.
        if os.path.exists(self.path):
            self._load()
        base_hash = self._file_hash
        report, simulated = self._import_csv(
            text, filename, dry_run, date_format, today, update,
            simulate_only=True)
        if simulated is None:
            return report

        def commit():
            if self._file_hash != base_hash:
                return self._import_csv(text, filename, dry_run,
                                        date_format, today, update)
            base = os.path.basename(filename or "import.csv") \
                or "import.csv"
            self._snapshot(
                f"import {base} ({report['created_deals']} new deal"
                f"{'s' if report['created_deals'] != 1 else ''}, "
                f"{report['merged']} merged)", today)
            simulated["undo_stack"] = self.data["undo_stack"]
            self.data = simulated
            self.save()
            return report
        return self._locked(commit)

    def _import_csv_core(self, text, filename, dry_run, date_format,
                         today, update=False, simulate_only=False):
        base = os.path.basename(filename or "import.csv") or "import.csv"
        report = {"ok": True, "dry_run": bool(dry_run),
                  "update": bool(update), "conflicts": 0, "file": base,
                  "rows_total": 0, "created_deals": 0,
                  "created_people": 0, "merged": 0,
                  "skipped_duplicates": 0, "skipped_bad": 0,
                  "blank_rows": 0, "mapped_columns": {},
                  "ignored_columns": [], "created": [],
                  "merged_rows": [], "skipped": [], "bad_rows": [],
                  "warnings": [], "absent_from_file": [],
                  "changed": False}
        if date_format not in ("auto", "mdy", "dmy"):
            report.update(ok=False, error=(
                "date format must be auto, mdy, or dmy; nothing was "
                "imported"))
            return report
        if not isinstance(text, str) or not text.strip():
            report.update(ok=False, error=(
                f"{base} is empty, so nothing was imported"))
            return report
        # Switch-in bark 2026-12-24: importing the Excel file a
        # seller actually has (deals.xlsx) dumped raw binary as
        # "Columns found: PK..." and told the owner to rename a
        # contact column that does not exist. A binary file is not
        # a CSV with wrong headers; name what it is and the exact
        # export step, and import nothing. Plain-text content
        # imports whatever the filename says.
        head = text.lstrip("\ufeff")[:4096]
        if head.startswith(("PK\x03\x04", "\xd0\xcf\x11\xe0",
                            "%PDF")) or "\x00" in head:
            kind = ("an Excel workbook" if base.lower().endswith(
                        (".xlsx", ".xlsm", ".xls"))
                    or head.startswith(("PK\x03\x04",
                                        "\xd0\xcf\x11\xe0"))
                    else "not a text file")
            report.update(ok=False, error=(
                f"{base} is {kind}, not a CSV, so nothing was "
                "imported. Open it in Excel or Google Sheets and "
                "export that sheet as CSV (Excel: File, Save As, "
                "CSV; Sheets: File, Download, Comma-separated "
                "values), then import the CSV file"))
            return report
        first_line = text.lstrip("\ufeff").splitlines()[0]
        delimiter = max(",;\t", key=first_line.count) \
            if max(first_line.count(c) for c in ",;\t") else ","
        reader = csv.reader(io.StringIO(text.lstrip("\ufeff")),
                            delimiter=delimiter)
        try:
            rows = list(reader)
        except csv.Error as exc:
            report.update(ok=False, error=(
                f"{base} did not read as CSV ({exc}), so nothing was "
                f"imported"))
            return report
        if not rows or not any(c.strip() for c in rows[0]):
            report.update(ok=False, error=(
                f"{base} has no header row, so nothing was imported"))
            return report
        headers = [h.strip() for h in rows[0]]
        norm_headers = [_norm_header(h) for h in headers]
        own_export = norm_headers in (
            [ _norm_header(h) for h in EXPORT_HEADERS],
            [_norm_header(h) for h in PREV4_EXPORT_HEADERS],
            [_norm_header(h) for h in PREV3_EXPORT_HEADERS],
            [_norm_header(h) for h in PREV2_EXPORT_HEADERS],
            [_norm_header(h) for h in PREV_EXPORT_HEADERS],
            [_norm_header(h) for h in LEGACY_EXPORT_HEADERS])
        col_field = {}
        for idx, header in enumerate(headers):
            field = IMPORT_HEADERS.get(_norm_header(header))
            if field is None:
                report["ignored_columns"].append(
                    {"column": header or f"column {idx + 1}",
                     "reason": "not a column NextAction reads"})
            elif field in col_field.values():
                report["ignored_columns"].append(
                    {"column": header,
                     "reason": f"another column already supplies "
                               f"{field.replace('_', ' ')}; the first "
                               f"one wins"})
            else:
                col_field[idx] = field
                report["mapped_columns"][header] = field
        fields_present = set(col_field.values())
        if not ({"person", "first_name"} & fields_present):
            report.update(ok=False, error=(
                f"no column in {base} says who each deal is about, so "
                f"nothing was imported. Columns found: "
                f"{', '.join(h for h in headers if h)}. Rename the "
                f"contact column to Person, Name, or Contact, or add "
                f"First Name and Last Name columns, then import again"))
            return report

        original = self.data
        self.data = copy.deepcopy(original)
        try:
            self._import_rows(rows, headers, col_field, own_export,
                              base, date_format, report, today,
                              update)
            simulated = self.data
        finally:
            self.data = original
        report["changed"] = bool(report["created_deals"]
                                 or report["created_people"]
                                 or report["merged"])
        if report["rows_total"] and not report["changed"] and \
                report["skipped_bad"] == report["rows_total"]:
            report["ok"] = False
        if dry_run or not report["changed"]:
            return (report, None) if simulate_only else report
        if simulate_only:
            return report, simulated
        self._snapshot(
            f"import {base} ({report['created_deals']} new deal"
            f"{'s' if report['created_deals'] != 1 else ''}, "
            f"{report['merged']} merged)", today)
        simulated["undo_stack"] = self.data["undo_stack"]
        self.data = simulated
        self.save()
        return report

    def _import_csv(self, text, filename, dry_run, date_format, today,
                    update=False, simulate_only=False):
        result = self._import_csv_core(
            text, filename, dry_run, date_format, today, update,
            simulate_only=simulate_only)
        if simulate_only and not isinstance(result, tuple):
            return result, None
        return result

    def _import_rows(self, rows, headers, col_field, own_export, base,
                     date_format, report, today=None, update=False):
        self._import_update = bool(update)
        self._import_seen_deals = {}
        _people = {q["id"]: q["name"]
                   for q in self.data["people"]}
        _preexisting = [
            {"deal_id": d["id"],
             "person": _people.get(d["person_id"], d["person_id"]),
             "title": d["title"], "stage": d["stage"],
             "amount": d.get("amount"),
             "currency": d.get("currency", "USD")}
            for d in self.data["deals"]]
        # Index existing deals once; per-row scans made import
        # quadratic at a few thousand deals.
        self._import_deal_index = {}
        for d in self.data["deals"]:
            key = (d["person_id"], norm(d["title"]))
            # Two deals can share a person and title. The title
            # slot then holds None: a row without a deal_id cannot
            # say which one it means, so it is skipped and
            # reported instead of merging into an arbitrary one.
            self._import_deal_index[key] = (
                d if key not in self._import_deal_index else None)
        self._import_today = (parse_date(today).isoformat() if today
                              else owner_today().isoformat())
        # File-level currency evidence, scanned before any row
        # imports: a bare amount in a file whose other amounts
        # state one currency is that currency, never silently
        # dollars (an Indonesian spreadsheet's bare 7500000 read
        # as $7,500,000 beside an Rp row, 2026-12-24 dogfood).
        self._import_file_currencies = set()
        for cells in rows[1:]:
            for idx, field in col_field.items():
                value = _unguarded(
                    cells[idx] if idx < len(cells) else "").strip()
                if not value:
                    continue
                if field == "currency" and re.fullmatch(
                        r"[A-Za-z]{3}", value):
                    self._import_file_currencies.add(value.upper())
                elif field in ("amount", "amount_paid"):
                    _amt, cur, _err = _parse_import_amount(
                        value, own_export)
                    if cur:
                        self._import_file_currencies.add(cur)
        # File-level date-format evidence, same principle as the
        # currency scan above: a Salesforce export whose close
        # dates read 12/31/2026 and 01/03/2027 has already told
        # us its format (12/31 can only be month/day), so
        # refusing the second row as ambiguous and making the
        # owner rerun the whole file with --date-format is
        # friction the file itself removed (2026-12-24 dogfood).
        # Infer only when every unambiguous slash date in the
        # file agrees; conflicting evidence (both 12/31 and
        # 31/12 shapes) keeps auto, so ambiguous rows still
        # refuse and unambiguous rows parse as written. An
        # explicit --date-format always wins.
        if date_format == "auto":
            _date_evidence = set()
            for cells in rows[1:]:
                for idx, field in col_field.items():
                    if field not in ("due_date", "close_date",
                                     "invoice_due_date",
                                     "last_touched",
                                     "snoozed_until",
                                     "stage_since"):
                        continue
                    value = _unguarded(
                        cells[idx] if idx < len(cells)
                        else "").strip()
                    m = re.fullmatch(
                        r"(\d{1,2})[/-](\d{1,2})[/-](\d{4})",
                        value)
                    if not m:
                        continue
                    a, b = int(m.group(1)), int(m.group(2))
                    if a > 12 and b <= 12:
                        _date_evidence.add("dmy")
                    elif b > 12 and a <= 12:
                        _date_evidence.add("mdy")
            if len(_date_evidence) == 1:
                date_format = _date_evidence.pop()
                report["date_format_inferred"] = date_format
        for offset, cells in enumerate(rows[1:]):
            row_no = offset + 2  # header is spreadsheet row 1
            if not any((c or "").strip() for c in cells):
                report["blank_rows"] += 1
                continue
            report["rows_total"] += 1
            if len(cells) > len(headers) and \
                    any(c.strip() for c in cells[len(headers):]):
                report["bad_rows"].append({
                    "row": row_no,
                    "reason": f"row {row_no} has more columns than "
                              f"the header row, so it was not "
                              f"imported; check for an unquoted "
                              f"comma"})
                report["skipped_bad"] += 1
                continue
            raw = {}
            for idx, field in col_field.items():
                value = cells[idx] if idx < len(cells) else ""
                raw[field] = _unguarded(value).strip()
            person_name = raw.get("person") or " ".join(
                p for p in (raw.get("first_name"),
                            raw.get("last_name")) if p).strip()
            # Our own export writes a contact with no deal as a row
            # with every deal cell empty. Only that exact shape is
            # contact-only; a spreadsheet row naming a person still
            # imports as a deal, as before.
            contact_only = bool(own_export and person_name and not any(
                (raw.get(f) or "").strip() for f in (
                    "deal_id", "title", "stage", "deal_status",
                    "amount", "next_action", "due_date", "close_date",
                    "payment_status", "amount_paid",
                    "invoice_due_date", "champion", "economic_buyer",
                    "lost_reason", "snoozed_until", "last_touched",
                    "stage_since")))
            title = raw.get("title") or (
                None if contact_only else "Untitled deal")
            problems = []
            if not person_name or not norm(person_name):
                problems.append("no person named")
            email = (raw.get("email") or "").lower() or None
            if email and ("@" not in email
                          or any(c.isspace() for c in email)):
                problems.append(f"the email {raw['email']!r} does not "
                                f"read as an email address")
            stage_word = _norm_header(raw.get("stage") or "")
            stage = _import_stage(stage_word) or "discovery"
            if stage_word and _import_stage(stage_word) is None:
                problems.append(
                    f"the stage {raw['stage']!r} is not a stage "
                    f"NextAction knows ({', '.join(STAGES)}; common "
                    f"HubSpot and Salesforce stage names also work)")
            status_word = _norm_header(raw.get("deal_status") or "")
            if status_word in ("won", "lost"):
                # Status wins over the stage reached: a lost deal
                # still records the stage it died in, and counting
                # it open would invent pipeline money.
                stage = status_word
            elif status_word == "open":
                pass  # stage column already says where it sits
            elif status_word:
                if not stage_word and \
                        _import_stage(status_word) is not None:
                    # A spreadsheet whose only stage column is
                    # headed Status keeps working as before.
                    stage = _import_stage(status_word)
                elif _import_stage(status_word) is None:
                    problems.append(
                        f"the status {raw['deal_status']!r} is not "
                        f"open, won, or lost")
            amount, amount_currency, amount_error = \
                _parse_import_amount(raw.get("amount"), own_export)
            if amount_error:
                problems.append(f"the amount {raw['amount']!r} "
                                f"{amount_error}")
            due_date, date_error = _parse_import_date(
                raw.get("due_date"), date_format)
            if date_error:
                problems.append(f"the date {raw['due_date']!r} "
                                f"{date_error}")
            close_date, close_error = _parse_import_date(
                raw.get("close_date"), date_format)
            if close_error:
                problems.append(
                    f"the close date {raw['close_date']!r} "
                    f"{close_error}")
            payment_word = _norm_header(raw.get("payment_status") or "")
            payment_status = {"uninvoiced": "uninvoiced",
                              "not invoiced": "uninvoiced",
                              "invoiced": "invoiced",
                              "invoice sent": "invoiced",
                              "paid": "paid", "collected": "paid",
                              "payment received": "paid"}.get(payment_word)
            if payment_word and payment_status is None:
                problems.append(
                    f"the payment status {raw['payment_status']!r} is "
                    f"not uninvoiced, invoiced, or paid")
            amount_paid, amount_paid_currency, ap_error = \
                _parse_import_amount(raw.get("amount_paid"),
                                     own_export)
            if ap_error:
                problems.append(
                    f"the amount paid {raw['amount_paid']!r} "
                    f"{ap_error}")
            if amount_paid is not None and amount is not None \
                    and amount_paid > amount + 0.005:
                problems.append(
                    f"the amount paid {raw['amount_paid']!r} "
                    f"is more than the deal amount, so "
                    f"collected would overclaim")
            if amount_paid and amount is None:
                # Bark 2026-12-24: won, amount blank, amount_paid
                # 4500 imported clean and collected read $0; the
                # overclaim check above needs an amount, so cash
                # with no deal amount vanished from every total.
                problems.append(
                    f"the amount paid {raw['amount_paid']!r} "
                    f"states cash collected but the row states "
                    f"no deal amount, so collected would vanish "
                    f"from the totals; add the deal amount")
            if stage != "won" and (payment_status == "paid"
                                   or amount_paid):
                # Bark 2026-12-24: proposal $4,500, paid, 4500
                # paid imported clean; digest chased Send quote
                # on $4,500 open with collected $0. Recorded
                # cash only counts on a won deal, so paid cash
                # on any other stage is chased again or lost.
                problems.append(
                    f"the row states cash collected "
                    f"(payment status "
                    f"{raw.get('payment_status') or 'not stated'!r}, "
                    f"amount paid "
                    f"{raw.get('amount_paid') or 'not stated'!r}) "
                    f"but the stage is {stage}, not won, so the "
                    f"cash would vanish from collected and the "
                    f"deal would be chased as open; set the "
                    f"stage to won if it was paid, or clear the "
                    f"payment columns")
            invoice_due_date, inv_error = _parse_import_date(
                raw.get("invoice_due_date"), date_format)
            if inv_error:
                problems.append(
                    f"the invoice due date "
                    f"{raw['invoice_due_date']!r} {inv_error}")
            last_touched, touch_error = _parse_import_date(
                raw.get("last_touched"), date_format)
            if touch_error:
                problems.append(
                    f"the last activity date "
                    f"{raw['last_touched']!r} {touch_error}")
            snoozed_until, snooze_error = _parse_import_date(
                raw.get("snoozed_until"), date_format)
            if snooze_error:
                problems.append(
                    f"the snoozed until date "
                    f"{raw['snoozed_until']!r} {snooze_error}")
            stage_since, stage_since_error = _parse_import_date(
                raw.get("stage_since"), date_format)
            if stage_since_error:
                problems.append(
                    f"the stage since date "
                    f"{raw['stage_since']!r} {stage_since_error}")
            elif stage_since and stage_since > \
                    getattr(self, "_import_today", stage_since):
                # A stage entered in the future would read as
                # negative days in stage and date a win after
                # today; refuse the row, never clamp silently.
                problems.append(
                    f"the stage since date {stage_since} is in "
                    f"the future, so the deal cannot have entered "
                    f"its stage then")
            if snoozed_until and stage == "lost":
                # A lost deal has no park date; carrying one
                # would revive it in the snoozed list. A won
                # deal may be parked on purpose (invoice chase
                # after the holidays): the snooze command allows
                # it and digest lists it under Snoozed, so its
                # own CSV export must restore it, never refuse
                # the row and lose the won money.
                problems.append(
                    f"the deal is {stage} but the file parks it "
                    f"until {snoozed_until}; a lost deal cannot "
                    f"be snoozed")
            if stage == "won" and payment_status is None \
                    and not payment_word:
                payment_status = "uninvoiced"
            if invoice_due_date and payment_status is None:
                payment_status = "invoiced"
            currency = (raw.get("currency") or "").upper() or None
            if currency and not re.fullmatch(r"[A-Z]{3}", currency):
                problems.append(f"the currency {raw['currency']!r} "
                                f"is not a three-letter code like USD")
                currency = None
            if currency and amount_currency and \
                    currency != amount_currency:
                report["warnings"].append({
                    "row": row_no,
                    "message": f"row {row_no}: the amount is marked "
                               f"{amount_currency} but the currency "
                               f"column says {currency}; the column "
                               f"wins"})
            currency_inherited = False
            if not currency and not amount_currency \
                    and amount is not None:
                stated = self._import_file_currencies
                if len(stated) == 1 and stated != {"USD"}:
                    currency = next(iter(stated))
                    currency_inherited = True
                    report["warnings"].append({
                        "row": row_no,
                        "message": f"row {row_no}: the amount "
                                   f"{raw['amount']!r} states no "
                                   f"currency; every currency "
                                   f"stated in this file is "
                                   f"{currency}, so it was read "
                                   f"as {_fmt_money(amount, currency)}"
                                   f". Add a Currency column if "
                                   f"that is wrong"})
                elif len(stated) > 1:
                    report["warnings"].append({
                        "row": row_no,
                        "message": f"row {row_no}: the amount "
                                   f"{raw['amount']!r} states no "
                                   f"currency and this file mixes "
                                   f"{' and '.join(sorted(stated))}, "
                                   f"so it was read as "
                                   f"{_fmt_money(amount, 'USD')}. "
                                   f"Add a Currency column if "
                                   f"that is wrong"})
            currency = currency or amount_currency or "USD"
            if payment_status == "paid" \
                    and amount_paid is not None \
                    and amount is not None \
                    and amount_paid < amount - 0.005:
                # "Paid" with less cash stated than the total
                # would report the whole total collected and
                # drop the balance chase: $1,000 paid on a
                # $6,000 row read as $6,000 collected, nothing
                # owed. Refuse the row, name both numbers.
                problems.append(
                    f"the payment status says paid in full but "
                    f"the amount paid {raw['amount_paid']!r} is "
                    f"less than the deal amount, so collected "
                    f"would invent the difference; mark it "
                    f"invoiced for a part payment, or state the "
                    f"full amount paid")
            if amount_paid_currency \
                    and amount_paid_currency != currency:
                # Cash stated in another currency is not cash
                # in this deal's currency: "IDR 4000" paid on
                # a USD deal counted as $4,000 collected.
                problems.append(
                    f"the amount paid {raw['amount_paid']!r} is "
                    f"in {amount_paid_currency} but the deal is "
                    f"in {currency}, so it cannot count toward "
                    f"collected; convert it first, or fix the "
                    f"currency")
            deal_id = raw.get("deal_id") or None
            person_id = raw.get("person_id") or None
            for label, rid in (("deal id", deal_id),
                               ("person id", person_id)):
                if rid and not re.fullmatch(
                        r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}", rid):
                    problems.append(
                        f"the {label} {rid!r} does not read as an "
                        f"id (letters, digits, - and _ only)")
            if problems:
                report["bad_rows"].append({
                    "row": row_no,
                    "reason": f"row {row_no} was not imported: "
                              + "; ".join(problems)})
                report["skipped_bad"] += 1
                continue
            if not stage_since and stage in TERMINAL \
                    and close_date and close_date <= \
                    getattr(self, "_import_today", close_date):
                # A closed deal's close date is when it closed.
                # Stamping import day instead made the first
                # weekly review claim old wins as this week's,
                # win rate and period-target credit included.
                stage_since = close_date
            row_data = {
                "person": person_name, "company": raw.get("company")
                or None, "email": email, "title": title,
                "stage": stage,
                # Blank stage defaults to discovery for a new deal
                # only; on a merge it states nothing, so a sync
                # file with an empty stage cell must not demote
                # the deal on file (or read as reopening a won
                # one). Status won/lost, or a stage named in the
                # status column, does state a stage; status open
                # alone does not.
                "stage_stated": bool(
                    stage_word or status_word in ("won", "lost")
                    or (status_word
                        and _import_stage(status_word) is not None)),
                "amount": amount,
                "currency": currency,
                "currency_stated": bool(
                    (raw.get("currency") or "").strip()
                    or amount_currency or currency_inherited),
                "next_action": raw.get("next_action") or None,
                "due_date": due_date, "close_date": close_date,
                "payment_status": payment_status,
                # Derived uninvoiced (won, no payment column) is a
                # fill for new deals, never a sync overwrite of a
                # stated invoiced/paid state on file.
                "payment_status_stated": bool(
                    payment_word or invoice_due_date),
                "amount_paid": amount_paid,
                "invoice_due_date": invoice_due_date,
                "champion": raw.get("champion") or None,
                "economic_buyer": raw.get("economic_buyer") or None,
                "lost_reason": raw.get("lost_reason") or None,
                "last_touched": last_touched,
                "snoozed_until": snoozed_until,
                "stage_since": stage_since,
                "sources": raw.get("sources") or None,
                "contact_only": contact_only,
                "deal_id": deal_id, "person_id": person_id}
            self._import_one(row_no, row_data, base, report)
        if update and _preexisting:
            # Sync bark 2026-12-24: deleting a won row from the
            # spreadsheet and importing --update reported only
            # skipped rows; the $6,000 won deal stayed with no
            # mention. A sync never deletes on absence (a partial
            # file must not wipe the pipeline), but it must name
            # every store deal no row matched, so a deliberate
            # deletion is a visible decision, not silent money.
            seen = self._import_seen_deals
            report["absent_from_file"] = [
                d for d in _preexisting
                if d["deal_id"] not in seen]

    def _import_one(self, row_no, row, base, report):
        src = f"import:{base}:row{row_no}"
        deal_id = row.get("deal_id")
        person_id = row.get("person_id")
        if person_id:
            # The id is the identity. Same-name contacts stay
            # distinct, and a renamed contact is still themselves.
            person = next((p for p in self.data["people"]
                           if p["id"] == person_id), None)
            ambiguous = False
            if person is not None and norm(row["person"]) not in (
                    [norm(person["name"])]
                    + [norm(a) for a in person.get("aliases", [])]):
                report["warnings"].append({
                    "row": row_no,
                    "message": f"row {row_no}: person id "
                               f"{person_id} is {person['name']} on "
                               f"file, the file says "
                               f"{row['person']!r}; the name on file "
                               f"stays"})
        else:
            person, ambiguous, _ = self._resolve_person(
                row["person"], row["email"], row["company"])
        if ambiguous and row["email"] and row["company"]:
            # Two customers can share a name. A row that states an
            # email nobody on file has and a company different from
            # every same-name contact is a distinct person stated by
            # the owner, not a guess. Anything weaker stays skipped.
            same_name = [p for p in self.data["people"]
                         if norm(p["name"]) == norm(row["person"])
                         or norm(row["person"]) in
                         [norm(a) for a in p["aliases"]]]
            email_known = any(
                isinstance(p.get("email"), str)
                and p["email"].strip().lower() == row["email"]
                for p in self.data["people"])
            if same_name and not email_known and all(
                    norm(p.get("company")) != norm(row["company"])
                    for p in same_name):
                person, ambiguous = None, False
        if ambiguous and row["email"]:
            # A contact who changed email between exports is not
            # two customers when exactly one same-name contact owns
            # a deal with this row's title and the company does not
            # contradict them. The email then flows through the
            # normal conflict/--update naming instead of the row
            # dying as ambiguous with advice to add the email that
            # is already in the file.
            owners = []
            for cand in self.data["people"]:
                if norm(cand["name"]) != norm(row["person"]) and \
                        norm(row["person"]) not in \
                        [norm(a) for a in cand.get("aliases", [])]:
                    continue
                if row["company"] and cand.get("company") and \
                        norm(cand["company"]) != norm(row["company"]):
                    continue
                if any(d["person_id"] == cand["id"] and
                       norm(d["title"]) == norm(row["title"])
                       for d in self.data["deals"]):
                    owners.append(cand)
            email_owner = [q for q in self.data["people"]
                           if isinstance(q.get("email"), str)
                           and q["email"].strip().lower()
                           == row["email"]]
            if len(owners) == 1 and not email_owner:
                person, ambiguous = owners[0], False
        if ambiguous:
            report["skipped"].append({
                "row": row_no, "person": row["person"],
                "title": row["title"],
                "reason": f"row {row_no} was not imported: more "
                          f"than one contact could be "
                          f"{row['person']}, so importing it could "
                          f"mix two customers. Add an email or "
                          f"company that tells them apart, then "
                          f"import again"})
            report["skipped_bad"] += 1
            return
        if row.get("contact_only"):
            # Restore the contact, invent no deal. Re-importing the
            # same export finds them by id and changes nothing.
            if person is None:
                sources = [_decode_source_id(x.strip())
                           for x in (row.get("sources") or "").split(";")
                           if x.strip()] or [src]
                person = {"id": person_id or self._id("p"),
                          "name": row["person"], "aliases": [],
                          "email": row["email"],
                          "company": row["company"],
                          "sources": sources}
                self.data["people"].append(person)
                self._bump_seq_past("p", person["id"])
                report["created_people"] += 1
                report["created"].append(
                    {"row": row_no, "person": person["name"],
                     "title": None, "new_person": True})
                return
            filled, conflicts, updated = self._import_fill_person(
                person, row, src, deal=None,
                update=getattr(self, "_import_update", False))
            report["conflicts"] = report.get("conflicts", 0) + \
                len(conflicts)
            if filled or updated:
                if src not in person["sources"]:
                    person["sources"].append(src)
                report["merged"] += 1
                report["merged_rows"].append({
                    "row": row_no, "person": person["name"],
                    "title": None, "filled": filled,
                    "updated": updated, "conflicts": conflicts})
            else:
                report["skipped_duplicates"] += 1
                reason = (f"row {row_no} already exists as the "
                          f"contact {person['name']}, so it was "
                          f"skipped")
                if conflicts:
                    reason += "; " + "; ".join(conflicts)
                report["skipped"].append(
                    {"row": row_no, "person": person["name"],
                     "title": None, "reason": reason})
            return
        deal = None
        retitled = False
        if deal_id:
            existing = next((d for d in self.data["deals"]
                             if d["id"] == deal_id), None)
            if existing is not None:
                owner = self._people_by_id()[existing["person_id"]]
                if person is None or \
                        person["id"] != existing["person_id"] or \
                        norm(row["title"]) != norm(existing["title"]):
                    report["skipped"].append({
                        "row": row_no, "person": row["person"],
                        "title": row["title"],
                        "reason": f"row {row_no} was not imported: "
                                  f"deal id {deal_id} already "
                                  f"belongs to {owner['name']} / "
                                  f"{existing['title']}, so "
                                  f"importing it as "
                                  f"{row['person']} / "
                                  f"{row['title']} could mix two "
                                  f"records. Remove the deal_id "
                                  f"column to import it as a new "
                                  f"deal, then import again"})
                    report["skipped_bad"] += 1
                    return
                self._import_merge(row_no, row, src, person,
                                   existing, report)
                return
            # A new deal_id is a new deal, even when the same
            # person already has a deal with this title. Title
            # matching below is only for files without ids.
        elif person is not None:
            index = getattr(self, "_import_deal_index", None) or {}
            title_key = (person["id"], norm(row["title"]))
            if title_key in index and index[title_key] is None:
                report["skipped"].append({
                    "row": row_no, "person": row["person"],
                    "title": row["title"],
                    "reason": f"row {row_no} was not imported: "
                              f"{person['name']} has more than one "
                              f"deal titled {row['title']!r} and "
                              f"the row carries no deal_id, so "
                              f"importing it could merge into the "
                              f"wrong one. Add the deal_id column "
                              f"from a NextAction export, then "
                              f"import again"})
                report["skipped_bad"] += 1
                return
            deal = index.get(title_key)
            if deal is None:
                # Chat-created deals are "Untitled deal"; the same
                # deal arriving from an incumbent with a real title
                # must merge, not double-count the pipeline. Match
                # on person plus amount, currency, and compatible
                # due date and stage, only when exactly one
                # candidate fits and one side is untitled.
                def compatible(d):
                    return (
                        (norm(d["title"]) == norm("Untitled deal"))
                        != (norm(row["title"]) == norm("Untitled deal"))
                        and row["amount"] is not None
                        and d["amount"] == row["amount"]
                        and d.get("currency", "USD") == row["currency"]
                        and (not d["due_date"] or not row["due_date"]
                             or d["due_date"] == row["due_date"])
                        and (not d.get("close_date")
                             or not row.get("close_date")
                             or d["close_date"] == row["close_date"])
                        and d["stage"] == row["stage"])
                cands = [d for d in self.data["deals"]
                         if d["person_id"] == person["id"]
                         and compatible(d)]
                if len(cands) == 1:
                    deal = cands[0]
                    if norm(deal["title"]) == norm("Untitled deal"):
                        deal["title"] = row["title"]
                        deal["facts"].append(
                            {"field": "deal_title",
                             "value": row["title"],
                             "source_msg_id": src})
                        retitled = True
                        index[(person["id"], norm(row["title"]))] = deal
                elif len(cands) > 1:
                    report["skipped"].append({
                        "row": row_no, "person": row["person"],
                        "title": row["title"],
                        "reason": f"row {row_no} was not imported: "
                                  f"it could match more than one "
                                  f"untitled deal for "
                                  f"{person['name']} with the same "
                                  f"amount, so importing it could "
                                  f"double-count. Title the deals "
                                  f"first, then import again"})
                    report["skipped_bad"] += 1
                    return
        if deal is not None:
            self._import_merge(row_no, row, src, person, deal, report,
                               retitled=retitled)
            return
        created_person = person is None
        if created_person:
            person = {"id": person_id or self._id("p"),
                      "name": row["person"],
                      "aliases": [], "email": row["email"],
                      "company": row["company"], "sources": [src]}
            self.data["people"].append(person)
            self._bump_seq_past("p", person["id"])
            report["created_people"] += 1
        else:
            _filled, conflicts, _upd = self._import_fill_person(
                person, row, src, deal=None,
                update=getattr(self, "_import_update", False))
            report["conflicts"] = report.get("conflicts", 0) + \
                len(conflicts)
            for conflict in conflicts:
                report["warnings"].append(
                    {"row": row_no,
                     "message": f"row {row_no}: {conflict}"})
        deal = {"id": deal_id or self._id("d"),
                "person_id": person["id"],
                "company": row["company"],
                "title": row["title"], "stage": row["stage"],
                "amount": row["amount"],
                "amount_history": ([{"amount": row["amount"],
                                     "source_msg_id": src}]
                                   if row["amount"] is not None
                                   else []),
                "next_action": row["next_action"],
                "due_date": row["due_date"],
                "close_date": row.get("close_date"),
                "payment_status": row.get("payment_status"),
                "amount_paid": row.get("amount_paid"),
                "invoice_due_date": row.get("invoice_due_date"),
                "champion": row.get("champion"),
                "economic_buyer": row.get("economic_buyer"),
                "stage_since": row.get("stage_since")
                or getattr(self, "_import_today", None)
                or owner_today().isoformat(),
                "lost_reason": row["lost_reason"],
                "snoozed_until": row.get("snoozed_until"),
                "last_touched": row.get("last_touched"),
                "currency": row["currency"], "facts": [],
                "imported_on": getattr(self, "_import_today", None)
                or owner_today().isoformat()}

        def fact(field, value):
            if value is not None:
                deal["facts"].append(
                    {"field": field, "value": value,
                     "source_msg_id": src,
                     "on": deal["imported_on"]})
        fact("person", row["person"])
        fact("company", row["company"])
        fact("email", row["email"])
        fact("deal_title", row["title"])
        fact("stage", row["stage"])
        fact("amount", row["amount"])
        if row["currency"] != "USD" or row["amount"] is not None:
            fact("currency", row["currency"])
        fact("next_action", row["next_action"])
        fact("due_date", row["due_date"])
        fact("close_date", row.get("close_date"))
        fact("payment_status", row.get("payment_status"))
        fact("amount_paid", row.get("amount_paid"))
        fact("invoice_due_date", row.get("invoice_due_date"))
        fact("champion", row.get("champion"))
        fact("economic_buyer", row.get("economic_buyer"))
        fact("lost_reason", row["lost_reason"])
        fact("snoozed_until", row.get("snoozed_until"))
        fact("stage_since", row.get("stage_since"))
        fact("last_touched", row.get("last_touched"))
        fact("imported_sources", row["sources"])
        self.data["deals"].append(deal)
        self._bump_seq_past("d", deal["id"])
        index = getattr(self, "_import_deal_index", None)
        if index is not None:
            # First deal with a title keeps the title slot; a
            # same-title sibling is reachable by its deal_id, and
            # the slot turns ambiguous for id-less rows.
            title_key = (person["id"], norm(row["title"]))
            if title_key in index and index[title_key] is not deal:
                index[title_key] = None
            else:
                index[title_key] = deal
        seen = getattr(self, "_import_seen_deals", None)
        if seen is not None:
            seen.setdefault(
                deal["id"],
                (row_no,
                 row["stage"] if row.get("stage_stated", True)
                 else None,
                 row["amount"]))
        report["created_deals"] += 1
        report["created"].append({"row": row_no,
                                  "person": person["name"],
                                  "title": row["title"],
                                  "new_person": created_person})

    def _import_fill_person(self, person, row, src, deal,
                            update=False):
        """Fill a missing company/email from an import row. Returns
        (filled, conflicts, updated) in owner wording. Overwrites
        only when the owner asked for --update sync."""
        filled, conflicts, updated = [], [], []
        for field in ("company", "email"):
            incoming, stored = row[field], person.get(field)
            if not incoming:
                continue
            if not stored:
                person[field] = incoming
                filled.append(field)
                if deal is not None:
                    deal["facts"].append(
                        {"field": field, "value": incoming,
                         "source_msg_id": src})
            elif norm(stored) != norm(incoming):
                if update:
                    person[field] = incoming
                    updated.append(
                        f"{field} {stored!r} to {incoming!r}")
                    if deal is not None:
                        deal["facts"].append(
                            {"field": field, "value": incoming,
                             "source_msg_id": src})
                else:
                    conflicts.append(
                        f"the {field} on file is {stored!r}, the "
                        f"file says {incoming!r}; the one on file "
                        f"stays")
        return filled, conflicts, updated

    def _import_merge(self, row_no, row, src, person, deal, report,
                      retitled=False):
        update = getattr(self, "_import_update", False)
        if not row.get("stage_stated", True):
            # A blank stage cell states nothing: merge as the
            # stage on file, never as the discovery default.
            row = dict(row, stage=deal["stage"])
        seen = getattr(self, "_import_seen_deals", None)
        if seen is None:
            seen = self._import_seen_deals = {}
        first = seen.get(deal["id"])
        if first is not None and (
                (first[1] is not None
                 and row.get("stage_stated", True)
                 and first[1] != row["stage"])
                or first[2] != row["amount"]):
            # Duplicate rows for one deal inside a single file
            # that disagree on stage or amount are a broken
            # export, not a sequence: last-wins flipped a won
            # deal to lost at $999 in dogfood. Keep the first
            # row's result and name the disagreement.
            report["skipped"].append({
                "row": row_no, "person": person["name"],
                "title": deal["title"],
                "reason": f"row {row_no} was not imported: rows "
                          f"{first[0]} and {row_no} both describe "
                          f"{person['name']} / {deal['title']} but "
                          f"disagree (stage {first[1]}, amount "
                          f"{first[2]} against stage "
                          f"{row['stage']}, amount "
                          f"{row['amount']}), so the later row "
                          f"changed nothing. Fix the duplicate in "
                          f"the file, then import again"})
            report["skipped_bad"] += 1
            report["conflicts"] = report.get("conflicts", 0) + 1
            return
        seen.setdefault(
            deal["id"],
            (row_no,
             row["stage"] if row.get("stage_stated", True) else None,
             row["amount"]))
        if update and deal["stage"] in ("won", "lost") and \
                row["stage"] != deal["stage"]:
            # A stale export must not reopen or flip a closed
            # deal. Chat corrections can reopen with the owner
            # saying so; a sync file cannot.
            report["skipped"].append({
                "row": row_no, "person": person["name"],
                "title": deal["title"],
                "reason": f"row {row_no} was not imported: "
                          f"{person['name']} / {deal['title']} is "
                          f"already {deal['stage']} on file and "
                          f"the file says {row['stage']}; a sync "
                          f"never reopens or flips a closed deal, "
                          f"so nothing from this row changed. If "
                          f"the close itself was wrong, correct "
                          f"it in chat first, then import again"})
            report["skipped_bad"] += 1
            report["conflicts"] = report.get("conflicts", 0) + 1
            return
        paid_on_file = float(deal.get("amount_paid") or 0.0)
        cash_guard = None
        if update and paid_on_file > 0 \
                and row.get("currency_stated") \
                and row["currency"] != deal.get("currency", "USD"):
            # Relabelling the currency relabels cash already
            # recorded: $4,000 collected became IDR 4,000
            # collected in dogfood. A sync file cannot do
            # that; the owner correcting the currency in
            # chat, with the cash named, can.
            cash_guard = (
                f"{person['name']} / {deal['title']} already "
                f"has {_fmt_money(paid_on_file, deal.get('currency', 'USD'))} "
                f"recorded as paid and the file says the deal "
                f"is in {row['currency']}; a sync never "
                f"relabels recorded cash, so nothing from "
                f"this row changed. If the currency itself "
                f"was wrong, correct it in chat first, then "
                f"import again")
        elif update and (row.get("payment_status_stated")
                         or row.get("amount_paid") is not None):
            result_status = row.get("payment_status") \
                if row.get("payment_status_stated") \
                else deal.get("payment_status")
            result_paid = row.get("amount_paid") \
                if row.get("amount_paid") is not None \
                else deal.get("amount_paid")
            result_amount = row.get("amount") \
                if row.get("amount") is not None \
                else deal.get("amount")
            if result_status == "paid" \
                    and result_paid is not None \
                    and result_amount is not None \
                    and float(result_paid) \
                    < float(result_amount) - 0.005:
                # Stating "paid" (or lowering the cash) on a
                # part-paid deal invents the balance as
                # collected and drops the chase.
                cash_guard = (
                    f"{person['name']} / {deal['title']} "
                    f"would read paid in full with only "
                    f"{_fmt_num(float(result_paid))} of "
                    f"{_fmt_num(float(result_amount))} paid, "
                    f"so collected would invent the "
                    f"difference; nothing from this row "
                    f"changed. Mark it invoiced for a part "
                    f"payment, or state the full amount paid")
        if cash_guard:
            report["skipped"].append({
                "row": row_no, "person": person["name"],
                "title": deal["title"],
                "reason": f"row {row_no} was not imported: "
                          + cash_guard})
            report["skipped_bad"] += 1
            report["conflicts"] = report.get("conflicts", 0) + 1
            return
        filled, conflicts, updated = self._import_fill_person(
            person, row, src, deal, update=update)
        cleared = set()
        if retitled:
            filled.append("deal title")

        def set_field(field, value, label=None):
            old = deal.get(field)
            deal[field] = value
            deal["facts"].append({"field": field, "value": value,
                                  "source_msg_id": src})
            updated.append(f"{label or field} {old!r} to {value!r}")

        # Currency fills only while no amount is stored: with an
        # amount on file the stored currency is part of that fact.
        # --update sync is the one exception, and it names both.
        if deal["amount"] is None and row["amount"] is not None:
            deal["amount"] = row["amount"]
            deal["amount_history"].append(
                {"amount": row["amount"], "source_msg_id": src})
            deal["facts"].append({"field": "amount",
                                  "value": row["amount"],
                                  "source_msg_id": src})
            filled.append("amount")
            if deal.get("currency", "USD") != row["currency"]:
                deal["currency"] = row["currency"]
                deal["facts"].append({"field": "currency",
                                      "value": row["currency"],
                                      "source_msg_id": src})
                filled.append("currency")
        elif row["amount"] is not None and \
                deal["amount"] != row["amount"]:
            paid_on_file = float(deal.get("amount_paid") or 0.0)
            paid_full_file = deal.get("payment_status") == "paid" \
                and paid_on_file >= float(deal["amount"]) - 0.005
            if update and paid_on_file > 0 and \
                    not paid_full_file and \
                    row["amount"] < paid_on_file - 0.005:
                # Cash already recorded as paid bounds the total
                # here too: a sync row below it would hide an
                # overpayment and keep chasing the customer.
                conflicts.append(
                    f"the file amount {_fmt_num(row['amount'])} "
                    f"is below the {_fmt_num(paid_on_file)} "
                    f"already recorded as paid, so the amount on "
                    f"file ({_fmt_num(deal['amount'])}) stays; "
                    f"the difference would be a refund or credit "
                    f"owed, not a sync update")
            elif update:
                old = deal["amount"]
                deal["amount"] = row["amount"]
                deal["amount_history"].append(
                    {"amount": row["amount"], "source_msg_id": src})
                deal["facts"].append({"field": "amount",
                                      "value": row["amount"],
                                      "source_msg_id": src})
                updated.append(
                    f"amount {_fmt_num(old)} to {_fmt_num(row['amount'])}")
                paid_now = float(deal.get("amount_paid") or 0.0)
                if paid_now > 0 and \
                        deal.get("payment_status") == "paid" and \
                        paid_now >= float(old) - 0.005 and \
                        row["amount"] < float(old):
                    deal["amount_paid"] = row["amount"]
                elif paid_now > 0 and \
                        abs(row["amount"] - paid_now) <= 0.005 and \
                        deal.get("payment_status") != "paid":
                    deal["payment_status"] = "paid"
                    deal["invoice_due_date"] = None
                    _clear_paid_chase(deal)
                    updated.append(
                        "payment status settled paid in full by "
                        "the amount already paid; chase cleared")
                elif paid_now > 0 and row["amount"] > paid_now:
                    if deal.get("payment_status") == "paid":
                        deal["payment_status"] = "uninvoiced"
                        updated.append(
                            "payment status 'paid' to 'uninvoiced' "
                            "(corrected total above the amount "
                            "already paid)")
                    if not deal.get("next_action") or \
                            (deal.get("next_action") or "").lower() \
                            .startswith("collect"):
                        deal["next_action"] = (
                            "Collect "
                            f"{_fmt_money(row['amount'] - paid_now, deal.get('currency', 'USD'))}"
                            " balance")
                if deal.get("currency", "USD") != row["currency"]:
                    set_field("currency", row["currency"])
            else:
                conflicts.append(
                    f"the amount on file is {_fmt_num(deal['amount'])}, "
                    f"the file says {_fmt_num(row['amount'])}; the one "
                    f"on file stays")
        elif row["amount"] is not None and \
                deal.get("currency", "USD") != row["currency"]:
            if update:
                set_field("currency", row["currency"])
            else:
                conflicts.append(
                    f"the currency on file is "
                    f"{deal.get('currency', 'USD')}, the file says "
                    f"{row['currency']}; the one on file stays")
        if deal["stage"] != row["stage"]:
            if update:
                set_field("stage", row["stage"])
                deal["stage_since"] = (
                    row.get("stage_since")
                    or getattr(self, "_import_today", None)
                    or owner_today().isoformat())
                if row["stage"] in ("won", "lost") and \
                        not row.get("next_action"):
                    # Terminal stage clears the pre-close promise,
                    # same as closing in chat; a next action the
                    # file itself states (kickoff, invoice) stays.
                    for field in ("next_action", "due_date",
                                  "snoozed_until"):
                        if deal.get(field):
                            deal[field] = None
                            cleared.add(field)
                            updated.append(
                                f"{field.replace('_', ' ')} cleared "
                                f"(deal {row['stage']})")
            else:
                conflicts.append(
                    f"the stage on file is {deal['stage']}, the "
                    f"file says {row['stage']}; the one on file "
                    f"stays")
        for field, label in (("next_action", "next action"),
                             ("due_date", "due date"),
                             ("close_date", "close date"),
                             ("payment_status", "payment status"),
                             ("amount_paid", "amount paid"),
                             ("invoice_due_date", "invoice due date"),
                             ("champion", "champion"),
                             ("economic_buyer", "economic buyer"),
                             ("lost_reason", "lost reason"),
                             ("snoozed_until", "snoozed until"),
                             ("last_touched", "last activity date"),
                             ("stage_since", "stage since")):
            incoming = row.get(field)
            if field == "payment_status" and \
                    not row.get("payment_status_stated") and \
                    deal.get(field):
                continue
            if not incoming or field in cleared:
                # A date the terminal-stage sync just cleared is
                # the pre-close promise, not a fresh obligation;
                # the file stating it again must not resurrect it.
                continue
            if not deal.get(field):
                deal[field] = incoming
                deal["facts"].append({"field": field,
                                      "value": incoming,
                                      "source_msg_id": src})
                filled.append(field)
            elif deal[field] != incoming:
                if update:
                    set_field(field, incoming, label)
                else:
                    conflicts.append(
                        f"the {label} on file is {deal[field]!r}, "
                        f"the file says {incoming!r}; the one on "
                        f"file stays")
        report["conflicts"] = report.get("conflicts", 0) + \
            len(conflicts)
        if filled or updated:
            if src not in person["sources"]:
                person["sources"].append(src)
            report["merged"] += 1
            report["merged_rows"].append({
                "row": row_no, "person": person["name"],
                "title": deal["title"], "filled": filled,
                "updated": updated, "conflicts": conflicts})
        else:
            # A duplicate row mutates nothing, which is what makes
            # re-running the same import a no-op.
            report["skipped_duplicates"] += 1
            reason = (f"row {row_no} already exists as "
                      f"{person['name']} / {deal['title']}, so it "
                      f"was skipped")
            if conflicts:
                reason += "; " + "; ".join(conflicts)
            report["skipped"].append({"row": row_no,
                                      "person": person["name"],
                                      "title": deal["title"],
                                      "reason": reason})

    def export_markdown(self, today):
        today = parse_date(today)
        esc = _esc_md
        t = self.totals(today)
        lines = [f"# Pipeline, {_fmt_date(today, year=True)}", ""]
        if len(t["by_currency"]) > 1:
            for cur, b in sorted(t["by_currency"].items()):
                lines.append(
                    f"Open ({cur}): "
                    f"{_fmt_money(b['open_pipeline'], cur)}. "
                    f"Won: {_fmt_money(b['won'], cur)} (collected "
                    f"{_fmt_money(b['collected'], cur)}, outstanding "
                    f"{_fmt_money(b['outstanding'], cur)}). "
                    f"Lost: {_fmt_money(b['lost'], cur)}.")
        else:
            cur = next(iter(t["by_currency"]), "USD")
            lines.append(f"Open: {_fmt_money(t['open_pipeline'], cur)} "
                         f"across {t['open_deals']} deal"
                         + ("" if t['open_deals'] == 1 else "s")
                         + f". Won: {_fmt_money(t['won'], cur)} "
                         f"(collected {_fmt_money(t['collected'], cur)}, "
                         f"outstanding "
                         f"{_fmt_money(t['outstanding'], cur)}). "
                         f"Lost: {_fmt_money(t['lost'], cur)}.")
        restore_line = ("Markdown is a reading view, not a restore "
                        "file. The CSV export restores the deals; "
                        "the store JSON restores everything.")
        gaps = self.csv_restore_gaps()
        if gaps:
            restore_line += (" A CSV restore would not bring back "
                             + ", ".join(gaps)
                             + "; use backup for a full restore.")
        lines.append(restore_line)

        def amount(r):
            return _money_display(r)

        def sources(deal_id):
            deal = next(d for d in self.data["deals"]
                        if d["id"] == deal_id)
            return "; ".join(sorted({f["source_msg_id"]
                                     for f in deal["facts"]}))

        def table(rows, dated=True):
            # A Deal title column of nothing but the stored
            # "Untitled deal" placeholder is width without
            # information; it appears only when a row in this
            # table carries a title a human actually gave.
            show_title = any(_real_title(r["title"]) for r in rows)
            head = ("| Person | Company |"
                    + (" Deal title |" if show_title else "")
                    + " Stage | Amount | Next action |"
                    + (" Due |" if dated else "") + " Sources |")
            rule = ("|---|---|" + ("---|" if show_title else "")
                    + "---|---|---|" + ("---|" if dated else "")
                    + "---|")
            out = ["", head, rule]
            for r in rows:
                flag = (f" ({r['days_overdue']}d overdue)"
                        if dated and r.get("days_overdue", 0) > 0 else "")
                if r.get("close_date"):
                    flag += f" · closes {_fmt_date(r['close_date'])}"
                flag += self._risk_bits(r)
                if r.get("payment_status") \
                        and r.get("obligation") != "invoice":
                    flag += f" · {r['payment_status']}"
                    if r.get("invoice_due_date"):
                        flag += (" invoice due "
                                 + _fmt_date(r["invoice_due_date"]))
                if r.get("lost_reason"):
                    flag += f" · lost because: {esc(r['lost_reason'])}"
                if r.get("snoozed_until") and \
                        parse_date(r["snoozed_until"]) > today:
                    flag += (" · snoozed until "
                             + _fmt_date(r["snoozed_until"]))
                    if not dated and r.get("due_date"):
                        flag += f" · due {_fmt_date(r['due_date'])}"
                if r.get("also_next_action"):
                    flag += (f" · also {esc(r['also_next_action'])}"
                             + (f" due {_fmt_date(r['also_due_date'])}"
                                if r.get("also_due_date") else ""))
                out.append(
                    f"| {esc(r['person'])} | {esc(r['company'])} | "
                    + (f"{esc(_real_title(r['title']) or '')} | "
                       if show_title else "")
                    + f"{r['stage'].title()} | {amount(r)} | "
                    f"{esc(r['next_action'])}"
                    # Undated/closed tables have no Due cell, so the
                    # flag rides on the next-action cell instead of
                    # being computed and dropped.
                    + ("" if dated else
                       flag if r.get("next_action")
                       else flag.removeprefix(" · ")) + " |"
                    + (f" {_fmt_date(r['due_date'])}{flag} |"
                       if dated else "")
                    + f" {esc(sources(r['deal_id']))} |")
            return out

        dated = self.queue(today)
        if dated:
            lines += table(dated)
        unscheduled = self.unscheduled(today)
        if unscheduled:
            lines += ["", "## Unscheduled open deals"]
            lines += table(unscheduled, dated=False)
        # Sections partition the pipeline: a won deal with a dated
        # next action already sits in the dated table above, so the
        # closed section lists only the rest. Listing it twice made
        # the rows double-count against the totals line.
        snoozed = [self._deal_row(d) for d in self.data["deals"]
                   if d["stage"] != "lost" and d.get("snoozed_until")
                   and parse_date(d["snoozed_until"]) > today
                   and d["id"] not in
                   {r["deal_id"] for r in dated + unscheduled}]
        if snoozed:
            lines += ["", f"## Snoozed deals ({len(snoozed)})"]
            lines += table(snoozed, dated=False)
        listed = {r["deal_id"]
                  for r in dated + unscheduled + snoozed}
        for stage, heading in (("won", "Won"), ("lost", "Lost")):
            closed = [self._deal_row(d) for d in self.data["deals"]
                      if d["stage"] == stage and d["id"] not in listed]
            if closed:
                rest = (" not listed above" if any(
                    d["stage"] == stage and d["id"] in listed
                    for d in self.data["deals"]) else "")
                lines += ["", f"## {heading} deals{rest} ({len(closed)})"]
                lines += table(closed, dated=False)
        if self.data["questions"]:
            lines += ["", "## Needs your answer"] + \
                     [f"- {esc(q['question'])} (source {esc(q['source_msg_id'])})"
                      for q in self.data["questions"]]
        return "\n".join(lines) + "\n"

def import_report_markdown(report):
    """Owner-readable import report: counts first, then every row
    that needs the owner's eyes, in row order, in plain words.
    File names, column names, and cell values are untrusted text
    and are escaped like every other markdown surface."""
    esc = _esc_md
    if not report.get("ok") and report.get("error"):
        return esc(report["error"]) + "\n"
    lines = []
    if report["dry_run"]:
        lines.append(f"Dry run for {esc(report['file'])}: nothing was "
                     f"written. A real import would do this:")
    elif report["changed"]:
        lines.append(f"Imported {esc(report['file'])}:")
    else:
        lines.append(f"Nothing new imported from {esc(report['file'])}:")
    lines.append(
        f"- {report['created_deals']} new deal"
        f"{'s' if report['created_deals'] != 1 else ''} "
        f"({report['created_people']} new contact"
        f"{'s' if report['created_people'] != 1 else ''})")
    lines.append(f"- {report['merged']} existing deal"
                 f"{'s' if report['merged'] != 1 else ''} filled in "
                 f"from the file")
    lines.append(f"- {report['skipped_duplicates']} row"
                 f"{'s' if report['skipped_duplicates'] != 1 else ''} "
                 f"skipped as already there")
    if report["skipped_bad"]:
        lines.append(f"- {report['skipped_bad']} row"
                     f"{'s' if report['skipped_bad'] != 1 else ''} "
                     f"not imported, listed below")
    if report.get("date_format_inferred"):
        _fmt = ("month/day/year" if
                report["date_format_inferred"] == "mdy"
                else "day/month/year")
        lines.append(f"- Dates read as {_fmt}: the file's own "
                     f"unambiguous dates prove that format, so "
                     f"no rerun with --date-format was needed")
    if report["ignored_columns"]:
        lines.append("- Columns ignored: " + ", ".join(
            f"{esc(c['column'])} ({esc(c['reason'])})"
            for c in report["ignored_columns"]))
    entries = []
    for entry in report["merged_rows"]:
        if entry.get("updated"):
            title = _real_title(entry["title"])
            entries.append((entry["row"],
                            f"Row {entry['row']} "
                            f"({esc(entry['person'])}"
                            + (f" / {esc(title)}" if title else "")
                            + "): updated "
                            + "; ".join(esc(u)
                                        for u in entry["updated"])))
        if entry["conflicts"]:
            title = _real_title(entry["title"])
            entries.append((entry["row"],
                            f"Row {entry['row']} "
                            f"({esc(entry['person'])}"
                            + (f" / {esc(title)}" if title else "")
                            + "): "
                            + "; ".join(esc(c)
                                        for c in entry["conflicts"])))
    for entry in report["skipped"]:
        entries.append((entry["row"], esc(entry["reason"])))
    for entry in report["bad_rows"]:
        entries.append((entry["row"], esc(entry["reason"])))
    for entry in report["warnings"]:
        entries.append((entry["row"], esc(entry["message"])))
    for _row, text in sorted(entries, key=lambda e: e[0]):
        lines.append(f"- {text}")
    absent = report.get("absent_from_file") or []
    if absent:
        def _absent_label(d):
            title = _real_title(d["title"])
            money = (f", {_fmt_money(d['amount'], d['currency'])}"
                     if d.get("amount") is not None else "")
            return (f"{esc(d['person'])}"
                    + (f" / {esc(title)}" if title else "")
                    + f" ({esc(d['stage'])}{money})")
        shown = "; ".join(_absent_label(d) for d in absent[:10])
        more = (f"; and {len(absent) - 10} more"
                if len(absent) > 10 else "")
        lines.append(
            f"- {len(absent)} deal"
            f"{'s' if len(absent) != 1 else ''} on file "
            f"{'were' if len(absent) != 1 else 'was'} not in "
            f"this file and {'were' if len(absent) != 1 else 'was'} "
            f"kept, not deleted: {shown}{more}. A sync never "
            f"deletes on absence; delete a deal in chat if it "
            f"should really go")
    if report.get("conflicts") and not report.get("update"):
        lines.append("Differences above kept the values on file. "
                     "If the file is the fresher record, run the "
                     "same import with --update to take the file's "
                     "values instead; every change is named and "
                     "one undo reverses the whole sync.")
    if report["dry_run"]:
        lines.append("Run the same command without --dry-run to "
                     "import for real.")
    elif report["changed"]:
        lines.append("The whole import is one change: undo reverses "
                     "it and restores the store from before.")
    else:
        lines.append("Nothing changed, so there is nothing new to "
                     "undo.")
    return "\n".join(lines) + "\n"

def main(argv=None):
    try:
        _owner_zone()
    except ValueError as exc:
        print(_json_dumps({"ok": False, "error": str(exc)}))
        return 2
    ap = argparse.ArgumentParser(prog="nextaction")
    ap.add_argument("--store", default="nextaction-store.json")
    sub = ap.add_subparsers(dest="cmd", required=True)
    ap_apply = sub.add_parser("apply", help="apply one event JSON from stdin")
    ap_apply.add_argument("--today", default=None,
                          help="date the message arrived, YYYY-MM-DD; "
                               "defaults to today")
    ap_apply.add_argument("--owner-channel", action="store_true",
                          help="this apply comes from the owner's own "
                               "words, not a forwarded message; only "
                               "then do owner_confirmed and a "
                               "closing/reopening correction count")
    q = sub.add_parser("queue", help="ranked follow-ups")
    q.add_argument("--today", default=owner_today().isoformat())
    q.add_argument("--format", choices=["json", "md", "relay"],
                   default="md",
                   help="md (default) is the chat-readable queue; "
                        "relay wraps it for verbatim copy; json is "
                        "the full structured queue")
    q.add_argument("--limit", type=int, default=20,
                   help="dated rows to show; 0 shows the full queue")
    q.add_argument("--offset", type=int, default=0,
                   help="skip this many dated rows (next page)")
    dg = sub.add_parser("digest", help="one-screen morning digest")
    dg.add_argument("--today", default=owner_today().isoformat())
    dg.add_argument("--stale-days", type=int, default=14)
    dg.add_argument("--format", choices=["json", "md", "relay"],
                    default="md",
                    help="relay wraps the exact markdown in a JSON "
                         "relay field for the agent to copy verbatim")
    se = sub.add_parser("search", help="find a person or deal by partial name")
    se.add_argument("query", nargs="+")
    se.add_argument("--today", default=owner_today().isoformat())
    se.add_argument("--format", choices=["json", "md", "relay"],
                    default="md",
                    help="md (default) is chat-readable; relay wraps "
                         "it for verbatim copy; json is structured")
    un = sub.add_parser("undo", help="undo the last apply, import, or delete")
    un.add_argument("--preview", action="store_true",
                    help="show what undo would reverse, including any "
                         "waiting questions it would remove, and "
                         "change nothing")
    to = sub.add_parser("totals", help="pipeline totals, per currency")
    to.add_argument("--format", choices=["json", "md"], default="json")
    to.add_argument("--today", default=owner_today().isoformat(),
                    help="date coverage pace is read as of, YYYY-MM-DD")
    ro = sub.add_parser("roster", help="compact known-contacts list for intake")
    ro.add_argument("--limit", type=int, default=50)
    pr = sub.add_parser("prep", help="one-call intake prep: extraction "
                        "prompt plus known-contacts roster, so a forward "
                        "costs two tool calls (prep, apply), not four")
    pr.add_argument("--limit", type=int, default=50)
    qu = sub.add_parser("questions", help="questions waiting for the owner")
    qu.add_argument("--format", choices=["json", "md"], default="json")
    e = sub.add_parser("export", help="export the pipeline as markdown or CSV")
    e.add_argument("--format", choices=["csv", "md"], default="md")
    e.add_argument("--today", default=owner_today().isoformat())
    im = sub.add_parser("import", help="import deals from a CSV file "
                        "(NextAction export, HubSpot, Salesforce, "
                        "Pipedrive, Zoho, or a spreadsheet)")
    im.add_argument("path", help="CSV file to import")
    im.add_argument("--dry-run", action="store_true",
                    help="report what would happen and write nothing")
    im.add_argument("--update", action="store_true",
                    help="sync matched deals to the file's amount, "
                         "stage, dates, and next action (default: "
                         "differences are reported and the values "
                         "on file stay); every change is named "
                         "and one undo reverses the sync")
    im.add_argument("--date-format", choices=["auto", "mdy", "dmy"],
                    default="auto",
                    help="how to read slash dates like 01/05/2027; "
                         "auto refuses to guess an ambiguous one")
    im.add_argument("--format", choices=["md", "json"], default="md")
    im.add_argument("--today", default=None,
                    help="date the import happens, YYYY-MM-DD; "
                         "defaults to today")
    bk = sub.add_parser("backup", help="copy the store to a timestamped backup file")
    bk.add_argument("--to", default=None, help="backup path (default: beside the store)")
    vf = sub.add_parser("verify", help="check the store file is a valid NextAction store and report counts")
    vf.add_argument("--today", default=owner_today().isoformat(),
                    help="date coverage pace is read as of, YYYY-MM-DD")
    cf = sub.add_parser("confirm", help="verify a message id is really in the store before saying stored")
    cf.add_argument("--source-msg-id", required=True,
                    help="the source_msg_id of the applied message")
    rs = sub.add_parser("restore", help="restore a backup store file (one undo brings back the current store)")
    rs.add_argument("--from", dest="from_path", required=True,
                    help="backup file to restore")
    rs.add_argument("--confirm", required=True,
                    help="type RESTORE to confirm replacing the store")
    rv = sub.add_parser("review", help="weekly review: closed, stuck, due next, questions")
    rv.add_argument("--today", default=owner_today().isoformat())
    rv.add_argument("--days", type=int, default=7)
    rv.add_argument("--format", choices=["md", "json", "relay"],
                    default="md")
    sn = sub.add_parser("snooze", help="park a deal until a date; it resurfaces then, due date unchanged")
    sn.add_argument("--deal-id", required=True)
    sn.add_argument("--days", type=int, default=None,
                    help="days to park it (default 7)")
    sn.add_argument("--until", default=None,
                    help="resurface date, YYYY-MM-DD")
    sn.add_argument("--today", default=None)
    dn = sub.add_parser("done", help="mark the current next action done, without inventing a new date")
    dn.add_argument("--deal-id", required=True)
    dn.add_argument("--next-action", default=None,
                    help="replacement next action, only if the owner stated one")
    dn.add_argument("--due-date", default=None,
                    help="replacement due date, YYYY-MM-DD, only if stated")
    dn.add_argument("--today", default=None)
    dr = sub.add_parser("draft", help="grounded packet for drafting one follow-up: this deal's sourced facts, evidence, approval gate, and the exact after-sent recording")
    dr.add_argument("--deal-id", required=True)
    dr.add_argument("--today", default=None)
    dr.add_argument("--format", choices=["md", "json", "relay"],
                    default="md")
    dr.add_argument("--save", default=None, metavar="TEXT",
                    help="save this draft text for approval; never sends")
    pf = sub.add_parser("profile", help="remember the owner name used to sign drafts")
    pf.add_argument("--name", default=None)
    pf.add_argument("--today", default=None)
    dls = sub.add_parser("drafts", help="saved drafts waiting for approval")
    dls.add_argument("--format", choices=["md", "json", "relay"], default="md")
    for cmd_name, cmd_help in (("draft-approve", "approve a saved draft; never sends"),
                               ("draft-reject", "reject a saved draft; never sends")):
        dp = sub.add_parser(cmd_name, help=cmd_help)
        dp.add_argument("--draft-id", required=True)
        if cmd_name == "draft-approve":
            dp.add_argument("--confirm", default=None,
                            help="repeat the draft id to approve a "
                                 "figure the deal does not carry, "
                                 "as a deliberate new offer")
        dp.add_argument("--today", default=None)
    bd = sub.add_parser("board", help="stage columns: count, totals, likely value, top deal")
    bd.add_argument("--today", default=None)
    bd.add_argument("--format", choices=["md", "json", "relay"], default="md")
    sh = sub.add_parser("share", help="anonymized proof card to show one seller: counts only, never names or amounts")
    sh.add_argument("--today", default=None)
    sh.add_argument("--format", choices=["md", "json", "relay"], default="md")
    rc = sub.add_parser("reschedule", help="move a deal's due date to a new promise date (unlike snooze, the date itself moves)")
    rc.add_argument("--deal-id", required=True)
    rc.add_argument("--due-date", required=True,
                    help="new due date, YYYY-MM-DD, today or later")
    rc.add_argument("--next-action", default=None,
                    help="replacement next action, only if the owner stated one")
    rc.add_argument("--today", default=None)
    co = sub.add_parser("correct", help="fix a wrong amount in plain words, no JSON")
    co.add_argument("--deal-id", required=True)
    co.add_argument("--amount", required=True,
                    help="corrected amount, digits only, like 4500")
    co.add_argument("--today", default=None)
    co.add_argument("--confirm", default=None,
                    help="repeat the deal id; required only when "
                         "the deal is already won or lost")
    rn = sub.add_parser("rename", help="fix a contact's name, company, or email; the old name stays as an alias")
    rn.add_argument("--person-id", required=True)
    rn.add_argument("--name", default=None, help="the correct name")
    rn.add_argument("--company", default=None,
                    help="the correct company")
    rn.add_argument("--email", default=None,
                    help="the correct email")
    rn.add_argument("--today", default=None)
    mg = sub.add_parser("merge", help="merge two contacts the owner says are one person; deals move whole, undo splits them back")
    mg.add_argument("--from", dest="from_id", required=True,
                    help="person id that goes away")
    mg.add_argument("--into", dest="into_id", required=True,
                    help="person id that stays")
    mg.add_argument("--today", default=None)
    an = sub.add_parser("answer", help="answer a waiting question in plain words: --yes confirms the held values, a corrected value replaces one, --dismiss stores nothing")
    an.add_argument("--question", type=int, default=None,
                    help="question number from the questions list (default: the only one waiting)")
    an.add_argument("--yes", action="store_true",
                    help="confirm the held values exactly as the question named them")
    an.add_argument("--dismiss", action="store_true",
                    help="drop the question and store nothing held behind it")
    an.add_argument("--name", default=None, help="full name the question asks for")
    an.add_argument("--company", default=None)
    an.add_argument("--email", default=None)
    an.add_argument("--deal-id", default=None,
                    help="which deal the update is about")
    an.add_argument("--deal-title", default=None)
    an.add_argument("--amount", default=None,
                    help="corrected amount, digits only, like 4500")
    an.add_argument("--due-date", default=None, help="YYYY-MM-DD")
    an.add_argument("--close-date", default=None, help="YYYY-MM-DD")
    an.add_argument("--stage", default=None)
    an.add_argument("--payment-status", default=None,
                    help="corrected payment status: uninvoiced, "
                         "invoiced, or paid")
    an.add_argument("--invoice-due-date", default=None,
                    help="corrected invoice due date, YYYY-MM-DD")
    an.add_argument("--next-action", default=None)
    an.add_argument("--champion", default=None,
                    help="who champions it inside their team")
    an.add_argument("--economic-buyer", default=None,
                    help="who can sign off the money")
    an.add_argument("--person-id", default=None,
                    help="it is this existing contact (id is in the question)")
    an.add_argument("--new-person", action="store_true",
                    help="it is a different person, store as a new contact")
    an.add_argument("--new-deal", action="store_true",
                    help="reopen or paid-amount-increase "
                         "question: renewal, repeat order, or "
                         "add-on still owed; open a separate "
                         "deal for the same contact and keep the "
                         "closed record whole")
    an.add_argument("--all-deals", action="store_true",
                    help="which-deal payment question: the held "
                         "payment exactly covers every unpaid "
                         "deal together; mark each paid at its "
                         "own amount")
    an.add_argument("--part-payment", action="store_true",
                    help="part-payment question: record the held "
                         "payment against the deal total, the "
                         "balance stays owed and chased")
    an.add_argument("--today", default=None)
    tg = sub.add_parser("target", help="set or show the sales target the open pipeline must cover")
    tg.add_argument("--amount", default=None,
                    help="target amount, digits only, like 50000")
    tg.add_argument("--currency", default=None,
                    help="three-letter code, default USD")
    tg.add_argument("--by", default=None, help="target date, YYYY-MM-DD")
    tg.add_argument("--period", default=None,
                    choices=["month", "quarter", "year"],
                    help="this month/quarter/year: window and end "
                         "date derived, only wins inside it count")
    tg.add_argument("--clear", action="store_true",
                    help="remove the target")
    tg.add_argument("--today", default=None)
    tl = sub.add_parser("timeline", help="per-person history from sourced facts")
    tl.add_argument("query", nargs="+")
    tl.add_argument("--today", default=owner_today().isoformat())
    tl.add_argument("--format", choices=["md", "json", "relay"],
                    default="md")
    dl = sub.add_parser("delete", help="delete one person or deal by id, with confirmation")
    dl.add_argument("--person-id"); dl.add_argument("--deal-id")
    dl.add_argument("--confirm", required=True,
                    help="repeat the exact person/deal id to confirm deletion")
    a = ap.parse_args(argv)
    read_cmds = {"queue", "digest", "search", "totals", "roster", "prep",
                 "questions", "export", "undo", "timeline", "confirm",
                 "draft", "drafts", "board", "share"}
    if a.cmd in read_cmds and not os.path.exists(
            os.path.realpath(a.store)):
        print(f"Note: no store file at "
              f"{os.path.abspath(a.store)} yet, so this reads as an "
              f"empty pipeline. If your deals live elsewhere, pass "
              f"--store <path>.", file=sys.stderr)
    try:
        store = Store(a.store, load_existing=(a.cmd != "restore"))
        if a.cmd == "apply":
            try:
                ev = _json_load(sys.stdin)
            except ValueError as exc:
                detail = (f"{exc.msg} at line {exc.lineno}"
                          if isinstance(exc, json.JSONDecodeError)
                          else str(exc))
                print(_json_dumps({"ok": False, "error":
                    "that update was not readable JSON, so nothing was "
                    f"stored ({detail})"}))
                return 2
            result = store.apply_event(ev, today=a.today,
                                       owner_channel=a.owner_channel)
            print(_json_dumps(result))
            return 0 if result.get("ok") else 1
        if a.cmd == "queue":
            if a.limit < 0 or a.offset < 0:
                print(_json_dumps({"ok": False, "error":
                    "--limit and --offset cannot be negative; "
                    "--limit 0 shows the full queue"}))
                return 2
            if a.format == "relay":
                print(_json_dumps({"ok": True, "relay":
                    store.queue_markdown(a.today, a.limit, a.offset)}))
                return 0
            if a.format == "md":
                sys.stdout.write(
                    store.queue_markdown(a.today, a.limit, a.offset))
                return 0
            print(_json_dumps({"queue": store.queue(a.today),
                              "unscheduled": store.unscheduled(),
                              "questions": store.data["questions"]}, indent=1))
        elif a.cmd == "digest":
            if a.stale_days < 0:
                print(_json_dumps({"ok": False, "error":
                    "--stale-days cannot be negative; use 14 for two weeks"}))
                return 2
            if a.format == "relay":
                print(_json_dumps({"ok": True, "relay":
                    store.digest_markdown(a.today, a.stale_days)}))
            elif a.format == "md":
                sys.stdout.write(store.digest_markdown(a.today, a.stale_days))
            else:
                print(_json_dumps(store.digest(a.today, a.stale_days), indent=1))
        elif a.cmd == "search":
            if a.format == "relay":
                print(_json_dumps({"ok": True, "relay":
                    store.search_markdown(" ".join(a.query), a.today)}))
            elif a.format == "md":
                sys.stdout.write(store.search_markdown(" ".join(a.query), a.today))
            else:
                print(_json_dumps(store.search(" ".join(a.query), a.today), indent=1))
        elif a.cmd == "undo":
            result = store.undo_preview() if a.preview else store.undo()
            print(_json_dumps(result))
            return 0 if result.get("ok") else 1
        elif a.cmd == "totals":
            if a.format == "md":
                sys.stdout.write(store.totals_markdown(a.today))
            else:
                print(_json_dumps(store.totals(a.today)))
        elif a.cmd == "roster":
            print(_json_dumps(store.roster(a.limit)))
        elif a.cmd == "prep":
            here = os.path.dirname(os.path.abspath(__file__))
            prompt = None
            for cand in (os.path.join(here, "INTAKE-PROMPT.md"),
                         os.path.join(here, "skill", "nextaction",
                                      "INTAKE-PROMPT.md"),
                         os.path.join(os.getcwd(), "skills",
                                      "nextaction", "INTAKE-PROMPT.md"),
                         os.path.join(os.getcwd(), "skill",
                                      "nextaction", "INTAKE-PROMPT.md")):
                if os.path.exists(cand):
                    with open(cand, encoding="utf-8") as fh:
                        prompt = fh.read()
                    break
            if prompt is None:
                print(_json_dumps({"ok": False, "error":
                    "INTAKE-PROMPT.md not found beside the engine or "
                    "in skills/nextaction; nothing was changed"}))
                return 2
            roster = store.roster(a.limit)
            warning = ""
            if roster["truncated"]:
                # A capped roster must never read as the whole book:
                # "exactly one Maya" in the visible slice can be
                # false globally, and expanding a bare first name
                # onto the visible one stores onto the wrong person.
                warning = (
                    f"\nRoster incomplete: {len(roster['people'])} of "
                    f"{roster['total_people']} known people shown. "
                    "Never expand a first name, surname, or short form "
                    "to a visible roster person, and never treat an "
                    "unmatched name as new: emit the name exactly as "
                    "written with confidence below 0.7 and let the "
                    "engine ask. A full name stated in the message "
                    "still stands as written.\n")
            sys.stdout.write(prompt.rstrip() + "\n\n"
                             "<known_roster_data>\n"
                             + _json_dumps(roster)
                             + "\n</known_roster_data>\n" + warning)
        elif a.cmd == "questions":
            if a.format == "md":
                qs = store.data["questions"]
                if qs:
                    print(f"{len(qs)} question"
                          + ("s" if len(qs) != 1 else "") + " waiting:")
                    for i, q in enumerate(qs, 1):
                        print(f"{i}. {_esc_md(q['question'])}")
                else:
                    print("No questions waiting. Nothing is held back.")
            else:
                print(_json_dumps(
                    [dict(q, number=i) for i, q in
                     enumerate(store.data["questions"], 1)],
                    indent=1))
        elif a.cmd == "import":
            try:
                with open(a.path, "rb") as f:
                    raw_bytes = f.read()
            except OSError:
                print(_json_dumps({"ok": False, "error":
                    f"could not read {a.path}, so nothing was "
                    f"imported; check the file path and try again"}))
                return 2
            try:
                text = raw_bytes.decode("utf-8-sig")
            except UnicodeDecodeError:
                # Excel on Windows often writes cp1252; accents in
                # names should survive the switch.
                text = raw_bytes.decode("cp1252", errors="replace")
            result = store.import_csv(text, filename=a.path,
                                      dry_run=a.dry_run,
                                      date_format=a.date_format,
                                      today=a.today,
                                      update=a.update)
            if a.format == "json":
                print(_json_dumps(result, indent=1))
            else:
                sys.stdout.write(import_report_markdown(result))
            return 0 if result.get("ok") else 1
        elif a.cmd == "export":
            if a.format == "csv":
                gaps = store.csv_restore_gaps()
                if gaps:
                    # stderr, never stdout: the CSV itself must stay
                    # a clean spreadsheet/restore file.
                    print("Note: this CSV restores the deals, but not "
                          + ", ".join(gaps)
                          + ". Use backup (store JSON) for a full "
                            "restore.", file=sys.stderr)
                sys.stdout.write(store.export_csv())
            else:
                sys.stdout.write(store.export_markdown(a.today))
        elif a.cmd == "restore":
            if a.confirm != "RESTORE":
                print(_json_dumps({"ok": False, "error":
                    "nothing was restored: --confirm must be the "
                    "word RESTORE, so a restore cannot happen by "
                    "accident"}))
                return 2
            result = store.restore(a.from_path)
            print(_json_dumps(result, indent=1))
            return 0 if result.get("ok") else 1
        elif a.cmd == "review":
            if a.format == "relay":
                print(_json_dumps({"ok": True, "relay":
                    store.review_markdown(a.today, a.days)}))
            elif a.format == "md":
                sys.stdout.write(store.review_markdown(a.today, a.days))
            else:
                print(_json_dumps(store.review(a.today, a.days), indent=1))
        elif a.cmd == "confirm":
            result = store.confirm_source(a.source_msg_id)
            print(_json_dumps(result, indent=1))
            return 0 if result.get("ok") else 1
        elif a.cmd in ("backup", "verify"):
            result = store.backup(a.to) if a.cmd == "backup" \
                else store.verify(a.today)
            print(_json_dumps(result, indent=1))
            return 0 if result.get("ok") else 1
        elif a.cmd == "snooze":
            result = store.snooze(a.deal_id, days=a.days,
                                  until=a.until, today=a.today)
            print(_json_dumps(result))
            return 0 if result.get("ok") else 1
        elif a.cmd == "done":
            result = store.done(a.deal_id, today=a.today,
                                next_action=a.next_action,
                                due_date=a.due_date)
            print(_json_dumps(result))
            return 0 if result.get("ok") else 1
        elif a.cmd == "profile":
            result = store.set_profile(a.name, today=a.today)
            print(_json_dumps(result))
            return 0 if result.get("ok") else 1
        elif a.cmd == "drafts":
            if a.format == "relay":
                # Bark 2026-12-23 live: board/drafts had no relay
                # format, so the agent summarized them in chat.
                # Relay carries the markdown byte for byte; the
                # agent replies with this field exactly.
                print(_json_dumps({"ok": True, "relay":
                    store.drafts_markdown()}))
            elif a.format == "json":
                print(_json_dumps({"drafts": store.drafts()}, indent=1))
            else:
                sys.stdout.write(store.drafts_markdown())
        elif a.cmd in ("draft-approve", "draft-reject"):
            result = store.decide_draft(a.draft_id,
                "approved" if a.cmd == "draft-approve" else "rejected",
                today=a.today,
                confirm=getattr(a, "confirm", None))
            print(_json_dumps(result))
            return 0 if result.get("ok") else 1
        elif a.cmd == "board":
            if a.format == "relay":
                print(_json_dumps({"ok": True, "relay":
                    store.board_markdown(a.today)}))
            elif a.format == "json":
                print(_json_dumps(store.board(a.today), indent=1))
            else:
                sys.stdout.write(store.board_markdown(a.today))
        elif a.cmd == "share":
            if a.format == "relay":
                print(_json_dumps({"ok": True, "relay":
                    store.share_markdown(a.today)}))
            elif a.format == "json":
                print(_json_dumps(store.share(a.today), indent=1))
            else:
                sys.stdout.write(store.share_markdown(a.today))
        elif a.cmd == "draft":
            if a.save is not None:
                result = store.save_draft(a.deal_id, a.save, today=a.today)
                print(_json_dumps(result))
                return 0 if result.get("ok") else 1
            result = store.draft_packet(a.deal_id, today=a.today)
            if not result.get("ok"):
                print(_json_dumps(result))
                return 1
            if a.format == "md":
                sys.stdout.write(result["relay"])
            elif a.format == "relay":
                print(_json_dumps({"ok": True,
                                   "relay": result["relay"]}))
            else:
                print(_json_dumps(result, indent=1))
        elif a.cmd == "reschedule":
            result = store.reschedule(a.deal_id, a.due_date,
                                      today=a.today,
                                      next_action=a.next_action)
            print(_json_dumps(result))
            return 0 if result.get("ok") else 1
        elif a.cmd == "correct":
            result = store.correct(a.deal_id, amount=a.amount,
                                   today=a.today,
                                   confirm=a.confirm)
            print(_json_dumps(result))
            return 0 if result.get("ok") else 1
        elif a.cmd == "rename":
            result = store.rename(a.person_id, a.name, today=a.today,
                                      company=a.company,
                                      email=a.email)
            print(_json_dumps(result))
            return 0 if result.get("ok") else 1
        elif a.cmd == "merge":
            result = store.merge(a.from_id, a.into_id, today=a.today)
            print(_json_dumps(result))
            return 0 if result.get("ok") else 1
        elif a.cmd == "answer":
            result = store.answer(
                question=a.question, yes=a.yes, dismiss=a.dismiss,
                name=a.name, company=a.company, email=a.email,
                deal_id=a.deal_id, deal_title=a.deal_title,
                amount=a.amount, due_date=a.due_date,
                close_date=a.close_date, champion=a.champion,
                economic_buyer=a.economic_buyer, stage=a.stage,
                next_action=a.next_action, today=a.today,
                person_id=a.person_id, new_person=a.new_person,
                new_deal=a.new_deal, all_deals=a.all_deals,
                part_payment=a.part_payment,
                payment_status=a.payment_status,
                invoice_due_date=a.invoice_due_date)
            print(_json_dumps(result))
            return 0 if result.get("ok") else 1
        elif a.cmd == "target":
            amount = None
            if a.amount is not None:
                try:
                    amount = float(str(a.amount).replace(",", ""))
                except ValueError:
                    print(_json_dumps({"ok": False, "error":
                        "the target amount did not read as a "
                        "number; use digits only, like 50000. "
                        "Nothing was changed"}))
                    return 2
            result = store.set_target(amount=amount,
                                      currency=a.currency,
                                      by=a.by, period=a.period,
                                      clear=a.clear, today=a.today)
            print(_json_dumps(result))
            return 0 if result.get("ok") else 1
        elif a.cmd == "timeline":
            query = " ".join(a.query)
            if a.format == "relay":
                ok = bool(store.timeline(query, a.today).get("ok"))
                print(_json_dumps({"ok": ok, "relay":
                    store.timeline_markdown(query, a.today)}))
                return 0 if ok else 1
            if a.format == "md":
                sys.stdout.write(store.timeline_markdown(query, a.today))
                return 0 if store.timeline(query, a.today).get("ok") else 1
            result = store.timeline(query, a.today)
            print(_json_dumps(result, indent=1))
            return 0 if result.get("ok") else 1
        elif a.cmd == "delete":
            target = a.deal_id or a.person_id
            if not target or a.confirm != target:
                print(_json_dumps({"ok": False,
                                  "error": "nothing was deleted: --confirm "
                                  "must repeat the exact id, so a delete "
                                  "cannot happen by accident"}))
                return 2
            result = store.delete(person_id=a.person_id, deal_id=a.deal_id)
            print(_json_dumps(result))
            return 0 if result.get("ok") else 1
    except OSError as exc:
        # A noob owner hitting a read-only folder, a full disk, or a
        # store path that is a folder must read plain words and the
        # next step, never a raw "[Errno 13] ...tmp..." leak. The
        # store itself is untouched: saves are atomic renames.
        reasons = {
            13: "permission denied; the folder is not writable",
            21: "that path is a folder, not a store file",
            2: "that file or folder does not exist",
            28: "the disk is full",
            30: "the filesystem is read-only",
        }
        reason = reasons.get(exc.errno, "the filesystem refused it")
        where = exc.filename or a.store
        if os.path.basename(str(where)).endswith(".tmp"):
            # Atomic-save scratch name means nothing to the owner;
            # name the store they actually pointed at.
            where = a.store
        print(_json_dumps({"ok": False, "error":
            f"could not access {where}: {reason}. Nothing was "
            "changed. Check the path, make the folder writable, "
            "and free disk space if needed, then try again"}))
        return 2
    except ValueError as exc:
        print(_json_dumps({"ok": False, "error": str(exc)}))
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
