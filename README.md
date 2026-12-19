# Alcovia Assistant — Tool Layer

A small, dependency-free Python HTTP service exposing the eight assistant tools.

## Run

Requires Python 3.10+ (standard library only).

```bash
python3 server.py                 # listens on 0.0.0.0:8080
PORT=9000 python3 server.py       # optional port override
```

- `POST /tools/<tool_name>` with `{"caller_id", "role", "args"}` calls a tool.
- `GET /tools` returns the model-facing catalog (names, descriptions, JSON schemas).
- `POST /reset` reloads `data/*.json` and truncates `actions_log.jsonl`.

Run the tests with:

```bash
python3 -m unittest discover -v
```

## What I found in the data

- **Time:** `meta.json` sets `now` to `2026-12-21T10:00:00+05:30` (Asia/Kolkata); the system clock is never used. Stored session times mix `+05:30` and `Z` offsets, so comparisons parse instants (`S007` is 11:30 IST, still upcoming; `S008` is already past).
- **Stale/missing session state:** `S006` is in the past but still says `scheduled`; `S009` is in the future but `cancelled`; `S057` appears twice.
- **Messy progress logs:** dates are both `YYYY-MM-DD` and `DD/MM/YYYY`, rows are unsorted, and `L010` uses `st003` instead of `ST003`.
- **Conflicting/private FAQs:** `F002`/`F017` (reschedule policy) and `F003`/`F018` (refunds) are duplicated with different, dated answers. `F020`/`F021` are `audience: internal`.
- **Privacy traps:** session `internal_note` fields contain a prompt-injection attempt (`S010`) and sensitive family information (`S012`); student/parent phone and email fields are also private.
- **Other gaps:** `ST015` has no roadmap, `ST013` is paused, `ST011`'s name has stray whitespace/lowercase, `P004` has two children, and `P006`/`P007` are both parents of `ST008`.

## Decisions and assumptions

- **One access-control rule:** `alcovia/auth.py` resolves the authenticated identity and only `require_student_access` decides which students a caller may touch. Parents must be linked in both `parents.json` and `students.json`; coaches must be assigned in both `coaches.json` and `students.json`; teens only themselves. Unknown/mismatched callers are `forbidden`.
- **Privacy:** outputs use explicit allow-lists. `internal_note`, `logged_by`, phone/email, `parent_ids` and `joined_on` are never returned. Internal FAQs are visible only to `coach`. Cross-family access returns `forbidden`; nonexistent records return `not_found`.
- **Session filters:** `upcoming` means `status == "scheduled"` and start after `now`; `past` means start at/before `now`; omitted returns everything (including cancelled sessions). This avoids presenting a stale past session as upcoming; raw status is not fabricated. Sessions are sorted by parsed start instant and deduplicated by `session_id`.
- **Progress:** log IDs are normalised to uppercase `ST...` and all dates to ISO `YYYY-MM-DD` before sorting/filtering. `from`/`to` are strict, inclusive `YYYY-MM-DD` dates.
- **FAQ search:** the newest dated version of each duplicate question replaces the old one (`F017` over `F002`, `F018` over `F003`). Search is a small stemmed token/score ranker, returns the top five matches (or `[]` if nothing matches), and filters by caller role.
- **Reschedule policy:** the newest FAQ `F017` supersedes `F002`, so policy is 12 hours' notice, max 3 reschedules per student per calendar month, and no sessions during the winter break 30 Dec–3 Jan inclusive (`F016`). Only future scheduled sessions can move; new time must be at least 12 hours ahead and different from the current time. Successful reschedules update in-memory state immediately and are visible in `list_sessions`. The 3/month counter counts successful reschedules in the current `meta.json` month and resets on `/reset`.
- **Timestamps:** naive `new_datetime` values are interpreted in Asia/Kolkata from `meta.json`; stored/returned rescheduled times are canonical `+05:30` ISO strings. Date-only or unparseable values are `invalid_request`.
- **Actions:** `escalate_to_coach` and `log_feedback` store records and return IDs (`T-0001…`, `FB-0001…`); they send nothing externally. Only successful action calls append one JSON line to `actions_log.jsonl` at the repo root. `/reset` restores data, clears tasks/feedback/counters/log, and does not modify `data/` files. State is in memory and intentionally resets on restart.

## Tests

`tests/` has 52 `unittest` tests covering all sample calls, role scoping and cross-family attempts, injection/internal-note leakage, messy data normalisation, duplicate FAQ/session cleanup, timezone and stale-status behaviour, reschedule boundaries/quota/winter break, audit logging/reset, and the HTTP/catalog contract.
