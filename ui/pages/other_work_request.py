"""Planning page for external Work Request registration."""


def render_other_work_request(*, st, issue_work_request):
    """Planning issues a standard Work Request on behalf of an external requester."""
    st.subheader("Other — External Work Request")
    st.caption(
        "Use this page to register a maintenance request received from a department or entity outside the system. "
        "The request follows the standard Work Request review and conversion workflow."
    )
    if st.button("Issue Work Request", type="primary", key="issue_external_wr"):
        issue_work_request(external=True)
