"""Shared table formatting, filtering, and record-browser helpers."""

def create_table_helpers(*, st, pd, _show_blank, fmt_prio, _h, rerun_current_page):
    """Build table helpers while keeping their existing call signatures."""
    _FSEQ = {}
    MAX_ROWS = 300
    MIN_ROWS_FILTER = 8
    DATE_KEYS = ("doc_date", "work_date", "from_date")

    def style_priority_df(df):
        """Apply the approved priority row tint and strong Priority-cell palette."""
        if "Priority" not in df.columns:
            return df
        palette = {
            "Emergency": ("#FFD6D6", "#FF4C4C", "#FFFFFF"),
            "Urgent": ("#FFF7B8", "#FFFF4C", "#493800"),
            "Shutdown": ("#FFE2B5", "#FDBA55", "#56300B"),
            "Normal": ("#FFFFFF", "#FFFFFF", "#354A39"),
        }
    
        def _priority_row(row):
            value = str(row.get("Priority", "")).strip()
            row_color, cell_color, cell_text = palette.get(
                value, ("#FFFFFF", "#FFFFFF", "#354A39"))
            styles = [f"background-color:{row_color};color:#26352A;"] * len(row)
            if "Priority" in row.index:
                styles[list(row.index).index("Priority")] = (
                    f"background-color:{cell_color};color:{cell_text};"
                    "font-weight:800;text-align:center;border:1px solid #D7E2CF;")
            return styles
    
        return df.style.apply(_priority_row, axis=1)
    
    
    def add_priority_column(rows, rename):
        """Expose stored priority on operational tables whenever the source rows contain it."""
        if not rows:
            return rows, rename
        rename = dict(rename or {})
        if "priority" in rows[0] and "priority" not in rename:
            rename["priority"] = "Priority"
        if "priority" in rename:
            rows = [dict(row, priority=fmt_prio(row.get("priority"))) for row in rows]
        return rows, rename

    _FSEQ = {}                    # عدّاد يضمن مفتاحاً ثابتاً وفريداً لشريط كل جدول
    MAX_ROWS = 300                # أقصى عدد صفوف يُرسل للمتصفح (البحث يعمل على كل السجلات)
    MIN_ROWS_FILTER = 8           # الجداول الفرعية الأصغر من هذا لا تحتاج شريط بحث
    DATE_KEYS = ("doc_date", "work_date", "from_date")
    
    
    def _fkey(rename):
        import hashlib
        sig = "|".join(map(str, (rename or {}).values())) or "x"
        h = hashlib.md5(sig.encode("utf-8")).hexdigest()[:8]
        _FSEQ[h] = _FSEQ.get(h, 0) + 1
        return f"flt_{h}_{_FSEQ[h]}"
    
    
    def _cap(rows, base):
        """Send at most MAX_ROWS rows to the browser unless the user asks for all."""
        if len(rows) <= MAX_ROWS:
            return rows
        if st.toggle(f"Show all {len(rows)} rows (slower)", key=base + "_all"):
            return rows
        st.caption(f"Showing the first {MAX_ROWS} of {len(rows)} — use search / date range to find older records.")
        return rows[:MAX_ROWS]
    
    
    def filter_bar(rows, rename, always=True):
        """Filter bar above the table: text search across all columns and a date range when a date column exists.
        Return only matching rows."""
        if not rows or (not always and len(rows) < MIN_ROWS_FILTER):
            return rows
        base = _fkey(rename)
        dkey = next((c for c in (rename or {}) if c in DATE_KEYS), None)
        cols = st.columns([5, 3] if dkey else [1])
        q = cols[0].text_input("🔍 Search", key=base + "_q", placeholder="Enter part of a number, description, or equipment name...")
        rng = ()
        if dkey:
            rng = cols[1].date_input("📅 Date range (from – to)", value=(), key=base + "_d")
        terms = (q or "").lower().split()
        start = rng[0].isoformat() if len(rng) >= 1 else None
        end = rng[1].isoformat() if len(rng) == 2 else None
        keys = list(rename) if rename else list(rows[0])
        out = []
        for r in rows:
            if terms:
                text = " ".join(str(r.get(k) if r.get(k) is not None else "") for k in keys).lower()
                if not all(t in text for t in terms):
                    continue
            if dkey and (start or end):
                v = str(r.get(dkey) or "")[:10]
                if not v or (start and v < start) or (end and v > end):
                    continue
            out.append(r)
        if terms or start or end:
            st.caption(f"Showing {len(out)} of {len(rows)}")
            if not out:
                st.info("No results match the selected filters.")
        return _cap(out, base)
    
    
    def show_df(rows, rename=None, height=None, filter_rows=True, auto_fit=False):
        if not rows:
            st.info("No data available.")
            return
        rows, rename = add_priority_column(rows, rename)
        rows = filter_bar(rows, rename, always=False) if filter_rows else list(rows)
        if not rows:
            return
        df = pd.DataFrame(rows)
        if rename:
            df = df[[c for c in rename if c in df.columns]].rename(columns=rename)
        df = _show_blank(df)
        column_config = {}
        if auto_fit:
            # Auto-fit only explicitly selected compact columns. Long narrative
            # fields keep a predictable width and never expand the whole table.
            fit_columns = (
                set(auto_fit) if isinstance(auto_fit, (list, tuple, set))
                else set(df.columns)
            )
            for column in df.columns:
                if column in fit_columns:
                    values = [str(value) for value in df[column].dropna().tolist()]
                    longest = max([len(str(column))] + [len(value) for value in values])
                    width = max(90, min(240, longest * 7 + 28))
                    column_config[column] = st.column_config.Column(width=width)
                elif column in ("Description", "Notes"):
                    column_config[column] = st.column_config.Column(width="large")

        st.dataframe(
            style_priority_df(df), hide_index=True, width="stretch",
            height=height or _h(len(df)), column_config=column_config,
        )
    
    
    def table_pick(rows, rename, key, height=None, progress=None):
        """Table where a row is selected by clicking; returns the selected row or None."""
        if not rows:
            st.info("No data available.")
            return None
        rows, rename = add_priority_column(rows, rename)
        rows = filter_bar(rows, rename)
        if not rows:
            return None
        key = f"{key}_{len(rows)}"            # يتصفّر التحديد عند تغيّر نتيجة الفلتر
        df = pd.DataFrame(rows)
        df = _show_blank(df[[c for c in rename if c in df.columns]].rename(columns=rename))
        cfg = {}
        if progress and progress in df.columns:
            cfg[progress] = st.column_config.ProgressColumn(min_value=0, max_value=100,
                                                            format="%d%%")
        ev = st.dataframe(style_priority_df(df), hide_index=True, width="stretch", height=height or _h(len(df)),
                          on_select="rerun", selection_mode="single-row", key=key,
                          column_config=cfg)
        idx = ev.selection.rows
        return rows[idx[0]] if idx and idx[0] < len(rows) else None
    
    
    RECORD_BROWSER_PANEL_HEIGHT = 900
    RECORD_BROWSER_TABLE_HEIGHT = 800
    
    
    def record_browser(rows, rename, key, title="Records", height=None, progress=None, filter_rows=True, details_expanded=False, panel_height=None, table_height=None):
        """Render a paired list/details view with page-specific height and aligned panels."""
        if not rows:
            st.info("No data available.")
            return None, None
    
        # Keep the table and details frame aligned. Page-specific values can increase
        # the available space, while the table retains room for its title and caption.
        panel_height = int(panel_height or RECORD_BROWSER_PANEL_HEIGHT)
        table_height = int(table_height or RECORD_BROWSER_TABLE_HEIGHT)
        table_height = max(300, min(table_height, panel_height - 100))
    
        rows, rename = add_priority_column(rows, rename)
        filtered = filter_bar(rows, rename) if filter_rows else list(rows)
        if not filtered:
            return None, None
    
        import hashlib
        identity_key = next((k for k in ("doc_no", "group_no", "tag_no", "code", "id")
                             if k in filtered[0]), None)
        identity = [str(r.get(identity_key, "")) for r in filtered] if identity_key else [repr(r) for r in filtered]
        signature = hashlib.md5("|".join(identity).encode("utf-8")).hexdigest()[:10]
        table_key = f"rb_{key}_{signature}"
        hide_key = f"_rb_hide_{key}"
        if st.session_state.pop(hide_key, False):
            st.session_state.pop(table_key, None)
    
        state = st.session_state.get(table_key, {})
        try:
            indexes = list(state["selection"]["rows"])
        except (KeyError, TypeError, AttributeError):
            try:
                indexes = list(state.selection.rows)
            except (AttributeError, TypeError):
                indexes = []
        selected = filtered[indexes[0]] if indexes and indexes[0] < len(filtered) else None
    
        def render_table():
            df = pd.DataFrame(filtered)
            cols = [c for c in rename if c in df.columns]
            df = _show_blank(df[cols].rename(columns=rename))
            cfg = {}
            if progress and progress in df.columns:
                cfg[progress] = st.column_config.ProgressColumn(min_value=0, max_value=100,
                                                                format="%d%%")
            st.dataframe(style_priority_df(df), hide_index=True, width="stretch", height=table_height,
                         on_select="rerun", selection_mode="single-row", key=table_key,
                         column_config=cfg)
    
        if selected is None:
            with st.container(border=True, height=panel_height):
                st.markdown(f"### {title}")
                st.caption(f"{len(filtered)} records — Select a row to view its details and available actions.")
                render_table()
            return None, None
    
        left, right = st.columns([1, 1], gap="medium")
        with left:
            with st.container(border=True, height=panel_height or RECORD_BROWSER_PANEL_HEIGHT):
                st.markdown(f"### {title}")
                st.caption(f"{len(filtered)} records — Select another row to change the details.")
                render_table()
        detail_panel = right.container(border=True, height=panel_height)
        with detail_panel:
            head, close = st.columns([5, 2])
            head.markdown("### Selected Record")
            if close.button("↩ Hide Details", key=f"{key}_hide_details", use_container_width=True):
                st.session_state[hide_key] = True
                rerun_current_page()
        return selected, detail_panel
    
    
    def hint(txt="Select a row to view its details and available actions."):
        st.caption("👈 " + txt)
    
    

    return {
        "style_priority_df": style_priority_df,
        "add_priority_column": add_priority_column,
        "filter_bar": filter_bar,
        "show_df": show_df,
        "table_pick": table_pick,
        "record_browser": record_browser,
        "hint": hint,
    }
