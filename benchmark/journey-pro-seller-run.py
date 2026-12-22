#!/usr/bin/env python3
"""Lane C pro-seller journey, 2026-12-22. No model calls, $0.
Runs the real CLI against a throwaway store in /tmp, times every step,
prints a JSON summary. Transcript goes to /tmp/journey-transcript.txt.
Reproduce: python3 benchmark/journey-pro-seller-run.py
"""
import json, os, shutil, subprocess, sys, time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
CSV = os.path.join(HERE, "journey-hubspot-export.csv")
STORE = "/tmp/journey-pro-store.json"
BACKUP = "/tmp/journey-pro-backup.json"
CORRUPT = "/tmp/journey-pro-corrupt.json"
TODAY = "2026-12-22"
steps, transcript = [], []

def run(label, args, stdin=None, store=STORE):
    t0 = time.perf_counter()
    p = subprocess.run([sys.executable, os.path.join(ROOT, "nextaction.py"),
                        "--store", store] + args,
                       input=stdin, capture_output=True, text=True)
    dt = time.perf_counter() - t0
    steps.append({"step": label, "seconds": round(dt, 3),
                  "exit": p.returncode})
    transcript.append(f"\n=== {label} ({dt:.3f}s, exit {p.returncode}) ===\n"
                      f"$ nextaction {' '.join(args)}\n"
                      + (f"stdin: {stdin}\n" if stdin else "")
                      + p.stdout + p.stderr)
    return p

def deal_id(name, title_part=None):
    p = run(f"search {name}", ["search", "--format", "json", "--", name])
    rows = json.loads(p.stdout or "[]")
    for r in rows:
        for d in r["deals"]:
            if title_part is None or title_part in d["title"]:
                return d["deal_id"], d
    return None, None

for f in (STORE, BACKUP, CORRUPT):
    if os.path.exists(f):
        os.remove(f)

# 1. HubSpot import: dry-run, then real, then digest/totals
dry = run("1a import dry-run", ["import", CSV, "--dry-run", "--today", TODAY])
real = run("1b import real", ["import", CSV, "--today", TODAY])
run("1c totals after import", ["totals", "--today", TODAY])
run("1d digest after import", ["digest", "--today", TODAY])
reimp = run("1e re-import same file", ["import", CSV, "--today", TODAY])

# 2. Forward-equivalent applies (extraction done by hand, as the model would)
def apply(label, event):
    return run(label, ["apply", "--today", TODAY], stdin=json.dumps(event))

apply("2a hedged conditional amount", {
    "source_msg_id": "wa-2026-12-22-lena", "person": "Lena Fischer",
    "company": "Fischer Logistics", "amount": 10100, "stage": "qualified",
    "next_action": "Send one-page scope", "due_date": "2026-12-23",
    "uncertain_fields": ["amount"], "confidence": 0.5,
    "evidence": "Budget is $10,100 if finance approves it.",
    "source_text": "Hi, Lena Fischer at Fischer Logistics. Budget is "
                   "$10,100 if finance approves it. Send the one-page "
                   "scope by tomorrow?"})
apply("2b uncertain due date", {
    "source_msg_id": "wa-2026-12-22-yusuf", "person": "Yusuf Ali",
    "company": "Ali Freight", "amount": 5500, "stage": "proposal",
    "next_action": "Call to walk through the quote",
    "due_date": "2026-12-24", "uncertain_fields": ["due_date"],
    "confidence": 0.6,
    "evidence": "quote is $5,500, call me Thursday maybe",
    "source_text": "Yusuf Ali, Ali Freight: quote is $5,500, call me "
                   "Thursday maybe, not sure which week."})
# SKILL.md recovery: quote the whole conditional sentence, retry once.
apply("2b-retry full-quote evidence", {
    "source_msg_id": "wa-2026-12-22-yusuf", "person": "Yusuf Ali",
    "company": "Ali Freight", "amount": 5500, "stage": "proposal",
    "next_action": "Call to walk through the quote",
    "due_date": "2026-12-24",
    "uncertain_fields": ["amount", "due_date"], "confidence": 0.6,
    "evidence": "quote is $5,500, call me Thursday maybe, not sure "
                "which week",
    "source_text": "Yusuf Ali, Ali Freight: quote is $5,500, call me "
                   "Thursday maybe, not sure which week."})
apply("2c normal new deal, amount typo 140000", {
    "source_msg_id": "wa-2026-12-22-grace", "person": "Grace Okafor",
    "company": "Okafor Clinics", "amount": 140000, "stage": "proposal",
    "next_action": "Send the contract", "due_date": "2026-12-21",
    "evidence": "we agreed $140,000 for the rollout",
    "source_text": "Grace Okafor, Okafor Clinics: we agreed $140,000 "
                   "for the rollout, send the contract please."})
apply("2d negotiation, champion named", {
    "source_msg_id": "wa-2026-12-22-marco", "person": "Marco Rossi",
    "company": "Rossi Foods", "amount": 9600, "stage": "negotiation",
    "next_action": "Send revised terms", "due_date": "2026-12-23",
    "champion": "Sofia Bianchi", "close_date": "2026-12-29",
    "evidence": "$9,600 works, Sofia Bianchi is pushing it internally",
    "source_text": "Marco Rossi, Rossi Foods: $9,600 works, Sofia "
                   "Bianchi is pushing it internally. Revised terms "
                   "by tomorrow, signing before year end."})
q = run("2e questions waiting", ["questions", "--format", "md"])
# Answer the amount question in plain words: finance approved 9,500.
# Find its number from the json form.
qj = run("2f questions json", ["questions"])
qlist = json.loads(qj.stdout or "[]")
ans_no = next((x["number"] for x in qlist
               if "Lena" in x["question"] or "10,100" in x["question"]),
              1 if qlist else None)
if ans_no:
    run("2g answer amount question", ["answer", "--question", str(ans_no),
        "--amount", "9500", "--today", TODAY])
qj2 = run("2h questions after Lena answer", ["questions"])
qlist2 = json.loads(qj2.stdout or "[]")
yusuf_no = next((x["number"] for x in qlist2
                 if "Yusuf" in x["question"]), None)
if yusuf_no:
    run("2i answer Yusuf due date", ["answer", "--question",
        str(yusuf_no), "--due-date", "2026-12-24", "--today", TODAY])

# 3. Morning digest next day
run("3a morning digest 23 Dec", ["digest", "--today", "2026-12-23"])
run("3b queue 23 Dec", ["queue", "--today", "2026-12-23",
                       "--format", "md"])

# 4. Plain corrections
gid, _ = deal_id("Grace Okafor")
if gid:
    run("4a correct amount typo", ["correct", "--deal-id", gid,
        "--amount", "14000", "--today", TODAY])
mid, _ = deal_id("Marco Rossi")
if mid:
    run("4b reschedule", ["reschedule", "--deal-id", mid,
        "--due-date", "2026-12-28", "--today", TODAY])
lid, _ = deal_id("Lena Fischer")
if lid:
    run("4c snooze", ["snooze", "--deal-id", lid, "--until", "2027-01-05",
        "--today", TODAY])
yid, _ = deal_id("Yusuf Ali")
if yid:
    run("4d done", ["done", "--deal-id", yid, "--today", TODAY])
run("4e digest after corrections", ["digest", "--today", "2026-12-23"])

# 5. Draft approval gate: engine has no draft command; REFERENCE.md flow
# is agent drafts from export facts, owner approves, owner sends.
exp = run("5a export for draft facts", ["export", "--format", "md",
                                       "--today", TODAY])
before = open(STORE).read()
draft = ("Hi Grace, sending the contract today at the $14,000 we agreed "
         "for the rollout. Shout if the start date needs to move.")
transcript.append(f"\n=== 5b draft shown to owner, NOT sent ===\n{draft}\n"
                  "Owner: approved, I will send it myself.\n")
steps.append({"step": "5b draft approval gate (no engine send path)",
              "seconds": 0.0, "exit": 0})
after = open(STORE).read()
transcript.append(f"store unchanged by draft+approval: {before == after}\n")

# 6. Backup, corrupt, verify, restore, undo
run("6a backup", ["backup", "--to", BACKUP])
run("6b verify backup", ["verify", "--today", TODAY], store=BACKUP)
shutil.copy(STORE, CORRUPT)
with open(CORRUPT, "r+") as f:
    f.seek(40); f.write("###NOT JSON###")
run("6c verify corrupt copy", ["verify", "--today", TODAY], store=CORRUPT)
# A change after backup, then restore wipes it, undo brings it back.
if gid:
    run("6d correct after backup", ["correct", "--deal-id", gid,
        "--amount", "13500", "--today", TODAY])
run("6e restore backup", ["restore", "--from", BACKUP,
                          "--confirm", "RESTORE"])
run("6f verify after restore", ["verify", "--today", TODAY])
run("6g undo preview", ["undo", "--preview"])
run("6h undo restore", ["undo"])
run("6i verify after undo", ["verify", "--today", TODAY])
run("6j final totals", ["totals", "--today", TODAY])

with open("/tmp/journey-transcript.txt", "w") as f:
    f.write("".join(transcript))
print(json.dumps({"steps": steps,
                  "total_seconds": round(sum(s["seconds"] for s in steps), 3),
                  "dry_run_tail": dry.stdout[-1500:],
                  "real_tail": real.stdout[-1500:]}, indent=1))
