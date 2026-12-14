"""Department workspace page selection and shared shell rendering."""

from ui.navigation import render_navigation
from ui.pages.menu_helpers import build_department_menu


def render_department_workspace(*, st, role, production_departments, pages, badges):
    """Build the role-specific menu, render the selected page, and show the shared footer."""
    menu = build_department_menu(
        role=role,
        production_departments=production_departments,
        pages=pages,
    )
    choice = render_navigation(st, role, menu, badges)

    message = st.session_state.pop("_flash", None)
    if message:
        st.toast(message, icon="✅")

    page_by_key = {key: page for key, _label, page in menu}
    page_by_key[choice]()

    # Shared footer rendered after the active page on every department screen.
    st.markdown(
        '<div class="lerco-dashboard-footer"><div class="lerco-footer-meta">'
        '<span>LIBYAN EMIRATI REFINING COMPANY</span>'
        '<span class="lerco-footer-credit">Designed &amp; Developed by ABDALATE ELZWEY</span>'
        '</div></div>',
        unsafe_allow_html=True,
    )
