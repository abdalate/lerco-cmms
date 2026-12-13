"""Shared equipment master-data selection and registration helpers."""


def create_equipment_helpers(*, st, db, dept_user, role):
    """Build equipment inputs using the active department identity."""

    def _master_select(category, label, current, key):
        """Choose an existing shared value or type a new one without leaving the form."""
        rows = db.list_master_data(category)
        values = [r["value"] for r in rows]
        current = (current or "").strip()
        if current and current not in values:
            values.append(current)
        c1, c2 = st.columns([3, 2])
        selected = c1.selectbox(
            label, [""] + sorted(values, key=str.casefold),
            index=(sorted([""] + values, key=str.casefold).index(current)
                   if current in values else 0),
            key=f"{key}_select", placeholder="Search or select…")
        typed = c2.text_input(f"Add new {label}", key=f"{key}_new",
                              placeholder="Type a new value…").strip()
        if typed and selected and typed.casefold() != selected.casefold():
            st.warning(f"New value will be used: {typed}")
        return typed or selected

    def equip_inputs(base, key="equipment"):
        """Equipment identification from shared searchable catalogs with in-form entry."""
        c1, c2 = st.columns([3, 2])
        tag_values = [r["value"] for r in db.list_master_data("TAG")]
        current_tag = (base.get("tag_no") or "").strip()
        if current_tag and current_tag not in tag_values:
            tag_values.append(current_tag)
        tag_selected = c1.selectbox(
            "Equipment Tag No. (if available)",
            [""] + sorted(tag_values, key=str.casefold),
            index=(sorted([""] + tag_values, key=str.casefold).index(current_tag)
                   if current_tag in tag_values else 0),
            key=f"{key}_tag", placeholder="Search or select Tag No.")
        tag_typed = c2.text_input("Add new Tag No.", key=f"{key}_tag_new",
                                  placeholder="Type a new Tag No.…").strip()
        tag = tag_typed or tag_selected
        name = _master_select("EQUIPMENT_NAME", "Equipment Name",
                              base.get("name") or base.get("equipment_name"),
                              f"{key}_name")
        loc = _master_select("LOCATION", "Location / Zone", base.get("location"),
                             f"{key}_location")
        return tag or "", name or "", loc or ""

    def _register_equipment_master_values(tag, name, location):
        """Publish newly entered equipment identifiers to the shared catalog."""
        actor = dept_user["username"]
        for category, value in (("TAG", tag), ("EQUIPMENT_NAME", name), ("LOCATION", location)):
            value = (value or "").strip()
            if not value:
                continue
            existing = [r for r in db.list_master_data(category, include_inactive=True)
                        if r["value"].casefold() == value.casefold()]
            if existing:
                if not existing[0]["active"]:
                    raise ValueError(f"{category} '{value}' is inactive; contact the administrator.")
                continue
            db.add_master_data(category, value, actor, role)

    return {
        "master_select": _master_select,
        "equipment_inputs": equip_inputs,
        "register_equipment_master_values": _register_equipment_master_values,
    }
