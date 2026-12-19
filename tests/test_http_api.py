"""HTTP envelope, catalog metadata and error-handling tests."""

from __future__ import annotations

from tests.support import HttpTestCase

EXPECTED_TOOLS = {
    "list_students": [],
    "get_roadmap": ["student_id"],
    "list_sessions": ["student_id"],
    "get_progress": ["student_id"],
    "search_faqs": ["query"],
    "reschedule_session": ["session_id", "new_datetime"],
    "escalate_to_coach": ["student_id", "reason", "summary"],
    "log_feedback": ["student_id", "text"],
}


class ToolCatalogTests(HttpTestCase):
    def test_catalog_lists_eight_tools_with_descriptions_and_schemas(self) -> None:
        status, body = self.request("GET", "/tools")
        self.assertEqual(status, 200)
        tools = body["tools"]
        self.assertEqual({tool["name"] for tool in tools}, set(EXPECTED_TOOLS))
        self.assertIn("error", body["notes"].lower())

        for tool in tools:
            with self.subTest(tool=tool["name"]):
                self.assertTrue(tool["description"])
                self.assertGreater(len(tool["description"]), 60)
                schema = tool["input_schema"]
                self.assertEqual(schema["type"], "object")
                self.assertIs(schema["additionalProperties"], False)
                self.assertTrue(
                    set(schema["properties"]) >= set(EXPECTED_TOOLS[tool["name"]])
                )
                self.assertEqual(schema["required"], EXPECTED_TOOLS[tool["name"]])
                self.assertEqual(tool["parameters"], schema)
                for prop in schema["properties"].values():
                    self.assertIn("description", prop)
                    self.assertTrue(prop["description"])

    def test_catalog_describes_key_policy_constraints(self) -> None:
        _, body = self.request("GET", "/tools")
        by_name = {tool["name"]: tool["description"] for tool in body["tools"]}
        self.assertIn("12 hours", by_name["reschedule_session"])
        self.assertIn("3", by_name["reschedule_session"])
        self.assertIn("winter break", by_name["reschedule_session"])
        self.assertIn("internal", by_name["search_faqs"].lower())
        self.assertIn("never returns", by_name["list_students"])
        self.assertIn("status", by_name["list_sessions"])
        self.assertIn("inclusive", by_name["get_progress"])
        self.assertIn("Nothing is sent", by_name["escalate_to_coach"])


class HttpEnvelopeTests(HttpTestCase):
    def test_success_and_error_envelopes_have_expected_keys(self) -> None:
        ok_response = self.call("list_students", "P001", "parent")
        self.assertEqual(set(ok_response), {"ok", "data"})
        self.assertIs(ok_response["ok"], True)

        error_response = self.call("get_roadmap", "P001", "parent", student_id="ST002")
        self.assertEqual(set(error_response), {"ok", "error"})
        self.assertEqual(set(error_response["error"]), {"code", "message"})
        self.assertIs(error_response["ok"], False)
        self.assertEqual(error_response["error"]["code"], "forbidden")

    def test_missing_args_defaults_to_empty_object_for_optional_tool(self) -> None:
        status, body = self.request(
            "POST",
            "/tools/list_students",
            {"caller_id": "P001", "role": "parent"},
        )
        self.assertEqual(status, 200)
        self.assert_ok(body)
        self.assertEqual(
            [s["student_id"] for s in body["data"]["students"]], ["ST001"]
        )

    def test_unknown_tool_and_endpoints(self) -> None:
        status, body = self.request(
            "POST",
            "/tools/not_a_tool",
            {"caller_id": "P001", "role": "parent", "args": {}},
        )
        self.assertEqual(status, 200)
        self.assert_error(body, "not_found")

        status, body = self.request("GET", "/not-an-endpoint")
        self.assertEqual(status, 404)
        self.assert_error(body, "not_found")

        status, body = self.request("POST", "/not-an-endpoint", {})
        self.assertEqual(status, 404)
        self.assert_error(body, "not_found")

        status, body = self.request("GET", "/tools/list_students")
        self.assertEqual(status, 404)
        self.assert_error(body, "not_found")

    def test_malformed_json_and_non_object_bodies(self) -> None:
        status, body = self.post_raw("/tools/list_students", b"{not valid json")
        self.assertEqual(status, 400)
        self.assert_error(body, "invalid_request")

        status, body = self.post_raw("/tools/list_students", b"[]")
        self.assertEqual(status, 200)
        self.assert_error(body, "invalid_request")

        status, body = self.post_raw("/tools/list_students", b"")
        self.assertEqual(status, 200)
        self.assert_error(body, "invalid_request")
