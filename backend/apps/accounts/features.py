"""USR-02: feature permission levels — a layer over the ``Cap.*`` checks.

Each (feature, level) grants a fixed set of capabilities; every endpoint keeps its own capability check. A
level includes the levels below it, and View of any feature grants ``customer.read`` (View is the floor).
A user with a permission set gets the set's levels (plus per-user overrides) on every customer they are an
active member of; a user without one keeps their per-membership role ("legacy").
"""

from __future__ import annotations

from typing import Any, Final

from .roles import Cap

VIEW: Final = "view"
ACT: Final = "act"
APPROVE: Final = "approve"
LEVELS: Final = (VIEW, ACT, APPROVE)

FEATURES: Final[list[tuple[str, str]]] = [
    ("dashboards", "Dashboards"),
    ("patching", "Patching"),
    ("devices", "Devices"),
    ("sites", "Sites & groups"),
    ("networks", "Networks"),
    ("reports", "Reports"),
    ("group_moves", "Group moves"),
    ("rings", "Rings"),
    ("data_sync", "Data & sync"),
    ("settings", "Customer settings"),
]
FEATURE_KEYS: Final = frozenset(k for k, _ in FEATURES)

# feature -> {level: capabilities that level adds on top of the level below}
GRANTS: Final[dict[str, dict[str, frozenset[str]]]] = {
    "dashboards": {ACT: frozenset({Cap.CUSTOMER_DASHBOARDS_MANAGE}), APPROVE: frozenset({Cap.CUSTOMER_DASHBOARDS_PIN})},
    "patching": {ACT: frozenset({Cap.CUSTOMER_PATCHING_MANAGE})},
    "devices": {ACT: frozenset({Cap.CUSTOMER_DEVICES_MANAGE})},
    "sites": {ACT: frozenset({Cap.CUSTOMER_SITES_MANAGE})},
    "networks": {ACT: frozenset({Cap.CUSTOMER_NETWORKS_MANAGE})},
    "reports": {ACT: frozenset({Cap.CUSTOMER_EXPORT}), APPROVE: frozenset({Cap.CUSTOMER_AUDIT_READ})},
    "group_moves": {ACT: frozenset({Cap.CUSTOMER_PROPOSE_MOVE}), APPROVE: frozenset({Cap.CUSTOMER_APPROVE_MOVE})},
    "rings": {
        ACT: frozenset({Cap.CUSTOMER_CF_ASSIGN}),
        APPROVE: frozenset({Cap.CUSTOMER_CF_BULK, Cap.CUSTOMER_CF_APPROVE}),
    },
    "data_sync": {ACT: frozenset({Cap.CUSTOMER_SYNC}), APPROVE: frozenset({Cap.CUSTOMER_PROPOSE_MAPPINGS})},
    "settings": {APPROVE: frozenset({Cap.CUSTOMER_MANAGE_MEMBERS})},
}

_TECH = {"dashboards": ACT, "reports": ACT, "data_sync": ACT, "group_moves": ACT, "rings": ACT}
# Built-in sets reproduce today's roles exactly (viewer, engineer, admin) plus one new combination.
BUILTIN_SETS: Final[dict[str, dict[str, str]]] = {
    "Read only": {},
    "Technician": dict(_TECH),
    "Senior technician": {**_TECH, "group_moves": APPROVE, "rings": APPROVE},
    "Customer administrator": {key: APPROVE for key, _ in FEATURES},
}
BUILTIN_DESCRIPTIONS: Final[dict[str, str]] = {
    "Read only": "Sees everything for their customers; changes nothing.",
    "Technician": "Exports reports, starts syncs, proposes group moves and assigns rings.",
    "Senior technician": "A technician who can also approve group moves and ring changes.",
    "Customer administrator": "Every feature at Approve, including customer members and settings.",
}


def validate_levels(levels: Any) -> dict[str, str]:
    """Return a clean ``{feature: level}`` dict; unknown features or levels raise ``ValueError``."""
    if not isinstance(levels, dict):
        raise ValueError("Levels must be an object of feature: level.")
    out: dict[str, str] = {}
    for key, level in levels.items():
        if key not in FEATURE_KEYS:
            raise ValueError(f"Unknown feature: {key}.")
        if level not in LEVELS:
            raise ValueError(f"Unknown level for {key}: {level}.")
        out[key] = level
    return out


def capabilities(levels: dict[str, str]) -> frozenset[str]:
    caps = {Cap.CUSTOMER_READ}
    for key, grants in GRANTS.items():
        rank = LEVELS.index(levels.get(key, VIEW))
        for level in LEVELS[1 : rank + 1]:
            caps |= grants.get(level, frozenset())
    return frozenset(caps)


def effective_levels(user: Any) -> dict[str, str] | None:
    """The user's levels for every feature, or ``None`` when the user has no permission set (legacy)."""
    if user is None or not getattr(user, "permission_set_id", None):
        return None
    levels = {key: VIEW for key, _ in FEATURES}
    levels.update({k: v for k, v in (user.permission_set.levels or {}).items() if k in FEATURE_KEYS and v in LEVELS})
    levels.update({k: v for k, v in (user.permission_overrides or {}).items() if k in FEATURE_KEYS and v in LEVELS})
    return levels
