"""Shared navigation component for LERCO CMMS."""
import re
from math import ceil

NAV_ICONS = {
    "home": "house", "my": "inbox", "dash": "dashboard",
    "pm": "calendar_month", "monthly": "calendar_view_month",
    "review": "fact_check", "sr": "handyman", "track": "monitoring",
    "groups": "groups", "tir": "biotech", "other": "add_circle_outline",
    "daily": "today", "settings": "settings",
}


def _balanced_rows(items, max_per_row=6):
    """Split destinations into balanced rows without leaving a single orphan."""
    total = len(items)
    if total <= max_per_row:
        return [items]
    row_count = ceil(total / max_per_row)
    per_row = ceil(total / row_count)
    return [items[index:index + per_row] for index in range(0, total, per_row)]


def render_navigation(st, role, menu, badges=None):
    """Render authorized destinations in a balanced workspace grid, without counts."""
    keys = [key for key, _label, _page in menu]
    if not keys:
        return None

    menu_key = f"menu_{role}"
    if st.session_state.get("_return_menu_role") == role:
        return_to = st.session_state.pop("_return_menu", None)
        st.session_state.pop("_return_menu_role", None)
        if return_to in keys:
            st.session_state[menu_key] = return_to
    if st.session_state.get(menu_key) not in keys:
        st.session_state[menu_key] = keys[0]

    st.markdown('<div class="lerco-nav-caption">WORKSPACE</div>', unsafe_allow_html=True)
    with st.container(key="lerco_navigation"):
        for row_items in _balanced_rows(menu, max_per_row=6):
            columns = st.columns(len(row_items), gap="small")
            for column, (key, label, _page) in zip(columns, row_items):
                display_label = re.sub(r"^[^\w]+", "", label).strip()
                active = st.session_state.get(menu_key) == key
                with column:
                    if st.button(
                        display_label, key=f"nav_{role}_{key}",
                        type="primary" if active else "secondary",
                        icon=f":material/{NAV_ICONS.get(key, 'apps')}:",
                        use_container_width=True, help=display_label,
                    ):
                        st.session_state[menu_key] = key
                        st.rerun()
    return st.session_state.get(menu_key, keys[0])
