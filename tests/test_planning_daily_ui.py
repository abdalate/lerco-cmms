"""Presentation-level date guard for Planning Daily report."""

from datetime import date
from ui.pages.planning_daily_report import _limit_report_dates


def test_planning_daily_report_never_displays_dates_after_selected_day():
    works = [{
        "doc_date": "2026-03-01",
        "start_date": "2026-03-02",
        "end_date": "2026-03-15",
        "wrs": [{
            "doc_date": "2026-03-03",
            "children": [{
                "doc_date": "2026-03-04",
                "start_date": "2026-03-05",
                "end_date": "2026-03-20",
                "submitted_at": "2026-03-21 09:00:00",
            }],
        }],
    }]

    result = _limit_report_dates(works, date(2026, 3, 10).isoformat())

    assert result[0]["doc_date"] == "2026-03-01"
    assert result[0]["start_date"] == "2026-03-02"
    assert result[0]["end_date"] is None
    assert result[0]["wrs"][0]["doc_date"] == "2026-03-03"
    assert result[0]["wrs"][0]["children"][0]["end_date"] is None
    assert result[0]["wrs"][0]["children"][0]["submitted_at"] is None


def _sample_group_with_one_work_order():
    child = {
        "kind": "WO",
        "doc_no": "WO-001",
        "description": "Repair pump",
        "party": "Mechanical",
        "status": "In Progress",
        "progress": 50,
        "start_date": "2026-12-15",
        "end_date": None,
        "mh_today": 8,
        "remarks": "",
    }
    request = {
        "kind": "WR",
        "key": "WR-001",
        "title": "Pump repair request",
        "notes": "",
        "equip": "P-001",
        "requesting_dept": "REF",
        "exec_dept": "M",
        "wr_status": "CONVERTED",
        "status": "O",
        "reject_reason": None,
        "progress": 50,
        "start_date": "2026-12-15",
        "end_date": None,
        "mh_today": 8,
        "children": [child],
    }
    group = {
        "kind": "WG",
        "key": "WG-001",
        "title": "Pump maintenance",
        "notes": "",
        "remarks": "",
        "equip": "P-001",
        "requesting_dept": "REF",
        "status": "O",
        "progress": 50,
        "start_date": "2026-12-15",
        "end_date": None,
        "mh_today": 8,
        "wr_list": ["WR-001"],
        "wrs": [request],
        "children": [],
    }
    return group


def test_planning_hierarchy_shows_hours_only_on_execution_documents():
    from types import SimpleNamespace
    from ui.pages.work_hierarchy import create_work_hierarchy_helpers

    fake_db = SimpleNamespace(
        WR_STATUS={"CONVERTED": "Converted"},
        dept_en=lambda code: {"REF": "Refining", "M": "Mechanical"}.get(code, code),
    )
    rows = create_work_hierarchy_helpers(
        db=fake_db, fmt_status=lambda status: status
    )([_sample_group_with_one_work_order()])

    hours = [row["Today's Hours"] for row in rows]
    assert hours == [None, None, 8]
    assert sum(value or 0 for value in hours) == 8


def test_planning_hierarchy_marks_parent_awaiting_acceptance():
    from types import SimpleNamespace
    from ui.pages.work_hierarchy import create_work_hierarchy_helpers

    group = _sample_group_with_one_work_order()
    request = group["wrs"][0]
    request["status"] = "C"
    child = request["children"][0]
    child.update({
        "status": "C",
        "status_label": "Awaiting Acceptance",
        "closed": False,
    })
    fake_db = SimpleNamespace(
        WR_STATUS={"CONVERTED": "Converted"},
        dept_en=lambda code: {"REF": "Refining", "M": "Mechanical"}.get(code, code),
    )

    rows = create_work_hierarchy_helpers(
        db=fake_db, fmt_status=lambda status: {
            "C": "Completed", "O": "In Progress",
        }.get(status, status)
    )([group])

    assert rows[1]["Status"] == "Awaiting Acceptance"
    assert rows[2]["Status"] == "Awaiting Acceptance"


def test_planning_daily_excel_does_not_repeat_parent_work_hours():
    from io import BytesIO
    from openpyxl import load_workbook
    from report import build_planning_daily_xlsx

    workbook_data = build_planning_daily_xlsx(
        date(2026, 12, 15), [_sample_group_with_one_work_order()]
    )
    ws = load_workbook(BytesIO(workbook_data), data_only=True).active

    # Rows 6-8 are the Work Group, its Work Request, and the Work Order.
    hours = [ws.cell(row=row, column=12).value for row in (6, 7, 8)]
    assert hours == [None, None, 8]
    assert sum(value or 0 for value in hours) == 8
