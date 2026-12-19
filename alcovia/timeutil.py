"""Date/time parsing helpers.

All "now" decisions come from data/meta.json; the system clock is never used.
Naive datetimes supplied by callers are interpreted in the program timezone
(Asia/Kolkata, taken from meta.json) rather than silently treated as UTC.
"""

from __future__ import annotations

import re
from datetime import date, datetime

_ISO_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_DMY_RE = re.compile(r"^(\d{1,2})/(\d{1,2})/(\d{4})$")


def parse_instant(value: str) -> datetime:
    """Parse an ISO-8601 timestamp. Raises ValueError for bad input."""
    if not isinstance(value, str) or not value.strip():
        raise ValueError("timestamp must be a non-empty string")
    text = value.strip()
    if not re.search(r"[T ]\d{2}:\d{2}", text):
        raise ValueError("timestamp must include a date and time")
    if text.endswith(("Z", "z")):
        text = text[:-1] + "+00:00"
    parsed = datetime.fromisoformat(text)
    return parsed


def parse_iso_date(value: str) -> date:
    """Parse a strict YYYY-MM-DD date."""
    if not isinstance(value, str) or not _ISO_DATE_RE.match(value.strip()):
        raise ValueError("date must be YYYY-MM-DD")
    return date.fromisoformat(value.strip())


def parse_log_date(value: str) -> date:
    """Parse dates as they appear in progress_logs.json.

    The source data contains both ISO dates and DD/MM/YYYY dates.
    """
    if not isinstance(value, str):
        raise ValueError("date must be a string")
    text = value.strip()
    if _ISO_DATE_RE.match(text):
        return date.fromisoformat(text)
    match = _DMY_RE.match(text)
    if match:
        day, month, year = (int(part) for part in match.groups())
        return date(year, month, day)
    raise ValueError(f"unrecognised date format: {value!r}")


def is_winter_break_date(day: date) -> bool:
    """No sessions run from 30 December through 3 January (inclusive)."""
    return (day.month == 12 and day.day >= 30) or (day.month == 1 and day.day <= 3)
