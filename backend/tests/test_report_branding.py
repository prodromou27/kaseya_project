"""RPT-02: report branding (portal + customer logos), report options (title, intro, cover, columns, parts) and Word."""

from __future__ import annotations

import io

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from docx import Document
from openpyxl import load_workbook
from PIL import Image
from pypdf import PdfReader

from apps.audit.models import AuditEvent
from apps.reporting.models import ReportDefinition

from .test_p2_reporting import csv_rows, download
from .test_patch_report import synced  # noqa: F401 - fixture
from .test_patching import vsa  # noqa: F401 - fixture

pytestmark = pytest.mark.django_db


def png(color=(200, 30, 30), size=(400, 120), fmt="PNG") -> bytes:
    out = io.BytesIO()
    Image.new("RGB", size, color).save(out, format=fmt)
    return out.getvalue()


def upload(client, url, data: bytes, name="logo.png", content_type="image/png"):
    return client.put(url, {"file": SimpleUploadedFile(name, data, content_type=content_type)}, format="multipart")


def report(world, capture, report_type="patch_status", fmt="csv", filters=None, options=None, expect=202):
    with capture(execute=True):
        resp = world.client(world.engineer_a).post(
            f"/api/v1/customers/{world.customer_a.id}/reports/",
            {"report_type": report_type, "format": fmt, "filters": filters or {}, "options": options or {}},
            format="json",
        )
    assert resp.status_code == expect, resp.content
    return resp.json()


def test_portal_branding_is_super_admin_only_and_audited(world):
    url = "/api/v1/report-branding/"
    assert world.client(world.admin_a).patch(url, {"company_name": "X"}, format="json").status_code == 403
    sa = world.client(world.super_admin)
    assert sa.patch(url, {"accent_color": "red"}, format="json").status_code == 400
    resp = sa.patch(
        url, {"company_name": "Odyssey IT", "accent_color": "#0a7d4f", "footer_text": "Internal"}, format="json"
    )
    assert resp.status_code == 200 and resp.json()["accent_color"] == "#0A7D4F"
    assert AuditEvent.objects.filter(action="report_branding.updated").exists()


def test_logos_are_validated_and_re_encoded(world):
    sa = world.client(world.super_admin)
    logo_url = "/api/v1/report-branding/logo/"
    assert upload(world.client(world.admin_a), logo_url, png()).status_code == 403
    svg = b'<svg xmlns="http://www.w3.org/2000/svg"><script>alert(1)</script></svg>'
    assert upload(sa, logo_url, svg, "x.svg", "image/svg+xml").status_code == 400
    assert upload(sa, logo_url, b"not an image").status_code == 400
    assert upload(sa, logo_url, png(fmt="JPEG"), "logo.jpg", "image/jpeg").status_code == 200
    got = world.client(world.viewer_a).get(logo_url)
    assert got.status_code == 200 and got["Content-Type"] == "image/png" and got["X-Content-Type-Options"] == "nosniff"
    assert Image.open(io.BytesIO(got.content)).format == "PNG"
    # Customer logo: customer administrators change it, readers see it, other customers cannot touch it.
    cust_url = f"/api/v1/customers/{world.customer_a.id}/report-logo/"
    assert upload(world.client(world.engineer_a), cust_url, png()).status_code in (403, 404)
    assert upload(world.client(world.engineer_b), cust_url, png()).status_code == 404
    assert upload(world.client(world.admin_a), cust_url, png((0, 0, 200))).status_code == 200
    assert world.client(world.viewer_a).get(cust_url).status_code == 200
    assert world.client(world.engineer_b).get(cust_url).status_code == 404
    assert world.client(world.admin_a).delete(cust_url).status_code == 204
    assert world.client(world.viewer_a).get(cust_url).status_code == 404


def test_word_report_with_cover_logos_and_intro(world, synced, django_capture_on_commit_callbacks):  # noqa: F811
    upload(world.client(world.super_admin), "/api/v1/report-branding/logo/", png())
    world.client(world.super_admin).patch("/api/v1/report-branding/", {"company_name": "Odyssey IT"}, format="json")
    upload(world.client(world.admin_a), f"/api/v1/customers/{world.customer_a.id}/report-logo/", png((0, 0, 200)))
    run = report(
        world,
        django_capture_on_commit_callbacks,
        fmt="docx",
        options={"title": "Ring 0 patching - November", "intro": "Monthly review.", "cover": True},
    )
    doc = Document(io.BytesIO(download(world, world.engineer_a, run["id"])))
    text = "\n".join(p.text for p in doc.paragraphs)
    assert "Ring 0 patching - November" in text and "Monthly review." in text
    assert "Odyssey IT" in doc.sections[0].header.paragraphs[0].text
    assert len(doc.inline_shapes) >= 2  # both logos on the cover
    tables_text = " ".join(c.text for t in doc.tables for row in t.rows for c in row.cells)
    assert "PC1" in tables_text and "patch status" in tables_text


def test_pdf_branding_and_hidden_details(world, synced, django_capture_on_commit_callbacks):  # noqa: F811
    world.client(world.super_admin).patch(
        "/api/v1/report-branding/", {"company_name": "Odyssey IT", "footer_text": "For internal use"}, format="json"
    )
    run = report(world, django_capture_on_commit_callbacks, fmt="pdf", options={"details": False, "logos": False})
    pdf = PdfReader(io.BytesIO(download(world, world.engineer_a, run["id"])))
    first = pdf.pages[0].extract_text()
    assert "Odyssey IT" in first and "For internal use" in first
    assert "Report run" not in "".join(p.extract_text() for p in pdf.pages)  # details page left out


def test_columns_and_parts_can_be_chosen(world, synced, django_capture_on_commit_callbacks):  # noqa: F811
    run = report(
        world,
        django_capture_on_commit_callbacks,
        options={"columns": ["patch_status", "hostname"]},  # report order is kept
    )
    _, rows = csv_rows(download(world, world.engineer_a, run["id"]))
    raw = download(world, world.engineer_a, run["id"]).decode("utf-8-sig")
    assert "hostname,patch_status" in raw and len(rows[0]) == 2
    run = report(
        world,
        django_capture_on_commit_callbacks,
        fmt="xlsx",
        options={"exclude_sections": ["Installed updates", "By group"]},
    )
    wb = load_workbook(io.BytesIO(download(world, world.engineer_a, run["id"])))
    assert "Installed updates" not in wb.sheetnames and "By group" not in wb.sheetnames
    assert "Pending updates" in wb.sheetnames
    bad = report(world, django_capture_on_commit_callbacks, options={"columns": ["password"]}, expect=400)
    assert "columns" in str(bad)
    bad = report(world, django_capture_on_commit_callbacks, options={"sections": ["Secrets"]}, expect=400)
    assert "sections" in str(bad)
    templates = {t["key"]: t for t in world.client(world.viewer_a).get("/api/v1/report-templates/").json()}
    assert "docx" in templates["patch_status"]["formats"] and "Pending updates" in templates["patch_status"]["sections"]


def test_definitions_keep_options_for_schedules(world):
    resp = world.client(world.engineer_a).post(
        f"/api/v1/customers/{world.customer_a.id}/report-definitions/",
        {
            "name": "Monthly patching",
            "report_type": "patch_status",
            "format": "docx",
            "filters": {},
            "options": {"cover": True, "intro": "Hello", "exclude_sections": ["Installed updates"]},
        },
        format="json",
    )
    assert resp.status_code == 201, resp.content
    d = ReportDefinition.objects.get(pk=resp.json()["id"])
    assert d.options == {"cover": True, "intro": "Hello", "exclude_sections": ["Installed updates"]}
