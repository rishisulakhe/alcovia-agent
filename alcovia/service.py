"""Tool handlers. Authentication, authorisation and policies live in their modules."""

from __future__ import annotations

import copy
import threading

from . import policies
from .auth import Caller, require_student_access, resolve_caller
from .errors import ToolError
from .faq_search import search_faqs
from .store import DataStore, clean_name
from .timeutil import parse_instant, parse_iso_date


class ToolService:
    def __init__(self, store: DataStore | None = None) -> None:
        self.store = store or DataStore()
        self._lock = threading.RLock()

    # --------------------------------------------------------------- public API
    def reset(self) -> dict:
        with self._lock:
            self.store.reset()
            return {"reset": True}

    def call(self, tool_name: str, payload: object) -> dict:
        with self._lock:
            try:
                data = self._dispatch(tool_name, payload)
                return {"ok": True, "data": data}
            except ToolError as error:
                return {"ok": False, "error": error.as_dict()}

    # ---------------------------------------------------------------- dispatch
    def _dispatch(self, tool_name: str, payload: object) -> dict:
        handlers = {
            "list_students": self._list_students,
            "get_roadmap": self._get_roadmap,
            "list_sessions": self._list_sessions,
            "get_progress": self._get_progress,
            "search_faqs": self._search_faqs,
            "reschedule_session": self._reschedule_session,
            "escalate_to_coach": self._escalate_to_coach,
            "log_feedback": self._log_feedback,
        }
        handler = handlers.get(tool_name)
        if handler is None:
            raise ToolError("not_found", f"Unknown tool {tool_name!r}.")

        if not isinstance(payload, dict):
            raise ToolError("invalid_request", "Request body must be a JSON object.")
        caller_id = payload.get("caller_id")
        role = payload.get("role")
        if not isinstance(caller_id, str) or not caller_id.strip():
            raise ToolError("invalid_request", "caller_id must be a non-empty string.")
        if not isinstance(role, str) or not role.strip():
            raise ToolError("invalid_request", "role must be a non-empty string.")
        args = payload.get("args", {})
        if args is None:
            args = {}
        if not isinstance(args, dict):
            raise ToolError("invalid_request", "args must be a JSON object.")

        caller = resolve_caller(self.store, caller_id.strip(), role.strip())
        return handler(caller, args)

    # --------------------------------------------------------------- validation
    @staticmethod
    def _check_keys(args: dict, allowed: set[str]) -> None:
        unexpected = sorted(set(args) - allowed)
        if unexpected:
            raise ToolError(
                "invalid_request",
                f"Unexpected argument(s): {', '.join(unexpected)}.",
            )

    @staticmethod
    def _required_string(args: dict, key: str) -> str:
        value = args.get(key)
        if not isinstance(value, str) or not value.strip():
            raise ToolError(
                "invalid_request", f"{key} is required and must be a non-empty string."
            )
        return value.strip()

    @staticmethod
    def _optional_string(args: dict, key: str) -> str | None:
        if key not in args or args[key] is None:
            return None
        value = args[key]
        if not isinstance(value, str):
            raise ToolError("invalid_request", f"{key} must be a string.")
        return value.strip()

    # -------------------------------------------------------------- read tools
    def _list_students(self, caller: Caller, args: dict) -> dict:
        self._check_keys(args, {"name"})
        name_filter = self._optional_string(args, "name")
        needle = clean_name(name_filter).lower() if name_filter else ""
        results = []
        for student_id in sorted(caller.student_ids):
            student = self.store.students[student_id]
            if needle and needle not in clean_name(student["name"]).lower():
                continue
            results.append(self.store.public_student(student))
        return {"students": results}

    def _get_roadmap(self, caller: Caller, args: dict) -> dict:
        self._check_keys(args, {"student_id"})
        student_id = self._required_string(args, "student_id")
        require_student_access(self.store, caller, student_id)
        roadmap = self.store.roadmaps.get(student_id)
        if roadmap is None:
            raise ToolError(
                "not_found", f"No roadmap exists yet for student {student_id}."
            )
        return copy.deepcopy(roadmap)

    def _list_sessions(self, caller: Caller, args: dict) -> dict:
        self._check_keys(args, {"student_id", "status"})
        student_id = self._required_string(args, "student_id")
        status_filter = self._optional_string(args, "status")
        if status_filter is not None and status_filter not in ("upcoming", "past"):
            raise ToolError(
                "invalid_request", "status must be 'upcoming', 'past', or omitted."
            )
        require_student_access(self.store, caller, student_id)

        now = self.store.now.astimezone(self.store.timezone)
        selected: list[dict] = []
        for session in self.store.sessions:
            if session["student_id"] != student_id:
                continue
            start = self.store.session_start(session)
            if status_filter == "upcoming":
                if not (start > now and session.get("status") == "scheduled"):
                    continue
            elif status_filter == "past":
                if not start <= now:
                    continue
            selected.append(session)

        selected.sort(key=lambda item: (self.store.session_start(item), item["session_id"]))
        return {"sessions": [self.store.public_session(s) for s in selected]}

    def _get_progress(self, caller: Caller, args: dict) -> dict:
        self._check_keys(args, {"student_id", "from", "to"})
        student_id = self._required_string(args, "student_id")
        date_from = self._optional_string(args, "from")
        date_to = self._optional_string(args, "to")
        if date_from is not None and not date_from:
            raise ToolError("invalid_request", "'from' must be a date in YYYY-MM-DD format.")
        if date_to is not None and not date_to:
            raise ToolError("invalid_request", "'to' must be a date in YYYY-MM-DD format.")
        try:
            parsed_from = parse_iso_date(date_from).isoformat() if date_from else None
            parsed_to = parse_iso_date(date_to).isoformat() if date_to else None
        except ValueError:
            raise ToolError(
                "invalid_request", "'from' and 'to' must be dates in YYYY-MM-DD format."
            ) from None
        if parsed_from and parsed_to and parsed_from > parsed_to:
            raise ToolError(
                "invalid_request", "'from' must not be later than 'to'."
            )
        require_student_access(self.store, caller, student_id)

        entries = []
        for entry in self.store.progress_logs:
            if entry["student_id"] != student_id:
                continue
            if parsed_from and entry["date"] < parsed_from:
                continue
            if parsed_to and entry["date"] > parsed_to:
                continue
            entries.append(entry)
        entries.sort(key=lambda item: (item["date"], item["log_id"]))
        return {
            "entries": [
                {
                    "log_id": entry["log_id"],
                    "student_id": entry["student_id"],
                    "date": entry["date"],
                    "text": entry["text"],
                }
                for entry in entries
            ]
        }

    def _search_faqs(self, caller: Caller, args: dict) -> dict:
        self._check_keys(args, {"query"})
        query = self._required_string(args, "query")
        return {"results": search_faqs(self.store.faqs, query, caller.role)}

    # ------------------------------------------------------------- action tools
    def _reschedule_session(self, caller: Caller, args: dict) -> dict:
        self._check_keys(args, {"session_id", "new_datetime"})
        session_id = self._required_string(args, "session_id")
        raw_datetime = self._required_string(args, "new_datetime")
        try:
            new_datetime = parse_instant(raw_datetime)
        except (ValueError, TypeError):
            raise ToolError(
                "invalid_request",
                "new_datetime must be an ISO-8601 timestamp, e.g. "
                "2026-12-28T17:30:00+05:30.",
            ) from None

        session = self.store.sessions_by_id.get(session_id)
        if session is None:
            raise ToolError("not_found", f"No session found with id {session_id!r}.")
        require_student_access(self.store, caller, session["student_id"])

        new_start = policies.validate_reschedule(self.store, session, new_datetime)
        session["start"] = new_start.isoformat()
        policies.record_reschedule(self.store, session["student_id"])

        data = {"session": self.store.public_session(session)}
        self.store.append_action(
            "reschedule_session",
            caller.caller_id,
            caller.role,
            {"session_id": session_id, "new_datetime": raw_datetime},
            data,
        )
        return data

    def _escalate_to_coach(self, caller: Caller, args: dict) -> dict:
        self._check_keys(args, {"student_id", "reason", "summary"})
        student_id = self._required_string(args, "student_id")
        reason = self._required_string(args, "reason")
        summary = self._required_string(args, "summary")
        student = require_student_access(self.store, caller, student_id)

        task_id = self.store.next_task_id()
        task = {
            "task_id": task_id,
            "student_id": student_id,
            "coach_id": student["coach_id"],
            "reason": reason,
        }
        self.store.tasks.append(
            {
                **task,
                "summary": summary,
                "created_by": caller.caller_id,
                "created_by_role": caller.role,
                "created_at": self.store.now_iso,
            }
        )
        data = {"task": task}
        self.store.append_action(
            "escalate_to_coach",
            caller.caller_id,
            caller.role,
            {"student_id": student_id, "reason": reason, "summary": summary},
            data,
        )
        return data

    def _log_feedback(self, caller: Caller, args: dict) -> dict:
        self._check_keys(args, {"student_id", "text"})
        student_id = self._required_string(args, "student_id")
        text = self._required_string(args, "text")
        require_student_access(self.store, caller, student_id)

        feedback_id = self.store.next_feedback_id()
        self.store.feedback.append(
            {
                "feedback_id": feedback_id,
                "student_id": student_id,
                "text": text,
                "created_by": caller.caller_id,
                "created_by_role": caller.role,
                "created_at": self.store.now_iso,
            }
        )
        data = {"feedback": {"feedback_id": feedback_id, "student_id": student_id}}
        self.store.append_action(
            "log_feedback",
            caller.caller_id,
            caller.role,
            {"student_id": student_id, "text": text},
            data,
        )
        return data
