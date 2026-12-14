"""Unified, procedure-aware table search, filtering, and sorting controls."""
PRIORITY_ORDER = {"Emergency": 0, "Urgent": 1, "Shutdown": 2, "Normal": 3, "—": 4, "": 5}
SORT_LABELS = {
    "date_desc": "Date (newest first)", "date_asc": "Date (oldest first)",
    "priority": "Priority (highest first)", "due_asc": "Due Date (earliest first)",
    "age_desc": "Age (oldest open first)", "progress_asc": "Progress % (lowest first)",
    "progress_desc": "Progress % (highest first)", "doc_asc": "Document No. (A–Z)", "type": "Type",
}


def _safe_float(value, default=-1.0):
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _doc_id(row):
    for key in ("doc_no", "reference", "group_no", "tag_no", "code", "id"):
        if row.get(key) is not None:
            return str(row[key])
    return ""


def _date_val(row, date_key):
    if date_key and row.get(date_key):
        return str(row[date_key])[:10]
    for key in ("doc_date", "date", "work_date", "from_date"):
        if row.get(key):
            return str(row[key])[:10]
    return ""


def default_sort_options(rows, date_key=None):
    if not rows:
        return ["doc_asc"]
    sample, options = rows[0], []
    if date_key or any(k in sample for k in ("doc_date", "date", "work_date", "from_date")):
        options.extend(["date_desc", "date_asc"])
    if "priority" in sample:
        options.append("priority")
    if "due_date" in sample:
        options.append("due_asc")
    if "age" in sample:
        options.append("age_desc")
    if "progress" in sample:
        options.extend(["progress_asc", "progress_desc"])
    if "type" in sample or "doc_type" in sample:
        options.append("type")
    options.append("doc_asc")
    return options


def sort_rows(rows, sort_key, date_key=None):
    result = list(rows)
    if sort_key == "date_desc":
        result.sort(key=lambda r: (_date_val(r, date_key), _doc_id(r)), reverse=True)
    elif sort_key == "date_asc":
        result.sort(key=lambda r: (_date_val(r, date_key), _doc_id(r)))
    elif sort_key == "priority":
        result.sort(key=lambda r: (PRIORITY_ORDER.get(str(r.get("priority") or "").strip(), 5),
                                   _date_val(r, date_key), _doc_id(r)))
    elif sort_key == "due_asc":
        result.sort(key=lambda r: (str(r.get("due_date") or "9999-99-99")[:10],
                                   PRIORITY_ORDER.get(str(r.get("priority") or "").strip(), 5), _doc_id(r)))
    elif sort_key == "age_desc":
        result.sort(key=lambda r: (_safe_float(r.get("age"), -1), _doc_id(r)), reverse=True)
    elif sort_key == "progress_asc":
        result.sort(key=lambda r: (_safe_float(r.get("progress"), 999), _doc_id(r)))
    elif sort_key == "progress_desc":
        result.sort(key=lambda r: (_safe_float(r.get("progress"), -1), _doc_id(r)), reverse=True)
    elif sort_key == "type":
        result.sort(key=lambda r: (str(r.get("type") or r.get("doc_type") or ""),
                                   _date_val(r, date_key), _doc_id(r)))
    else:
        result.sort(key=_doc_id)
    return result


def _filter_options(rows, spec):
    if "options" in spec:
        return list(spec["options"])
    field = spec["field"]
    values = sorted({str(r.get(field)).strip() for r in rows if r.get(field) not in (None, "", "—")})
    if field == "priority":
        values.sort(key=lambda value: PRIORITY_ORDER.get(value, 5))
    return values


def _date_bounds(value):
    """Convert Streamlit's tuple/list date range into comparable ISO strings."""
    if not isinstance(value, (tuple, list)):
        return None, None
    start = value[0].isoformat() if len(value) >= 1 and hasattr(value[0], "isoformat") else None
    end = value[1].isoformat() if len(value) >= 2 and hasattr(value[1], "isoformat") else None
    return start, end


def _reset_state(st, prefix):
    for key in list(st.session_state.keys()):
        if str(key).startswith(prefix):
            del st.session_state[key]


def apply_table_controls(
    st, rows, rename, *, key, filters=None, sort_options=None, default_sort=None,
    date_key=None, search_placeholder="Search number, equipment, description...", show_sort=True,
):
    """Render Search, Sort, inline and secondary filters, date range, and reset controls."""
    if not rows:
        return []

    prefix = f"tblctl_{key}_"
    reset_flag = f"_reset_{prefix}"
    if st.session_state.pop(reset_flag, False):
        _reset_state(st, prefix)
        # A reset must also discard any selected-row state from this table.
        table_prefix = f"rb_{key}_"
        for state_key in list(st.session_state.keys()):
            if str(state_key).startswith(table_prefix):
                del st.session_state[state_key]

    if date_key is None:
        date_key = next((k for k in ("doc_date", "date", "work_date", "from_date")
                         if (rename and k in rename) or k in rows[0]), None)

    filters = list(filters or [])
    inline_filters = [f for f in filters if f.get("inline")]
    popover_filters = [f for f in filters if not f.get("inline")]
    has_popover = bool(popover_filters or date_key)
    sort_opts = list(sort_options or default_sort_options(rows, date_key))
    sort_index = sort_opts.index(default_sort) if default_sort in sort_opts else 0

    # Keep the last selected secondary filters active even while the popover is closed.
    values = {
        spec["key"]: st.session_state.get(
            f"{prefix}f_{spec['key']}", False if spec.get("type") == "bool" else spec.get("default", "All")
        )
        for spec in filters
    }
    date_key_state = f"{prefix}date"
    date_range = st.session_state.get(date_key_state, ())
    active_secondary = sum(
        1 for spec in popover_filters
        if (values.get(spec["key"]) if spec.get("type") == "bool"
            else values.get(spec["key"]) and values.get(spec["key"]) != "All")
    ) + (1 if date_range else 0)

    widths = [spec.get("width", 1.15) for spec in inline_filters] + [3.0]
    if show_sort and sort_opts:
        widths.append(1.45)
    if has_popover:
        widths.append(0.95)
    cols = st.columns(widths, gap="small", vertical_alignment="bottom")
    index = 0

    for spec in inline_filters:
        option_list = ["All"] + _filter_options(rows, spec)
        default_value = spec.get("default", "All")
        default_index = option_list.index(default_value) if default_value in option_list else 0
        values[spec["key"]] = cols[index].selectbox(
            spec["label"], option_list, index=default_index,
            key=f"{prefix}f_{spec['key']}", format_func=spec.get("format_func", str),
        )
        index += 1

    search_text = cols[index].text_input("Search", key=f"{prefix}q", placeholder=search_placeholder)
    index += 1
    sort_choice = sort_opts[sort_index] if sort_opts else "doc_asc"
    if show_sort and sort_opts:
        sort_choice = cols[index].selectbox(
            "Sort by", sort_opts, index=sort_index,
            format_func=lambda value: SORT_LABELS.get(value, value), key=f"{prefix}sort",
        )
        index += 1

    if has_popover:
        label = f"Filters ({active_secondary})" if active_secondary else "Filters"
        with cols[index].popover(label, icon=":material/tune:", width="stretch"):
            for spec in popover_filters:
                widget_key = f"{prefix}f_{spec['key']}"
                if spec.get("type") == "bool":
                    values[spec["key"]] = st.checkbox(spec["label"], key=widget_key)
                else:
                    values[spec["key"]] = st.selectbox(
                        spec["label"], ["All"] + _filter_options(rows, spec), key=widget_key,
                        format_func=spec.get("format_func", str),
                    )
            if date_key:
                date_range = st.date_input("Date range (from – to)", value=(), key=date_key_state)
            if st.button("Reset filters", key=f"{prefix}reset_pop", width="stretch"):
                st.session_state[reset_flag] = True
                st.rerun()

    # Re-read widget state so closed-popover selections are never discarded.
    for spec in filters:
        values[spec["key"]] = st.session_state.get(f"{prefix}f_{spec['key']}", values.get(spec["key"]))
    date_range = st.session_state.get(date_key_state, date_range)
    start, end = _date_bounds(date_range)

    terms = (search_text or "").strip().lower().split()
    search_keys = list(dict.fromkeys(
        (list(rename) if rename else list(rows[0]))
        + [k for k in ("doc_no", "reference", "tag_no", "wr_no", "job_no") if k in rows[0]]
    ))

    filtered = []
    for row in rows:
        if terms:
            haystack = " ".join(str(row.get(k) if row.get(k) is not None else "") for k in search_keys).lower()
            if not all(term in haystack for term in terms):
                continue
        if date_key and (start or end):
            current_date = str(row.get(date_key) or "")[:10]
            if not current_date or (start and current_date < start) or (end and current_date > end):
                continue
        matched = True
        for spec in filters:
            value = values.get(spec["key"])
            if spec.get("type") == "bool":
                if value and not spec["predicate"](row):
                    matched = False
                    break
            elif value and value != "All":
                if "predicate" in spec:
                    if not spec["predicate"](row, value):
                        matched = False
                        break
                elif str(row.get(spec["field"]) or "").strip() != str(value):
                    matched = False
                    break
        if matched:
            filtered.append(row)

    if show_sort and sort_opts:
        filtered = sort_rows(filtered, sort_choice, date_key=date_key)

    active = bool(terms or start or end or any(
        value is True if spec.get("type") == "bool" else value and value != "All"
        for spec in filters for value in [values.get(spec["key"])]
    ))
    if active:
        info_col, reset_col = st.columns([6, 1], vertical_alignment="center")
        info_col.caption(f"Showing {len(filtered)} of {len(rows)} matching records.")
        if reset_col.button("↺ Reset", key=f"{prefix}reset_bar", width="stretch"):
            st.session_state[reset_flag] = True
            st.rerun()
        if not filtered:
            st.info("No records match the selected filters.")
    return filtered
