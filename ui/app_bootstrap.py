"""Ordered startup sequence for the LERCO CMMS Streamlit application."""


def bootstrap_app(*, st, db, initialize_database, apply_global_theme):
    """Apply page configuration, global styling, and database startup tasks in order."""
    st.set_page_config(
        page_title="LERCO CMMS",
        page_icon="🛠️",
        layout="wide",
        initial_sidebar_state="collapsed",
    )

    apply_global_theme(st)
    initialize_database()
    db.jc_auto_close()  # Safety net: close Job Cards left open at the end of their day.
    db.auto_close_unaccepted_jobs()  # Apply the requester acceptance deadline.
    db.auto_classify_unselected_days()  # Close past unclassified dates with no activity as non-working.
    db.auto_suspend_unworked_work_orders()  # Ignore non-working days; suspend idle open WOs after normal workdays.
