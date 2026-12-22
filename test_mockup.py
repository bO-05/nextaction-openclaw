import pathlib
import unittest


class TestMockupProfessionalFloor(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.html = (pathlib.Path(__file__).parent / "mockup" / "index.html").read_text()

    def test_landmarks_and_focus_management(self):
        for needle in [
            'class="skip" href="#main"',
            '<main id="main" tabindex="-1">',
            'aria-controls="tl-',
            'expandedTimelines',
            'restoreAct',
            'moveFocus',
            'focusStatus("intakeStatus")',
            'aria-current',
        ]:
            self.assertIn(needle, self.html)

    def test_human_surfaces_and_coherent_hero(self):
        for needle in [
            "Needs you on 9 deals: 1 invoice overdue, ",
            "needIds", "No invoice is waiting to come due",
            "Chase payment</strong> — Tom Becker, $2,500",
            "dcNeeds", "dcList", "dcFoot", "heroRows",
            "Nothing is snoozed",
            "Decide the next step",
            "fmtDate(d.due)",
            "stuckInStage",
            "nobody named to sign",
            "champion",
            "coverageLine",
            "Gap to the usual 3x cover",
            "sample target, owner-set",
        ]:
            self.assertIn(needle, self.html)
        for robot in ["stage=<b>", "amount=<b>", "Clear: \" + clear.join"]:
            self.assertNotIn(robot, self.html)

    def test_won_deal_one_digest_row_earliest_obligation(self):
        # Tom Becker: overdue invoice chase is the row; his kickoff
        # rides on it, no second Won follow-through row (engine parity).
        for needle in ["alsoFollow(d)", 'd.payment === "paid"',
                       '", your chase" + alsoFollow(d)']:
            self.assertIn(needle, self.html)

    def test_totals_overdue_split_and_other_currencies(self):
        # Totals must make the digest's split: overdue ON YOU vs a
        # customer's late invoice to chase, due-today counted alone
        # (seed: 3 on you, 2 due today, Tom's $2,500 invoice overdue;
        # the old line read "3 overdue · 5 due now" and hid the chase).
        for needle in ['" on you"', '" due today"', '" to chase"',
                       "nInvOverdue", "otherWon", "otherLost",
                       '" · also won:"', '" · also lost:"']:
            self.assertIn(needle, self.html)
        self.assertNotIn('" due now"', self.html)
        self.assertNotIn("dueNow", self.html)

    def test_draft_refuses_without_next_step(self):
        # Done clears next/due; generating then wrote "Next step on
        # my side: , at the $6,800 we discussed" and stayed
        # approvable. Lost deals likewise get no invented follow-up.
        for needle in ['d.stage === "Lost" || !d.next',
                       "no next step is ",
                       "nothing honest to promise",
                       "that deal is lost, "]:
            self.assertIn(needle, self.html)

    def test_terminal_transition_clears_preclose_promise(self):
        # Advance-to-Won kept Nina's "Send revised terms" (digest:
        # "signed, send invoice; also send revised terms") and
        # Mark-lost kept Maya's "Send proposal". Engine clears
        # next/due on terminal stage; mockup must match, and the
        # card must not render a blank "Next:" for closed deals.
        for needle in ['d.stage === "Won" || d.stage === "Lost"',
                       'd.next = ""; d.due = null; d.snoozedUntil = null;',
                       "none, this deal is lost",
                       "invoice sent, chase payment if it slips"]:
            self.assertIn(needle, self.html)

    def test_done_on_won_deal_status_names_money_side(self):
        # Done on Tom's won kickoff said "shows under no due date",
        # but that section is open deals only; his overdue invoice
        # chase still leads the digest. Status must say so.
        for needle in ["the overdue invoice chase still leads the digest",
                       "sending the invoice still leads the digest",
                       "the invoice is still waiting on them",
                       '(finished || "the dated promise")']:
            self.assertIn(needle, self.html)

    def test_paid_preset_is_collected_not_uninvoiced(self):
        # Nina preset: "paid the $4,000 invoice" set Won but never
        # payment=paid, so digest said "Won, not invoiced yet /
        # Send invoice" and totals counted $4,000 outstanding,
        # $0 collected. Paid in her words means collected, and her
        # undated kickoff must still surface in the digest.
        for needle in ['d.payment = "paid"; d.invoiceDue = null;',
                       "no invoice is sent to someone who already paid",
                       '"paid, no due date"']:
            self.assertIn(needle, self.html)

    def test_clear_line_never_contradicts_digest_rows(self):
        # Seed digest leads with Tom's overdue invoice chase, yet the
        # clear line claimed "Every won deal is invoiced or paid";
        # snoozing the three overdue deals added "Nothing is
        # overdue" beside the Snoozed row. Engine suppresses both
        # all-clears; mockup must match.
        for needle in ['secCount["invoices overdue, chase payment"]',
                       'secCount["snoozed"]',
                       'c !== "won, not invoiced yet"']:
            self.assertIn(needle, self.html)

    def test_draft_never_approvable_under_another_person(self):
        # Generate Jonah's draft, select Maya, approve: outbox was
        # labelled "Maya Chen" holding "Hi Jonah ... $6,800".
        # Draft text is bound to its deal; switching locks approval
        # and approveDraft itself refuses a mismatched owner.
        for needle in ["var draftDealId = null",
                       "draftDealId = d.id;",
                       "draftDealId !== id",
                       "draftDealId !== selectedId",
                       "dealById(draftDealId || selectedId)",
                       "cannot be approved for"]:
            self.assertIn(needle, self.html)

    def test_surname_answer_undoable_and_logged(self):
        # Answering "Ravi Menon" mutated the contact with no undo
        # snapshot and no ledger entry, so one Undo fell through to
        # "add Ravi" and deleted the whole deal, question included.
        # The answer now snapshots first, logs to ledger + timeline,
        # and snapshots carry the pending question so undoing any
        # answered question brings the question back.
        for needle in ["snapshot(\"complete \" + d.person",
                       'src:"owner:answer"',
                       "Owner answered the full-name question",
                       "pendingQuestion: pendingQuestion",
                       "pendingQuestion = s.pendingQuestion || null",
                       "showQuestion(pendingQuestion)"]:
            self.assertIn(needle, self.html)

    def test_accessibility_floor(self):
        for needle in [
            "@media (forced-colors:active)",
            "@media (prefers-reduced-motion:reduce)",
            "min-height:48px",
            "outline:3px solid var(--focus)",
        ]:
            self.assertIn(needle, self.html)
        self.assertNotIn("article.deal.closed{opacity:.72}", self.html)


if __name__ == "__main__":
    unittest.main()
