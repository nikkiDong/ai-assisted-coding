# Streamlit UI Plan — Student Enrollment App

## File Structure

```
enrollment_starter.py          # Session 1 backend (EnrollmentDB + EnrollmentService)
app.py                         # NEW — Streamlit UI entry point
student_enrollment_practice.db # SQLite database (created at runtime)
student_enrollment_snapshot.json
requirements.txt               # Add streamlit dependency
```

Only one new file is created: `app.py`. The backend file `enrollment_starter.py` should require no changes — the UI calls `EnrollmentService` methods exclusively.

---

## Session State Keys

| Key | Type | Default | Purpose |
|---|---|---|---|
| `page` | `str` | `"dashboard"` | Current page: `"dashboard"` or `"class_detail"` |
| `selected_class` | `dict` or `None` | `None` | The class the student clicked "Go to Class" on |
| `role` | `str` | `"student"` | Simulated role for the current user |
| `feedback` | `dict` or `None` | `None` | `{"type": "success"|"error"|"warning", "message": "..."}` |

All keys are initialized on first load using `if key not in st.session_state`.

---

## App Initialization

1. Import `EnrollmentDB`, `EnrollmentService`, `CURRENT_STUDENT`, `DB_PATH` from `enrollment_starter`.
2. Create `EnrollmentDB(DB_PATH)` and `EnrollmentService(db)` — cache with `@st.cache_resource` so the connection persists across reruns.
3. Call `db.create_tables()` and `db.seed_sample_data()` once at startup.
4. Initialize all `st.session_state` defaults.
5. Check `st.session_state["role"] == "student"` — if not, show `st.error("Access denied")` and `st.stop()`.

---

## Page Routing

```
if st.session_state["page"] == "dashboard":
    render_dashboard(service)
elif st.session_state["page"] == "class_detail":
    render_class_detail(service)
```

Navigation is controlled by setting `st.session_state["page"]` and calling `st.rerun()`.

### Sidebar

- `st.sidebar.title("Navigation")`
- `st.sidebar.radio` with options `["Dashboard", "Class Detail"]` — synced to `st.session_state["page"]`
- `st.sidebar.divider()`
- `st.sidebar.caption` showing the current student name and email

---

## Page 1: Student Dashboard

### Layout

```
┌─────────────────────────────────────────────────┐
│  st.title("📚 Enrollment Dashboard")            │
│  st.caption("Welcome, Maya Patel")              │
├─────────────────────────────────────────────────┤
│  [Feedback message area — if any pending]       │
├─────────┬──────────┬────────────────────────────┤
│ Metric  │ Metric   │ Metric                     │
│ Total:2 │Enrolled:2│ Unenrolled:0               │
├─────────┴──────────┴────────────────────────────┤
│  st.subheader("Enroll in a New Course")         │
│  st.text_input("Enter enrollment key")          │
│  st.button("Enroll")                            │
├─────────────────────────────────────────────────┤
│  st.subheader("Your Enrolled Classes")          │
│  For each enrolled class:                       │
│    st.container with course_name, instructor    │
│    [Go to Class] button  [Unenroll] button      │
└─────────────────────────────────────────────────┘
```

### Elements

1. **Title and greeting**
   - `st.title("Enrollment Dashboard")`
   - `st.caption(f"Welcome, {CURRENT_STUDENT['name']} ({CURRENT_STUDENT['email']})")`

2. **Feedback display**
   - Check `st.session_state["feedback"]`; if not `None`, display using `st.success` / `st.error` / `st.warning` based on `feedback["type"]`
   - Clear `st.session_state["feedback"]` to `None` after displaying

3. **Summary metrics** (from `service.get_student_summary(user_id)`)
   - Three `st.metric` widgets inside `st.columns(3)`:
     - Total Records
     - Enrolled
     - Unenrolled

4. **Enrollment key input**
   - `st.subheader("Enroll in a New Course")`
   - `key_input = st.text_input("Enter enrollment key", placeholder="e.g. MISY350-SPRING")`
   - `st.button("Enroll")` — on click:
     - Call `service.enroll_with_key(user_id, email, key_input)`
     - If result is not `None`: set feedback `{"type": "success", "message": "Successfully enrolled in [course_name]!"}` and `st.rerun()`
     - If result is `None`: set feedback `{"type": "error", "message": "Invalid enrollment key. Please try again."}` and `st.rerun()`

5. **Enrolled classes list** (from `service.get_student_enrollments(user_id)`)
   - `st.subheader("Your Enrolled Classes")`
   - If no enrollments: `st.info("You are not enrolled in any classes yet.")`
   - For each class, display inside a `st.container` with `st.columns`:
     - Left column: course name, instructor
     - Right column: two buttons —
       - "Go to Class" → sets `st.session_state["selected_class"]` to the class dict, sets `page` to `"class_detail"`, calls `st.rerun()`
       - "Unenroll" → calls `service.unenroll_student(user_id, course_id)`, sets feedback `{"type": "warning", "message": "You have unenrolled from [course_name]."}`, calls `st.rerun()`

---

## Page 2: Selected Class Page

### Layout

```
┌─────────────────────────────────────────────────┐
│  st.button("← Back to Dashboard")              │
├─────────────────────────────────────────────────┤
│  st.title(course_name)                          │
│  st.divider()                                   │
│  Course ID: MISY350                             │
│  Instructor: Dr. Rivera                         │
│  Status: enrolled                               │
│  Enrolled At: 2026-05-08 ...                    │
└─────────────────────────────────────────────────┘
```

### Elements

1. **Back button**
   - `st.button("← Back to Dashboard")` → sets `page` to `"dashboard"`, clears `selected_class`, calls `st.rerun()`

2. **Class information**
   - `st.title(selected_class["course_name"])`
   - `st.divider()`
   - `st.write(f"**Course ID:** {selected_class['course_id']}")`
   - `st.write(f"**Instructor:** {selected_class['instructor']}")`
   - `st.write(f"**Status:** {selected_class['status']}")`
   - `st.write(f"**Enrolled At:** {selected_class['enrolled_at']}")`

3. **Guard**: If `selected_class` is `None`, show `st.warning("No class selected.")` and a button to go back to dashboard.

---

## Soft Unenroll Flow (Critical)

1. Student clicks "Unenroll" next to a class on the dashboard.
2. App calls `service.unenroll_student(user_id, course_id)`.
3. Service calls `db.update_enrollment_status(user_id, course_id, "unenrolled")` — the row stays in the database, only `status` changes.
4. App sets `st.session_state["feedback"] = {"type": "warning", "message": "You have unenrolled from [course_name]."}`.
5. App calls `st.rerun()` — the dashboard reloads, the class disappears from the enrolled list, and the warning message shows at the top.

---

## Backend Changes Required

**None expected.** The UI layer only calls `EnrollmentService` methods. The `EnrollmentDB` and `EnrollmentService` classes from Session 1 provide all needed functionality. The only new file is `app.py`.

If any backend change is needed (e.g., adding `@st.cache_resource`), it would be in `app.py`'s initialization, not in the backend classes.

---

## Requirements

Add `streamlit` to `requirements.txt`:

```
streamlit
```

Run locally with: `streamlit run app.py`
