"""Composition point for shared page helpers used across LERCO CMMS."""

from ui.pages.common_helpers import create_common_helpers
from ui.pages.runtime_helpers import create_runtime_helpers
from ui.pages.table_helpers import create_table_helpers
from ui.pages.equipment_helpers import create_equipment_helpers
from ui.pages.activity_timeline_helpers import create_activity_timeline_helpers


def create_shared_page_helpers(*, st, pd, db, dept_user, role, maintenance_departments):
    """Build the existing shared helper groups with explicit application dependencies."""
    common = create_common_helpers(st=st, pd=pd, db=db)

    runtime = create_runtime_helpers(
        st=st,
        pd=pd,
        with_equip=common["with_equip"],
        fmt_cat=common["fmt_cat"],
        fmt_prio=common["fmt_prio"],
    )

    table = create_table_helpers(
        st=st,
        pd=pd,
        _show_blank=runtime["show_blank"],
        fmt_prio=common["fmt_prio"],
        _h=common["table_height"],
        rerun_current_page=common["rerun_current_page"],
    )

    equipment = create_equipment_helpers(
        st=st,
        db=db,
        dept_user=dept_user,
        role=role,
    )

    activity_timeline = create_activity_timeline_helpers(st=st, db=db)

    return {
        "common": common,
        "runtime": runtime,
        "table": table,
        "equipment": equipment,
        "activity_timeline": activity_timeline,
    }
