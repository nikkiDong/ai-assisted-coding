# Enrollment Manager — Backend Refactor Plan

This document plans the move of `enrollment_starter.py` from a flat,
procedural module into a two-class layered backend in the **same file**.
It is a planning artifact — no code is written here.

It builds on the structural analysis in
`enrollment_structure_analysis.md`, which identified five core issues:

1. `enroll_with_key` mixes input validation with SQL.
2. Every function opens its own `connect()` — no connection reuse, no
   transaction management.
3. `get_student_summary` calls a DB function then counts in Python —
   the counting is service-level work, not DB work.
4. `export_database_snapshot` combines DB reads, global state access,
   and file I/O in one function.
5. There is no class structure, making dependency injection and
   testing difficult.

---

## Goal

- `EnrollmentDB` owns SQLite — it knows about rows, tables, and SQL.
- `EnrollmentService` owns business meaning — it knows about
  enrollment rules, dashboard data, and summary counting.
- Constants stay at the top as module-level config.
- `main()` becomes a thin runner that wires the two classes together.

No Streamlit, no UI, no behavior changes. The terminal output of
`main()` should match the original.

---

## Target Architecture

```
┌─────────────────────────────────────────────┐
│ Module-level constants                      │
│   DB_PATH, SNAPSHOT_PATH, CURRENT_STUDENT,  │
│   STATUS_*, AVAILABLE_COURSE_KEYS, SAMPLES  │
└─────────────────────────────────────────────┘
                 ▲                 ▲
                 │                 │
┌────────────────┴───────┐  ┌──────┴──────────────────┐
│ EnrollmentDB           │  │ EnrollmentService       │
│ ───────────            │  │ ───────────             │
│ - owns sqlite3 conn    │◀─│ - holds an EnrollmentDB │
│ - context manager      │  │ - validates inputs      │
│ - DDL + seed           │  │ - applies rules         │
│ - SELECT/INSERT/UPDATE │  │ - aggregates / counts   │
│ - NO business rules    │  │ - writes JSON snapshot  │
│ - NO file I/O          │  │ - NO raw SQL            │
└────────────────────────┘  └─────────────────────────┘
                 ▲
                 │
        ┌────────┴─────────────────────────┐
        │ main() runner                    │
        │   with EnrollmentDB() as db:     │
        │       svc = EnrollmentService(db)│
        └──────────────────────────────────┘
```

---

## Class 1 — `EnrollmentDB` (database layer)

**Responsibility.** Talk to SQLite. Nothing else. Each method is one
SQL statement (or a tightly related pair) that returns plain Python
types — `dict`, `list[dict]`, `bool`, `None`. No validation, no
aggregation, no JSON, no globals.

**State it owns.**
- `self.connection: sqlite3.Connection` — created **once** in
  `__init__`, reused for every query. Sets
  `row_factory = sqlite3.Row` so reads return dict-like rows.

**Lifecycle.**
- `__init__(db_path: Path = DB_PATH)` — opens the connection.
- `__enter__` / `__exit__` — supports `with EnrollmentDB() as db:`
  and closes on exit.
- `close()` — closes the connection.

**Methods (CRUD only).**

| Method | Purpose |
|---|---|
| `create_tables()` | DDL for `courses` and `enrollments`. |
| `seed_sample_data()` | Insert sample courses + enrollments with `INSERT OR IGNORE`. |
| `get_courses()` | All courses, ordered. |
| `get_course_by_key(key)` | One course matching an enrollment key (case-normalized). |
| `get_enrollments_by_user(user_id, status=None)` | Enrollment rows for one user, optionally filtered by status, joined with `courses`. |
| `get_course_record(user_id, course_id)` | One enrollment row. |
| `get_all_enrollments()` | Every enrollment row joined with course info. |
| `upsert_enrollment(user_id, email, course_id, status)` | One `INSERT … ON CONFLICT … DO UPDATE`. |
| `update_enrollment_status(user_id, course_id, status)` | One `UPDATE`, returns `True` if a row changed. |

**What it explicitly does NOT do.** It does not validate emails, does
not interpret enrollment keys, does not count statuses, does not read
globals like `CURRENT_STUDENT`, does not write files.

---

## Class 2 — `EnrollmentService` (business layer)

**Responsibility.** Hold the meaning of the application — what counts
as a valid enrollment attempt, what a "student summary" is, what the
dashboard should see. Calls into `EnrollmentDB` for data access.
Contains zero raw SQL.

**State it owns.**
- `self.db: EnrollmentDB` — injected via constructor. This is the
  dependency-injection seam that makes testing easy (you can pass a
  DB pointed at an in-memory or temp-file SQLite).

**Methods.**

*Read / dashboard meaning:*
- `get_available_course_keys()` → list of courses the UI should show.
- `get_student_enrollments(user_id)` → currently enrolled rows only
  (filters by `STATUS_ENROLLED`). Returns `[]` if `user_id` is empty.
- `get_student_enrollment_history(user_id)` → all rows for a student,
  enrolled + unenrolled.

*Business actions:*
- `enroll_with_key(user_id, email, enrollment_key)` — **the function
  that gets split**. Service does validation: `user_id` non-empty,
  `email` non-empty and contains `@`, `enrollment_key` non-empty.
  Then calls `db.get_course_by_key`. If no match, return `None`.
  Otherwise call `db.upsert_enrollment` and return the resulting
  record via `db.get_course_record`.
- `unenroll_student(user_id, course_id)` — validates inputs, then
  calls `db.update_enrollment_status` with `STATUS_UNENROLLED`.

*Aggregation:*
- `get_student_summary(user_id)` — calls
  `get_student_enrollment_history`, then **counts statuses in Python**
  (this is service-layer work, per Issue 3 — counting belongs above
  the DB). Returns
  `{"total_records": int, "enrolled": int, "unenrolled": int}`.

*Export:*
- `export_snapshot(path=SNAPSHOT_PATH)` — gathers `CURRENT_STUDENT`,
  course list, and full enrollment table from the DB, then writes
  JSON. This is the only method that does file I/O.

---

## Constants / Config

Stay at module level, unchanged in value:
`DB_PATH`, `SNAPSHOT_PATH`, `CURRENT_STUDENT`, `STATUS_ENROLLED`,
`STATUS_UNENROLLED`, `AVAILABLE_COURSE_KEYS`, `SAMPLE_ENROLLMENTS`.

`CURRENT_STUDENT` stays a module global for now (a real auth/session
source is out of scope for Session 1) but is **only read inside
`EnrollmentService.export_snapshot`** — the DB class never touches it.

---

## How this fixes each issue from the analysis

| Issue | Fix in this plan |
|---|---|
| **(1)** `enroll_with_key` mixes input validation with SQL | Validation lives in `EnrollmentService.enroll_with_key`; the `INSERT … ON CONFLICT … DO UPDATE` lives in `EnrollmentDB.upsert_enrollment`. The service calls the DB. |
| **(2)** Every function opens its own `connect()` | One `sqlite3.Connection` is opened in `EnrollmentDB.__init__` and reused. Context manager closes it. Future transactions become possible because all writes go through the same connection. |
| **(3)** `get_student_summary` counts in Python after a DB call | Stays in Python, but moves *up* into `EnrollmentService` where counting is a service concern. The DB only supplies rows; counting is meaning. |
| **(4)** `export_database_snapshot` mixes DB reads, globals, and file I/O | DB reads → `EnrollmentDB`. Global access (`CURRENT_STUDENT`) and file I/O → `EnrollmentService.export_snapshot`. The mixing is removed by giving each piece to the right class. |
| **(5)** No class structure → hard to test / inject | `EnrollmentService` takes an `EnrollmentDB` in its constructor. A test can build an `EnrollmentDB(":memory:")` and inject it without touching the service code. |

---

## Out of scope

- No Streamlit, no UI, no frontend.
- No new business rules (e.g., "max 5 courses") — preserve current
  behavior exactly.
- No exception types yet — keep the existing `None` / `False` failure
  conventions.
- No SQL changes to schema or seed data.
- No moving constants into a separate config file.

---

## Acceptance check

Running `python enrollment_starter.py` produces the same terminal
sections as today:

1. Current student
2. Available enrollment keys
3. Initial enrolled classes
4. Result of entering key `DATA210-SPRING`
5. Updated enrolled classes
6. Student summary
7. Snapshot file path

And `student_enrollment_snapshot.json` contains the same three
top-level keys: `current_student`, `available_course_keys`,
`enrollment_table`.

---

## Implementation Prompt

Use this prompt verbatim once the plan above is approved.

> Refactor `enrollment_starter.py` in place from procedural code into
> two classes in the same file. Do not change any external behavior —
> `python enrollment_starter.py` must print the same sections as
> before, and `student_enrollment_snapshot.json` must keep the same
> top-level keys (`current_student`, `available_course_keys`,
> `enrollment_table`).
>
> **Keep at module level (unchanged values):** `DB_PATH`,
> `SNAPSHOT_PATH`, `CURRENT_STUDENT`, `STATUS_ENROLLED`,
> `STATUS_UNENROLLED`, `AVAILABLE_COURSE_KEYS`, `SAMPLE_ENROLLMENTS`.
>
> **Class 1 — `EnrollmentDB` (database layer, all SQL lives here, no
> business logic, no globals, no file I/O):**
> - `__init__(db_path: Path = DB_PATH)` — open one
>   `sqlite3.Connection`, set `row_factory = sqlite3.Row`, store as
>   `self.connection`.
> - Context manager support: `__enter__` returns `self`; `__exit__`
>   calls `close()`.
> - `close()` — close the connection.
> - `create_tables()` — DDL for `courses` and `enrollments` (same
>   schema as the current file).
> - `seed_sample_data()` — `INSERT OR IGNORE` from
>   `AVAILABLE_COURSE_KEYS` and `SAMPLE_ENROLLMENTS`.
> - `get_courses()` → `list[dict]` of every course, ordered by
>   `course_id`.
> - `get_course_by_key(enrollment_key: str)` → `dict | None`.
>   Normalize the key with `.strip().upper()` before matching.
> - `get_enrollments_by_user(user_id: str, status: str | None = None)`
>   → `list[dict]` joined with `courses`. If `status` is given, filter
>   on it.
> - `get_course_record(user_id: str, course_id: str)` → `dict | None`.
> - `get_all_enrollments()` → `list[dict]` of every enrollment joined
>   with `courses`, ordered by `user_id, course_id`.
> - `upsert_enrollment(user_id, email, course_id, status)` — single
>   `INSERT … ON CONFLICT(user_id, course_id) DO UPDATE` that refreshes
>   `email`, `status`, and `enrolled_at`.
> - `update_enrollment_status(user_id, course_id, status)` → `bool`
>   (True if a row changed).
> - All reads return plain `dict` / `list[dict]`, never `sqlite3.Row`
>   objects, so the service layer never sees SQLite types.
>
> **Class 2 — `EnrollmentService` (business layer, no raw SQL
> anywhere):**
> - `__init__(db: EnrollmentDB)` — store as `self.db`. This is the DI
>   seam.
> - `get_available_course_keys()` → delegates to `db.get_courses()`.
> - `get_student_enrollments(user_id)` → returns `[]` if `user_id` is
>   falsy; otherwise
>   `db.get_enrollments_by_user(user_id, status=STATUS_ENROLLED)`.
> - `get_student_enrollment_history(user_id)` → returns `[]` if
>   `user_id` is falsy; otherwise `db.get_enrollments_by_user(user_id)`.
> - `enroll_with_key(user_id, email, enrollment_key)` — **validation
>   lives here, SQL lives in the DB**. Reject (return `None`) if
>   `user_id` is empty, `email` is empty or missing `@`, or
>   `enrollment_key` is empty. Look up the course via
>   `db.get_course_by_key`; if missing, return `None`. Otherwise call
>   `db.upsert_enrollment(..., STATUS_ENROLLED)` and return
>   `db.get_course_record(...)`.
> - `unenroll_student(user_id, course_id)` → `bool`. Return `False`
>   on empty inputs; otherwise call
>   `db.update_enrollment_status(..., STATUS_UNENROLLED)`.
> - `get_student_summary(user_id)` → counts `enrolled` / `unenrolled`
>   / `total_records` **in Python** by iterating
>   `get_student_enrollment_history(user_id)`. Counting is service
>   work, not DB work.
> - `export_snapshot(path: Path = SNAPSHOT_PATH)` — the only method
>   allowed to do file I/O. Builds
>   `{"current_student": CURRENT_STUDENT,`
>   `"available_course_keys": self.get_available_course_keys(),`
>   `"enrollment_table": self.db.get_all_enrollments()}`
>   and writes it as indented JSON.
>
> **`main()`:** wrap everything in `with EnrollmentDB() as db:`. Call
> `db.create_tables()` and `db.seed_sample_data()`. Build
> `service = EnrollmentService(db)`. Then print, in order: current
> student → available keys → initial enrolled → result of
> `service.enroll_with_key(user_id, email, "DATA210-SPRING")` →
> updated enrolled → `service.get_student_summary(user_id)` → call
> `service.export_snapshot()` and print the snapshot path.
>
> **Style:** type hints on every method signature, one-line
> docstrings, no comments that just restate the code. Do not add
> Streamlit, do not add new exception classes, do not change schema
> or seed values, do not introduce new business rules.
