"""FRM-01: per-user display preferences (theme)."""

from __future__ import annotations

import pytest

pytestmark = pytest.mark.django_db

URL = "/api/v1/auth/me/preferences/"


def test_preferences_saved_per_user(world):
    me = world.client(world.engineer_a)
    assert me.get("/api/v1/auth/me/").json()["preferences"] == {"theme": "light"}
    resp = me.patch(URL, {"theme": "dark"}, format="json")
    assert resp.status_code == 200 and resp.json()["preferences"]["theme"] == "dark"
    assert me.get("/api/v1/auth/me/").json()["preferences"]["theme"] == "dark"
    assert world.client(world.viewer_a).get("/api/v1/auth/me/").json()["preferences"]["theme"] == "light"


def test_preferences_reject_unknown_theme(world):
    resp = world.client(world.engineer_a).patch(URL, {"theme": "neon"}, format="json")
    assert resp.status_code == 400


def test_preferences_ignore_unknown_keys(world):
    c = world.client(world.engineer_a)
    assert c.patch(URL, {"theme": "dark", "is_super_admin": True}, format="json").status_code == 200
    world.engineer_a.refresh_from_db()
    assert world.engineer_a.preferences == {"theme": "dark"} and not world.engineer_a.is_super_admin


def test_preferences_require_login(world):
    assert world.client(None).patch(URL, {"theme": "dark"}, format="json").status_code in (401, 403)
