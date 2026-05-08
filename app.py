"""
Streamlit UI for the Student Enrollment App.

This file is the UI layer. It calls EnrollmentService methods only —
no raw SQL, no direct EnrollmentDB access.

Run with:
    streamlit run app.py
"""

import streamlit as st
from enrollment_starter import (
    CURRENT_STUDENT,
    DB_PATH,
    EnrollmentDB,
    EnrollmentService,
)


# ---------------------------------------------------------------------------
# App initialisation
# ---------------------------------------------------------------------------

@st.cache_resource
def get_service() -> EnrollmentService:
    """Create the DB and Service once, reuse across reruns."""
    db = EnrollmentDB(DB_PATH)
    db.create_tables()
    db.seed_sample_data()
    return EnrollmentService(db)


def init_session_state() -> None:
    """Set default session-state values on first load."""
    defaults = {
        "page": "dashboard",
        "selected_class": None,
        "role": "student",
        "feedback": None,
    }
    for key, value in defaults.items():
        if key not in st.session_state:
            st.session_state[key] = value


def show_feedback() -> None:
    """Display and clear any pending feedback message."""
    feedback = st.session_state.get("feedback")
    if feedback is None:
        return

    msg = feedback["message"]
    kind = feedback["type"]

    if kind == "success":
        st.success(msg)
    elif kind == "error":
        st.error(msg)
    elif kind == "warning":
        st.warning(msg)

    st.session_state["feedback"] = None


# ---------------------------------------------------------------------------
# Page 1 — Student Dashboard
# ---------------------------------------------------------------------------

def render_dashboard(service: EnrollmentService) -> None:
    """Render the main student dashboard."""
    user_id = CURRENT_STUDENT["user_id"]
    email = CURRENT_STUDENT["email"]

    st.title("Enrollment Dashboard")
    st.caption(f"Welcome, {CURRENT_STUDENT['name']} ({email})")

    show_feedback()

    # --- summary metrics ---------------------------------------------------
    summary = service.get_student_summary(user_id)
    col1, col2, col3 = st.columns(3)
    col1.metric("Total Records", summary["total_records"])
    col2.metric("Enrolled", summary["enrolled"])
    col3.metric("Unenrolled", summary["unenrolled"])

    st.divider()

    # --- enrollment key input ----------------------------------------------
    st.subheader("Enroll in a New Course")
    key_input = st.text_input(
        "Enter enrollment key",
        placeholder="e.g. MISY350-SPRING",
    )

    if st.button("Enroll"):
        if not key_input.strip():
            st.session_state["feedback"] = {
                "type": "error",
                "message": "Please enter an enrollment key.",
            }
            st.rerun()

        result = service.enroll_with_key(user_id, email, key_input)
        if result:
            st.session_state["feedback"] = {
                "type": "success",
                "message": f"Successfully enrolled in {result.get('course_id', 'the course')}!",
            }
        else:
            st.session_state["feedback"] = {
                "type": "error",
                "message": "Invalid enrollment key. Please try again.",
            }
        st.rerun()

    st.divider()

    # --- enrolled classes list ---------------------------------------------
    st.subheader("Your Enrolled Classes")
    enrollments = service.get_student_enrollments(user_id)

    if not enrollments:
        st.info("You are not enrolled in any classes yet.")
        return

    for enrollment in enrollments:
        with st.container():
            left, right = st.columns([3, 2])
            with left:
                st.markdown(
                    f"**{enrollment['course_name']}**  \n"
                    f"{enrollment['instructor']} · `{enrollment['course_id']}`"
                )
            with right:
                btn_cols = st.columns(2)
                with btn_cols[0]:
                    if st.button(
                        "Go to Class",
                        key=f"go_{enrollment['course_id']}",
                    ):
                        st.session_state["selected_class"] = enrollment
                        st.session_state["page"] = "class_detail"
                        st.rerun()
                with btn_cols[1]:
                    if st.button(
                        "Unenroll",
                        key=f"unenroll_{enrollment['course_id']}",
                    ):
                        service.unenroll_student(
                            user_id, enrollment["course_id"]
                        )
                        st.session_state["feedback"] = {
                            "type": "warning",
                            "message": f"You have unenrolled from {enrollment['course_name']}.",
                        }
                        st.rerun()
            st.divider()


# ---------------------------------------------------------------------------
# Page 2 — Selected Class Detail
# ---------------------------------------------------------------------------

def render_class_detail(service: EnrollmentService) -> None:
    """Render the selected-class detail page."""
    selected = st.session_state.get("selected_class")

    if selected is None:
        st.warning("No class selected.")
        if st.button("Back to Dashboard"):
            st.session_state["page"] = "dashboard"
            st.rerun()
        return

    if st.button("← Back to Dashboard"):
        st.session_state["page"] = "dashboard"
        st.session_state["selected_class"] = None
        st.rerun()

    st.title(selected["course_name"])
    st.divider()
    st.write(f"**Course ID:** {selected['course_id']}")
    st.write(f"**Instructor:** {selected['instructor']}")
    st.write(f"**Status:** {selected['status']}")
    st.write(f"**Enrolled At:** {selected['enrolled_at']}")


# ---------------------------------------------------------------------------
# Sidebar
# ---------------------------------------------------------------------------

def render_sidebar() -> None:
    """Render the sidebar navigation."""
    st.sidebar.title("Navigation")

    pages = {"Dashboard": "dashboard", "Class Detail": "class_detail"}
    current = st.session_state["page"]
    labels = list(pages.keys())
    current_label = [k for k, v in pages.items() if v == current][0]

    choice = st.sidebar.radio(
        "Go to",
        labels,
        index=labels.index(current_label),
    )

    chosen_page = pages[choice]
    if chosen_page != current:
        st.session_state["page"] = chosen_page
        st.rerun()

    st.sidebar.divider()
    st.sidebar.caption(
        f"**{CURRENT_STUDENT['name']}**  \n{CURRENT_STUDENT['email']}"
    )


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main() -> None:
    """Streamlit app entry point."""
    st.set_page_config(
        page_title="Student Enrollment",
        page_icon="📚",
        layout="centered",
    )

    init_session_state()

    # role guard
    if st.session_state["role"] != "student":
        st.error("Access denied. This app is for students only.")
        st.stop()

    service = get_service()
    render_sidebar()

    if st.session_state["page"] == "dashboard":
        render_dashboard(service)
    elif st.session_state["page"] == "class_detail":
        render_class_detail(service)


if __name__ == "__main__":
    main()
