"""Tool catalog returned by GET /tools: names, model-facing descriptions and schemas."""

from __future__ import annotations

import copy

_ERROR_NOTE = (
    "Errors use code forbidden (caller may not access that record), not_found "
    "(the record does not exist), invalid_request (bad arguments or a policy "
    "refusal), or needs_clarification (ask the user for missing/ambiguous detail)."
)

_TOOLS: list[dict] = [
    {
        "name": "list_students",
        "description": (
            "List the students the authenticated caller is allowed to act for "
            "(the teen themselves, a parent's linked children, or a coach's "
            "assigned students). Use this first when the user names a student "
            "and you need their student_id. The optional name filter is a "
            "case-insensitive substring match. Returns an empty list if no "
            "authorised student matches; it never returns other families' "
            "students. Only public fields are returned (no phone numbers)."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "name": {
                    "type": "string",
                    "description": "Optional full or partial student name to filter by.",
                }
            },
            "required": [],
            "additionalProperties": False,
        },
    },
    {
        "name": "get_roadmap",
        "description": (
            "Get a student's goals and milestones with their statuses and due "
            "dates. Use for questions about what is left on the roadmap, current "
            "goals, or upcoming milestones. Requires the exact student_id from "
            "list_students. Returns not_found if the student does not exist or "
            "has no roadmap yet; do not invent milestones."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "student_id": {
                    "type": "string",
                    "description": "Student identifier such as ST001.",
                }
            },
            "required": ["student_id"],
            "additionalProperties": False,
        },
    },
    {
        "name": "list_sessions",
        "description": (
            "List a student's sessions sorted by start time, earliest first. "
            "status='upcoming' returns scheduled sessions starting after 'now'; "
            "status='past' returns sessions whose start time is at or before "
            "'now'; omit status to return all sessions including cancelled ones. "
            "Uses meta.json 'now' and Asia/Kolkata time, not the system clock. "
            "Each item includes a family-safe summary and never internal mentor "
            "notes. Note that old dates/statuses in source sheets may disagree; "
            "upcoming/past is based on start time."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "student_id": {
                    "type": "string",
                    "description": "Student identifier such as ST001.",
                },
                "status": {
                    "type": "string",
                    "enum": ["upcoming", "past"],
                    "description": "Optional temporal filter; omit for all sessions.",
                },
            },
            "required": ["student_id"],
            "additionalProperties": False,
        },
    },
    {
        "name": "get_progress",
        "description": (
            "Get a student's dated progress log entries sorted by date, earliest "
            "first. Omit 'from' and/or 'to' for an open-ended range; both bounds "
            "are inclusive and use YYYY-MM-DD dates. Source dates in mixed "
            "formats are normalised to YYYY-MM-DD. Use this for progress, "
            "attendance or recent updates. Do not extrapolate beyond the entries "
            "returned."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "student_id": {
                    "type": "string",
                    "description": "Student identifier such as ST001.",
                },
                "from": {
                    "type": "string",
                    "format": "date",
                    "description": "Inclusive start date, YYYY-MM-DD.",
                },
                "to": {
                    "type": "string",
                    "format": "date",
                    "description": "Inclusive end date, YYYY-MM-DD.",
                },
            },
            "required": ["student_id"],
            "additionalProperties": False,
        },
    },
    {
        "name": "search_faqs",
        "description": (
            "Search program FAQs with a natural-language query and return the "
            "most relevant entries first, including each answer's last-updated "
            "date. Only current versions of duplicated questions are returned. "
            "Internal staff FAQs are hidden from teens and parents and visible "
            "to coaches. If no entry matches, returns an empty results list; "
            "tell the user the FAQ does not cover it instead of guessing."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "query": {
                    "type": "string",
                    "description": "Question or keywords, e.g. 'how long is a mentor session'.",
                }
            },
            "required": ["query"],
            "additionalProperties": False,
        },
    },
    {
        "name": "reschedule_session",
        "description": (
            "Move one of an authorised student's scheduled sessions to a new "
            "time. new_datetime must be an ISO-8601 timestamp with offset (e.g. "
            "2026-12-28T17:30:00+05:30); naive values are treated as Asia/Kolkata. "
            "Refuses completed/cancelled/past sessions, requests with less than "
            "12 hours' notice, new times within 12 hours or during the winter "
            "break (30 Dec-3 Jan), and students who already used 3 reschedules "
            "this month. On success the change is immediately visible in "
            "list_sessions and logged to actions_log.jsonl. Confirm the exact "
            "session and time with the user before calling."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "session_id": {
                    "type": "string",
                    "description": "Session identifier such as S001.",
                },
                "new_datetime": {
                    "type": "string",
                    "format": "date-time",
                    "description": "New start as ISO-8601 datetime, e.g. 2026-12-28T17:30:00+05:30.",
                },
            },
            "required": ["session_id", "new_datetime"],
            "additionalProperties": False,
        },
    },
    {
        "name": "escalate_to_coach",
        "description": (
            "Create a task for the student's assigned coach (for example a "
            "mentor-change request, scheduling issue or wellbeing concern). "
            "Nothing is sent to anyone; the task and an audit entry are recorded. "
            "Provide a short non-empty reason category and a useful summary with "
            "the facts the coach needs. Requires access to the student; returns "
            "the new task_id, student_id, coach_id and reason."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "student_id": {
                    "type": "string",
                    "description": "Student identifier such as ST009.",
                },
                "reason": {
                    "type": "string",
                    "description": "Short reason label, e.g. mentor_change.",
                },
                "summary": {
                    "type": "string",
                    "description": "Concise context for the coach.",
                },
            },
            "required": ["student_id", "reason", "summary"],
            "additionalProperties": False,
        },
    },
    {
        "name": "log_feedback",
        "description": (
            "Record feedback or a complaint about the programme for an "
            "authorised student. Nothing is sent to anyone; the feedback and an "
            "audit entry are stored. Requires non-empty text and access to the "
            "student. Returns a unique feedback_id and the student_id."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "student_id": {
                    "type": "string",
                    "description": "Student identifier such as ST010.",
                },
                "text": {
                    "type": "string",
                    "description": "The feedback or complaint text.",
                },
            },
            "required": ["student_id", "text"],
            "additionalProperties": False,
        },
    },
]


def tool_definitions() -> list[dict]:
    """Return a copy of the catalog with schema aliases for common SDKs."""
    definitions = []
    for tool in _TOOLS:
        schema = copy.deepcopy(tool["input_schema"])
        definitions.append(
            {
                "name": tool["name"],
                "description": tool["description"],
                "input_schema": schema,
                "parameters": copy.deepcopy(schema),
            }
        )
    return definitions


def catalog_response() -> dict:
    return {
        "tools": tool_definitions(),
        "notes": _ERROR_NOTE,
    }
