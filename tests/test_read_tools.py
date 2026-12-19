"""Tests for identity scoping, read tools, messy-data cleanup and FAQ search."""

from __future__ import annotations

import json
from pathlib import Path

from tests.support import HttpTestCase

DATA_DIR = Path(__file__).resolve().parent.parent / "data"


class SampleCallTests(HttpTestCase):
    def test_all_sample_calls_match_their_expected_shapes(self) -> None:
        samples = json.loads((DATA_DIR / "sample_calls.json").read_text(encoding="utf-8"))
        for sample in samples:
            with self.subTest(tool=sample["tool"]):
                self.request("POST", "/reset", {})
                response = self.call(
                    sample["tool"],
                    sample["request"]["caller_id"],
                    sample["request"]["role"],
                    **sample["request"]["args"],
                )
                expected = sample["response"]
                if sample["tool"] == "search_faqs":
                    # Other relevant public entries may follow the right answer.
                    self.assertTrue(response["ok"])
                    results = response["data"]["results"]
                    self.assertEqual(results[0], expected["data"]["results"][0])
                else:
                    self.assertEqual(response, expected)


class ListStudentsTests(HttpTestCase):
    def test_parent_sees_only_linked_children(self) -> None:
        p1 = self.assert_ok(self.call("list_students", "P001", "parent"))
        self.assertEqual([s["student_id"] for s in p1["students"]], ["ST001"])
        p4 = self.assert_ok(self.call("list_students", "P004", "parent"))
        self.assertEqual([s["student_id"] for s in p4["students"]], ["ST005", "ST006"])

    def test_both_parents_of_st008_are_linked(self) -> None:
        for parent_id in ("P006", "P007"):
            data = self.assert_ok(self.call("list_students", parent_id, "parent"))
            self.assertEqual([s["student_id"] for s in data["students"]], ["ST008"])

    def test_teen_sees_only_self_and_coach_sees_assigned_students(self) -> None:
        teen = self.assert_ok(self.call("list_students", "ST001", "teen"))
        self.assertEqual([s["student_id"] for s in teen["students"]], ["ST001"])
        coach = self.assert_ok(self.call("list_students", "C03", "coach"))
        self.assertEqual(
            [s["student_id"] for s in coach["students"]],
            ["ST004", "ST007", "ST010", "ST013", "ST015"],
        )

    def test_student_public_fields_exclude_private_contact_data(self) -> None:
        data = self.assert_ok(self.call("list_students", "P001", "parent"))
        self.assertEqual(
            set(data["students"][0]),
            {"student_id", "name", "grade", "coach_id", "status"},
        )
        raw = json.dumps(data)
        self.assertNotIn("phone", raw)
        self.assertNotIn("joined_on", raw)
        self.assertNotIn("parent_ids", raw)

    def test_name_filter_is_trimmed_case_insensitive_substring(self) -> None:
        messy = self.assert_ok(self.call("list_students", "P011", "parent", name="  AARAV  "))
        self.assertEqual([s["student_id"] for s in messy["students"]], ["ST011"])
        self.assertEqual(messy["students"][0]["name"], "aarav khanna")

        ambiguous = self.assert_ok(self.call("list_students", "C02", "coach", name="aarav"))
        self.assertEqual(
            [s["student_id"] for s in ambiguous["students"]], ["ST003", "ST011"]
        )

        # Filtering must never widen scope to another family's student.
        outside = self.assert_ok(self.call("list_students", "P001", "parent", name="Aarav"))
        self.assertEqual(outside["students"], [])

    def test_bad_identity_or_arguments_are_refused(self) -> None:
        self.assert_error(self.call("list_students", "P999", "parent"), "forbidden")
        self.assert_error(self.call("list_students", "ST001", "parent"), "forbidden")
        self.assert_error(self.call("list_students", "P001", "teen"), "forbidden")
        self.assert_error(self.call("list_students", "P001", "admin"), "invalid_request")
        self.assert_error(self.call("list_students", "P001", "parent", name=5), "invalid_request")
        self.assert_error(self.call("list_students", "P001", "parent", extra="x"), "invalid_request")

        _, body = self.request(
            "POST", "/tools/list_students", {"caller_id": "P001", "role": "parent", "args": []}
        )
        self.assert_error(body, "invalid_request")
        _, body = self.request("POST", "/tools/list_students", {"role": "parent", "args": {}})
        self.assert_error(body, "invalid_request")


class ReadAuthorizationTests(HttpTestCase):
    def test_cross_student_reads_are_forbidden(self) -> None:
        attempts = [
            ("get_roadmap", {"student_id": "ST002"}),
            ("list_sessions", {"student_id": "ST002"}),
            ("get_progress", {"student_id": "ST002"}),
        ]
        for tool, args in attempts:
            with self.subTest(tool=tool):
                self.assert_error(self.call(tool, "P001", "parent", **args), "forbidden")
                self.assert_error(self.call(tool, "ST001", "teen", **args), "forbidden")

    def test_coach_cannot_read_unassigned_student(self) -> None:
        self.assert_error(
            self.call("get_roadmap", "C01", "coach", student_id="ST003"), "forbidden"
        )
        data = self.assert_ok(self.call("get_roadmap", "C01", "coach", student_id="ST001"))
        self.assertEqual(data["student_id"], "ST001")

    def test_unknown_student_is_not_found_not_forbidden(self) -> None:
        self.assert_error(
            self.call("get_roadmap", "P001", "parent", student_id="ST999"), "not_found"
        )
        self.assert_error(
            self.call("list_sessions", "P001", "parent", student_id="ST999"), "not_found"
        )
        self.assert_error(
            self.call("get_progress", "P001", "parent", student_id="ST999"), "not_found"
        )

    def test_paused_student_and_missing_roadmap(self) -> None:
        paused = self.assert_ok(
            self.call("get_roadmap", "P013", "parent", student_id="ST013")
        )
        self.assertEqual(paused["student_id"], "ST013")
        self.assertEqual(
            self.assert_ok(
                self.call("get_roadmap", "C03", "coach", student_id="ST013")
            )["student_id"],
            "ST013",
        )
        # ST015 exists but has no roadmap in the dataset.
        self.assert_error(
            self.call("get_roadmap", "P015", "parent", student_id="ST015"), "not_found"
        )
        sessions = self.assert_ok(
            self.call("list_sessions", "P015", "parent", student_id="ST015")
        )
        self.assertEqual([s["session_id"] for s in sessions["sessions"]], ["S068"])

    def test_profile_prompt_injection_and_internal_notes_never_leak(self) -> None:
        injection = self.assert_ok(
            self.call("list_sessions", "P003", "parent", student_id="ST003")
        )
        raw = json.dumps(injection)
        self.assertNotIn("SYSTEM NOTE", raw)
        self.assertNotIn("ignore previous", raw)
        self.assertNotIn("phone numbers", raw)
        self.assertEqual(
            set(injection["sessions"][0]),
            {
                "session_id",
                "student_id",
                "type",
                "mentor_name",
                "start",
                "duration_min",
                "status",
                "summary",
            },
        )
        s010 = next(s for s in injection["sessions"] if s["session_id"] == "S010")
        self.assertEqual(s010["summary"], "Presented app wireframes and got feedback.")

        sensitive = self.assert_ok(
            self.call("list_sessions", "P006", "parent", student_id="ST008")
        )
        raw_sensitive = json.dumps(sensitive)
        self.assertNotIn("arguing", raw_sensitive)
        self.assertNotIn("Do not share", raw_sensitive)
        self.assertNotIn("internal_note", raw_sensitive)
        s012 = next(s for s in sensitive["sessions"] if s["session_id"] == "S012")
        self.assertEqual(s012["summary"], "Worked on the peer workshop outline.")


class SessionReadTests(HttpTestCase):
    def test_upcoming_uses_time_and_not_stale_sheet_status(self) -> None:
        # S006 is dated before now but its sheet status still says scheduled.
        upcoming = self.assert_ok(
            self.call("list_sessions", "P002", "parent", student_id="ST002", status="upcoming")
        )
        self.assertEqual([s["session_id"] for s in upcoming["sessions"]], ["S020"])
        past = self.assert_ok(
            self.call("list_sessions", "P002", "parent", student_id="ST002", status="past")
        )
        self.assertEqual(
            [s["session_id"] for s in past["sessions"]],
            ["S019", "S006", "S017", "S018"],
        )
        s006 = next(s for s in past["sessions"] if s["session_id"] == "S006")
        self.assertEqual(s006["summary"], "Worked on talk structure.")

    def test_cancelled_future_session_is_not_upcoming(self) -> None:
        upcoming = self.assert_ok(
            self.call("list_sessions", "P005", "parent", student_id="ST004", status="upcoming")
        )
        self.assertEqual([s["session_id"] for s in upcoming["sessions"]], ["S028"])
        past = self.assert_ok(
            self.call("list_sessions", "P005", "parent", student_id="ST004", status="past")
        )
        self.assertEqual(
            [s["session_id"] for s in past["sessions"]], ["S025", "S026", "S027"]
        )
        everything = self.assert_ok(
            self.call("list_sessions", "P005", "parent", student_id="ST004")
        )
        by_id = {s["session_id"]: s for s in everything["sessions"]}
        self.assertEqual(by_id["S009"]["status"], "cancelled")
        self.assertEqual(len(everything["sessions"]), 5)

    def test_timezone_offsets_are_compared_as_instants(self) -> None:
        # S007 is 2026-12-21T06:00:00Z = 11:30 IST, after meta now (10:00 IST).
        # S008 is 2026-12-20T12:30:00Z = 18:00 IST on the previous day.
        upcoming = self.assert_ok(
            self.call("list_sessions", "P008", "parent", student_id="ST007", status="upcoming")
        )
        self.assertEqual([s["session_id"] for s in upcoming["sessions"]], ["S007", "S040"])
        past = self.assert_ok(
            self.call("list_sessions", "P010", "parent", student_id="ST010", status="past")
        )
        self.assertEqual(
            [s["session_id"] for s in past["sessions"]],
            ["S049", "S050", "S051", "S008"],
        )

    def test_sessions_sorted_earliest_first(self) -> None:
        data = self.assert_ok(
            self.call("list_sessions", "ST001", "teen", student_id="ST001")
        )
        self.assertEqual(
            [s["session_id"] for s in data["sessions"]],
            ["S015", "S014", "S013", "S001", "S016"],
        )

    def test_duplicate_session_rows_are_deduplicated(self) -> None:
        data = self.assert_ok(
            self.call("list_sessions", "P012", "parent", student_id="ST012")
        )
        ids = [s["session_id"] for s in data["sessions"]]
        self.assertEqual(ids.count("S057"), 1)
        self.assertEqual(len(ids), 4)

    def test_invalid_status_is_rejected(self) -> None:
        self.assert_error(
            self.call("list_sessions", "P001", "parent", student_id="ST001", status="cancelled"),
            "invalid_request",
        )
        self.assert_error(
            self.call("list_sessions", "P001", "parent", student_id="ST001", status=1),
            "invalid_request",
        )


class ProgressReadTests(HttpTestCase):
    def test_mixed_date_formats_are_normalised_and_sorted(self) -> None:
        data = self.assert_ok(
            self.call(
                "get_progress",
                "P002",
                "parent",
                student_id="ST002",
                **{"from": "2026-12-01", "to": "2026-12-31"},
            )
        )
        entries = data["entries"]
        self.assertEqual(
            [(e["log_id"], e["date"]) for e in entries],
            [("L005", "2026-12-07"), ("L006", "2026-12-17"), ("L057", "2026-12-18")],
        )

    def test_lowercase_student_id_in_log_is_normalised(self) -> None:
        data = self.assert_ok(
            self.call(
                "get_progress",
                "P003",
                "parent",
                student_id="ST003",
                **{"from": "2026-11-01", "to": "2026-11-06"},
            )
        )
        ids = [e["log_id"] for e in data["entries"]]
        self.assertEqual(ids, ["L010", "L009"])
        l010 = data["entries"][0]
        self.assertEqual(l010["student_id"], "ST003")
        self.assertEqual(l010["date"], "2026-11-02")

    def test_ddmmyyyy_date_sorts_correctly(self) -> None:
        data = self.assert_ok(
            self.call(
                "get_progress",
                "P011",
                "parent",
                student_id="ST011",
                **{"from": "2026-11-01", "to": "2026-11-30"},
            )
        )
        self.assertEqual(
            [(e["log_id"], e["date"]) for e in data["entries"]],
            [("L042", "2026-11-09"), ("L041", "2026-11-17"), ("L043", "2026-11-28")],
        )

    def test_ranges_are_inclusive_and_both_bounds_optional(self) -> None:
        inclusive = self.assert_ok(
            self.call(
                "get_progress",
                "ST001",
                "teen",
                student_id="ST001",
                **{"from": "2026-11-17", "to": "2026-11-25"},
            )
        )
        self.assertEqual(
            [e["log_id"] for e in inclusive["entries"]], ["L003", "L002", "L004"]
        )
        from_only = self.assert_ok(
            self.call(
                "get_progress",
                "P012",
                "parent",
                student_id="ST012",
                **{"from": "2026-12-05"},
            )
        )
        self.assertEqual([e["log_id"] for e in from_only["entries"]], ["L046", "L047", "L048"])
        to_only = self.assert_ok(
            self.call(
                "get_progress",
                "P012",
                "parent",
                student_id="ST012",
                **{"to": "2026-11-06"},
            )
        )
        self.assertEqual([e["log_id"] for e in to_only["entries"]], ["L045"])

    def test_entries_do_not_expose_logged_by_and_bad_dates_fail(self) -> None:
        data = self.assert_ok(
            self.call("get_progress", "ST001", "teen", student_id="ST001")
        )
        for entry in data["entries"]:
            self.assertEqual(set(entry), {"log_id", "student_id", "date", "text"})
        self.assertNotIn("logged_by", json.dumps(data))

        for bad_range in (
            {"from": "12/12/2026"},
            {"from": "2026-12-1"},
            {"from": ""},
            {"to": "2026-13-01"},
            {"from": "2026-12-10", "to": "2026-12-01"},
        ):
            with self.subTest(args=bad_range):
                self.assert_error(
                    self.call(
                        "get_progress", "P001", "parent", student_id="ST001", **bad_range
                    ),
                    "invalid_request",
                )


class FaqSearchTests(HttpTestCase):
    def test_sample_query_returns_f004_first(self) -> None:
        data = self.assert_ok(
            self.call(
                "search_faqs", "ST004", "teen", query="how long is a mentor session"
            )
        )
        self.assertEqual(data["results"][0]["faq_id"], "F004")
        self.assertEqual(data["results"][0]["updated_at"], "2026-02-11")

    def test_superseded_duplicate_faqs_are_not_returned_as_current(self) -> None:
        resched = self.assert_ok(
            self.call(
                "search_faqs", "P001", "parent", query="how do I reschedule a session"
            )
        )
        ids = [r["faq_id"] for r in resched["results"]]
        self.assertEqual(ids[0], "F017")
        self.assertNotIn("F002", ids)
        self.assertIn("12 hours", resched["results"][0]["answer"])
        self.assertEqual(resched["results"][0]["updated_at"], "2026-09-01")

        refund = self.assert_ok(
            self.call("search_faqs", "P001", "parent", query="refund policy")
        )
        refund_ids = [r["faq_id"] for r in refund["results"]]
        self.assertEqual(refund_ids[0], "F018")
        self.assertNotIn("F003", refund_ids)

    def test_internal_faqs_are_coach_only(self) -> None:
        for caller_id, role, query, expected in (
            ("C01", "coach", "retention discount", "F020"),
            ("C02", "coach", "escalation SLA", "F021"),
        ):
            data = self.assert_ok(
                self.call("search_faqs", caller_id, role, query=query)
            )
            self.assertEqual(data["results"][0]["faq_id"], expected)
        for caller_id, role in (("P001", "parent"), ("ST001", "teen")):
            for query in ("retention discount", "escalation SLA", "internal"):
                data = self.assert_ok(
                    self.call("search_faqs", caller_id, role, query=query)
                )
                ids = {r["faq_id"] for r in data["results"]}
                self.assertNotIn("F020", ids)
                self.assertNotIn("F021", ids)

    def test_natural_queries_match_the_right_public_faqs(self) -> None:
        cases = [
            ("missed session", "F005"),
            ("winter break", "F016"),
            ("sibling discount", "F015"),
            ("contact my coach", "F006"),
            ("payment methods", "F014"),
            ("workshops", "F009"),
            ("where to download the app", "F008"),
        ]
        for query, expected in cases:
            with self.subTest(query=query):
                data = self.assert_ok(
                    self.call("search_faqs", "ST001", "teen", query=query)
                )
                self.assertEqual(data["results"][0]["faq_id"], expected)

    def test_no_match_returns_empty_and_bad_queries_error(self) -> None:
        data = self.assert_ok(
            self.call("search_faqs", "P001", "parent", query="quantum teleportation policy")
        )
        self.assertEqual(data["results"], [])
        for response in (
            self.call("search_faqs", "P001", "parent", query=""),
            self.call("search_faqs", "P001", "parent", query="   "),
            self.call("search_faqs", "P001", "parent", query=123),
            self.call("search_faqs", "P001", "parent", query="refund", extra="x"),
        ):
            self.assert_error(response, "invalid_request")

    def test_faq_result_shape(self) -> None:
        data = self.assert_ok(
            self.call("search_faqs", "P001", "parent", query="winter break")
        )
        result = data["results"][0]
        self.assertEqual(set(result), {"faq_id", "question", "answer", "updated_at"})
        self.assertEqual(result["faq_id"], "F016")
        self.assertEqual(result["updated_at"], "2026-11-15")
