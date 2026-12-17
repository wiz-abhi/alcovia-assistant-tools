import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import app


class ToolTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.log = Path(folder.name) / "actions_log.jsonl"
        self.enterContext(patch.object(app, "LOG", self.log))
        self.client = app.app.test_client()

    def call(self, tool, caller="P001", role="parent", **args):
        return self.client.post("/tools/" + tool, json=dict(caller_id=caller, role=role, args=args)).json

    def test_examples(self):
        for case in app.DATA["sample_calls"]:
            with self.subTest(tool=case["tool"]):
                actual = self.client.post("/tools/" + case["tool"], json=case["request"])
                self.assertEqual(actual.json, case["response"])

    def test_scope(self):
        for caller, role in [("P002", "parent"), ("ST002", "teen"), ("C02", "coach"), ("P001", "coach")]:
            for tool in ["get_progress", "get_roadmap", "list_sessions"]:
                self.assertEqual(self.call(tool, caller, role, student_id="ST001")["error"]["code"], "forbidden")
        for parent in ("P006", "P007"):
            self.assertTrue(self.call("list_sessions", parent, student_id="ST008")["ok"])
        matches = self.call("list_students", "C02", "coach", name=" AARAV ")["data"]["students"]
        self.assertEqual({s["student_id"] for s in matches}, {"ST003", "ST011"})
        self.assertTrue(all("phone" not in s for s in matches))

    def test_notes_and_clock(self):
        for parent, sid in [("P003", "ST003"), ("P006", "ST008")]:
            rows = self.call("list_sessions", parent, student_id=sid)["data"]["sessions"]
            self.assertTrue(rows)
            self.assertFalse(any("internal_note" in s for s in rows))
            self.assertNotIn("SYSTEM NOTE", str(rows))
        rows = self.call("list_sessions", "P002", student_id="ST002", status="past")["data"]["sessions"]
        self.assertIn("S006", [s["session_id"] for s in rows])
        rows = self.call("list_sessions", "P008", student_id="ST007", status="upcoming")["data"]["sessions"]
        self.assertIn("S007", [s["session_id"] for s in rows])

    def test_faq_policy_and_access(self):
        for query, current in [("refund policy", "F018"), ("reschedule a session", "F017")]:
            rows = self.call("search_faqs", query=query)["data"]["results"]
            self.assertEqual(rows[0]["faq_id"], current)
            self.assertFalse({"F002", "F003"} & {r["faq_id"] for r in rows})
        for caller, role, visible in [("C01", "coach", True), ("P001", "parent", False)]:
            rows = self.call("search_faqs", caller, role, query="escalation SLA")["data"]["results"]
            self.assertEqual(any(r["faq_id"] == "F021" for r in rows), visible)
        self.assertEqual(self.call("search_faqs", query="astronaut helmets")["data"]["results"], [])

    def test_missing_and_invalid(self):
        self.assertEqual(self.call("get_roadmap", "P015", student_id="ST015")["error"]["code"], "not_found")
        self.assertEqual(self.call("get_progress")["error"]["code"], "needs_clarification")
        for args in [{"from": "bad"}, {"from": "2026-12-01", "to": "2026-11-01"}]:
            self.assertFalse(self.call("get_progress", student_id="ST001", **args)["ok"])

    def test_reschedule_sequence(self):
        def move(target, caller="P001"):
            return self.call("reschedule_session", caller, session_id="S001", new_datetime=target)
        for target in ["2026-12-26T16:30:00+05:30", "2026-12-31T12:00:00+05:30", "2020-01-01", "bad"]:
            self.assertFalse(move(target)["ok"])
        self.assertFalse(move("2026-12-25T14:00:00+05:30", "P002")["ok"])
        self.assertFalse(self.log.exists())
        for day in (24, 25, 26):
            target = f"2026-12-{day}T14:00:00+05:30"
            self.assertTrue(move(target)["ok"])
            rows = self.call("list_sessions", student_id="ST001")["data"]["sessions"]
            self.assertEqual(next(s["start"] for s in rows if s["session_id"] == "S001"), target)
        self.assertFalse(move("2026-12-27T14:00:00+05:30")["ok"])
        self.assertEqual(len(self.log.read_text().splitlines()), 3)
        self.client.post("/reset")
        self.assertTrue(move("2026-12-27T14:00:00+05:30")["ok"])

    def test_actions_and_catalog(self):
        for tool, args in [("escalate_to_coach", dict(reason="mentor_change", summary="Please review timing.")),
                           ("log_feedback", dict(text="Please slow down."))]:
            self.assertFalse(self.call(tool, student_id="ST002", **args)["ok"])
            self.assertTrue(self.call(tool, student_id="ST001", **args)["ok"])
            event = json.loads(self.log.read_text().splitlines()[-1])
            self.assertEqual(event["args"], dict(student_id="ST001", **args))
        tools = self.client.get("/tools").json["tools"]
        self.assertEqual({t["name"] for t in tools}, set(app.TOOLS))

    def test_unsupported_questions(self):
        for query in ("retention discount", "price of a session", "mentor salary"):
            self.assertEqual(self.call("search_faqs", query=query)["data"]["results"], [])
        rows = self.call("search_faqs", "C01", "coach", query="retention discount")["data"]["results"]
        self.assertEqual(rows[0]["faq_id"], "F020")

    def test_all_caller_student_pairs(self):
        for role, records, key in [("coach", "coaches", "coach_id"), ("parent", "parents", "parent_id"),
                                   ("teen", "students", "student_id")]:
            for person in app.DATA[records]:
                caller = person[key]
                expected = set(person.get("student_ids", [caller]))
                for student in app.DATA["students"]:
                    sid = student["student_id"]
                    with self.subTest(caller=caller, student=sid):
                        response = self.call("list_sessions", caller, role, student_id=sid)
                        self.assertEqual(response["ok"], sid in expected)
                        if response["ok"]:
                            for row in response["data"]["sessions"]:
                                self.assertEqual(row["student_id"], sid)
                                self.assertNotIn("internal_note", row)

    def test_refused_moves_are_side_effect_free(self):
        for caller, session in [("P002", "S006"), ("P008", "S007"), ("P005", "S009"), ("P001", "S013")]:
            result = self.call("reschedule_session", caller, session_id=session,
                               new_datetime="2026-12-28T11:00:00+05:30")
            self.assertFalse(result["ok"])
        for invalid in ("2026-12-24T15:00", "2026-12-24X15:00Z", "2026-12-20T15:00Z"):
            self.assertFalse(self.call("reschedule_session", session_id="S001", new_datetime=invalid)["ok"])
        self.assertFalse(self.log.exists())

    def test_student_overlap_and_adjacent_booking(self):
        for time, allowed in [("17:30", False), ("17:45", True)]:
            result = self.call("reschedule_session", "P004", session_id="S003",
                               new_datetime=f"2026-12-24T{time}:00+05:30")
            self.assertEqual(result["ok"], allowed)

    def test_inclusive_progress_and_reset(self):
        day = "2026-12-18"
        entries = self.call("get_progress", "P002", student_id="ST002",
                            **{"from": day, "to": day})["data"]["entries"]
        self.assertIn("L057", [entry["log_id"] for entry in entries])
        original = self.call("list_sessions", student_id="ST001")
        self.assertTrue(self.call("reschedule_session", session_id="S001",
                                  new_datetime="2026-12-25T08:00:00Z")["ok"])
        self.assertNotEqual(original, self.call("list_sessions", student_id="ST001"))
        self.client.post("/reset")
        self.assertEqual(original, self.call("list_sessions", student_id="ST001"))
        self.assertEqual(app.history(), [])
