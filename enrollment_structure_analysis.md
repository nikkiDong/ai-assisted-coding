# Enrollment Manager — Session 1: Backend Structure Analysis

## Phase 1: Student Analysis

After running `enrollment_starter.py`, the program creates an SQLite database (`student_enrollment_practice.db`) with two tables — `courses` and `enrollments` — seeds them with sample data, performs enrollment operations, and exports a JSON snapshot (`student_enrollment_snapshot.json`).

### Function / Responsibility Classification

| Function or Responsibility | Location (S/DB/M) | Task Level | State / Data | Future Design |
|---|---|---|---|---|
| `DB_PATH`, `SNAPSHOT_PATH`, statuses, current student | M (Mixed) | Single Task | Reads Global State | Constants/Config |
| `AVAILABLE_COURSE_KEYS` list | S (Service) | Single Task | Reads Global State | Constants/Config |
| `connect` | DB | Single Task | Reads Global State | Database Class |
| `create_tables` | DB | Mixed (Same Layer) | Self-Contained | Database Class |
| `seed_sample_data` | DB | Mixed (Same Layer) | Reads Global State | Database Class |
| `get_available_course_keys` | DB | Single Task | Self-Contained | Database Class |
| `get_course_by_key` | DB | Single Task | Requires Passing State | Database Class |
| `get_student_enrollments` | DB | Single Task | Requires Passing State | Database Class |
| `get_student_enrollment_history` | DB | Single Task | Requires Passing State | Database Class |
| `enroll_with_key` | M (Mixed) | Mixed (Cross Layer) | Requires Passing State | Needs Splitting |
| `soft_unenroll_student` | DB | Single Task | Requires Passing State | Database Class |
| `get_student_summary` | S (Service) | Mixed (Cross Layer) | Requires Passing State | Service Class |
| `get_all_enrollment_records` | DB | Single Task | Self-Contained | Database Class |
| `export_database_snapshot` / JSON writing | M (Mixed) | Mixed (Cross Layer) | Reads Global State | Needs Splitting |
| SQLite SELECT, INSERT, UPDATE | DB | Single Task | Requires Passing State | Database Class |
| `main` runner / top-level test flow | M (Mixed) | Mixed (Cross Layer) | Reads Global State | Needs Splitting |

### Key Observations from Phase 1

The starter code is **procedural** — every function is at the module level with no class organization. Most functions open their own database connection via `connect()`, meaning there is no connection reuse or lifecycle management. The `enroll_with_key` function is the most clearly "mixed" because it combines enrollment-key validation (service logic) with the SQL INSERT/UPDATE (database logic). Similarly, `get_student_summary` is pure service-layer logic that aggregates data retrieved from the database layer. The `export_database_snapshot` function mixes reading from the database with writing JSON to disk.

---

## Phase 2: AI Structural Analysis

### Layer Identification

The current code has **no explicit layers**. All responsibilities — configuration, database access, business rules, data aggregation, and file I/O — live in a single flat file. However, three natural layers can be identified:

1. **Database Layer** — functions that directly execute SQL: `connect`, `create_tables`, `seed_sample_data`, `get_available_course_keys`, `get_course_by_key`, `get_student_enrollments`, `get_student_enrollment_history`, `get_student_course_record`, `soft_unenroll_student`, `get_all_enrollment_records`.

2. **Service Layer** — functions that apply business rules, aggregate, or orchestrate: `enroll_with_key` (validates key then delegates to DB), `get_student_summary` (counts statuses from history), `export_database_snapshot` (reads data then writes JSON).

3. **Configuration / Constants** — `DB_PATH`, `SNAPSHOT_PATH`, `CURRENT_STUDENT`, `STATUS_ENROLLED`, `STATUS_UNENROLLED`, `AVAILABLE_COURSE_KEYS`, `SAMPLE_ENROLLMENTS`.

### Design Issues

1. **No separation of concerns**: Business logic and SQL are interleaved. For example, `enroll_with_key` does key validation, course lookup, AND the SQL INSERT/UPDATE all in one function.

2. **Repeated connection creation**: Every function calls `connect()` independently. There is no connection pooling, no shared transaction, and no way to run multiple operations in a single transaction from the outside.

3. **Mixed abstraction levels**: `get_student_summary` calls `get_student_enrollment_history` (a DB function) and then loops in Python to count statuses. This counting could be done in SQL, or the service layer should clearly sit above the DB layer.

4. **No class structure**: Everything is module-level functions. This makes it hard to inject dependencies (like a test database), manage state, or reuse components.

5. **Hard-coded data**: `CURRENT_STUDENT` is a global dictionary. In a real app, this would come from authentication/session state.

6. **`enroll_with_key` mixes layers**: It calls `get_course_by_key` (DB read), then does an INSERT (DB write), then calls `get_student_course_record` (DB read again) — three separate connections for one logical operation.

7. **No error handling beyond None/False returns**: Functions return `None` or `False` on failure but provide no error messages or exceptions for the UI to display.

---

## Phase 3: Analysis Review

### Comparison of Student vs. AI Analysis

Both analyses agree on the core issue: **the code has no layer separation**. The student analysis correctly identified that `enroll_with_key` and `export_database_snapshot` are "Mixed" — they combine business logic with database access. The AI analysis adds more detail about *why* this matters: repeated connections, no transaction management, and difficulty testing.

### What Matters Most for Refactoring

The highest priority issues to fix are:

1. **Create a Database class** that encapsulates all SQL operations and manages connections in one place. This is the foundation — without it, nothing else improves cleanly.

2. **Create a Service class** that holds business rules (enrollment-key validation, summary counting, snapshot exporting) and calls the Database class for data access.

3. **Separate configuration** into class attributes or a config section so constants are not scattered globally.

4. **Connection management** — use a single connection (or context manager pattern) instead of opening a new connection per function call.

---

## Phase 4: Planning

### Refactor Plan

The refactoring will restructure the single-file procedural code into two clearly separated classes within the same file (since this is backend-only, Session 1):

**`EnrollmentDB`** — Database layer class:
- Owns the connection and manages its lifecycle (`__init__`, `close`, context manager)
- Contains all SQL: `create_tables`, `seed_sample_data`, `get_courses`, `get_course_by_key`, `get_enrollments_by_user`, `get_enrollment_history_by_user`, `get_course_record`, `upsert_enrollment`, `update_enrollment_status`, `get_all_enrollments`
- No business logic — only CRUD operations

**`EnrollmentService`** — Service layer class:
- Receives an `EnrollmentDB` instance (dependency injection)
- Contains business rules: `enroll_with_key` (validate input → look up course → call DB upsert), `unenroll_student` (validate → call DB update), `get_student_summary` (fetch history → count), `export_snapshot` (gather data → write JSON)
- Provides the interface that a future Streamlit UI will call

**Constants / Config** remain at the top of the file as module-level constants.

**`main()`** creates instances and runs the same test flow as before.

### Implementation Prompt

> Refactor `enrollment_starter.py` into two classes in the same file:
>
> 1. `EnrollmentDB` — a database-layer class that owns the SQLite connection (passed DB_PATH in __init__), supports context manager protocol, and exposes pure CRUD methods (no business logic). Move all SQL here.
>
> 2. `EnrollmentService` — a service-layer class that receives an `EnrollmentDB` instance, handles input validation, enrollment-key rules, summary counting, and JSON snapshot export. No raw SQL here.
>
> Keep module-level constants at the top. Rewrite `main()` to instantiate both classes and run the same test flow so the terminal output matches the original. Add type hints and docstrings throughout.

---

## Phase 5: Implementation

The refactored backend code has been written to `enrollment_starter.py`. See the file for the complete implementation.

### Summary of Changes

- **`EnrollmentDB` class**: Encapsulates the SQLite connection with `__enter__`/`__exit__` for context manager support. All 10+ SQL operations are now methods on this class. The connection is created once in `__init__` and reused across all method calls.

- **`EnrollmentService` class**: Receives an `EnrollmentDB` instance via constructor injection. Business logic methods (`enroll_with_key`, `unenroll_student`, `get_student_summary`, `export_snapshot`) validate inputs and delegate to the DB layer. No SQL appears in this class.

- **`main()` function**: Uses a `with` statement to manage the DB lifecycle, creates the service, and runs the same test flow as the original.

- **Test verification**: Running the refactored code produces the same terminal output as the original starter.

---

## Phase 6: Code Reflection

### What the Refactored Code Does

The refactored code performs exactly the same operations as the original — creating tables, seeding data, enrolling students, building summaries, and exporting JSON snapshots — but organizes the logic into two distinct layers:

The **`EnrollmentDB`** class is responsible for all direct database interaction. It creates a single SQLite connection when instantiated and reuses it for every query. Methods like `get_courses()`, `get_course_by_key()`, and `upsert_enrollment()` are thin wrappers around SQL statements. The context manager protocol (`__enter__`/`__exit__`) ensures the connection is properly closed when the block exits, preventing resource leaks.

The **`EnrollmentService`** class contains all the business rules. `enroll_with_key()` validates the user input (non-empty user_id, valid email format, non-empty key), looks up the course through the DB layer, then asks the DB layer to upsert the enrollment. `get_student_summary()` fetches enrollment history from the DB layer and counts statuses in Python. `export_snapshot()` gathers data from multiple DB methods and writes the JSON file. None of these methods contain any SQL.

### Which Issues It Solved

1. **Separation of concerns** — SQL and business logic are now in different classes. Adding a new business rule (e.g., "cannot enroll in more than 5 courses") would only require changes in `EnrollmentService`, not in any SQL method.

2. **Connection management** — Instead of 10+ separate `connect()` calls (one per function), the refactored code creates one connection per `EnrollmentDB` instance. This is more efficient and makes transaction management possible in the future.

3. **Dependency injection** — `EnrollmentService` receives its database dependency through the constructor. For testing, you could pass a mock or an in-memory SQLite database without changing any service code.

4. **Clearer abstractions** — Each class has a single responsibility. The DB class answers "how do I talk to SQLite?" while the service class answers "what are the enrollment rules?" This makes the codebase easier to navigate and extend in Session 2 when the Streamlit UI is added.

5. **Resource safety** — The context manager pattern ensures the database connection is always closed, even if an error occurs during processing.
