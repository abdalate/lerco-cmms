"""Department-specific navigation menu definitions for LERCO CMMS."""


def build_department_menu(*, role, production_departments, pages):
    """Return the existing navigation menu for the signed-in department."""
    if role in production_departments:
        return [("home", "🏠 Home", pages["production_home"]),
                ("my", "📊 My Requests", pages["my_requests"]),
                ("dash", "📈 Department Dashboard", pages["production_dashboard"]),
                ("pm", "🗓️ Maintenance Plan", pages["maintenance_plan"]),
                ("monthly", "📅 Monthly Report", pages["monthly_report"])]
    if role == "PLN":
        return [("home", "🏠 Home", pages["planning_home"]),
                ("other", "External Work", pages["other_work_request"]),
                ("review", "🔎 Work Request Review", pages["work_request_review"]),
                ("sr", "🚧 Service Requests", pages["service_requests"]),
                ("track", "🧰 Work Order", pages["work_order_tracking"]),
                ("groups", "🧩 Work Groups", pages["work_groups"]),
                ("pm", "🗓️ Maintenance Plans", pages["maintenance_plan"]),
                ("tir", "🔬 Technical Inspection", pages["technical_inspection"]),
                ("daily", "📄 Daily Report", pages["planning_daily_report"]),
                ("monthly", "📅 Monthly Report", pages["monthly_report"]),
                ("settings", "⚙️ Planning Settings", pages["planning_settings"]),
                ("dash", "📈 Overview Dashboard", pages["planning_dashboard"])]
    if role == "INSP":
        return [("home", "🏠 Home", pages["inspection_home"]),
                ("tir", "🔬 Technical Inspection Reports", pages["technical_inspection"]),
                ("dash", "📈 Inspection Dashboard", pages["inspection_dashboard"]),
                ("daily", "📄 Daily Report", pages["inspection_daily_report"]),
                ("monthly", "📅 Monthly Report", pages["monthly_report"])]
    return [("home", "🏠 Home", pages["maintenance_home"]),
            ("hours", "⏱️ Daily Work Hours", pages["daily_work_hours"]),
            ("dash", "📈 Department Dashboard", pages["department_dashboard"]),
            ("track", "🧰 Work Order", pages["work_order_tracking"]),
            ("my", "📨 My Requests", pages["my_requests"]),
            ("pm", "🗓️ Maintenance Plan", pages["maintenance_plan"]),
            ("daily", "📄 Daily Report", pages["maintenance_daily_report"]),
            ("monthly", "📅 Monthly Report", pages["monthly_report"])]
