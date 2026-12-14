"""Read-only navigation badge counts for department menus."""


def build_navigation_badges(*, db, role, production_departments):
    """Return the pending-item counts displayed beside navigation entries."""
    if role in production_departments:
        return {"my": db.awaiting_count(role)}
    if role == "PLN":
        return {
            "review": db.query(
                "SELECT COUNT(*) n FROM work_requests WHERE requesting_dept!='OTH' AND status='NEW'"
            )[0]["n"],
            "other": db.query(
                "SELECT COUNT(*) n FROM work_requests WHERE requesting_dept='OTH' AND status='NEW'"
            )[0]["n"],
            "sr": db.query("SELECT COUNT(*) n FROM service_requests WHERE status!='C'")[0]["n"],
            "tir": db.tir_badge("PLN"),
        }
    if role == "INSP":
        return {"tir": db.tir_badge("INSP")}
    return {"home": db.new_wo_count(role), "my": db.awaiting_count(role)}
