"""Business policies enforced centrally before actions happen."""

from __future__ import annotations

from datetime import datetime, timedelta

from .errors import ToolError
from .store import DataStore
from .timeutil import is_winter_break_date

RESCHEDULE_NOTICE = timedelta(hours=12)
MAX_RESCHEDULES_PER_MONTH = 3


def validate_reschedule(
    store: DataStore, session: dict, new_datetime: datetime
) -> datetime:
    """Validate a reschedule request and return the new start in program timezone.

    Policy comes from the newest FAQ answers (F017, F016):
      * at least 12 hours' notice
      * at most 3 reschedules per student per month
      * no sessions from 30 December to 3 January
    """
    if new_datetime.tzinfo is None:
        new_datetime = new_datetime.replace(tzinfo=store.timezone)
    new_local = new_datetime.astimezone(store.timezone)
    now = store.now.astimezone(store.timezone)

    if session.get("status") != "scheduled":
        raise ToolError(
            "invalid_request",
            f"Only scheduled sessions can be rescheduled; this session is "
            f"{session.get('status')!r}.",
        )

    old_start = store.session_start(session)
    if old_start <= now:
        raise ToolError(
            "invalid_request",
            "This session is already in the past and cannot be rescheduled.",
        )
    if old_start - now < RESCHEDULE_NOTICE:
        raise ToolError(
            "invalid_request",
            "A session must be rescheduled with at least 12 hours' notice.",
        )

    if new_local == old_start:
        raise ToolError(
            "invalid_request",
            "The new time must be different from the current session time.",
        )
    if new_local < now + RESCHEDULE_NOTICE:
        raise ToolError(
            "invalid_request",
            "The new session time must be at least 12 hours from now.",
        )
    if is_winter_break_date(new_local.date()):
        raise ToolError(
            "invalid_request",
            "No sessions run during the winter break (30 December to 3 January).",
        )

    month_key = store.current_month_key()
    count = store.reschedule_counts.get((session["student_id"], month_key), 0)
    if count >= MAX_RESCHEDULES_PER_MONTH:
        raise ToolError(
            "invalid_request",
            "This student has reached the limit of 3 rescheduled sessions this month.",
        )

    return new_local


def record_reschedule(store: DataStore, student_id: str) -> None:
    key = (student_id, store.current_month_key())
    store.reschedule_counts[key] = store.reschedule_counts.get(key, 0) + 1
