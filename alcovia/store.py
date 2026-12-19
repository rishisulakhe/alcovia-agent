"""In-memory operational store loaded and normalised from data/*.json.

The files in data/ are never modified. /reset reloads them from disk and clears
the action log, so every test run starts from the same clean state.
"""

from __future__ import annotations

import copy
import json
import re
from datetime import date, datetime
from pathlib import Path
from typing import Any

from .timeutil import parse_instant, parse_log_date

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
ACTION_LOG_PATH = ROOT / "actions_log.jsonl"


def clean_name(value: Any) -> str:
    """Trim and collapse whitespace without changing letter case."""
    return " ".join(str(value).split())


def normalize_question(value: str) -> str:
    return re.sub(r"\s+", " ", value.strip().lower())


def _read_json(name: str) -> Any:
    with (DATA_DIR / name).open(encoding="utf-8") as handle:
        return json.load(handle)


class DataStore:
    """Holds mutable state for one running service and action-log writes."""

    def __init__(self) -> None:
        self._load()
        self._clear_action_log()

    # ------------------------------------------------------------------ load
    def _load(self) -> None:
        meta = _read_json("meta.json")
        self.meta: dict = meta
        self.now: datetime = parse_instant(meta["now"])
        self.timezone = self.now.tzinfo
        self.now_iso: str = meta["now"]

        raw_students = _read_json("students.json")
        self.students: dict[str, dict] = {}
        for student in raw_students:
            record = copy.deepcopy(student)
            record["name"] = clean_name(record.get("name", ""))
            self.students[record["student_id"]] = record

        self.parents: dict[str, dict] = {
            parent["parent_id"]: copy.deepcopy(parent)
            for parent in _read_json("parents.json")
        }
        self.coaches: dict[str, dict] = {
            coach["coach_id"]: copy.deepcopy(coach)
            for coach in _read_json("coaches.json")
        }

        self.roadmaps: dict[str, dict] = {}
        for roadmap in _read_json("roadmaps.json"):
            self.roadmaps[roadmap["student_id"]] = copy.deepcopy(roadmap)

        # Deduplicate sessions by session_id (the source file repeats S057).
        self.sessions: list[dict] = []
        self.sessions_by_id: dict[str, dict] = {}
        for session in _read_json("sessions.json"):
            session_id = session["session_id"]
            if session_id in self.sessions_by_id:
                continue
            record = copy.deepcopy(session)
            self.sessions.append(record)
            self.sessions_by_id[session_id] = record

        # Normalise messy progress logs: lowercase student IDs and DD/MM/YYYY
        # dates become canonical. Sort order is applied at query time.
        self.progress_logs: list[dict] = []
        for entry in _read_json("progress_logs.json"):
            record = copy.deepcopy(entry)
            record["student_id"] = str(record["student_id"]).strip().upper()
            parsed_date: date = parse_log_date(record["date"])
            record["date"] = parsed_date.isoformat()
            self.progress_logs.append(record)

        # Two FAQ questions are duplicated with conflicting, dated answers.
        # Keep only the most recently updated version of each question.
        latest_by_question: dict[str, dict] = {}
        for faq in _read_json("faqs.json"):
            record = copy.deepcopy(faq)
            key = normalize_question(record["question"])
            current = latest_by_question.get(key)
            if current is None or record["updated_at"] >= current["updated_at"]:
                latest_by_question[key] = record
        self.faqs: list[dict] = sorted(
            latest_by_question.values(), key=lambda item: item["faq_id"]
        )

        # Ephemeral action state (reset along with the dataset).
        self.tasks: list[dict] = []
        self.feedback: list[dict] = []
        self.task_counter = 0
        self.feedback_counter = 0
        self.reschedule_counts: dict[tuple[str, str], int] = {}

    def reset(self) -> None:
        """Reload the original dataset and clear all action state/logs."""
        self._load()
        self._clear_action_log()

    # --------------------------------------------------------------- actions
    def _clear_action_log(self) -> None:
        # Truncate rather than delete so readers can always open the log file.
        ACTION_LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
        ACTION_LOG_PATH.write_text("", encoding="utf-8")

    def append_action(
        self,
        tool: str,
        caller_id: str,
        role: str,
        args: dict,
        result: dict,
    ) -> None:
        record = {
            "timestamp": self.now_iso,
            "tool": tool,
            "action": tool,
            "caller_id": caller_id,
            "role": role,
            "args": args,
            "result": result,
        }
        with ACTION_LOG_PATH.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(record, ensure_ascii=False, separators=(",", ":")))
            handle.write("\n")
            handle.flush()

    def current_month_key(self) -> str:
        return self.now.astimezone(self.timezone).strftime("%Y-%m")

    def next_task_id(self) -> str:
        self.task_counter += 1
        return f"T-{self.task_counter:04d}"

    def next_feedback_id(self) -> str:
        self.feedback_counter += 1
        return f"FB-{self.feedback_counter:04d}"

    # ------------------------------------------------------------- serializers
    def public_student(self, student: dict) -> dict:
        return {
            "student_id": student["student_id"],
            "name": student["name"],
            "grade": student["grade"],
            "coach_id": student["coach_id"],
            "status": student["status"],
        }

    def session_start(self, session: dict) -> datetime:
        parsed = parse_instant(session["start"])
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=self.timezone)
        return parsed.astimezone(self.timezone)

    def public_session(self, session: dict) -> dict:
        summary = session.get("summary_for_family")
        if summary is None or (isinstance(summary, str) and not summary.strip()):
            summary = None
        # internal_note is deliberately never included here.
        return {
            "session_id": session["session_id"],
            "student_id": session["student_id"],
            "type": session["type"],
            "mentor_name": session["mentor_name"],
            "start": session["start"],
            "duration_min": session["duration_min"],
            "status": session["status"],
            "summary": summary,
        }
