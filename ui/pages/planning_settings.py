"""Planning configuration page."""


def render_planning_settings(*, st, db, role, done):
    st.subheader("Planning Settings")
    st.caption("Includes Planning-controlled workflow thresholds, reporting targets, and Job Card automatic closure. Plant-wide labor settings are available in Admin Control Panel.")
    with st.form("planning_settings_form", border=False):
        cur = {x["key"]: x for x in db.settings_all()}
        vals = {
            k: st.text_input(x["label"], value=str(x["value"]), key=f"planning_set_{k}")
            for k, x in cur.items()
        }
        if st.form_submit_button("Save Settings", type="primary"):
            errs, n = [], 0
            for k, v in vals.items():
                if v.strip() != str(cur[k]["value"]):
                    try:
                        db.set_setting(k, v, role)
                        n += 1
                    except ValueError as e:
                        errs.append(f"{cur[k]['label']}: {e}")
            for error in errs:
                st.error(error)
            if n and not errs:
                done(f"{n} setting(s) saved")
