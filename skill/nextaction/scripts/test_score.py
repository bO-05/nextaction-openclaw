#!/usr/bin/env python3
"""Scorer sanity tests: perfect input scores 100, degraded input drops.

These test the scorer and engine together. They measure no model.
Run: python3 -m unittest test_score (from this folder)
"""
import copy, json, os, unittest

import score as scorer

HERE = os.path.dirname(os.path.abspath(__file__))
EXPECTED = json.load(open(os.path.join(
    HERE, "..", "..", "..", "fixture", "expected.json")))


class TestScorer(unittest.TestCase):
    def test_perfect_input_scores_100(self):
        r = scorer.score(scorer.expected_events(EXPECTED), EXPECTED)
        self.assertEqual(r["core_accuracy"], 1.0)
        for k in ("entity", "stage", "next_action", "date", "amount"):
            self.assertEqual(r[f"{k}_accuracy"], 1.0, k)
        self.assertEqual(r["alias_merge_rate"], 1.0)
        self.assertEqual(r["duplicate_people"], 0)
        self.assertEqual(r["extra_contacts"], 0)
        self.assertEqual(r["false_alarms"], 0)
        self.assertEqual(r["sourced_fact_rate"], 1.0)
        self.assertEqual(r["misses"], [])
        self.assertEqual(r["totals"]["open_pipeline"], 83900)
        self.assertEqual(r["totals"]["won"], 4000)
        self.assertEqual(r["totals"]["lost"], 2500)

    def test_degraded_input_drops(self):
        events = copy.deepcopy(scorer.expected_events(EXPECTED))
        # Drop one whole deal (D09 Nina Petrova).
        events = [e for e in events if "Petrova" not in (e.get("company") or "")]
        for e in events:
            if e["source_msg_id"] == "exp-D01-final":
                e["stage"] = "qualified"          # wrong stage
                e["due_date"] = "2026-12-25"      # wrong date
            if e["source_msg_id"] == "exp-D02-final":
                e["next_action"] = "Send invoice"  # wrong next action
            if e["source_msg_id"] == "exp-D03-final":
                e.pop("source_msg_id")            # unsourced, rejected
        # An extra person with an extra deal. Evidence included and
        # quoted exactly: without it the mandatory gate rejects the
        # amount and the extra person never lands to be counted. (A
        # near-name like Leo Martens now queues a same-person question
        # instead of landing, so it cannot test this counter.)
        events.append({"source_msg_id": "bad-1", "person": "Ruth Alvarez",
                       "company": "Alvarez Dental", "deal_title": "Loyalty program",
                       "amount": 5400, "stage": "qualified",
                       "evidence": "loyalty program, $5,400",
                       "source_text": "Ruth Alvarez from Alvarez Dental wants "
                                      "the loyalty program, $5,400.",
                       "confidence": 0.9})
        r = scorer.score(events, EXPECTED)
        self.assertLess(r["core_accuracy"], 1.0)
        self.assertLess(r["entity_accuracy"], 1.0)
        self.assertLess(r["stage_accuracy"], 1.0)
        self.assertLess(r["date_accuracy"], 1.0)
        self.assertLess(r["next_action_accuracy"], 1.0)
        self.assertGreaterEqual(r["extra_people_with_deals"], 1)
        self.assertGreaterEqual(r["rejected_events"], 1)
        self.assertGreater(r["false_alarms"], 0)
        self.assertTrue(r["misses"])


if __name__ == "__main__":
    unittest.main()


class TestDealLessContacts(unittest.TestCase):
    def test_deal_less_lead_is_extra_contact_not_duplicate(self):
        events = copy.deepcopy(scorer.expected_events(EXPECTED))
        events.append({"source_msg_id": "lead-1", "person": "Ruth Alvarez",
                       "company": "Alvarez Dental",
                       "evidence": "Ruth Alvarez from Alvarez Dental",
                       "source_text": "Ruth Alvarez from Alvarez Dental, "
                                      "just saying hello.",
                       "confidence": 0.9})
        r = scorer.score(events, EXPECTED)
        self.assertEqual(r["duplicate_people"], 0)
        self.assertEqual(r["extra_contacts"], 1)
        self.assertEqual(r["extra_deals"], 0)
        self.assertTrue(r["claim_gate_pass"], r["misses"])

    def test_split_fragment_person_is_duplicate(self):
        events = copy.deepcopy(scorer.expected_events(EXPECTED))
        first = EXPECTED["deals"][0]["person"].split()[-1]
        events.append({"source_msg_id": "frag-1", "person": first,
                       "company": "Unrelated Co",
                       "evidence": f"{first} from Unrelated Co",
                       "source_text": f"{first} from Unrelated Co, hello.",
                       "confidence": 0.9})
        r = scorer.score(events, EXPECTED)
        self.assertEqual(r["duplicate_people"], 1)
        self.assertEqual(r["extra_contacts"], 0)
        self.assertFalse(r["claim_gate_pass"])

    def test_expected_contact_matches_deal_less_person(self):
        expected = copy.deepcopy(EXPECTED)
        expected["contacts"] = [{"person": "Ruth Alvarez",
                                 "company": "Alvarez Dental"}]
        events = copy.deepcopy(scorer.expected_events(EXPECTED))
        events.append({"source_msg_id": "lead-1", "person": "Ruth Alvarez",
                       "company": "Alvarez Dental",
                       "evidence": "Ruth Alvarez from Alvarez Dental",
                       "source_text": "Ruth Alvarez from Alvarez Dental, "
                                      "just saying hello.",
                       "confidence": 0.9})
        r = scorer.score(events, expected)
        self.assertEqual(r["duplicate_people"], 0)
        self.assertEqual(r["extra_contacts"], 0)
        self.assertTrue(r["claim_gate_pass"], r["misses"])


class TestDroidScorerFixes(unittest.TestCase):
    def test_negated_next_action_does_not_match(self):  # H1
        self.assertFalse(scorer._next_action_match(
            "Do not send revised quote", "Send revised quote"))
        self.assertTrue(scorer._next_action_match(
            "Send revised quote", "Send revised quote"))

    def test_degenerate_no_amounts_fails_claim_gate(self):  # H1
        events = copy.deepcopy(scorer.expected_events(EXPECTED))
        for e in events:
            e.pop("amount", None)
            e.pop("aliases", None)
        r = scorer.score(events, EXPECTED)
        self.assertEqual(r["amount_accuracy"], 0.0)
        self.assertFalse(r["claim_gate_pass"])


class TestTotalsGate(unittest.TestCase):
    def test_perfect_totals_exact_and_gate_pass(self):
        r = scorer.score(scorer.expected_events(EXPECTED), EXPECTED)
        self.assertEqual(r["expected_totals"],
                         {"open_pipeline": 83900, "won": 4000,
                          "lost": 2500})
        self.assertTrue(r["totals_exact"])
        self.assertEqual(r["totals_delta"],
                         {"open_pipeline": 0, "won": 0, "lost": 0})
        self.assertTrue(r["claim_gate_pass"])

    def test_vanished_lost_total_fails_gate(self):
        # unseen2 hole: one lost deal's amount missing leaves core
        # and amount accuracy at/above 0.9, but lost total is $0.
        events = copy.deepcopy(scorer.expected_events(EXPECTED))
        lost = [d for d in EXPECTED["deals"] if d["stage"] == "lost"][0]
        for e in events:
            if e["person"] == lost["person"]:
                e.pop("amount", None)
        r = scorer.score(events, EXPECTED)
        self.assertGreaterEqual(r["core_accuracy"], 0.9)
        self.assertGreaterEqual(r["amount_accuracy"], 0.9)
        self.assertEqual(r["totals"]["lost"], 0)
        self.assertEqual(r["totals_delta"]["lost"], -2500)
        self.assertFalse(r["totals_exact"])
        self.assertFalse(r["claim_gate_pass"])

    def test_open_total_off_by_one_deal_fails_gate(self):
        events = copy.deepcopy(scorer.expected_events(EXPECTED))
        for e in events:
            if e["source_msg_id"].startswith("exp-D01-") and \
                    "amount" in e:
                e["amount"] += 1
        r = scorer.score(events, EXPECTED)
        self.assertFalse(r["totals_exact"])
        self.assertFalse(r["claim_gate_pass"])

class TestEvidenceGateAlignment(unittest.TestCase):
    # 2026-12-24 bark: engine gate grew date/lost claims, scorer
    # legacy detection did not, perfect input scored 39.58% and
    # README's 10-of-10 / run-4-reproduces claims were false.
    def test_perfect_events_carry_evidence_not_legacy(self):
        r = scorer.score(scorer.expected_events(EXPECTED), EXPECTED)
        self.assertEqual(r["legacy_replay_events"], 0)
        self.assertEqual(r["rejected_events"], 0)
        self.assertEqual(r["core_accuracy"], 1.0)

    def test_date_only_pre_gate_event_is_legacy_replay(self):
        ev = {"source_msg_id": "old-1", "person": "Maya Chen",
              "company": "Northwind Bakery",
              "deal_title": "Website redesign with online ordering",
              "due_date": "2026-12-18"}
        self.assertTrue(scorer._needs_evidence(ev))
        r = scorer.score([ev], EXPECTED)
        self.assertEqual(r["legacy_replay_events"], 1)
        self.assertEqual(r["rejected_events"], 0)
