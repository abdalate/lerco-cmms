"""Shared runtime utilities used by the Streamlit application."""


def create_runtime_helpers(*, st, pd, with_equip, fmt_cat, fmt_prio):
    """Build lightweight runtime helpers while preserving their app interfaces."""

    def show_blank(df):
        """Replace empty values (None) with an em dash in displayed tables."""
        for column in df.columns:
            if not pd.api.types.is_numeric_dtype(df[column]):
                df[column] = (
                    df[column].astype(object)
                    .where(df[column].notna(), "—")
                    .replace("", "—")
                )
        return df

    def seg(label, options, key, fmt=str, default=None):
        """Direct selection using buttons instead of a dropdown."""
        selected_default = default if default in options else options[0]
        value = st.segmented_control(
            label, options, format_func=fmt, default=selected_default, key=key
        )
        return value or selected_default

    def number_value(value):
        return 0.0 if value is None or pd.isna(value) else float(value)

    def job_rows(jobs):
        rows = with_equip([dict(job) for job in jobs])
        for job in rows:
            job["category"] = fmt_cat(
                job["category"] if job.get("cat_set", 1) else None
            )
            job["priority"] = fmt_prio(job["priority"])
        return rows

    return {
        "show_blank": show_blank,
        "seg": seg,
        "number_value": number_value,
        "job_rows": job_rows,
    }
