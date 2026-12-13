"""Read-only details renderer for the Planning home queue."""


def create_planning_home_helpers(*, st):
    def _render_planning_home_details(item):
        """Show only supplementary information already not visible in the queue table."""
        doc_type = item.get("type") or "Transaction"
        st.caption("Additional information")
        st.caption("Equipment / Location")
        st.write(item.get("equipment") or "—")
    
        st.caption("Work Description")
        st.write(item.get("description") or "—")
    
        if doc_type == "Work Order" and item.get("status") == "Suspended":
            st.warning("Planning follow-up required: this Work Order has remained suspended beyond the configured threshold.")
            pending_cols = st.columns(2)
            with pending_cols[0]:
                st.caption("Suspended Since")
                st.write(item.get("pending_since") or "—")
            with pending_cols[1]:
                st.caption("Continuous Suspension")
                st.write(f"{item.get('pending_days', 0)} days")
            st.caption("Suspension Reason")
            st.write(item.get("pending_reason") or "—")
    
        if item.get("notes"):
            st.caption("Additional Notes")
            st.write(item.get("notes"))
    
        st.caption("Read-only summary. Use the relevant Planning workspace to perform operational actions.")
    return {"render_planning_home_details": _render_planning_home_details}
