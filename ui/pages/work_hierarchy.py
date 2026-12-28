"""Shared hierarchical row builder for work group and planning reports."""


def create_work_hierarchy_helpers(*, db, fmt_status):
    """Build shared work hierarchy callbacks from application services."""

    def _wr_label(w):
        """Show requester acceptance as a distinct parent state after execution documents complete."""
        if w["wr_status"] in ("NEW", "STUDY", "REJECTED", "RETURNED", "CANCELLED", "CLOSED"):
            if w["wr_status"] == "RETURNED":
                return "Returned — awaiting requester correction"
            return db.WR_STATUS.get(w["wr_status"], w["wr_status"])
        children = w.get("children") or []
        if any(
            child.get("kind") == "WO"
            and child.get("status_label") == "Needs Planning Review"
            for child in children
        ):
            return "Needs Planning Review"
        if children and all(child.get("status") == "C" for child in children) and any(
            child.get("kind") in ("WO", "SR")
            and not child.get("closed")
            for child in children
        ):
            return "Awaiting Acceptance"
        return fmt_status(w["status"])
    
    
    def hier_rows(works, hours=True):
        """Hierarchical table rows: Work Group ← Work Request(s) ← (Work Order / Service Request / Inspection Request)."""
        flat = []
    
        def row(pad, kind, key, desc, notes, equip, party, status, prog, mh, st_, en_):
            r = {"No.": pad + key, "Description": desc, "Equipment": equip or "",
                 "Department": party, "Status": status, "Progress %": prog,
                 "Started": st_ or "—", "End Date": en_ or "—"}
            if hours:
                r["Today's Hours"] = mh
            r["Notes"] = notes or ""
            flat.append(r)
    
        def wr_rows(w, wpad, cpad):
            party = db.dept_en(w["requesting_dept"]) + (
                f" → {db.dept_en(w['exec_dept'])}" if w["exec_dept"] else "")
            # Preserve the original WR notes and append cancellation audit details.
            notes = w.get("notes") or ""
            if w.get("wr_status") == "CANCELLED":
                cancelled_date = w.get("cancelled_date")
                if cancelled_date:
                    try:
                        from datetime import datetime
                        cancelled_date = datetime.strptime(
                            str(cancelled_date)[:10], "%Y-%m-%d"
                        ).strftime("%d-%b-%Y")
                    except ValueError:
                        cancelled_date = str(cancelled_date)
                    notes = (notes + "\\n" if notes else "") + f"Cancelled on: {cancelled_date}"
                if w.get("reject_reason"):
                    notes = (notes + "\\n" if notes else "") + (
                        f"Cancellation reason: {w['reject_reason']}"
                    )
            # Hours are displayed only on the execution document rows below.
            # WR hours are a roll-up of its children and would duplicate those values.
            row(wpad, "WR", w["key"], w["title"], notes, w["equip"], party, _wr_label(w),
                w["progress"], None, w["start_date"], w["end_date"])
            for c in w["children"]:
                row(cpad, c["kind"], c["doc_no"], c["description"], c.get("notes"), "", c["party"],
                    (c.get("status_label") or fmt_status(c["status"]))
                    if c["kind"] == "WO" else fmt_status(c["status"]),
                    c["progress"], c["mh_today"],
                    c["start_date"], c["end_date"])
    
        for w in works:
            if w["kind"] == "WG":
                row("", "WG", w["key"], w["title"], w.get("notes") or w.get("remarks"), w["equip"],
                    db.dept_en(w["requesting_dept"]) if w["requesting_dept"] else "",
                    fmt_status(w["status"]), w["progress"], None,
                    w["start_date"], w["end_date"])
                for x in w["wrs"]:
                    wr_rows(x, "   └ ", "        └ ")
            else:
                wr_rows(w, "", "   └ ")
        return flat

    return hier_rows
