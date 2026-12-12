"""Historical snapshot projection for the Planning Daily report."""

from database import _apply_daily_historical_state


def test_daily_report_projects_document_status_to_selected_day():
    docs = {"WR-1": [
        {"kind": "WO", "doc_no": "WO-1", "status": "C", "progress": 100,
         "start_date": "2026-02-01", "end_date": "2026-02-08", "done_date": "2026-02-08",
         "closed": True},
        {"kind": "SR", "doc_no": "SR-1", "status": "C", "progress": 100,
         "start_date": "2026-02-02", "end_date": "2026-02-09", "done_date": "2026-02-09",
         "closed": True},
        {"kind": "TIR", "doc_no": "TIR-1", "status": "C", "progress": 50,
         "start_date": "2026-02-03", "end_date": "2026-02-10", "done_date": "2026-02-10",
         "closed": True},
    ]}
    events = [
        {"doc_no": "WO-1", "ts": "2026-02-08 09:00:00", "event": "JOB_STATUS",
         "old_value": "O", "new_value": "C"},
        {"doc_no": "SR-1", "ts": "2026-02-09 10:00:00", "event": "SR_STATUS",
         "old_value": "O", "new_value": "C"},
        {"doc_no": "TIR-1", "ts": "2026-02-10 11:00:00", "event": "TIR_SUBMITTED",
         "old_value": "O", "new_value": "C"},
    ]

    result = _apply_daily_historical_state(docs, "2026-02-07", events[:0] + [
        event for event in events if event["ts"][:10] <= "2026-02-07"
    ])

    assert result["WR-1"][0]["status"] == "P"
    assert result["WR-1"][0]["end_date"] is None
    assert result["WR-1"][1]["status"] == "P"
    assert result["WR-1"][1]["end_date"] is None
    assert result["WR-1"][2]["status"] == "P"
    assert result["WR-1"][2]["end_date"] is None


def test_daily_report_keeps_completion_on_or_before_selected_day():
    docs = {"WR-1": [
        {"kind": "WO", "doc_no": "WO-1", "status": "C", "progress": 100,
         "start_date": "2026-02-01", "end_date": "2026-02-08", "done_date": "2026-02-08",
         "closed": True}
    ]}
    events = [{"doc_no": "WO-1", "ts": "2026-02-08 09:00:00", "event": "JOB_STATUS",
               "old_value": "O", "new_value": "C"}]

    result = _apply_daily_historical_state(docs, "2026-02-08", events)

    assert result["WR-1"][0]["status"] == "C"
    assert result["WR-1"][0]["end_date"] == "2026-02-08"
    assert result["WR-1"][0]["progress"] == 100
