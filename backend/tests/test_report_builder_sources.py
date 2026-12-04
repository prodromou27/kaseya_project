"""RPB-01: the report builder covers every data set (spec §8.6). Fixture-based - NOT live."""

from __future__ import annotations

import pytest

from apps.integrations.vsa.fixtures import FixtureVsaTransport
from apps.reporting import custom
from apps.reporting.registry import _pin_generations

from .test_patching_overview import _assets, synced  # noqa: F401 - synced is a fixture
from .test_vsa1_hierarchy_network import asset, env, run  # noqa: F401 - env is a fixture

pytestmark = pytest.mark.django_db

NEW = ("patch_status", "patch_errors", "policies", "custom_fields", "groups", "alerts", "changes")
EVERY = {
    "devices", "health", "patch_status", "os_updates", "patch_errors", "policies", "software", "third_party",
    "compliance", "custom_fields", "groups", "subnets", "scope_fields", "alerts", "changes", "script_values",
}  # fmt: skip


def _rows(customer, key):
    return custom.SOURCES[key].load(customer, _pin_generations(customer, None))


def test_catalog_lists_every_data_set():
    cat = {s["key"]: s for s in custom.catalog()}
    assert set(cat) >= EVERY
    assert cat["patch_errors"]["time_field"] == "occurred_at"
    assert cat["devices"]["device_based"] is True and cat["subnets"]["device_based"] is False
    for key in ("policies", "groups", "alerts", "scope_fields", "subnets"):
        assert cat[key]["device_based"] is False, key


def test_device_rows_carry_asset_id_not_as_column():
    for key, s in custom.SOURCES.items():
        assert "asset_id" not in s.fields, key
        if s.time_field:
            assert s.fields[s.time_field].type == "date", key


def test_new_sources_rows_scoped(world, synced):  # noqa: F811
    a, b = world.customer_a, world.customer_b
    b_hosts = {r["hostname"] for r in _rows(b, "devices")}
    assert b_hosts and not b_hosts & {r["hostname"] for r in _rows(a, "devices")}
    for key in NEW:
        rows = _rows(a, key)
        if custom.SOURCES[key].device_based:
            assert all(r.get("asset_id") for r in rows), key
        assert not {r.get("hostname") for r in rows} & b_hosts, key
    status = {r["hostname"]: r for r in _rows(a, "patch_status")}
    assert len(status) == 4 and status["PC2"]["missing_critical"] == 1
    assert {(r["hostname"], r["field"], r["value"]) for r in _rows(a, "custom_fields")} == {
        ("PC1", "Patch Ring", "Ring 0"),
        ("PC2", "Patch Ring", "Ring 1"),
        ("PC3", "Patch Ring", "Ring 1"),
    }
    groups = {r["group"]: r for r in _rows(a, "groups")}
    assert sum(r["devices"] for r in groups.values()) == 4
    assert sum(r["patch_failed"] for r in groups.values()) == 1
    policies = _rows(a, "policies")
    assert sum(r["devices"] for r in policies) == 4
    alerts = _rows(a, "alerts")
    assert all(r["devices"] > 0 and r["alert"] for r in alerts)
    assert _rows(a, "changes") == []  # one snapshot: nothing to compare


def test_patch_errors_rows_have_code_and_cause(world, synced):  # noqa: F811
    rows = _rows(world.customer_a, "patch_errors")
    assert [(r["hostname"], r["code"], r["kb"]) for r in rows] == [("PC3", "0x80070643", "KB5099999")]
    assert rows[0]["occurred_at"] is not None and rows[0]["cause"]  # seeded cause library meaning


def test_changes_rows_after_second_sync(world, synced, env):  # noqa: F811
    later = _assets()
    later[1]["Name"] = "PC2-RENAMED"
    assert run(env["ma"], world.engineer_a, FixtureVsaTransport(later)).state == "completed"
    rows = _rows(world.customer_a, "changes")
    assert ("PC2-RENAMED", "hostname", "PC2", "PC2-RENAMED") in {
        (r["hostname"], r["kind"], r["from"], r["to"]) for r in rows
    }
    assert all(r["asset_id"] for r in rows)
