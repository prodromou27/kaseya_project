"""POL-06: devices per patch policy are counted by policy ID, not by (ID, name).

After a policy is renamed in VSA X, devices not refetched in this sync keep the old name (carried forward). They are
still on the same policy, so every count and filter for that policy must include them.
"""

from __future__ import annotations

import pytest

from apps.inventory.models import Asset
from apps.patching.models import AppliedPolicyObservation

from .test_patch_policies import synced, url  # noqa: F401 - synced is a fixture
from .test_vsa1_hierarchy_network import env  # noqa: F401 - env is a fixture

pytestmark = pytest.mark.django_db


def _rename_on_one_device(world):
    """Device 4 moves onto policy 301 but still reports the policy's previous name."""
    dev4 = Asset.objects.get(customer=world.customer_a, external_id="11-dev-004")
    AppliedPolicyObservation.objects.filter(asset=dev4).update(
        patch_state="assigned", patch_policy_id="301", patch_policy_name="WS weekly (old name)"
    )
    return dev4


def test_summary_counts_each_policy_once_by_id(world, synced):  # noqa: F811
    _rename_on_one_device(world)
    s = world.client(world.viewer_a).get(url(world.customer_a, "patch-policies/summary/")).json()
    assert [(p["policy_id"], p["devices"]) for p in s["by_policy"]] == [("301", 2)]
    assert s["by_policy"][0]["policy_name"] == "WS weekly"  # the collected definition's current name


def test_device_filter_by_policy_name_includes_old_names(world, synced):  # noqa: F811
    dev4 = _rename_on_one_device(world)
    client = world.client(world.viewer_a)
    for name in ("WS weekly", "WS weekly (old name)"):
        rows = client.get(url(world.customer_a, "assets/"), {"patch_policy": name}).json()["results"]
        assert len(rows) == 2, name
        assert str(dev4.id) in {r["id"] for r in rows}


def test_patch_failures_policy_filter_includes_old_names(world, synced):  # noqa: F811
    from apps.patching.failures import assets_with_policy

    dev4 = _rename_on_one_device(world)
    ids = set(assets_with_policy(world.customer_a.id, "WS weekly").values_list("asset_id", flat=True))
    assert dev4.id in ids and len(ids) == 2


def test_policy_filter_stays_customer_scoped(world, synced):  # noqa: F811
    # Customer B has policy 999 "B only"; the same name never matches customer A's devices.
    client = world.client(world.viewer_a)
    assert client.get(url(world.customer_a, "assets/"), {"patch_policy": "B only"}).json()["count"] == 0
