#!/usr/bin/env python3
"""Engine tests. Fixture tests check planted ground truth integrity and
that the engine reproduces expected totals/queue from expected events.
They do NOT measure extraction accuracy; no model has run yet."""
import json, os, unittest
from nextaction import Store

HERE = os.path.dirname(os.path.abspath(__file__))


def ev(**kw):
    base = {"source_msg_id": "mX", "person": "Maya Chen", "company": "Northwind Bakery",
            "deal_title": "Website redesign"}
    base.update(kw)
    return base


class TestEngine(unittest.TestCase):
    def setUp(self):
        self.s = Store()

    def test_missing_source_rejected(self):
        r = self.s.apply_event({"person": "Maya Chen"})
        self.assertFalse(r["ok"])

    def test_create_and_totals(self):
        self.s.apply_event(ev(amount=3000, stage="discovery"))
        self.s.apply_event(ev(source_msg_id="mY", amount=4500, stage="proposal",
                              next_action="Send revised quote", due_date="2026-12-18"))
        t = self.s.totals()
        self.assertEqual(t["open_pipeline"], 4500)
        self.assertEqual(t["open_deals"], 1)
        deal = self.s.data["deals"][0]
        self.assertEqual([h["amount"] for h in deal["amount_history"]], [3000, 4500])
        self.assertTrue(all(f["source_msg_id"] for f in deal["facts"]))

    def test_alias_merge(self):
        self.s.apply_event(ev(amount=4500))
        self.s.apply_event(ev(source_msg_id="m2", person="Maya C.", amount=4500))
        self.assertEqual(len(self.s.data["people"]), 1)
        self.assertIn("Maya C.", self.s.data["people"][0]["aliases"])

    def test_email_merge_and_fuller_name_wins(self):
        self.s.apply_event(ev(person="Leo Martin", company="Martins Coffee",
                              deal_title="Loyalty", amount=5400))
        self.s.apply_event(ev(source_msg_id="m2", person="Leo Martins",
                              email="leo@martinscoffee.example",
                              company="Martins Coffee", deal_title="Loyalty", amount=5400))
        # Different normalized names, no shared email yet: two people until
        # the alias is confirmed. Engine must not silently merge.
        self.assertEqual(len(self.s.data["people"]), 2)
        self.s.apply_event(ev(source_msg_id="m3", person="Leo Martins",
                              email="leo@martinscoffee.example",
                              company="Martins Coffee", deal_title="Loyalty", amount=5400))
        self.assertEqual(len(self.s.data["people"]), 2)

    def test_first_name_unique_merges(self):
        self.s.apply_event(ev(person="Omar Haddad", company="Haddad Foods",
                              deal_title="Inventory", amount=6500))
        self.s.apply_event(ev(source_msg_id="m2", person="Omar", company="Haddad Foods",
                              deal_title="Inventory", amount=7200))
        self.assertEqual(len(self.s.data["people"]), 1)
        self.assertEqual(self.s.totals()["open_pipeline"], 7200)

    def test_ambiguous_first_name_queues_question(self):
        self.s.apply_event(ev(person="Sam Ortiz", company="Ortiz Fitness", deal_title="App"))
        self.s.apply_event(ev(source_msg_id="m2", person="Sam Lee", company="Lee Studio",
                              deal_title="Site"))
        r = self.s.apply_event(ev(source_msg_id="m3", person="Sam", deal_title="App",
                                  amount=100))
        self.assertFalse(r["ok"])
        self.assertEqual(len(self.s.data["questions"]), 1)

    def test_stage_backward_blocked_unless_correction(self):
        self.s.apply_event(ev(stage="negotiation"))
        r = self.s.apply_event(ev(source_msg_id="m2", stage="discovery"))
        self.assertIn("stage_backward", r["queued"])
        self.assertEqual(self.s.data["deals"][0]["stage"], "negotiation")
        r = self.s.apply_event(ev(source_msg_id="m3", stage="proposal", correction=True))
        self.assertEqual(self.s.data["deals"][0]["stage"], "proposal")

    def test_terminal_reopen_blocked(self):
        self.s.apply_event(ev(stage="lost", lost_reason="Budget freeze",
                              next_action="Call", due_date="2026-12-20"))
        deal = self.s.data["deals"][0]
        self.assertIsNone(deal["next_action"])
        self.assertEqual(deal["lost_reason"], "Budget freeze")
        r = self.s.apply_event(ev(source_msg_id="m2", stage="proposal"))
        self.assertIn("stage_reopen_terminal", r["queued"])

    def test_uncertain_field_not_stored(self):
        r = self.s.apply_event(ev(amount=9999, uncertain_fields=["amount"],
                                  next_action="Send quote", due_date="2026-12-21"))
        deal = self.s.data["deals"][0]
        self.assertIsNone(deal["amount"])
        self.assertEqual(deal["next_action"], "Send quote")
        self.assertIn("amount", r["queued"])
        self.assertEqual(len(self.s.data["questions"]), 1)

    def test_low_confidence_queued(self):
        r = self.s.apply_event(ev(amount=100, confidence=0.4))
        self.assertIn("low_confidence", r["queued"])

    def test_invalid_date_queued_not_stored(self):
        r = self.s.apply_event(ev(due_date="next Friday-ish"))
        self.assertIn("due_date_invalid", r["queued"])
        self.assertIsNone(self.s.data["deals"][0]["due_date"])

    def test_queue_ranking_overdue_first(self):
        self.s.apply_event(ev(person="A One", company="A", deal_title="D1", amount=100,
                              next_action="Call", due_date="2026-12-19"))
        self.s.apply_event(ev(source_msg_id="m2", person="B Two", company="B",
                              deal_title="D2", amount=99999, next_action="Call",
                              due_date="2026-12-15"))
        self.s.apply_event(ev(source_msg_id="m3", person="C Three", company="C",
                              deal_title="D3", amount=500, next_action="Call",
                              due_date="2026-12-20"))
        self.s.apply_event(ev(source_msg_id="m4", person="D Four", company="D",
                              deal_title="D4", amount=500, next_action="Call",
                              due_date="2026-12-27"))
        q = self.s.queue("2026-12-20")
        self.assertEqual([r["person"] for r in q],
                         ["B Two", "A One", "C Three", "D Four"])
        self.assertEqual(q[0]["days_overdue"], 5)
        self.assertEqual(q[2]["days_overdue"], 0)

    def test_won_lost_excluded_from_queue_and_open(self):
        self.s.apply_event(ev(amount=4000, stage="won", next_action="Kickoff",
                              due_date="2026-12-28"))
        t = self.s.totals()
        self.assertEqual((t["open_pipeline"], t["won"]), (0, 4000))

    def test_exports_contain_sources(self):
        self.s.apply_event(ev(amount=4500, stage="proposal",
                              next_action="Send revised quote", due_date="2026-12-18"))
        self.assertIn("mX", self.s.export_csv())
        md = self.s.export_markdown("2026-12-20")
        self.assertIn("2d overdue", md)
        self.assertIn("$4,500", md)

    def test_persistence_roundtrip(self):
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "store.json")
            Store(path).apply_event(ev(amount=4500))
            s2 = Store(path)
            self.assertEqual(s2.totals()["open_pipeline"], 4500)


class TestFixture(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with open(os.path.join(HERE, "fixture", "messages.json")) as f:
            cls.msgs = json.load(f)
        with open(os.path.join(HERE, "fixture", "expected.json")) as f:
            cls.exp = json.load(f)

    def test_fixture_shape(self):
        m = self.msgs["messages"]
        self.assertEqual(len(m), 60)
        self.assertEqual(len({x["id"] for x in m}), 60)
        self.assertTrue(self.msgs["mock"] and self.exp["mock"])
        self.assertEqual(len(self.exp["deals"]), 12)
        stages = {d["stage"] for d in self.exp["deals"]}
        self.assertIn("lost", stages)
        self.assertIn("won", stages)
        changed = [d for d in self.exp["deals"] if len(d["amount_history"]) > 1]
        self.assertGreaterEqual(len(changed), 3)
        aliased = [d for d in self.exp["deals"] if d["aliases"]]
        self.assertGreaterEqual(len(aliased), 4)

    def test_expected_totals_arithmetic(self):
        deals = self.exp["deals"]
        open_sum = sum(d["amount"] for d in deals
                       if d["stage"] not in ("won", "lost"))
        self.assertEqual(open_sum, self.exp["totals"]["open_pipeline"])
        overdue = [d["deal_id"] for d in deals if d["overdue"]]
        self.assertEqual(sorted(overdue), sorted(self.exp["totals"]["overdue_deal_ids"]))

    def test_engine_reproduces_expected(self):
        s = Store()
        for d in self.exp["deals"]:
            for i, amt in enumerate(d["amount_history"]):
                s.apply_event({"source_msg_id": f"exp-{d['deal_id']}-{i}",
                               "person": d["person"], "company": d["company"],
                               "deal_title": d["title"], "amount": amt})
            s.apply_event({"source_msg_id": f"exp-{d['deal_id']}-final",
                           "person": d["person"], "company": d["company"],
                           "deal_title": d["title"], "stage": d["stage"],
                           "next_action": d["next_action"], "due_date": d["due_date"],
                           "lost_reason": d.get("lost_reason")})
        t = s.totals()
        self.assertEqual(t["open_pipeline"], self.exp["totals"]["open_pipeline"])
        self.assertEqual(t["won"], self.exp["totals"]["won"])
        self.assertEqual(t["lost"], self.exp["totals"]["lost"])
        self.assertEqual(len(s.data["people"]), 12)
        q = s.queue(self.exp["reference_date"])
        overdue_people = [r["person"] for r in q if r["days_overdue"] > 0]
        self.assertEqual(overdue_people, ["Sam Ortiz", "Maya Chen", "Aisha Rahman"])
        due_today = [r["person"] for r in q if r["days_overdue"] == 0]
        self.assertEqual(due_today, ["Tom Becker"])


if __name__ == "__main__":
    unittest.main(verbosity=2)


class TestConfirmedAlias(unittest.TestCase):
    def test_confirmed_alias_merges_nickname(self):
        s = Store()
        s.apply_event({"source_msg_id": "m1", "person": "Jonah Park",
                       "company": "Park Dental", "aliases": ["Jon"],
                       "deal_title": "Booking", "amount": 8000})
        s.apply_event({"source_msg_id": "m2", "person": "Jon",
                       "company": "Park Dental", "deal_title": "Booking",
                       "stage": "qualified"})
        self.assertEqual(len(s.data["people"]), 1)
        self.assertEqual(len(s.data["deals"]), 1)


class TestUndatedMentionGuard(unittest.TestCase):
    def test_undated_mention_does_not_erase_dated_next_action(self):
        import tempfile, os
        from nextaction import Store
        with tempfile.TemporaryDirectory() as d:
            s = Store(os.path.join(d, "store.json"))
            s.apply_event({"source_msg_id": "x1", "person": "Jonah Park",
                     "next_action": "Demo call", "due_date": "2026-12-22"})
            s.apply_event({"source_msg_id": "x2", "person": "Jonah Park",
                     "next_action": "Confirm text reminders inclusion"})
            deal = s.data["deals"][0]
            self.assertEqual(deal["next_action"], "Demo call")
            self.assertEqual(deal["due_date"], "2026-12-22")


class TestPiece5QuestionCuts(unittest.TestCase):
    """Piece 5 general engine changes: fewer owner questions, same stored state."""

    def test_later_certain_event_resolves_open_question(self):
        s = Store()
        s.apply_event(ev(amount=9999, uncertain_fields=["amount"]))
        self.assertEqual(len(s.data["questions"]), 1)
        s.apply_event(ev(source_msg_id="m2", amount=4500))
        self.assertEqual(len(s.data["questions"]), 0)
        self.assertEqual(s.data["deals"][0]["amount"], 4500)

    def test_unresolved_question_stays(self):
        s = Store()
        s.apply_event(ev(amount=9999, uncertain_fields=["amount"]))
        s.apply_event(ev(source_msg_id="m2", next_action="Call",
                         due_date="2026-12-21"))
        self.assertEqual(len(s.data["questions"]), 1)
        self.assertIsNone(s.data["deals"][0]["amount"])

    def test_low_confidence_noop_queues_nothing(self):
        s = Store()
        r = s.apply_event(ev(confidence=0.5, uncertain_fields=["next_action"]))
        self.assertEqual(len(s.data["questions"]), 0)
        self.assertNotIn("low_confidence", r["queued"])

    def test_low_confidence_with_storable_field_still_queues(self):
        s = Store()
        r = s.apply_event(ev(amount=100, confidence=0.5))
        self.assertIn("low_confidence", r["queued"])
        self.assertEqual(len(s.data["questions"]), 1)

    def test_backward_stage_mention_no_owner_question(self):
        s = Store()
        s.apply_event(ev(stage="proposal"))
        r = s.apply_event(ev(source_msg_id="m2", stage="qualified"))
        self.assertIn("stage_backward", r["queued"])  # not applied
        self.assertEqual(s.data["deals"][0]["stage"], "proposal")
        self.assertEqual(len(s.data["questions"]), 0)

    def test_terminal_reopen_still_queues_question(self):
        s = Store()
        s.apply_event(ev(stage="lost", lost_reason="Budget freeze"))
        s.apply_event(ev(source_msg_id="m2", stage="proposal"))
        self.assertEqual(len(s.data["questions"]), 1)
