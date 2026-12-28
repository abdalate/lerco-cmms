"""Date-range helpers for maintenance reporting."""
import calendar
from datetime import date


def resolve_reporting_period(
    today,
    period_type,
    *,
    year=None,
    month=None,
    quarter=None,
    half_year=None,
    start_date=None,
    end_date=None,
):
    """Resolve a custom, monthly, quarterly, half-yearly, or annual date range."""
    if period_type == "custom":
        if not isinstance(start_date, date) or not isinstance(end_date, date):
            raise ValueError("Enter valid start and end dates")
        start, end = start_date, end_date
    else:
        selected_year = int(year if year is not None else today.year)
        if selected_year < 1 or selected_year > 9999:
            raise ValueError("Select a valid year")
        if period_type == "monthly":
            selected_month = int(month)
            if selected_month < 1 or selected_month > 12:
                raise ValueError("Select a valid month")
            start = date(selected_year, selected_month, 1)
            end = date(
                selected_year,
                selected_month,
                calendar.monthrange(selected_year, selected_month)[1],
            )
        elif period_type == "quarterly":
            selected_quarter = int(quarter)
            if selected_quarter < 1 or selected_quarter > 4:
                raise ValueError("Select a valid quarter")
            first_month = (selected_quarter - 1) * 3 + 1
            start = date(selected_year, first_month, 1)
            last_month = first_month + 2
            end = date(
                selected_year,
                last_month,
                calendar.monthrange(selected_year, last_month)[1],
            )
        elif period_type == "half_yearly":
            selected_half = int(half_year)
            if selected_half not in (1, 2):
                raise ValueError("Select a valid half-year")
            first_month = 1 if selected_half == 1 else 7
            last_month = 6 if selected_half == 1 else 12
            start = date(selected_year, first_month, 1)
            end = date(
                selected_year,
                last_month,
                calendar.monthrange(selected_year, last_month)[1],
            )
        elif period_type == "annual":
            start = date(selected_year, 1, 1)
            end = date(selected_year, 12, 31)
        else:
            raise ValueError("Select a valid reporting period")

    if start > end:
        raise ValueError("The start date must not be later than the end date")
    # Current reporting periods are month/quarter/half-year/year-to-date,
    # not projections into future calendar days.
    if period_type != "custom" and start <= today <= end:
        end = today
    return start, end
