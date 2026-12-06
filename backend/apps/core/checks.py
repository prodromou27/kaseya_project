"""Startup checks: configuration mistakes are reported when the portal starts, not at the first scheduled run."""

from __future__ import annotations

from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from django.conf import settings
from django.core.checks import Error, register


@register()
def portal_time_zone(app_configs: Any, **kwargs: Any) -> list[Error]:
    name = getattr(settings, "PORTAL_TIME_ZONE", "")
    try:
        ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError):
        return [
            Error(
                f"PORTAL_TIME_ZONE {name!r} is not a known time zone.",
                hint="Use an IANA name such as Asia/Nicosia or Europe/London.",
                id="core.E001",
            )
        ]
    return []
