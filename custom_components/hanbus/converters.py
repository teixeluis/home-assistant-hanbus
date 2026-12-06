"""Optional conversions applied to a decoded register value."""

from __future__ import annotations

from datetime import UTC, datetime

from .const import _LOGGER, Conversion


def clock_to_datetime(value: str | None) -> datetime | None:
    """Convert an E-Redes clock register into a UTC datetime.

    The clock register (``>HBBBBBBBhB``) decodes to comma-separated fields:
    year, month, day, weekday, hour, minute, second, hundredths, deviation and
    clock status, e.g. ``2026,12,6,7,12,27,44,255,-32768,0``. Only the date and
    time fields are used; the time is taken as UTC.
    """
    if not value:
        return None
    try:
        fields = [int(float(field)) for field in value.split(",")]
        year, month, day, _weekday, hour, minute, second = fields[:7]
        return datetime(year, month, day, hour, minute, second, tzinfo=UTC)
    except (TypeError, ValueError) as err:
        _LOGGER.warning("Cannot convert clock value %r to a date/time: %s", value, err)
        return None


def convert_value(conversion: str, value: str | None) -> str | datetime | None:
    """Apply the configured conversion to a decoded register value."""
    if conversion == Conversion.DATETIME:
        return clock_to_datetime(value)
    return value
