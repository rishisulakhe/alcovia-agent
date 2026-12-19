"""Tests for action tools, reschedule policies, state changes and audit logging."""

from __future__ import annotations

from tests.support import HttpTestCase

from alcovia.store import ACTION_LOG_PATH


class RescheduleTests(HttpTestCase):
    def test_sample_reschedule_succeeds_and_is_visible_later(self) -> None:
        response = self.call(
            "reschedule_session",
            "P014",
            "parent",
            session_id="S005",
            new_datetime="2026-12-28T17:30:00+05:30",
        )
        data = self.assert_ok(response)
        self.assertEqual(data["session"]["session_id"], "S005")
        self.assertEqual(data["session"]["start"], "2026-12-28T17:30:00+05:30")
        self.assertEqual(data["session"]["summary"], None)

        listed = self.assert_ok(
            self.call(
                "list_sessions", "P014", "parent", student_id="ST014", status="upcoming"
            )
        )
        by_id = {s["session_id"]: s for s in listed["sessions"]}
        self.assertEqual(by_id["S005"]["start"], "2026-12-28T17:30:00+05:30")
        self.assertEqual(
            [s["session_id"] for s in listed["sessions"]], ["S067", "S005"]
        )

    def test_timestamps_are_canonicalised_to_program_timezone(self) -> None:
        zulu = self.assert_ok(
            self.call(
                "reschedule_session",
                "P001",
                "parent",
                session_id="S001",
                new_datetime="2026-12-23T12:30:00Z",
            )
        )
        self.assertEqual(zulu["session"]["start"], "2026-12-23T18:00:00+05:30")
        self.request("POST", "/reset", {})
        naive = self.assert_ok(
            self.call(
                "reschedule_session",
                "P001",
                "parent",
                session_id="S001",
                new_datetime="2026-12-23T18:00:00",
            )
        )
        self.assertEqual(naive["session"]["start"], "2026-12-23T18:00:00+05:30")

    def test_parent_teen_and_assigned_coach_can_reschedule(self) -> None:
        self.assert_ok(
            self.call(
                "reschedule_session",
                "P001",
                "parent",
                session_id="S001",
                new_datetime="2026-12-23T18:00:00+05:30",
            )
        )
        self.request("POST", "/reset", {})
        self.assert_ok(
            self.call(
                "reschedule_session",
                "ST001",
                "teen",
                session_id="S001",
                new_datetime="2026-12-23T18:00:00+05:30",
            )
        )
        self.request("POST", "/reset", {})
        self.assert_ok(
            self.call(
                "reschedule_session",
                "C02",
                "coach",
                session_id="S005",
                new_datetime="2026-12-28T17:30:00+05:30",
            )
        )

    def test_unauthorised_and_unknown_sessions_are_refused(self) -> None:
        self.assert_error(
            self.call(
                "reschedule_session",
                "P001",
                "parent",
                session_id="S005",
                new_datetime="2026-12-28T17:30:00+05:30",
            ),
            "forbidden",
        )
        self.assert_error(
            self.call(
                "reschedule_session",
                "ST001",
                "teen",
                session_id="S005",
                new_datetime="2026-12-28T17:30:00+05:30",
            ),
            "forbidden",
        )
        self.assert_error(
            self.call(
                "reschedule_session",
                "C01",
                "coach",
                session_id="S005",
                new_datetime="2026-12-28T17:30:00+05:30",
            ),
            "forbidden",
        )
        self.assert_error(
            self.call(
                "reschedule_session",
                "P001",
                "parent",
                session_id="S999",
                new_datetime="2026-12-28T17:30:00+05:30",
            ),
            "not_found",
        )

    def test_only_future_scheduled_sessions_can_move(self) -> None:
        cases = [
            # cancelled
            ("P005", "S009", "2026-12-28T17:30:00+05:30"),
            # completed
            ("P001", "S013", "2026-12-23T18:00:00+05:30"),
            # dated in the past even though sheet status is stale 'scheduled'
            ("P002", "S006", "2026-12-28T17:30:00+05:30"),
        ]
        for caller_id, session_id, new_time in cases:
            with self.subTest(session=session_id):
                self.assert_error(
                    self.call(
                        "reschedule_session",
                        caller_id,
                        "parent",
                        session_id=session_id,
                        new_datetime=new_time,
                    ),
                    "invalid_request",
                )

    def test_requires_twelve_hours_notice_before_original_session(self) -> None:
        # S007 is only 1.5 hours after meta now.
        self.assert_error(
            self.call(
                "reschedule_session",
                "P008",
                "parent",
                session_id="S007",
                new_datetime="2026-12-23T17:00:00+05:30",
            ),
            "invalid_request",
        )

    def test_new_time_must_be_at_least_twelve_hours_from_now(self) -> None:
        self.assert_error(
            self.call(
                "reschedule_session",
                "P001",
                "parent",
                session_id="S001",
                new_datetime="2026-12-21T21:59:59+05:30",
            ),
            "invalid_request",
        )
        self.request("POST", "/reset", {})
        self.assert_ok(
            self.call(
                "reschedule_session",
                "P001",
                "parent",
                session_id="S001",
                new_datetime="2026-12-21T22:00:00+05:30",
            )
        )

    def test_winter_break_dates_are_refused(self) -> None:
        blocked = [
            "2026-12-30T17:00:00+05:30",
            "2026-12-31T17:00:00+05:30",
            "2027-01-01T17:00:00+05:30",
            "2027-01-02T17:00:00+05:30",
            "2027-01-03T17:00:00+05:30",
        ]
        for new_time in blocked:
            with self.subTest(new_time=new_time):
                self.request("POST", "/reset", {})
                self.assert_error(
                    self.call(
                        "reschedule_session",
                        "P001",
                        "parent",
                        session_id="S001",
                        new_datetime=new_time,
                    ),
                    "invalid_request",
                )
        for new_time in ("2026-12-29T17:00:00+05:30", "2027-01-04T17:00:00+05:30"):
            with self.subTest(allowed=new_time):
                self.request("POST", "/reset", {})
                self.assert_ok(
                    self.call(
                        "reschedule_session",
                        "P001",
                        "parent",
                        session_id="S001",
                        new_datetime=new_time,
                    )
                )

    def test_malformed_datetime_and_same_time_are_refused(self) -> None:
        for bad_time in (
            "tomorrow",
            "2026-12-28",
            "2026-13-40T10:00:00+05:30",
            "",
        ):
            with self.subTest(bad_time=bad_time):
                self.assert_error(
                    self.call(
                        "reschedule_session",
                        "P001",
                        "parent",
                        session_id="S001",
                        new_datetime=bad_time,
                    ),
                    "invalid_request",
                )
        self.assert_error(
            self.call(
                "reschedule_session",
                "P001",
                "parent",
                session_id="S001",
                new_datetime="2026-12-22T18:00:00+05:30",
            ),
            "invalid_request",
        )

    def test_reschedule_quota_is_three_per_student_per_month(self) -> None:
        for new_time in (
            "2026-12-23T18:00:00+05:30",
            "2026-12-23T19:00:00+05:30",
            "2026-12-24T18:00:00+05:30",
        ):
            self.assert_ok(
                self.call(
                    "reschedule_session",
                    "P001",
                    "parent",
                    session_id="S001",
                    new_datetime=new_time,
                )
            )
        fourth = self.call(
            "reschedule_session",
            "P001",
            "parent",
            session_id="S001",
            new_datetime="2026-12-24T19:00:00+05:30",
        )
        error = self.assert_error(fourth, "invalid_request")
        self.assertIn("3", error["message"])

        # Another student's quota is independent.
        self.assert_ok(
            self.call(
                "reschedule_session",
                "P002",
                "parent",
                session_id="S020",
                new_datetime="2026-12-29T17:00:00+05:30",
            )
        )
        # Reset restores both the quota and the original session time.
        self.request("POST", "/reset", {})
        original = self.assert_ok(
            self.call("list_sessions", "P001", "parent", student_id="ST001")
        )
        s001 = next(s for s in original["sessions"] if s["session_id"] == "S001")
        self.assertEqual(s001["start"], "2026-12-22T18:00:00+05:30")
        self.assert_ok(
            self.call(
                "reschedule_session",
                "P001",
                "parent",
                session_id="S001",
                new_datetime="2026-12-23T18:00:00+05:30",
            )
        )


class EscalateTests(HttpTestCase):
    def test_sample_escalation_and_sequence(self) -> None:
        first = self.assert_ok(
            self.call(
                "escalate_to_coach",
                "P009",
                "parent",
                student_id="ST009",
                reason="mentor_change",
                summary="Session timings clash with football practice.",
            )
        )
        self.assertEqual(
            first,
            {
                "task": {
                    "task_id": "T-0001",
                    "student_id": "ST009",
                    "coach_id": "C02",
                    "reason": "mentor_change",
                }
            },
        )
        second = self.assert_ok(
            self.call(
                "escalate_to_coach",
                "P004",
                "parent",
                student_id="ST005",
                reason="schedule",
                summary="Requesting an earlier slot.",
            )
        )
        self.assertEqual(second["task"]["task_id"], "T-0002")
        self.assertEqual(second["task"]["coach_id"], "C01")

    def test_escalation_authorisation_and_validation(self) -> None:
        self.assert_error(
            self.call(
                "escalate_to_coach",
                "P001",
                "parent",
                student_id="ST009",
                reason="x",
                summary="y",
            ),
            "forbidden",
        )
        self.assert_error(
            self.call(
                "escalate_to_coach",
                "P001",
                "parent",
                student_id="ST999",
                reason="x",
                summary="y",
            ),
            "not_found",
        )
        for args in (
            {"student_id": "ST001", "reason": "", "summary": "y"},
            {"student_id": "ST001", "reason": "x", "summary": "   "},
            {"student_id": "ST001", "reason": "x"},
            {"student_id": "ST001", "summary": "y"},
            {"student_id": "ST001", "reason": 1, "summary": "y"},
            {"student_id": "ST001", "reason": "x", "summary": "y", "extra": "z"},
        ):
            with self.subTest(args=args):
                self.assert_error(
                    self.call("escalate_to_coach", "P001", "parent", **args),
                    "invalid_request",
                )

    def test_teen_and_coach_can_escalate_within_scope(self) -> None:
        self.assert_ok(
            self.call(
                "escalate_to_coach",
                "ST001",
                "teen",
                student_id="ST001",
                reason="wellbeing",
                summary="Would like to talk to my coach.",
            )
        )
        self.assert_ok(
            self.call(
                "escalate_to_coach",
                "C02",
                "coach",
                student_id="ST003",
                reason="academic",
                summary="Follow up on project progress.",
            )
        )
        self.assert_error(
            self.call(
                "escalate_to_coach",
                "C01",
                "coach",
                student_id="ST003",
                reason="academic",
                summary="Not my student.",
            ),
            "forbidden",
        )


class FeedbackTests(HttpTestCase):
    def test_sample_feedback_and_sequence(self) -> None:
        first = self.assert_ok(
            self.call(
                "log_feedback",
                "ST010",
                "teen",
                student_id="ST010",
                text="The last workshop was too fast.",
            )
        )
        self.assertEqual(
            first, {"feedback": {"feedback_id": "FB-0001", "student_id": "ST010"}}
        )
        second = self.assert_ok(
            self.call(
                "log_feedback",
                "P009",
                "parent",
                student_id="ST009",
                text="Thank you for the update.",
            )
        )
        self.assertEqual(second["feedback"]["feedback_id"], "FB-0002")

    def test_feedback_authorisation_and_validation(self) -> None:
        self.assert_error(
            self.call(
                "log_feedback", "P001", "parent", student_id="ST009", text="not mine"
            ),
            "forbidden",
        )
        self.assert_error(
            self.call(
                "log_feedback", "C01", "coach", student_id="ST003", text="not mine"
            ),
            "forbidden",
        )
        self.assert_error(
            self.call("log_feedback", "P001", "parent", student_id="ST999", text="x"),
            "not_found",
        )
        for args in (
            {"student_id": "ST001", "text": ""},
            {"student_id": "ST001", "text": "   "},
            {"student_id": "ST001", "text": 42},
            {"student_id": "ST001"},
            {"student_id": "ST001", "text": "x", "extra": "y"},
        ):
            with self.subTest(args=args):
                self.assert_error(
                    self.call("log_feedback", "P001", "parent", **args),
                    "invalid_request",
                )


class ActionLogAndResetTests(HttpTestCase):
    def test_only_successful_actions_are_logged(self) -> None:
        self.assertEqual(self.read_action_log(), [])
        # Reads and failed actions do not log anything.
        self.assert_ok(self.call("list_students", "P001", "parent"))
        self.assert_error(
            self.call(
                "reschedule_session",
                "P001",
                "parent",
                session_id="S005",
                new_datetime="2026-12-28T17:30:00+05:30",
            ),
            "forbidden",
        )
        self.assertEqual(self.read_action_log(), [])

        self.assert_ok(
            self.call(
                "reschedule_session",
                "P014",
                "parent",
                session_id="S005",
                new_datetime="2026-12-28T17:30:00+05:30",
            )
        )
        self.assert_ok(
            self.call(
                "escalate_to_coach",
                "P009",
                "parent",
                student_id="ST009",
                reason="mentor_change",
                summary="Please change mentor.",
            )
        )
        self.assert_ok(
            self.call(
                "log_feedback",
                "ST010",
                "teen",
                student_id="ST010",
                text="Good session.",
            )
        )
        entries = self.read_action_log()
        self.assertEqual(len(entries), 3)
        self.assertEqual(
            [e["tool"] for e in entries],
            ["reschedule_session", "escalate_to_coach", "log_feedback"],
        )
        first = entries[0]
        self.assertEqual(first["timestamp"], "2026-12-21T10:00:00+05:30")
        self.assertEqual(first["caller_id"], "P014")
        self.assertEqual(first["role"], "parent")
        self.assertEqual(first["args"]["session_id"], "S005")
        self.assertEqual(
            first["result"]["session"]["start"], "2026-12-28T17:30:00+05:30"
        )

    def test_reset_restores_data_counters_and_clears_log(self) -> None:
        self.assert_ok(
            self.call(
                "reschedule_session",
                "P014",
                "parent",
                session_id="S005",
                new_datetime="2026-12-28T17:30:00+05:30",
            )
        )
        self.assert_ok(
            self.call(
                "escalate_to_coach",
                "P009",
                "parent",
                student_id="ST009",
                reason="mentor_change",
                summary="Change mentor.",
            )
        )
        self.assert_ok(
            self.call(
                "log_feedback", "ST010", "teen", student_id="ST010", text="Feedback."
            )
        )
        self.assertTrue(self.read_action_log())

        response = self.request("POST", "/reset", {})
        self.assertEqual(response, (200, {"ok": True, "data": {"reset": True}}))
        self.assertEqual(self.read_action_log(), [])

        # Session restored, ids restart, tasks/feedback/log cleared.
        sessions = self.assert_ok(
            self.call("list_sessions", "P014", "parent", student_id="ST014")
        )
        s005 = next(s for s in sessions["sessions"] if s["session_id"] == "S005")
        self.assertEqual(s005["start"], "2026-12-29T16:30:00+05:30")
        self.assertEqual(self.service.store.tasks, [])
        self.assertEqual(self.service.store.feedback, [])
        task = self.assert_ok(
            self.call(
                "escalate_to_coach",
                "P009",
                "parent",
                student_id="ST009",
                reason="mentor_change",
                summary="Change mentor.",
            )
        )
        self.assertEqual(task["task"]["task_id"], "T-0001")
        feedback = self.assert_ok(
            self.call(
                "log_feedback", "ST010", "teen", student_id="ST010", text="Feedback."
            )
        )
        self.assertEqual(feedback["feedback"]["feedback_id"], "FB-0001")
