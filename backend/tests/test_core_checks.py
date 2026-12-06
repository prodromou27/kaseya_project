"""Deferred review minor: a mistyped PORTAL_TIME_ZONE is reported at startup instead of breaking every dispatch."""

from __future__ import annotations

from apps.core.checks import portal_time_zone


def test_valid_zone_passes(settings):
    settings.PORTAL_TIME_ZONE = "Europe/Athens"
    assert portal_time_zone(None) == []


def test_unknown_zone_is_an_error(settings):
    settings.PORTAL_TIME_ZONE = "Europe/Atlantis"
    (error,) = portal_time_zone(None)
    assert error.id == "core.E001" and "Europe/Atlantis" in error.msg
