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
