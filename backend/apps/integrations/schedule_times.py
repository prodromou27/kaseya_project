"""DSF-02: fixed daily sync times in the portal's local time zone (default 06:00, 13:00 and 19:00)."""

from __future__ import annotations

import re
from datetime import UTC, datetime, time, timedelta
from zoneinfo import ZoneInfo

from django.conf import settings
from django.core.exceptions import ValidationError

MAX_TIMES = 6
_HHMM = re.compile(r"([01]\d|2[0-3]):([0-5]\d)")


def validate(times: object) -> list[str]:
    """1-6 ``HH:MM`` (24-hour) values, returned sorted without duplicates."""
    if not isinstance(times, list) or not times:
        raise ValidationError("Enter at least one time as HH:MM.")
    out: set[str] = set()
    for t in times:
        if not isinstance(t, str) or not _HHMM.fullmatch(t):
            raise ValidationError(f"{t!r} is not a time as HH:MM (00:00-23:59).")
        out.add(t)
    if len(times) > MAX_TIMES:
        raise ValidationError(f"At most {MAX_TIMES} times a day.")
    return sorted(out)


def next_slot(times: list[str], after: datetime, tz: str | None = None) -> datetime:
    """The first of ``times`` (local wall-clock in ``tz``) strictly after ``after``, as an aware UTC datetime."""
    zone = ZoneInfo(tz or settings.PORTAL_TIME_ZONE)
    start = after.astimezone(zone).date()
    clock = [time(int(t[:2]), int(t[3:])) for t in sorted(times)]
    for day in range(3):
        d = start + timedelta(days=day)
        for c in clock:
            candidate = datetime.combine(d, c, tzinfo=zone)
            if candidate > after:
                return candidate.astimezone(UTC)
    raise ValueError("no schedule times")  # unreachable for a validated, non-empty list
