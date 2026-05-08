"""
Module 8 Student Enrollment backend — refactored.

Refactored from a flat procedural file into two clearly separated layers:

    EnrollmentDB      – database layer (all SQL lives here)
    EnrollmentService – service layer  (business rules, no SQL)

The original behavior is preserved: creating tables, seeding sample data,
enrolling a student by key, computing summaries, and exporting a JSON
snapshot all work exactly as before.

Run with:
    python enrollment_starter.py
"""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any, Optional


# ---------------------------------------------------------------------------
# Configuration / constants
# ---------------------------------------------------------------------------

DB_PATH = Path(__file__).with_name("student_enrollment_practice.db")
SNAPSHOT_PATH = Path(__file__).with_name("student_enrollment_snapshot.json")

CURRENT_STUDENT = {
    "user_id": "u100",
    "name": "Maya Patel",
    "email": "maya.patel@example.edu",
}

STATUS_ENROLLED = "enrolled"
STATUS_UNENROLLED = "unenrolled"

AVAILABLE_COURSE_KEYS = [
    {
        "course_id": "MISY350",
        "course_name": "Python for Business Analytics",
        "instructor": "Dr. Rivera",
        "enrollment_key": "MISY350-SPRING",
    },
    {
        "course_id": "DATA210",
        "course_name": "Data Storytelling",
        "instructor": "Prof. Morgan",
        "enrollment_key": "DATA210-SPRING",
    },
    {
        "course_id": "WEB220",
        "course_name": "Web Apps With Streamlit",
        "instructor": "Dr. Chen",
        "enrollment_key": "WEB220-SPRING",
    },
]

SAMPLE_ENROLLMENTS = [
    ("u100", "maya.patel@example.edu", "MISY350", STATUS_ENROLLED),
    ("u100", "maya.patel@example.edu", "DATA210", STATUS_UNENROLLED),
    ("u101", "alex@example.edu", "MISY350", STATUS_ENROLLED),
    ("u102", "blair@example.edu", "WEB220", STATUS_ENROLLED),
]


# ---------------------------------------------------------------------------
# Database layer
# ---------------------------------------------------------------------------

class EnrollmentDB:
    """Thin wrapper around SQLite — every SQL statement lives here."""

    def __init__(self, db_path: Path = DB_PATH) -> None:
        # check_same_thread=False lets Streamlit reuse one cached
        # connection across its ScriptRunner threads.
        self.connection: sqlite3.Connection = sqlite3.connect(
            db_path, check_same_thread=False
        )
        self.connection.row_factory = sqlite3.Row

    # -- context manager ----------------------------------------------------

    def __enter__(self) -> "EnrollmentDB":
        return self

    def __exit__(self, exc_type, exc_val, exc_tb) -> None:  # noqa: ANN001
        self.close()

    def close(self) -> None:
        """Close the underlying database connection."""
        self.connection.close()

    # -- helpers ------------------------------------------------------------

    @staticmethod
    def _rows_to_dicts(rows: list[sqlite3.Row]) -> list[dict[str, Any]]:
        """Convert a list of sqlite3.Row objects into plain dictionaries."""
        return [dict(row) for row in rows]

    # -- DDL / seeding ------------------------------------------------------

    def create_tables(self) -> None:
        """Create the courses and enrollments tables if they do not exist."""
        self.connection.execute(
            """
            CREATE TABLE IF NOT EXISTS courses (
                course_id TEXT PRIMARY KEY,
                course_name TEXT NOT NULL,
                instructor TEXT NOT NULL,
                enrollment_key TEXT NOT NULL UNIQUE
            )
            """
        )
        self.connection.execute(
            """
            CREATE TABLE IF NOT EXISTS enrollments (
                enrollment_id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id TEXT NOT NULL,
                email TEXT NOT NULL,
                course_id TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'enrolled',
                enrolled_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                UNIQUE(user_id, course_id),
                FOREIGN KEY(course_id) REFERENCES courses(course_id)
            )
            """
        )
        self.connection.commit()

    def seed_sample_data(self) -> None:
        """Insert sample courses and enrollment records (ignores duplicates)."""
        self.connection.executemany(
            """
            INSERT OR IGNORE INTO courses (
                course_id, course_name, instructor, enrollment_key
            )
            VALUES (?, ?, ?, ?)
            """,
            [
                (c["course_id"], c["course_name"], c["instructor"], c["enrollment_key"])
                for c in AVAILABLE_COURSE_KEYS
            ],
        )
        self.connection.executemany(
            """
            INSERT OR IGNORE INTO enrollments (user_id, email, course_id, status)
            VALUES (?, ?, ?, ?)
            """,
            SAMPLE_ENROLLMENTS,
        )
        self.connection.commit()

    # -- read queries -------------------------------------------------------

    def get_courses(self) -> list[dict[str, Any]]:
        """Return all courses ordered by course_id."""
        rows = self.connection.execute(
            """
            SELECT course_id, course_name, instructor, enrollment_key
            FROM courses
            ORDER BY course_id
            """
        ).fetchall()
        return self._rows_to_dicts(rows)

    def get_course_by_key(self, enrollment_key: str) -> Optional[dict[str, Any]]:
        """Look up a single course by its enrollment key."""
        row = self.connection.execute(
            """
            SELECT course_id, course_name, instructor, enrollment_key
            FROM courses
            WHERE enrollment_key = ?
            """,
            (enrollment_key.strip().upper(),),
        ).fetchone()
        return dict(row) if row else None

    def get_enrollments_by_user(
        self, user_id: str, status: Optional[str] = None
    ) -> list[dict[str, Any]]:
        """Return enrollment records for a user, optionally filtered by status."""
        if status:
            rows = self.connection.execute(
                """
                SELECT e.enrollment_id, e.user_id, e.email, e.course_id,
                       c.course_name, c.instructor, e.status, e.enrolled_at
                FROM enrollments e
                JOIN courses c ON c.course_id = e.course_id
                WHERE e.user_id = ? AND e.status = ?
                ORDER BY c.course_id
                """,
                (user_id, status),
            ).fetchall()
        else:
            rows = self.connection.execute(
                """
                SELECT e.enrollment_id, e.user_id, e.email, e.course_id,
                       c.course_name, c.instructor, e.status, e.enrolled_at
                FROM enrollments e
                JOIN courses c ON c.course_id = e.course_id
                WHERE e.user_id = ?
                ORDER BY c.course_id
                """,
                (user_id,),
            ).fetchall()
        return self._rows_to_dicts(rows)

    def get_course_record(
        self, user_id: str, course_id: str
    ) -> Optional[dict[str, Any]]:
        """Return a single enrollment record for one user + course."""
        row = self.connection.execute(
            """
            SELECT enrollment_id, user_id, email, course_id, status, enrolled_at
            FROM enrollments
            WHERE user_id = ? AND course_id = ?
            """,
            (user_id, course_id),
        ).fetchone()
        return dict(row) if row else None

    def get_all_enrollments(self) -> list[dict[str, Any]]:
        """Return every enrollment record (for snapshot export)."""
        rows = self.connection.execute(
            """
            SELECT e.enrollment_id, e.user_id, e.email, e.course_id,
                   c.course_name, c.instructor, e.status, e.enrolled_at
            FROM enrollments e
            JOIN courses c ON c.course_id = e.course_id
            ORDER BY e.user_id, e.course_id
            """
        ).fetchall()
        return self._rows_to_dicts(rows)

    # -- write queries ------------------------------------------------------

    def upsert_enrollment(
        self, user_id: str, email: str, course_id: str, status: str
    ) -> None:
        """Insert a new enrollment or update an existing one."""
        self.connection.execute(
            """
            INSERT INTO enrollments (user_id, email, course_id, status)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(user_id, course_id)
            DO UPDATE SET
                email = excluded.email,
                status = excluded.status,
                enrolled_at = CURRENT_TIMESTAMP
            """,
            (user_id, email, course_id, status),
        )
        self.connection.commit()

    def update_enrollment_status(
        self, user_id: str, course_id: str, status: str
    ) -> bool:
        """Update the status of an enrollment record. Returns True if a row was changed."""
        cursor = self.connection.execute(
            """
            UPDATE enrollments
            SET status = ?
            WHERE user_id = ? AND course_id = ?
            """,
            (status, user_id, course_id),
        )
        self.connection.commit()
        return cursor.rowcount > 0


# ---------------------------------------------------------------------------
# Service layer
# ---------------------------------------------------------------------------

class EnrollmentService:
    """Business rules and orchestration — no raw SQL here."""

    def __init__(self, db: EnrollmentDB) -> None:
        self.db = db

    # -- read operations ----------------------------------------------------

    def get_available_course_keys(self) -> list[dict[str, Any]]:
        """Return courses that a UI would list for enrollment."""
        return self.db.get_courses()

    def get_student_enrollments(self, user_id: str) -> list[dict[str, Any]]:
        """Return currently enrolled classes for a student."""
        if not user_id:
            return []
        return self.db.get_enrollments_by_user(user_id, status=STATUS_ENROLLED)

    def get_student_enrollment_history(self, user_id: str) -> list[dict[str, Any]]:
        """Return all enrollment records (enrolled + unenrolled) for a student."""
        if not user_id:
            return []
        return self.db.get_enrollments_by_user(user_id)

    # -- business actions ---------------------------------------------------

    def enroll_with_key(
        self, user_id: str, email: str, enrollment_key: str
    ) -> Optional[dict[str, Any]]:
        """Validate inputs, look up the course, and enroll or reactivate the student."""
        if not user_id or not email or "@" not in email or not enrollment_key:
            return None

        course = self.db.get_course_by_key(enrollment_key)
        if not course:
            return None

        self.db.upsert_enrollment(user_id, email, course["course_id"], STATUS_ENROLLED)
        return self.db.get_course_record(user_id, course["course_id"])

    def unenroll_student(self, user_id: str, course_id: str) -> bool:
        """Soft-unenroll a student (sets status rather than deleting the record)."""
        if not user_id or not course_id:
            return False
        return self.db.update_enrollment_status(user_id, course_id, STATUS_UNENROLLED)

    # -- aggregation --------------------------------------------------------

    def get_student_summary(self, user_id: str) -> dict[str, int]:
        """Count total, enrolled, and unenrolled records for a student."""
        summary: dict[str, int] = {
            "total_records": 0,
            STATUS_ENROLLED: 0,
            STATUS_UNENROLLED: 0,
        }
        for record in self.get_student_enrollment_history(user_id):
            summary["total_records"] += 1
            status = record["status"]
            if status in summary:
                summary[status] += 1
        return summary

    # -- export -------------------------------------------------------------

    def export_snapshot(self, path: Path = SNAPSHOT_PATH) -> None:
        """Write the current database state to a JSON file for inspection."""
        snapshot = {
            "current_student": CURRENT_STUDENT,
            "available_course_keys": self.get_available_course_keys(),
            "enrollment_table": self.db.get_all_enrollments(),
        }
        path.write_text(json.dumps(snapshot, indent=2), encoding="utf-8")


# ---------------------------------------------------------------------------
# Main runner
# ---------------------------------------------------------------------------

def main() -> None:
    """Terminal test runner — same flow as the original starter."""
    with EnrollmentDB() as db:
        db.create_tables()
        db.seed_sample_data()

        service = EnrollmentService(db)

        user_id = CURRENT_STUDENT["user_id"]
        email = CURRENT_STUDENT["email"]

        print("Current student:")
        print(CURRENT_STUDENT)

        print("\nAvailable enrollment keys:")
        print(service.get_available_course_keys())

        print("\nInitial enrolled classes:")
        print(service.get_student_enrollments(user_id))

        print("\nStudent enters key DATA210-SPRING:")
        print(service.enroll_with_key(user_id, email, "DATA210-SPRING"))

        print("\nUpdated enrolled classes:")
        print(service.get_student_enrollments(user_id))

        print("\nStudent summary:")
        print(service.get_student_summary(user_id))

        service.export_snapshot()
        print(f"\nDatabase snapshot written to: {SNAPSHOT_PATH}")


if __name__ == "__main__":
    main()
