"""Authentication and caller-scoped access rules.

This is the single place that decides which students a caller may act for.
Every tool that accepts a student_id goes through require_student_access.
"""

from __future__ import annotations

from dataclasses import dataclass

from .errors import ToolError
from .store import DataStore

ROLES = ("teen", "parent", "coach")


@dataclass(frozen=True)
class Caller:
    caller_id: str
    role: str
    student_ids: frozenset[str]


def resolve_caller(store: DataStore, caller_id: str, role: str) -> Caller:
    """Resolve an authenticated caller, or refuse with a safe error."""
    if role not in ROLES:
        raise ToolError(
            "invalid_request",
            "role must be one of: teen, parent, coach.",
        )

    if role == "teen":
        if caller_id not in store.students:
            raise ToolError("forbidden", "Caller is not a recognised student.")
        return Caller(caller_id, role, frozenset({caller_id}))

    if role == "parent":
        parent = store.parents.get(caller_id)
        if parent is None:
            raise ToolError("forbidden", "Caller is not a recognised parent.")
        linked = {
            student_id
            for student_id in parent.get("student_ids", [])
            if student_id in store.students
            and caller_id in store.students[student_id].get("parent_ids", [])
        }
        return Caller(caller_id, role, frozenset(linked))

    coach = store.coaches.get(caller_id)
    if coach is None:
        raise ToolError("forbidden", "Caller is not a recognised coach.")
    assigned = {
        student_id
        for student_id in coach.get("student_ids", [])
        if student_id in store.students
        and store.students[student_id].get("coach_id") == caller_id
    }
    return Caller(caller_id, role, frozenset(assigned))


def require_student_access(
    store: DataStore, caller: Caller, student_id: str
) -> dict:
    """Return the student if they exist and the caller is allowed to act for them."""
    student = store.students.get(student_id)
    if student is None:
        raise ToolError("not_found", f"No student found with id {student_id!r}.")
    if student_id not in caller.student_ids:
        raise ToolError(
            "forbidden",
            "You do not have permission to access this student's information.",
        )
    return student
