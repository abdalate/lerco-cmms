"""Reusable KPI cards matching the LERCO Planning home visual standard."""

_ICONS = {
    "request": '<path d="M7 3.8h8l3 3V20H7z"/><path d="M15 3.8v3.5h3"/><path d="M10 11h5M10 14.5h5M10 18h3"/>',
    "clock": '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3.5 2"/>',
    "work": '<circle cx="12" cy="12" r="3"/><path d="M19 13.5a7 7 0 0 0 0-3l2-1.5-2-3.4-2.4 1a7 7 0 0 0-2.6-1.5L13.6 2h-3.2L10 5.1a7 7 0 0 0-2.6 1.5l-2.4-1L3 9l2 1.5a7 7 0 0 0 0 3L3 15l2 3.4 2.4-1a7 7 0 0 0 2.6 1.5l.4 3.1h3.2l.4-3.1a7 7 0 0 0 2.6-1.5l2.4 1 2-3.4z"/>',
    "check": '<circle cx="12" cy="12" r="9"/><path d="m7.5 12.2 3 3 6-6.3"/>',
    "people": '<path d="M16 20v-1.5a4 4 0 0 0-4-4H8a4 4 0 0 0-4 4V20"/><circle cx="10" cy="7" r="3"/><path d="M20 20v-1.5a4 4 0 0 0-3-3.87M16 4.2a3 3 0 0 1 0 5.6"/>',
    "alert": '<path d="m12 3 9 16H3z"/><path d="M12 9v4m0 3h.01"/>',
    "hours": '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',
    "equipment": '<path d="M4 20V8l8-5 8 5v12z"/><path d="M9 20v-6h6v6M8 9h.01M16 9h.01"/>',
}

def _icon_for(label):
    name = str(label).lower()
    if any(x in name for x in ("overdue", "awaiting", "pending", "shortage")):
        return "alert" if "overdue" in name or "shortage" in name else "clock"
    if any(x in name for x in ("hour", "capacity", "utilization")):
        return "hours"
    if any(x in name for x in ("technician", "supervisor", "contractor", "manpower")):
        return "people"
    if any(x in name for x in ("equipment", "tag")):
        return "equipment"
    if any(x in name for x in ("completed", "issued", "submitted", "reports sent")):
        return "check"
    if any(x in name for x in ("work order", "job card", "work group", "service request")):
        return "work"
    if any(x in name for x in ("request", "report", "requirement", "rows")):
        return "request"
    return "clock"

def render_kpi_cards(st, cards, columns=None, top_margin=0):
    """Render evenly sized KPI cards; optional top spacing separates them from the section heading."""
    if not cards:
        return
    per_row = max(1, int(columns or 4))
    if top_margin:
        st.markdown(
            f'<div style="height:{max(0, int(top_margin))}px; width:100%;"></div>',
            unsafe_allow_html=True,
        )
    for start in range(0, len(cards), per_row):
        batch = cards[start:start + per_row]
        cols = st.columns(len(batch), gap="medium")
        for col, card in zip(cols, batch):
            label, value, note = card[:3]
            tone = card[3] if len(card) > 3 else ""
            icon_key = card[4] if len(card) > 4 else _icon_for(label)
            icon = _ICONS.get(icon_key, _ICONS["request"])
            safe_label = str(label).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
            safe_note = str(note).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
            if icon_key == "priority" and isinstance(value, dict):
                chips = (
                    ("E", value.get("Emergency", 0), "#FF4C4C", "#FFFFFF"),
                    ("U", value.get("Urgent", 0), "#FFFF4C", "#493800"),
                    ("S", value.get("Shutdown", 0), "#FDBA55", "#56300B"),
                    ("N", value.get("Normal", 0), "#E9ECE6", "#354A39"),
                )
                safe_value = "".join(
                    f'<span class="priority-chip" style="background:{bg};color:{fg};">{short} {count}</span>'
                    for short, count, bg, fg in chips
                )
                icon_markup = ""
                value_class = "planning-kpi-priority"
            else:
                safe_value = str(value).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
                icon_markup = (
                    f'<div class="planning-kpi-icon"><svg viewBox="0 0 24 24" fill="none" '
                    f'stroke="currentColor" stroke-width="1.9" stroke-linecap="round" '
                    f'stroke-linejoin="round">{icon}</svg></div>'
                )
                value_class = "planning-kpi-value"
            col.markdown(
                f'<div class="planning-kpi {tone}" style="max-width:none; min-width:0; margin:0;">'
                f'{icon_markup}'
                f'<div class="planning-kpi-content">'
                f'<div class="{value_class}">{safe_value}</div>'
                f'<div class="planning-kpi-label">{safe_label}</div>'
                f'<div class="planning-kpi-note">{safe_note}</div>'
                f'</div></div>', unsafe_allow_html=True)
