"""Demo lane tests: one-command sample, safe reset, plain refusals."""
import io
import json
import os
import tempfile
import unittest
from contextlib import redirect_stdout

import demo


def run(argv):
    out = io.StringIO()
    with redirect_stdout(out):
        code = demo.main(argv)
    return code, out.getvalue()


class DemoTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.store = os.path.join(self.dir, "nextaction-demo-store.json")

    def test_build_shows_full_digest(self):
        code, out = run(["--store", self.store, "--today", "2026-12-21"])
        self.assertEqual(code, 0)
        for needle in ("Sample pipeline built", "Start here",
                       "Maya Chen", "Jonah Park", "Priya Nair",
                       "Sam Lee", "Recently lost", "Chose a cheaper",
                       "demo.py --reset", "demo.py --remove",
                       "Target: $50,000", "Gap to the usual 3x",
                       "--period quarter"):
            self.assertIn(needle, out)
        with open(self.store) as f:
            self.assertTrue(json.load(f)["nextaction_demo"])

    def test_rerun_keeps_state_reset_rebuilds(self):
        run(["--store", self.store, "--today", "2026-12-21"])
        code, out = run(["--store", self.store, "--today", "2026-12-21"])
        self.assertEqual(code, 0)
        self.assertIn("already here", out)
        code, out = run(["--store", self.store, "--reset",
                         "--today", "2026-12-22"])
        self.assertEqual(code, 0)
        self.assertIn("Sample pipeline built", out)

    def test_refuses_real_store_and_remove_is_safe(self):
        real = os.path.join(self.dir, "nextaction-store.json")
        with open(real, "w") as f:
            json.dump({"people": [], "deals": []}, f)
        for argv in (["--store", real], ["--store", real, "--reset"],
                     ["--store", real, "--remove"]):
            code, out = run(argv)
            self.assertEqual(code, 2)
            self.assertIn("will not touch it", out)
            self.assertTrue(os.path.exists(real))
        run(["--store", self.store])
        code, out = run(["--store", self.store, "--remove"])
        self.assertEqual(code, 0)
        self.assertFalse(os.path.exists(self.store))
        code, out = run(["--store", self.store, "--remove"])
        self.assertEqual(code, 0)
        self.assertIn("Nothing was changed", out)

    def test_undo_then_reset_still_recognises_sample(self):
        run(["--store", self.store, "--today", "2026-12-21"])
        import nextaction
        store = nextaction.Store(self.store)
        self.assertTrue(store.undo()["ok"])
        code, out = run(["--store", self.store, "--reset",
                         "--today", "2026-12-21"])
        self.assertEqual(code, 0)
        self.assertIn("Sample pipeline built", out)

    def test_bad_date_plain_error(self):
        code, out = run(["--store", self.store, "--today", "21/12/2026"])
        self.assertEqual(code, 2)
        self.assertIn("YYYY-MM-DD", out)
        self.assertFalse(os.path.exists(self.store))

    def test_reset_and_remove_conflict_refused(self):
        run(["--store", self.store])
        code, out = run(["--store", self.store, "--reset",
                         "--remove"])
        self.assertEqual(code, 2)
        self.assertIn("Pick one", out)
        self.assertTrue(os.path.exists(self.store))

    def test_build_refuses_non_demo_directly(self):
        real = os.path.join(self.dir, "real.json")
        with open(real, "w") as f:
            json.dump({"people": []}, f)
        import datetime
        with self.assertRaises(ValueError):
            demo.build(real, datetime.date(2026, 12, 22))
        self.assertTrue(os.path.exists(real))


if __name__ == "__main__":
    unittest.main()
