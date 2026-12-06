"""PFL-01: patch failures (OS and third-party) from VSA X device notifications.

The vendor confirmed (2026-11-30) that patch failure alerts, for OS and third-party patches, are VSA X notifications.
The portal already collects notifications per device (``GET /api/v3/devices/{id}/notifications``, the same records as
the tenant-wide ``/api/v3/notifications``, which is not used because it cannot be scoped to one organisation and the
tenant is shared). Messages are redacted before storage.

A notification counts as a patch failure when its text mentions both a patch/update and a failure. It is "OS" when it
also names a Windows update (KB number, cumulative/security/feature update, servicing stack, ...); otherwise
"third-party". The match is on the message text, so it is shown as such and the raw (redacted) message is always
available. The exact wording VSA X uses must be confirmed on the live tenant; the patterns below are deliberately broad.
"""

from __future__ import annotations

import hashlib
import re
from collections import Counter, defaultdict
from datetime import timedelta
from typing import Any

from django.conf import settings
from django.db.models import Q, QuerySet
from django.utils import timezone

# PostgreSQL ARE and Python re both accept these (no \b, no lookarounds).
FAILURE_WORDS = r"(fail|error|unsuccessful|could not|couldn't|did not install|cannot install|rolled back|rollback)"
ERROR_CODE = r"0x8[0-9a-f]{7}"
# Codes that report success (ERROR_SUCCESS_REBOOT_REQUIRED: a restart is needed). Alone they are not a failure.
SUCCESS_CODES = r"0x80070bc2"
FAILURE = f"({FAILURE_WORDS}|{ERROR_CODE})"
PATCH = r"(patch|update|hotfix|kb[0-9]{6,8}|service pack)"
OS = (
    r"(kb[0-9]{6,8}|windows update|cumulative update|security update|feature update|quality update|servicing stack"
    r"|operating system|os patch|\.net framework|windows defender|definition update|monthly rollup)"
)
_WORDS, _ANY_CODE, _SUCCESS, _PATCH, _OS = (
    re.compile(p, re.IGNORECASE) for p in (FAILURE_WORDS, ERROR_CODE, SUCCESS_CODES, PATCH, OS)
)


def _is_failure(text: str) -> bool:
    if _WORDS.search(text):
        return True
    return any(not _SUCCESS.fullmatch(c) for c in _ANY_CODE.findall(text))


KINDS = ("os", "third_party")
KIND_LABEL = {"os": "OS", "third_party": "Third-party"}


def classify(message: str) -> str | None:
    """'os', 'third_party' or None (not a patch failure)."""
    text = message or ""
    if not (_is_failure(text) and _PATCH.search(text)):
        return None
    return "os" if _OS.search(text) else "third_party"


def failure_q(kind: str = "") -> Q:
    """Database filter for patch-failure notifications, optionally only OS or only third-party."""
    # A success code alone (0x80070bc2) is not a failure; a message naming it and another code is rare and missed.
    failed = Q(message__iregex=FAILURE_WORDS) | (Q(message__iregex=ERROR_CODE) & ~Q(message__iregex=SUCCESS_CODES))
    q = failed & Q(message__iregex=PATCH)
    if kind == "os":
        q &= Q(message__iregex=OS)
    elif kind == "third_party":
        q &= ~Q(message__iregex=OS)
    return q


def failures(
    customer_id: Any,
    *,
    kind: str = "",
    q: str = "",
    days: int | None = None,
    asset: Any = None,
    policy: str = "",
    device_scope: Any = None,
) -> QuerySet[Any]:
    """Patch-failure notifications of the customer's current snapshot (customer-scoped)."""
    from apps.inventory.models import DeviceNotification
    from apps.inventory.queries import current_generations

    qs = DeviceNotification.objects.filter(
        customer_id=customer_id, generation__in=current_generations(customer_id)
    ).filter(failure_q(kind))
    if q:
        qs = qs.filter(message__icontains=q[:100])
    if days:
        qs = qs.filter(occurred_at__gte=timezone.now() - timedelta(days=days))
    if asset:
        qs = qs.filter(asset_id=asset)
    if policy:
        qs = qs.filter(asset_id__in=assets_with_policy(customer_id, policy))
    if device_scope:
        qs = qs.filter(asset_id__in=assets_in_scope(customer_id, device_scope))
    return qs


def assets_in_scope(customer_id: Any, scope_id: Any) -> QuerySet[Any]:
    """SCP-01: the devices of a customer's device scope (current inventory)."""
    from apps.inventory import scopes
    from apps.inventory.models import DeviceScope
    from apps.inventory.queries import current_observations

    scope = DeviceScope.objects.filter(customer_id=customer_id, pk=scope_id).first()
    if scope is None:
        return current_observations(customer_id).none().values("asset_id")
    return scopes.filter_scope(current_observations(customer_id), scope).values("asset_id")


def assets_with_policy(customer_id: Any, policy: str) -> QuerySet[Any]:
    from apps.inventory.queries import current_generations

    from .models import AppliedPolicyObservation
    from .policies import assigned_policy_q

    gens = current_generations(customer_id).values("id")
    rows = AppliedPolicyObservation.objects.filter(customer_id=customer_id, generation__in=gens)
    if policy == "__none__":
        rows = rows.exclude(patch_state="assigned")
    else:
        rows = rows.filter(assigned_policy_q(gens, policy))  # POL-06: by ID, old names included
    return rows.values("asset_id")


def policy_by_asset(customer_id: Any, asset_ids: list[Any]) -> dict[str, str]:
    """Assigned patch policy name per device (current snapshot); '' when none or not collected. POL-06: one name
    per policy ID, so a renamed policy is not split in two."""
    from apps.inventory.queries import current_generations

    from .models import AppliedPolicyObservation
    from .policies import policy_names

    gens = list(current_generations(customer_id).values_list("id", flat=True))
    names = policy_names(customer_id, gens)
    return {
        str(a): (names.get(pid) or name if state == "assigned" else "")
        for a, pid, name, state in AppliedPolicyObservation.objects.filter(
            customer_id=customer_id, generation__in=gens, asset_id__in=asset_ids
        ).values_list("asset_id", "patch_policy_id", "patch_policy_name", "patch_state")
    }


_QUOTED = re.compile(r"'[^']*'|\"[^\"]*\"")
_SPACE = re.compile(r"\s+")


def message_pattern(message: str) -> str:
    """Group similar messages: quoted device/user names removed, whitespace collapsed; KB and error codes kept."""
    return _SPACE.sub(" ", _QUOTED.sub("'…'", message or "")).strip()[:200]


_CODE = re.compile(r"0x(8[0-9a-f]{7})", re.IGNORECASE)
_KB = re.compile(r"kb([0-9]{6,8})", re.IGNORECASE)
_DATE = re.compile(r"[0-9]{1,4}[-/.][0-9]{1,2}[-/.][0-9]{1,4}")
_TIME = re.compile(r"[0-9]{1,2}:[0-9]{2}(:[0-9]{2})?")
_DIGITS = re.compile(r"[0-9]+")


def normalized(message: str, hostname: str = "") -> str:
    """PAT-02: the message with the device's own name (quoted or not), KB numbers, dates, times and other numbers
    removed, lowercased and with whitespace collapsed. Other quoted text (such as a product name) is kept, so
    failures of different products stay apart; messages that differ only in the removed parts land in one group."""
    text = message or ""
    if len(hostname.strip()) >= 3:  # very short names would also remove ordinary words
        text = re.sub(re.escape(hostname.strip()), "<device>", text, flags=re.IGNORECASE)
    text = _KB.sub("KB#", text)
    text = _TIME.sub("", _DATE.sub("", text))
    text = _DIGITS.sub("#", text)
    return _SPACE.sub(" ", text.lower()).strip()[:200]


def fingerprint(message: str, hostname: str = "") -> tuple[str, str]:
    """PAT-02 (spec §8.2): ``("code:0x8…", code)`` when the message names a Windows error code (the first one),
    otherwise ``("msg:<16 hex>", "")`` from the normalized message."""
    m = _CODE.search(message or "")
    if m:
        code = f"0x{m.group(1).lower()}"
        return f"code:{code}", code
    return "msg:" + hashlib.sha256(normalized(message, hostname).encode()).hexdigest()[:16], ""


def names_kb_or_code(qs: Any, kb: str = "", code: str = "") -> Any:
    """Failures whose message names this KB or error code as a whole number: KB509912 does not match KB5099123.
    Both are validated first (``KB`` + digits, ``0x`` + 8 hex digits), so they are safe inside the pattern."""
    if kb:
        qs = qs.filter(message__iregex=rf"{re.escape(kb)}(?![0-9])")
    if code:
        qs = qs.filter(message__iregex=rf"{re.escape(code)}(?![0-9a-f])")
    return qs


def extract_kbs(message: str) -> list[str]:
    """KB numbers named in the message, uppercase, in order, without repeats."""
    return list(dict.fromkeys(f"KB{n}" for n in _KB.findall(message or "")))


def summary(customer_id: Any, days: int, device_scope: Any = None) -> dict[str, Any]:
    from apps.inventory.models import DeviceDetailFetch
    from apps.inventory.queries import current_generations, current_observations

    window = settings.NOTIFICATION_WINDOW_DAYS
    days = max(1, min(days, window))
    rows = list(
        failures(customer_id, days=days, device_scope=device_scope).values(
            "asset_id", "occurred_at", "message", "fetch__observation__hostname"
        )
    )
    today = timezone.now().date()
    by_day = {today - timedelta(days=i): {"os": 0, "third_party": 0} for i in range(days - 1, -1, -1)}
    devices: dict[str, set[str]] = {"os": set(), "third_party": set()}
    per_device: Counter[str] = Counter()
    hostnames: dict[str, str] = {}
    patterns: dict[str, Counter[str]] = defaultdict(Counter)
    for r in rows:
        kind = classify(r["message"]) or "third_party"
        asset = str(r["asset_id"])
        devices[kind].add(asset)
        per_device[asset] += 1
        hostnames[asset] = r["fetch__observation__hostname"] or asset
        patterns[kind][message_pattern(r["message"])] += 1
        if r["occurred_at"] and r["occurred_at"].date() in by_day:
            by_day[r["occurred_at"].date()][kind] += 1
    policies = policy_by_asset(customer_id, list(per_device))
    by_policy: Counter[str] = Counter()
    for asset in per_device:
        by_policy[policies.get(asset) or ""] += 1
    gens = current_generations(customer_id)
    in_scope = current_observations(customer_id)
    fetches = DeviceDetailFetch.objects.filter(
        customer_id=customer_id,
        generation__in=gens,
        kind="notifications",
        status__in=["collected", "carried_forward"],
    )
    if device_scope:
        in_scope = in_scope.filter(asset_id__in=assets_in_scope(customer_id, device_scope))
        fetches = fetches.filter(asset_id__in=assets_in_scope(customer_id, device_scope))
    collected = fetches.values("asset_id").distinct().count()
    return {
        "days": days,
        "window_days": window,
        "failures": len(rows),
        "by_kind": {k: sum(p.values()) for k, p in patterns.items()} | {k: 0 for k in KINDS if k not in patterns},
        "devices_affected": len(per_device),
        "devices_by_kind": {k: len(v) for k, v in devices.items()},
        "by_day": [{"day": d.isoformat(), **counts} for d, counts in by_day.items()],
        "top_devices": [
            {"asset_id": a, "hostname": hostnames[a], "failures": n, "patch_policy": policies.get(a, "")}
            for a, n in per_device.most_common(10)
        ],
        "top_messages": sorted(
            ({"kind": k, "message": m, "count": n} for k, c in patterns.items() for m, n in c.most_common(10)),
            key=lambda x: -x["count"],
        )[:10],
        "by_policy": [{"patch_policy": p, "devices": n} for p, n in by_policy.most_common()],
        "coverage": {"devices": in_scope.count(), "notifications_collected": collected},
        "note": "Patch failures are VSA X notifications whose text names a patch or update and a failure; OS when it "
        "names a Windows update (KB, cumulative/security/feature update, ...), otherwise third-party. Only devices "
        "whose notifications were collected are covered.",
    }
