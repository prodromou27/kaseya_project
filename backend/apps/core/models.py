"""Portal-wide settings (DSF-05)."""

from __future__ import annotations

from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models


class SmtpSettings(models.Model):
    """Outgoing email server for the portal (one row, pk=1). TLS is always required; the password is encrypted with
    ``CONNECTOR_ENCRYPTION_KEY`` and never returned by the API."""

    class Security(models.TextChoices):
        STARTTLS = "starttls", "STARTTLS"
        SSL = "ssl", "SSL/TLS"

    id = models.PositiveSmallIntegerField(primary_key=True, default=1, editable=False)
    enabled = models.BooleanField(default=False)
    host = models.CharField(max_length=253, blank=True)
    port = models.PositiveIntegerField(default=587, validators=[MinValueValidator(1), MaxValueValidator(65535)])
    security = models.CharField(max_length=8, choices=Security.choices, default=Security.STARTTLS)
    username = models.CharField(max_length=254, blank=True)
    password_ciphertext = models.TextField(blank=True, editable=False)
    from_address = models.EmailField(blank=True)
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "SMTP settings"
        verbose_name_plural = "SMTP settings"

    def __str__(self) -> str:
        return f"SMTP {self.host or '(not set)'}"

    @classmethod
    def load(cls) -> SmtpSettings:
        obj, _ = cls.objects.get_or_create(pk=1)
        return obj


class PortalSettings(models.Model):
    """OPS-02: portal-wide dashboard and alert settings (one row, pk=1), editable by super administrators."""

    id = models.PositiveSmallIntegerField(primary_key=True, default=1, editable=False)
    patch_target_pct = models.PositiveSmallIntegerField(
        default=95, validators=[MinValueValidator(50), MaxValueValidator(100)]
    )
    onboarding_stuck_days = models.PositiveSmallIntegerField(
        default=14, validators=[MinValueValidator(1), MaxValueValidator(365)]
    )
    ring_field_name = models.CharField(
        max_length=120, blank=True, help_text="PAT-03: the custom field whose value is a device's patch ring."
    )
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self) -> str:
        return "Portal settings"

    @classmethod
    def load(cls) -> PortalSettings:
        obj, _ = cls.objects.get_or_create(pk=1)
        return obj
