"""NPS-01: match a device list by the first characters of the name (groups and rings by name)."""

from __future__ import annotations

import pytest
from rest_framework.exceptions import ValidationError

from apps.customfields import matching
from apps.inventory.queries import current_observations

from .test_automation import demo  # noqa: F401

pytestmark = pytest.mark.django_db


def rename(world, names: list[str], servers: bool = False) -> list:
    """Give the first workstations (or servers) of customer A the given hostnames; returns the observations."""
    qs = current_observations(world.customer_a.id).order_by("hostname")
    qs = qs.filter(hostname__contains="SRV") if servers else qs.exclude(hostname__contains="SRV")
    obs = list(qs[: len(names)])
    for o, name in zip(obs, names, strict=True):
        type(o).objects.filter(pk=o.pk).update(hostname=name)
        o.hostname = name
    return obs


def run(world, demo, text: str, length: int = 13, workstations_only: bool = True):  # noqa: F811
    return matching.match_prefix(
        world.customer_a, demo, matching.from_text(text), length, workstations_only=workstations_only
    )


def test_prefix_matches_all_devices_sharing_the_first_13_characters(world, demo):  # noqa: F811
    rename(world, ["MCWDCAL2CKALAPODAS", "MCWDCAL2CKALAXX", "MCWDCAL2CKALB01"])
    items = run(world, demo, "mcwdcal2ckalapodas.dmrid.local")
    assert {i["hostname"] for i in items} == {"MCWDCAL2CKALAPODAS", "MCWDCAL2CKALAXX"}
    assert all(i["match_status"] == "matched" and i["key"] == "mcwdcal2ckala" and not i["many"] for i in items)
    assert {i["position"] for i in items} == {0}


def test_short_line_matches_only_the_exact_name(world, demo):  # noqa: F811
    rename(world, ["MCWDCAL2CKALB01", "MCWDCAL2CKALB012"])
    items = run(world, demo, "MCWDCAL2CKALB01\nPC", length=20)
    assert [(i["position"], i["match_status"], i.get("hostname")) for i in items] == [
        (0, "matched", "MCWDCAL2CKALB01"),
        (1, "too_short", None),
    ]


def test_same_key_twice_is_a_duplicate_line(world, demo):  # noqa: F811
    rename(world, ["MCWDCAL2CKALAPODAS", "MCWDCAL2CKALAXX"])
    items = run(world, demo, "MCWDCAL2CKALAPODAS\nMCWDCAL2CKALAXX")
    assert len([i for i in items if i["match_status"] == "matched"]) == 2
    second = [i for i in items if i["position"] == 1]
    assert len(second) == 1 and second[0]["match_status"] == "duplicate" and not second[0].get("asset_id")


def test_more_than_ten_devices_are_flagged_many(world, demo):  # noqa: F811
    rename(world, [f"ABCDEFGHIJKLM{n:02d}" for n in range(1, 12)])
    items = run(world, demo, "ABCDEFGHIJKLMZZ")
    assert len(items) == 11 and all(i["many"] and i["match_status"] == "matched" for i in items)


def test_empty_hostnames_never_match_and_unknown_is_not_found(world, demo):  # noqa: F811
    rename(world, ["", ""])
    items = run(world, demo, "GHOSTPC-ABCDEFGH\nbad name!")
    assert [i["match_status"] for i in items] == ["not_found", "invalid"]


def test_servers_are_excluded_for_rings_but_kept_for_groups(world, demo):  # noqa: F811
    rename(world, ["SRVPREFIXABCDE01"], servers=True)
    assert run(world, demo, "SRVPREFIXABCDE99")[0]["match_status"] == "unsupported"
    assert run(world, demo, "SRVPREFIXABCDE99", workstations_only=False)[0]["match_status"] == "matched"


def test_parse_prefix_length():
    assert matching.parse_prefix_length(None) == 13
    assert matching.parse_prefix_length("") == 13
    assert matching.parse_prefix_length("8") == 8
    for bad in (0, 4, 64, 200, "abc"):
        with pytest.raises(ValidationError) as exc:
            matching.parse_prefix_length(bad)
        assert "prefix_length" in exc.value.detail
