"""DSF-05: send portal email through the configured SMTP server (TLS required, certificates verified)."""

from __future__ import annotations

from typing import Any

from django.core.mail import EmailMessage, get_connection

from .models import SmtpSettings

TIMEOUT_SECONDS = 15


class EmailNotConfigured(Exception):
    """SMTP is switched off or incomplete."""


def _connection(**kwargs: Any) -> Any:
    return get_connection("django.core.mail.backends.smtp.EmailBackend", **kwargs)


def _connection_for(cfg: SmtpSettings) -> Any:
    from apps.integrations.secrets import decrypt_secret

    password = decrypt_secret("smtp", cfg.password_ciphertext) if cfg.password_ciphertext else ""
    # Django's SMTP backend wraps STARTTLS / SSL with ssl.create_default_context(): hostname and chain are verified.
    return _connection(
        host=cfg.host,
        port=cfg.port,
        username=cfg.username or None,
        password=password or None,
        use_tls=cfg.security == SmtpSettings.Security.STARTTLS,
        use_ssl=cfg.security == SmtpSettings.Security.SSL,
        timeout=TIMEOUT_SECONDS,
        fail_silently=False,
    )


def send_portal_email(to: list[str], subject: str, body: str) -> None:
    cfg = SmtpSettings.objects.filter(pk=1).first()
    if cfg is None or not cfg.enabled or not cfg.host or not cfg.from_address:
        raise EmailNotConfigured(
            "Email is not set up. A super administrator can set it under Settings → Portal → Email (SMTP)."
        )
    msg = EmailMessage(subject=subject, body=body, from_email=cfg.from_address, to=to)
    _connection_for(cfg).send_messages([msg])
