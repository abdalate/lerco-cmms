"""Historical date filtering for the Inspection Daily report."""

from ui.pages.inspection_daily import open_inspection_requests_as_of


def test_open_inspection_requests_as_of_selected_day():
    rows = [
        {"doc_no": "TIR-OLD-OPEN", "doc_date": "2026-01-02", "status": "O"},
        {"doc_no": "TIR-SUBMITTED-AWAITING-SEND", "doc_date": "2026-01-03", "status": "C",
         "submitted_at": "2026-01-04 10:30:00"},
        {"doc_no": "TIR-SENT-THAT-DAY", "doc_date": "2026-01-01", "status": "C",
         "submitted_at": "2026-01-03 09:00:00", "sent_at": "2026-01-05 11:00:00"},
        {"doc_no": "TIR-ISSUED-LATER", "doc_date": "2026-01-07", "status": "O"},
        {"doc_no": "TIR-LEGACY-CLOSED-NOT-SENT", "doc_date": "2026-01-01", "status": "C"},
    ]

    result = open_inspection_requests_as_of(rows, "2026-01-05")

    assert [row["doc_no"] for row in result] == [
        "TIR-OLD-OPEN", "TIR-SUBMITTED-AWAITING-SEND", "TIR-LEGACY-CLOSED-NOT-SENT"
    ]


def test_open_inspection_requests_as_of_excludes_requests_not_yet_issued():
    rows = [
        {"doc_no": "TIR-FUTURE", "doc_date": "2026-12-12", "status": "P"},
        {"doc_no": "TIR-TODAY", "doc_date": "2026-12-11", "status": "P"},
    ]

    result = open_inspection_requests_as_of(rows, "2026-12-11")

    assert [row["doc_no"] for row in result] == ["TIR-TODAY"]
