"""VER-01: record the installed VSA X version (``GET /api/v3/environment``).

Best effort: a failure never fails the caller (connection test or sync). Only ProductVersion, ServerType and Language
are kept; tenant name and licence counts are never stored (shared tenant).
"""

from __future__ import annotations

import logging
from typing import Any

from django.utils import timezone

from apps.audit.services import record_event

from .models import IntegrationInstance

logger = logging.getLogger(__name__)


def record_environment(instance: IntegrationInstance, adapter: Any, *, actor: Any = None, request: Any = None) -> dict:
    """Read the version and store it on ``instance``. Returns the normalised fields, or {} when unavailable."""
    from .vsa.schema import normalize_environment

    try:
        env = normalize_environment(adapter.get_environment())
    except Exception as exc:  # best effort: the version is context, never a blocker
        logger.warning("vsa_environment_unavailable", extra={"error": type(exc).__name__})
        return {}
    now = timezone.now()
    current = IntegrationInstance.objects.filter(pk=instance.pk).values_list("vsa_version", flat=True).first() or ""
    fields = {
        "vsa_version": env["product_version"],
        "vsa_server_type": env["server_type"],
        "vsa_language": env["language"],
        "vsa_version_checked_at": now,
    }
    changed = bool(current) and current != env["product_version"]
    if changed:
        fields.update(vsa_previous_version=current, vsa_version_changed_at=now)
    IntegrationInstance.objects.filter(pk=instance.pk).update(**fields)
    for key, value in fields.items():
        setattr(instance, key, value)
    if changed:
        record_event(
            action="integration.vsa_version_changed",
            outcome="success",
            actor=actor,
            target_type="integration",
            target_id=str(instance.id),
            request=request,
            metadata={"from": current, "to": env["product_version"]},
        )
    return env
