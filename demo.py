#!/usr/bin/env python3
"""NextAction one-command demo. No OpenClaw, no account, no key.

    python3 demo.py            build the sample pipeline, print the digest
    python3 demo.py --reset    throw the sample away, rebuild it fresh
    python3 demo.py --remove   delete the sample store file

Sample data only: invented people, invented amounts, dates relative
to today so the digest always shows overdue, due today, stale, won
follow-through, recently lost, and one waiting question. The sample
lives in its own store file (nextaction-demo-store.json) and carries
a demo marker. Reset and remove refuse to touch any file without
that marker, so a real store can never be wiped by this script.
"""
import argparse
import datetime
import json
import os
import shlex
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from nextaction import Store, owner_today  # noqa: E402

DEFAULT_STORE = "nextaction-demo-store.json"
MARKER = "nextaction_demo"
BUILT_ON = "nextaction_demo_built_on"


def _day(today, offset):
    return (today + datetime.timedelta(days=offset)).isoformat()


def sample_events(today):
    """(event, applied_days_ago). Dates relative to today."""
    return [
        ({"source_msg_id": "demo-001", "person": "Priya Nair",
          "company": "Lotus Hotels", "amount": 12000,
          "stage": "qualified",
          "next_action": "Send the group-rate proposal",
          "due_date": _day(today, 9),
          "close_date": _day(today, -4)}, 25),  # stale, stuck, slipped
        ({"source_msg_id": "demo-002", "person": "Maya Chen",
          "company": "Northwind Bakery", "amount": 4500,
          "stage": "proposal",
          "next_action": "Send revised quote",
          "champion": "Sarah Lim", "economic_buyer": "Tom Reed",
          "due_date": _day(today, -3)}, 6),           # overdue, threaded
        ({"source_msg_id": "demo-003", "person": "Jonah Park",
          "company": "Park Dental", "amount": 7300,
          "stage": "qualified",
          "next_action": "Send sample import",
          "due_date": _day(today, 0)}, 2),            # due today
        ({"source_msg_id": "demo-004", "person": "Ana Ruiz",
          "company": "Casa Verde", "amount": 8500,
          "stage": "negotiation",
          "next_action": "Confirm catering dates",
          "champion": "Luis Vega",  # negotiation, nobody named to sign
          "due_date": _day(today, 3),
          "close_date": _day(today, 10)}, 1),  # closing in 14 days
        ({"source_msg_id": "demo-005", "person": "Sam Lee",
          "company": "Lee Fitness", "amount": 6000,
          "stage": "won", "next_action": "Kickoff call",
          "due_date": _day(today, 1),
          "payment_status": "invoiced",
          "invoice_due_date": _day(today, -2)}, 1),  # won, invoice overdue
        ({"source_msg_id": "demo-006", "person": "Sam Ortiz",
          "company": "Ortiz Auto", "amount": 3000,
          "stage": "lost", "lost_reason": "Chose a cheaper vendor",
          "next_action": None, "due_date": None}, 2),  # recently lost
        ({"source_msg_id": "demo-007", "person": "Sam",
          "amount": 2000, "stage": "qualified",
          "next_action": "Send pricing",
          "due_date": _day(today, 5)}, 0),            # ambiguous: one question
    ]


def is_demo_store(path):
    try:
        with open(path) as f:
            data = json.load(f)
    except (OSError, ValueError):
        return False
    return isinstance(data, dict) and data.get(MARKER) is True


def demo_built_on(path):
    try:
        with open(path) as f:
            data = json.load(f)
    except (OSError, ValueError):
        return None
    if isinstance(data, dict) and data.get(MARKER) is True:
        return data.get(BUILT_ON)
    return None


def build(path, today):
    if os.path.exists(path) and not is_demo_store(path):
        raise ValueError(
            f"{path} exists and is not a NextAction sample store; "
            "refusing to overwrite it")
    if os.path.exists(path):
        os.remove(path)
    store = Store(path)
    # Marker first, so undo snapshots carry it and reset still
    # recognises the sample after the owner undoes a change.
    store.data[MARKER] = True
    store.data[BUILT_ON] = today.isoformat()
    for event, days_ago in sample_events(today):
        # Sample events go through the same evidence gate as real
        # intake: the quote must state the amount (and signed /
        # role names), or the engine rightly refuses to store it.
        event = dict(event)
        bits = [f"budget is ${event['amount']:,}"]
        for _f in ("due_date", "close_date", "invoice_due_date"):
            if event.get(_f):
                bits.append(f"by {int(event[_f][8:10])} "
                            + "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()[int(event[_f][5:7])-1]
                            + f" {event[_f][:4]}")
        if event.get("stage") == "won":
            bits.append("contract signed")
        for role in ("champion", "economic_buyer"):
            if event.get(role):
                bits.append(f"{event[role]} is named for this deal")
        text = ", ".join(bits) + "."
        event.setdefault("evidence", text)
        event.setdefault("source_text", text)
        result = store.apply_event(event,
                                   today=_day(today, -days_ago))
        # demo-007 is deliberately ambiguous (which Sam?) and
        # queues the one waiting question; that is success here.
        if not result.get("ok") and not result.get("queued_question"):
            raise RuntimeError(
                f"sample event {event['source_msg_id']} refused: "
                f"{result.get('error')}")
    store.data[MARKER] = True
    store.data[BUILT_ON] = today.isoformat()
    # Sample target, set as sample construction (not an owner
    # action, so no undo snapshot): the digest then shows pipeline
    # coverage and the gap, the way a real owner's would.
    store.data["target"] = {
        "amount": 50000.0, "currency": "USD",
        "by": _day(today, 40), "period": None, "start": None,
        "set_on": today.isoformat()}
    store.save()
    return store


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="demo.py",
        description="NextAction sample pipeline. No OpenClaw, no "
                    "account, no key. Sample data only.")
    parser.add_argument("--store", default=DEFAULT_STORE,
                        help="sample store file "
                             f"(default {DEFAULT_STORE})")
    parser.add_argument("--reset", action="store_true",
                        help="throw the sample away and rebuild it")
    parser.add_argument("--remove", action="store_true",
                        help="delete the sample store and stop")
    parser.add_argument("--today", default=None,
                        help="pretend today is YYYY-MM-DD "
                             "(for testing)")
    args = parser.parse_args(argv)
    if args.reset and args.remove:
        print("Pick one: --reset rebuilds the sample, --remove "
              "deletes it. Nothing was changed.")
        return 2

    try:
        # Owner zone, not host zone: a Jakarta owner on a UTC host
        # who set NEXTACTION_TZ as the docs say must not get
        # yesterday's sample after midnight. Bad zone is the
        # engine's plain error, never a silent host fallback.
        today = (datetime.date.fromisoformat(args.today)
                 if args.today else owner_today())
    except ValueError as exc:
        if args.today:
            print("That date does not read. Use YYYY-MM-DD, "
                  "for example 2026-12-21. Nothing was changed.")
        else:
            print(exc)
        return 2

    exists = os.path.exists(args.store)
    if exists and not is_demo_store(args.store):
        print(f"{args.store} already exists and is not a NextAction "
              "sample store, so I will not touch it. Pick another "
              "name with --store, for example "
              "--store my-demo-store.json.")
        return 2

    if args.remove:
        if exists:
            os.remove(args.store)
            print(f"Sample removed: {args.store} deleted. "
                  "Your real store was never touched.")
        else:
            print("No sample store to remove. Nothing was changed.")
        return 0

    # The sample story is dated relative to its build day. Shown a
    # day later, every date has slid: overdue money grows, due-today
    # vanishes, and the digest no longer matches the README lines
    # quoted verbatim from it. Same-day reruns keep the owner's
    # try-next changes; a stale sample rebuilds itself for today.
    stale = exists and not args.reset \
        and demo_built_on(args.store) != today.isoformat()
    if stale:
        store = build(args.store, today)
        print("Sample pipeline was built for an earlier day, so "
              "its dates had slid. Rebuilt fresh for today: "
              "invented people, invented amounts, nothing sends.")
    elif exists and not args.reset:
        store = Store(args.store)
        if os.path.abspath(os.getcwd()) == HERE:
            hint = "python3 demo.py --reset"
            if args.store != DEFAULT_STORE:
                hint += f" --store {shlex.quote(args.store)}"
        else:
            hint = ("python3 "
                    + shlex.quote(os.path.join(HERE, "demo.py"))
                    + " --reset --store "
                    + shlex.quote(os.path.abspath(args.store)))
        print("Sample pipeline already here. Showing it as you "
              f"left it. Rebuild fresh any time with: {hint}")
    else:
        store = build(args.store, today)
        print("Sample pipeline built. Invented people, invented "
              "amounts, nothing sends, no account needed.")
    print()
    print(store.digest_markdown(today.isoformat()))
    # Copy-paste lines must work from wherever the owner ran this.
    if os.path.abspath(os.getcwd()) == HERE:
        engine = "skill/nextaction/scripts/nextaction.py"
        demo_cmd = ["python3", "demo.py"]
        setup_cmd = "setup.sh"
        wizard_cmd = "wizard.py"
    else:
        engine = os.path.join(HERE, "skill/nextaction/scripts/nextaction.py")
        demo_cmd = ["python3", os.path.join(HERE, "demo.py")]
        setup_cmd = os.path.join(HERE, "setup.sh")
        wizard_cmd = os.path.join(HERE, "wizard.py")
    # The sample store path is relative to where demo.py was run,
    # so from any other folder the printed lines must name it by
    # absolute path or they read, rebuild, or delete a different
    # file than the sample just shown.
    shown_store = (args.store
                   if os.path.abspath(os.getcwd()) == HERE
                   else os.path.abspath(args.store))
    q_engine, q_store = shlex.quote(engine), shlex.quote(shown_store)
    print("In real use you do none of this in a terminal. You forward the chat to your bot and send: queue.")
    print("Optional, same engine by hand, copy and paste:")
    print(f"  python3 {q_engine} --store {q_store} "
          "search --format md -- 'maya'")
    print(f"  python3 {q_engine} --store {q_store} "
          "timeline -- 'Maya Chen'")
    # The sample target ends 40 days out; the copy-paste line must
    # keep that date. --period quarter would silently move the
    # deadline to quarter-end and multiply the weekly pace.
    q_demo = " ".join(shlex.quote(x) for x in demo_cmd)
    # Reset/remove must name the same store the sample lives in:
    # without --store they would rebuild or delete the default
    # sample and leave a custom-named one behind, untouched.
    store_arg = ("" if shown_store == DEFAULT_STORE
                 else f" --store {q_store}")
    print(f"Start over:  {q_demo} --reset{store_arg}")
    print(f"Remove it:   {q_demo} --remove{store_arg}")
    print(f"Start for real: bash {shlex.quote(setup_cmd)}  "
          f"then python3 {shlex.quote(wizard_cmd)}")
    print()
    print("Know one solo seller who loses follow-ups in chat? Send them this:")
    print("  NextAction remembers who, how much, what you promised, and when.")
    print("  Sample in one minute, invented people, no account:")
    print("  https://github.com/bO-05/nextaction-openclaw then python3 demo.py")
    print("  No terminal? On that page tap Code, Download ZIP, unzip,")
    print("  and open mockup/index.html in your browser.")
    print("Tried it? Tell us where it broke, one line is enough:")
    print("  1. Did the morning list make sense in five seconds?")
    print("  2. Where did setup stop you?")
    print("  3. What would your first real forward be?")
    print("  https://github.com/bO-05/nextaction-openclaw/issues")
    return 0


if __name__ == "__main__":
    sys.exit(main())
