"""DSF-05: SMTP settings (portal settings). TLS required, password encrypted and write-only, audited test send.

Uses a stub connection: no real mail server is contacted.
"""

from __future__ import annotations

import json
import smtplib

import pytest
from cryptography.fernet import Fernet

from apps.audit.models import AuditEvent
from apps.core import email
from apps.core.models import SmtpSettings
from apps.integrations.secrets import decrypt_secret

pytestmark = pytest.mark.django_db

URL = "/api/v1/system/smtp/"
PASSWORD = "S3cret-relay-pass!"
VALID = {
    "enabled": True,
    "host": "smtp.example.test",
    "port": 587,
    "security": "starttls",
    "username": "portal@example.test",
    "password": PASSWORD,
    "from_address": "portal@example.test",
}


@pytest.fixture(autouse=True)
def key(settings):
    from django.core.cache import cache

    settings.CONNECTOR_ENCRYPTION_KEY = Fernet.generate_key().decode()
    cache.clear()  # the test endpoint is rate limited per user


class StubConnection:
    sent: list = []
    kwargs: dict = {}
    fail: Exception | None = None

    def __init__(self, **kwargs):
        StubConnection.kwargs = kwargs

    def send_messages(self, messages):
        if StubConnection.fail:
            raise StubConnection.fail
        StubConnection.sent.extend(messages)
        return len(messages)


@pytest.fixture
def stub(monkeypatch):
    StubConnection.sent, StubConnection.kwargs, StubConnection.fail = [], {}, None
    monkeypatch.setattr(email, "_connection", lambda **kw: StubConnection(**kw))
    return StubConnection


def test_only_super_admin_reads_and_saves(world):
    for user in (world.admin_a, world.engineer_a, world.viewer_a):
        assert world.client(user).get(URL).status_code == 403
        assert world.client(user).patch(URL, VALID, format="json").status_code == 403
    assert world.client(None).get(URL).status_code in (401, 403)
    assert world.client(world.super_admin).get(URL).status_code == 200


def test_save_encrypts_password_and_never_returns_it(world):
    sa = world.client(world.super_admin)
    resp = sa.patch(URL, VALID, format="json")
    assert resp.status_code == 200, resp.content
    body = resp.json()
    assert "password" not in body and body["has_password"] is True
    assert PASSWORD not in resp.content.decode()
    row = SmtpSettings.objects.get(pk=1)
    assert row.password_ciphertext and PASSWORD not in row.password_ciphertext
    assert decrypt_secret("smtp", row.password_ciphertext) == PASSWORD
    got = sa.get(URL)
    assert PASSWORD not in got.content.decode() and got.json()["host"] == "smtp.example.test"


def test_blank_password_keeps_the_stored_one(world):
    sa = world.client(world.super_admin)
    sa.patch(URL, VALID, format="json")
    resp = sa.patch(URL, {"from_address": "noreply@example.test", "password": ""}, format="json")
    assert resp.status_code == 200 and resp.json()["has_password"] is True
    row = SmtpSettings.objects.get(pk=1)
    assert row.from_address == "noreply@example.test"
    assert decrypt_secret("smtp", row.password_ciphertext) == PASSWORD
    resp = sa.patch(URL, {"clear_password": True}, format="json")
    assert resp.json()["has_password"] is False


def test_security_must_be_tls(world):
    sa = world.client(world.super_admin)
    assert sa.patch(URL, {**VALID, "security": "none"}, format="json").status_code == 400
    assert sa.patch(URL, {**VALID, "port": 0}, format="json").status_code == 400
    assert sa.patch(URL, {**VALID, "from_address": "not-an-email"}, format="json").status_code == 400


def test_enabling_needs_host_and_from(world):
    sa = world.client(world.super_admin)
    assert sa.patch(URL, {"enabled": True}, format="json").status_code == 400


def test_audit_metadata_never_contains_password(world):
    world.client(world.super_admin).patch(URL, VALID, format="json")
    ev = AuditEvent.objects.get(action="system.smtp_saved")
    assert PASSWORD not in json.dumps(ev.metadata)
    assert "password" in ev.metadata["changed"]  # the fact it changed, never the value


def test_send_test_uses_tls_and_reports_success(world, stub):
    sa = world.client(world.super_admin)
    sa.patch(URL, VALID, format="json")
    resp = sa.post(f"{URL}test/")
    assert resp.status_code == 200 and resp.json() == {"sent": True}
    assert stub.kwargs["use_tls"] is True and stub.kwargs["use_ssl"] is False
    assert stub.kwargs["password"] == PASSWORD and stub.kwargs["timeout"] == 15
    assert stub.sent[0].to == [world.super_admin.email]
    assert AuditEvent.objects.filter(action="system.smtp_tested", outcome="success").exists()


def test_ssl_mode(world, stub):
    sa = world.client(world.super_admin)
    sa.patch(URL, {**VALID, "security": "ssl", "port": 465}, format="json")
    assert sa.post(f"{URL}test/").status_code == 200
    assert stub.kwargs["use_ssl"] is True and stub.kwargs["use_tls"] is False


def test_send_test_reports_failure_without_secrets(world, stub):
    sa = world.client(world.super_admin)
    sa.patch(URL, VALID, format="json")
    stub.fail = smtplib.SMTPAuthenticationError(535, f"bad credentials for {PASSWORD}".encode())
    resp = sa.post(f"{URL}test/")
    assert resp.status_code == 400
    text = resp.content.decode()
    assert PASSWORD not in text and "Traceback" not in text and "SMTPAuthenticationError" in text
    ev = AuditEvent.objects.get(action="system.smtp_tested")
    assert ev.outcome == "failure" and PASSWORD not in json.dumps(ev.metadata)


def test_send_test_when_not_configured(world, stub):
    resp = world.client(world.super_admin).post(f"{URL}test/")
    assert resp.status_code == 400 and not stub.sent


def test_send_portal_email_refuses_when_disabled(world):
    with pytest.raises(email.EmailNotConfigured):
        email.send_portal_email(["a@example.test"], "s", "b")


def test_changing_server_requires_the_password_again(world):
    """Review fix: the stored password is never sent to a server it was not entered for."""
    sa = world.client(world.super_admin)
    sa.patch(URL, VALID, format="json")
    for change in ({"host": "attacker.example.test"}, {"port": 2525}, {"username": "other@example.test"}):
        resp = sa.patch(URL, change, format="json")
        assert resp.status_code == 400, change
        assert "password" in resp.json()["error"]["details"]
    assert sa.patch(URL, {"host": "relay.example.test", "password": "new-pass"}, format="json").status_code == 200
    assert sa.patch(URL, {"from_address": "noreply@example.test"}, format="json").status_code == 200  # not sensitive
    assert sa.patch(URL, {"host": "relay2.example.test", "clear_password": True}, format="json").status_code == 200


def test_non_ascii_password_is_refused(world):
    resp = world.client(world.super_admin).patch(URL, {**VALID, "password": "pässword"}, format="json")
    assert resp.status_code == 400


def test_unexpected_send_error_is_a_400_and_audited(world, stub):
    sa = world.client(world.super_admin)
    sa.patch(URL, VALID, format="json")
    stub.fail = UnicodeError(f"label empty or too long {PASSWORD}")
    resp = sa.post(f"{URL}test/")
    assert resp.status_code == 400 and PASSWORD not in resp.content.decode()
    assert "UnicodeError" in resp.content.decode()
    ev = AuditEvent.objects.get(action="system.smtp_tested")
    assert ev.outcome == "failure" and ev.metadata["reason"] == "UnicodeError"


@pytest.mark.parametrize("error", [ConnectionRefusedError(), TimeoutError(), OSError("no route to host")])
def test_network_failures_look_the_same(world, stub, error):
    """Deferred review minor: refused, timed out and unreachable give one answer, so the test is no port scanner."""
    sa = world.client(world.super_admin)
    sa.patch(URL, VALID, format="json")
    stub.fail = error
    detail = sa.post(f"{URL}test/").json()["error"]["details"]["detail"]
    assert detail == "The test email could not be sent: the server could not be reached."
    assert AuditEvent.objects.get(action="system.smtp_tested").metadata["reason"] == type(error).__name__


def test_send_test_is_rate_limited(world, stub, settings):
    sa = world.client(world.super_admin)
    sa.patch(URL, VALID, format="json")
    codes = [sa.post(f"{URL}test/").status_code for _ in range(6)]
    assert codes[:5] == [200] * 5 and codes[5] == 429
