"""Timezone utilities using the configured IANA timezone."""

import os
from datetime import datetime, time, timedelta

import pytz


# Backwards-compatible default used by legacy callers and tests.
BOGOTA_TZ = pytz.timezone("America/Bogota")

bogota_tz = BOGOTA_TZ


def bogota_now() -> datetime:
    """Get the current datetime in the configured application timezone."""
    return datetime.now(tz=_application_timezone())


def _application_timezone() -> pytz.BaseTzInfo:
    """Resolve the configured timezone, falling back to the documented example."""
    try:
        return pytz.timezone(os.getenv("TIMEZONE", "America/Bogota"))
    except pytz.UnknownTimeZoneError:
        return BOGOTA_TZ


def to_bogota_time(dt: datetime) -> datetime:
    """
    Convert a datetime to Bogota timezone.

    Args:
        dt: Datetime to convert (naive datetimes are assumed to be UTC)

    Returns:
        Datetime in Bogota timezone
    """
    if dt.tzinfo is None:
        # Assume naive datetime is UTC
        dt = pytz.UTC.localize(dt)
    return dt.astimezone(_application_timezone())


def today_bogota() -> str:
    """Get today's date as YYYY-MM-DD in Bogota timezone."""
    return bogota_now().strftime("%Y-%m-%d")


def is_within_24h(timestamp: datetime) -> bool:
    """
    Check if a timestamp is within the last 24 hours.

    Args:
        timestamp: Timestamp to check

    Returns:
        True if timestamp is within last 24 hours
    """
    now = bogota_now()
    timestamp_bogota = to_bogota_time(timestamp)
    return (now - timestamp_bogota) < timedelta(hours=24)


def get_day_of_week(dt: datetime | None = None) -> str:
    """
    Get lowercase day of week for a datetime.

    Args:
        dt: Datetime to get day for (defaults to now in Bogota)

    Returns:
        Lowercase day name (monday, tuesday, etc.)
    """
    if dt is None:
        dt = bogota_now()
    else:
        dt = to_bogota_time(dt)
    return dt.strftime("%A").lower()


_DAYS_ES = {
    0: "Lunes",
    1: "Martes",
    2: "Miércoles",
    3: "Jueves",
    4: "Viernes",
    5: "Sábado",
    6: "Domingo",
}

_MONTHS_ES = {
    1: "Enero",
    2: "Febrero",
    3: "Marzo",
    4: "Abril",
    5: "Mayo",
    6: "Junio",
    7: "Julio",
    8: "Agosto",
    9: "Septiembre",
    10: "Octubre",
    11: "Noviembre",
    12: "Diciembre",
}


def format_datetime_spanish(dt: datetime) -> str:
    """
    Format a datetime as a human-readable Spanish string.

    Converts to Bogota timezone first, then formats as:
    "Jueves 26 de Febrero a las 03:45 PM"

    Args:
        dt: Datetime to format

    Returns:
        Formatted string with correct day of week in Spanish
    """
    dt_bogota = to_bogota_time(dt)
    day_name = _DAYS_ES[dt_bogota.weekday()]
    day_num = dt_bogota.day
    month_name = _MONTHS_ES[dt_bogota.month]
    time_str = dt_bogota.strftime("%I:%M %p")
    return f"{day_name} {day_num} de {month_name} a las {time_str}"


def format_date_spanish(dt: datetime) -> str:
    """
    Format a datetime as a human-readable Spanish date string (without time).

    Converts to Bogota timezone first, then formats as:
    "Jueves 26 de Febrero"

    Args:
        dt: Datetime to format

    Returns:
        Formatted date string with correct day of week in Spanish
    """
    dt_bogota = to_bogota_time(dt)
    day_name = _DAYS_ES[dt_bogota.weekday()]
    day_num = dt_bogota.day
    month_name = _MONTHS_ES[dt_bogota.month]
    return f"{day_name} {day_num} de {month_name}"


def combine_date_time_bogota(date_str: str, time_obj: time) -> datetime:
    """
    Combine a date string and time into a Bogota-localized datetime.

    Args:
        date_str: Date in YYYY-MM-DD format
        time_obj: Time object

    Returns:
        Localized datetime in Bogota timezone
    """
    from datetime import datetime as dt

    date = dt.strptime(date_str, "%Y-%m-%d").date()
    naive_dt = dt.combine(date, time_obj)
    return _application_timezone().localize(naive_dt)
