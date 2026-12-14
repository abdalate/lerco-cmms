"""Shared formatting, display, and page-action helpers for department pages."""


def create_common_helpers(*, st, pd, db):
    """Build shared helpers while keeping their existing app-level interfaces."""

    def fmt_status(code):
        return db.STATUS.get(code, code)

    def fmt_cat(code):
        return db.CATEGORY.get(code, code) if code else "Unclassified"

    def fmt_prio(code):
        return db.PRIORITY.get(code, code)

    def ltr(value):
        """Return a value without RTL isolation; the interface is left-to-right."""
        return str(value)

    def priority_badge(value):
        """Return a compact label using the approved priority palette."""
        priority = str(fmt_prio(value) or "—")
        palette = {
            "Emergency": ("#FF4C4C", "#FFFFFF"),
            "Urgent": ("#FFFF4C", "#493800"),
            "Shutdown": ("#FDBA55", "#56300B"),
            "Normal": ("#FFFFFF", "#354A39"),
        }
        if priority not in palette:
            return priority
        background, foreground = palette[priority]
        return (f'<span style="display:inline-block;padding:3px 10px;border-radius:7px;'
                f'background:{background};color:{foreground};font-weight:800;'
                f'border:1px solid #D7E2CF;">{priority}</span>')

    def ex_label(code, short=False):
        if not code:
            return "Not specified"
        return db.dept_en(code) if short else db.dept_label(code)

    def table_height(row_count, maximum=330):
        """Set table height based on row count, with a maximum to avoid page scrollbars."""
        return int(min(42 + 35 * max(row_count, 1), maximum))

    def with_equip(rows):
        """Add a display column for equipment: Tag No. or name with location."""
        for row in rows:
            row["equip"] = db.equipment_label(
                row.get("tag_no"), row.get("equipment_name"), row.get("location")
            )
        return rows

    def rerun_current_page():
        """Rerun after an action without resetting the selected department page."""
        role = st.session_state.get("role", "PLN")
        menu_key = f"menu_{role}"
        st.session_state["_return_menu_role"] = role
        st.session_state["_return_menu"] = st.session_state.get(menu_key)
        st.rerun()

    def done(message):
        """Close the dialog and display a brief notification after rerunning."""
        st.session_state["_flash"] = message
        rerun_current_page()

    def phone_is_valid(value):
        """Phone/contact field accepts digits only; an empty optional value is valid."""
        value = (value or "").strip()
        return not value or value.isdigit()

    return {
        "fmt_status": fmt_status,
        "fmt_cat": fmt_cat,
        "fmt_prio": fmt_prio,
        "ltr": ltr,
        "priority_badge": priority_badge,
        "ex_label": ex_label,
        "table_height": table_height,
        "with_equip": with_equip,
        "rerun_current_page": rerun_current_page,
        "done": done,
        "phone_is_valid": phone_is_valid,
    }
