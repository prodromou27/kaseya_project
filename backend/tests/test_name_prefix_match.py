"""NPS-01/NPS-04: match a device list by the whole name (group Match by name and Rings by name)."""

from __future__ import annotations

import pytest
from rest_framework.exceptions import ValidationError

from apps.customfields import matching
from apps.inventory.queries import current_observations

from .test_automation import demo  # noqa: F401
from .test_custom_field_assignment import _clean, base, ready, ring  # noqa: F401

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


def test_whole_name_is_compared_to_the_last_letter(world, demo):  # noqa: F811
    """NPS-04 (product owner 2026-12-02): a line matches only the device with exactly that name."""
    rename(world, ["INSRASPROU", "INSRASPROU1", "MCWDCAL2CKALAPODAS", "MCWDCAL2CKALAXX"])
    items = run(world, demo, "insrasprou\nmcwdcal2ckalapodas.dmrid.local\nMCWDCAL2CKALA", length=5)
    assert [(i["position"], i["match_status"], i.get("hostname") or "", i["key"]) for i in items] == [
        (0, "matched", "INSRASPROU", "insrasprou"),
        (1, "matched", "MCWDCAL2CKALAPODAS", "mcwdcal2ckalapodas"),
        (2, "not_found", "", "mcwdcal2ckala"),
    ]


def test_name_cut_to_15_characters_still_matches(world, demo):  # noqa: F811
    rename(world, ["MCWDCAL2CKALAPO", "MCWDCAL2CKALAPX"])
    items = run(world, demo, "MCWDCAL2CKALAPODAS\nMCWDCAL2CKALAP")
    assert [(i["match_status"], i.get("hostname") or "") for i in items] == [
        ("matched", "MCWDCAL2CKALAPO"),
        ("not_found", ""),
    ]


def test_short_names_match_exactly(world, demo):  # noqa: F811
    rename(world, ["PC", "PC2"])
    items = run(world, demo, "PC\nAB")
    assert [(i["match_status"], i.get("hostname") or "") for i in items] == [("matched", "PC"), ("not_found", "")]


def test_same_name_twice_is_a_duplicate_line(world, demo):  # noqa: F811
    rename(world, ["MCWDCAL2CKALAPODAS"])
    items = run(world, demo, "MCWDCAL2CKALAPODAS\nmcwdcal2ckalapodas.dmrid.local")
    assert [i["match_status"] for i in items] == ["matched", "duplicate"]


def test_empty_hostnames_never_match_and_unknown_is_not_found(world, demo):  # noqa: F811
    rename(world, ["", ""])
    items = run(world, demo, "GHOSTPC-ABCDEFGH\nbad name!")
    assert [i["match_status"] for i in items] == ["not_found", "invalid"]


def test_servers_are_excluded_for_rings_but_kept_for_groups(world, demo):  # noqa: F811
    rename(world, ["SRVPREFIXABCDE01"], servers=True)
    assert run(world, demo, "SRVPREFIXABCDE01")[0]["match_status"] == "unsupported"
    assert run(world, demo, "SRVPREFIXABCDE01", workstations_only=False)[0]["match_status"] == "matched"


def test_parse_prefix_length():
    assert matching.parse_prefix_length(None) == 13
    assert matching.parse_prefix_length("") == 13
    assert matching.parse_prefix_length("8") == 8
    for bad in (0, 4, 64, 200, "abc"):
        with pytest.raises(ValidationError) as exc:
            matching.parse_prefix_length(bad)
        assert "prefix_length" in exc.value.detail


# ------------------------------------------------------------------------------------------------ rings by name


def test_ring_check_compares_the_whole_name_excludes_servers_and_records_nothing(world, ready):  # noqa: F811
    """Product owner 2026-12-02: rings by name compare the whole name, to the last letter."""
    from apps.audit.models import AuditEvent
    from apps.customfields.models import AssignmentJob

    rename(world, ["RINGPREFIXABC01", "RINGPREFIXABC012", "MCWDCAL2CKALAPO"])
    rename(world, ["RINGPREFIXABCSRV"], servers=True)
    before = (AssignmentJob.objects.count(), AuditEvent.objects.count())
    resp = world.client(world.engineer_a).post(
        f"{base(world)}/custom-field-jobs/check-prefix/",
        {
            "field": str(ring(world).id),
            "text": "ringprefixabc01.dmrid.local\nRINGPREFIXABCSRV\nRINGPREFIXABC0\nPC\nMCWDCAL2CKALAPODAS",
            "prefix_length": 5,  # ignored
        },
        format="json",
    )
    assert resp.status_code == 200, resp.content
    body = resp.json()
    assert body["match"] == "whole_name"
    assert [(r["line"], r["status"], r["hostname"]) for r in body["rows"]] == [
        (1, "matched", "RINGPREFIXABC01"),  # not RINGPREFIXABC012
        (2, "excluded", "RINGPREFIXABCSRV"),
        (3, "not_found", ""),
        (4, "not_found", ""),
        (5, "matched", "MCWDCAL2CKALAPO"),  # name cut to the Windows limit of 15 characters
    ]
    assert (AssignmentJob.objects.count(), AuditEvent.objects.count()) == before


def test_ring_job_from_prefix_records_origin(world, ready):  # noqa: F811
    from apps.audit.models import AuditEvent

    obs = rename(world, ["RINGPREFIXABC01", "RINGPREFIXABC02"])
    resp = world.client(world.engineer_a).post(
        f"{base(world)}/custom-field-jobs/",
        {
            "field": str(ring(world).id),
            "value": "Ring 2",
            "source": "selection",
            "assets": [str(o.asset_id) for o in obs],
            "origin": "name_prefix",
        },
        format="json",
    )
    assert resp.status_code == 201, resp.content
    event = AuditEvent.objects.get(action="custom_field.job_created", target_id=resp.json()["id"])
    assert event.metadata["origin"] == "name_prefix"


def test_ring_check_prefix_needs_assign_capability(world, ready):  # noqa: F811
    body = {"field": str(ring(world).id), "text": "RINGPREFIXABC01"}
    url = f"{base(world)}/custom-field-jobs/check-prefix/"
    assert world.client(world.viewer_a).post(url, body, format="json").status_code in (403, 404)
    assert world.client(world.engineer_b).post(url, body, format="json").status_code in (403, 404)


def test_a_file_without_a_name_column_is_not_compared_to_names(world, demo):  # noqa: F811
    """Deferred review minor: a serial or device ID is never compared with device names."""
    obs = rename(world, ["PC-SERIAL-LOOKALIKE"])
    records = matching.from_rows(
        [(2, ["pc-serial-lookalike", ""]), (3, ["", "PC-SERIAL-LOOKALIKE"])], {"serial": 0, "hostname": 1}
    )
    items = matching.match_prefix(world.customer_a, demo, records)
    assert [(i["input_row"], i["match_status"]) for i in items] == [(2, "invalid"), (3, "matched")]
    assert items[0]["match_note"] == "No name on this line: match by name needs a name column"
    assert items[1]["asset_id"] == obs[0].asset_id
