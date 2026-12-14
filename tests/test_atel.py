"""
Telemetry tests: paired started/finished events and queryability.
"""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from atel.core import actions, init_db, query_events, record_event, timeline


class TestAtel(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = Path(self.tmp.name) / "events.sqlite"
        init_db(self.db)

    def tearDown(self):
        self.tmp.cleanup()

    def test_init_creates_db(self):
        self.assertTrue(self.db.exists())

    def test_actions_pairs_started_finished(self):
        with actions("unit_test_action", {"foo": 1}, path=self.db) as ctx:
            ctx["result"] = 42

        events = query_events(action="unit_test_action", path=self.db)
        kinds = {e["kind"] for e in events}
        self.assertIn("started", kinds)
        self.assertIn("finished", kinds)

        started = [e for e in events if e["kind"] == "started"][0]
        finished = [e for e in events if e["kind"] == "finished"][0]
        self.assertEqual(finished["parent_id"], started["id"])
        self.assertEqual(finished["status"], "ok")
        self.assertIsNotNone(finished["duration_ms"])
        self.assertGreaterEqual(finished["duration_ms"], 0)

    def test_actions_error_status(self):
        with self.assertRaises(RuntimeError):
            with actions("failing_action", path=self.db):
                raise RuntimeError("boom")

        events = query_events(action="failing_action", path=self.db)
        finished = [e for e in events if e["kind"] == "finished"][0]
        self.assertEqual(finished["status"], "error")

    def test_search(self):
        record_event("info", action="solve_equation", payload={"eq": "x=1"}, path=self.db)
        record_event("info", action="other", payload={"eq": "y=2"}, path=self.db)
        hits = query_events(search="solve", path=self.db)
        self.assertTrue(any(h["action"] == "solve_equation" for h in hits))
        self.assertFalse(any(h["action"] == "other" for h in hits))

    def test_timeline(self):
        with actions("tl_action", path=self.db) as ctx:
            ctx["ok"] = True
        pairs = timeline(action="tl_action", path=self.db)
        self.assertEqual(len(pairs), 1)
        self.assertEqual(pairs[0]["action"], "tl_action")
        self.assertEqual(pairs[0]["status"], "ok")
        self.assertIsNotNone(pairs[0]["duration_ms"])


if __name__ == "__main__":
    unittest.main()
