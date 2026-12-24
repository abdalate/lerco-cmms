"""Shared application constants and department configuration for LERCO CMMS."""


def build_app_config(db):
    """Build the existing application constants from database department codes."""
    return {
        "ROLES": ["REF", "OM", "PLN", "M", "E", "I", "INSP"],
        "PROD": db.dept_codes("PRODUCTION"),
        "MAINT": db.dept_codes("MAINTENANCE"),
        "NEED_LABELS": {
            "": "",
            "WO": "Work Order (Maintenance)",
            "SR": "Service Request",
            "BOTH": "Work Order + Service Request",
        },
        "RECORD_BROWSER_PANEL_HEIGHT": 900,
        "RECORD_BROWSER_TABLE_HEIGHT": 800,
        "JOB_COLS": {
            "doc_no": "No.",
            "doc_type": "Type",
            "doc_date": "Date",
            "equip": "Equipment",
            "description": "Description",
            "category": "Maintenance",
            "priority": "Priority",
            "stage": "Stage",
            "progress": "Progress %",
            "age": "Age (days)",
        },
        "MP_LABELS": {
            "approved": "Approved Total",
            "supervisors": "Available Supervisors",
            "technicians": "Available Technicians",
            "rent": "Rent Technicians (Received)",
            "leave_n": "Leave",
            "absent": "Absent",
            "sick": "Sick",
            "in_train": "Internal Training",
            "ex_train": "External Training",
            "shift_rest": "Shift Rest",
            "other": "Other",
            "contract": "Contracts",
        },
        "KIND_LABELS": {
            "WG": "Work Group",
            "WR": "Work Request",
            "WO": "Work Order",
            "SR": "Service Request",
            "TIR": "Inspection Request",
        },
    }
