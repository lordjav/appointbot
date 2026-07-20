"""Holiday hooks for the AppointBot demo.

The demo has no country-specific holiday calendar. Deployments can replace these
hooks with the business calendar appropriate for their configured timezone.
"""

from datetime import date


def is_colombian_holiday(check_date: date) -> bool:
    """Return whether a date is unavailable because of a configured holiday.

    This compatibility hook intentionally returns ``False`` in the generic demo.
    """
    del check_date
    return False


def get_holidays_in_range(start_date: date, end_date: date) -> set[date]:
    """Return configured holidays in a date range (none in the demo)."""
    del start_date, end_date
    return set()
