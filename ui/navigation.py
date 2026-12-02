"""Shared top navigation renderer for LERCO CMMS."""

NAV_NAMES = {
    "home": "Home", "review": "WR Review", "sr": "Service Requests",
    "track": "Work Tracking", "groups": "Work Groups",
    "pm": "Maintenance Plans", "tir": "Technical Inspection",
    "my": "My Requests", "dash": "Reports",
    "daily": "Daily Report", "monthly": "Monthly Report",
    "settings": "Settings",
}
NAV_ICONS = {
    "home": ":material/home:",
    "review": ":material/assignment:",
    "sr": ":material/build:",
    "track": ":material/analytics:",
    "groups": ":material/groups:",
    "pm": ":material/calendar_month:",
    "tir": ":material/search:",
    "my": ":material/inbox:",
    "dash": ":material/monitoring:",
    "daily": ":material/description:",
    "monthly": ":material/calendar_view_month:",
    "settings": ":material/settings:",
}
NAV_WEIGHTS = {
    "home": .72, "review": .92, "sr": 1.08, "track": 1.00,
    "groups": .92, "pm": 1.12, "tir": 1.18,
}


def render_navigation(st, role, menu, badges=None):
    """Render one-line department navigation and return the selected menu key.

    Menu entries retain the existing (key, label, callable) contract. Navigation
    does not decide access rights; the app supplies only pages authorized for role.
    """
    badges = badges or {}
    labels = {
        key: (f"{label} ({badges[key]})" if badges.get(key) and key != "sr" else label)
        for key, label, _page in menu
    }
    keys = [key for key, _label, _page in menu]
    if not keys:
        return None

    menu_key = f"menu_{role}"
    if st.session_state.get("_return_menu_role") == role:
        return_to = st.session_state.pop("_return_menu", None)
        st.session_state.pop("_return_menu_role", None)
        if return_to in keys:
            st.session_state[menu_key] = return_to
    if menu_key not in st.session_state:
        st.session_state[menu_key] = keys[0]

    st.markdown(
        '<div class="lerco-nav-caption">WORKSPACE NAVIGATION</div>',
        unsafe_allow_html=True,
    )
    with st.container(key="lerco_navigation", border=True):
        # Keep all authorized destinations visible as direct buttons, matching
        # the approved Canva navigation bar rather than hiding pages in popovers.
        weights = [max(.8, NAV_WEIGHTS.get(key, 1.0)) for key in keys]
        nav_columns = st.columns(weights, gap="small")
        for index, key in enumerate(keys):
            with nav_columns[index]:
                label = labels.get(key, NAV_NAMES.get(key, key))
                active = st.session_state.get(menu_key) == key
                if st.button(
                    label,
                    key=f"nav_{role}_{key}",
                    type="primary" if active else "secondary",
                    icon=NAV_ICONS.get(key),
                    use_container_width=True,
                    help=label,
                ):
                    st.session_state[menu_key] = key
                    st.rerun()

    return st.session_state.get(menu_key, keys[0])
