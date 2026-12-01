"""RPT-02: report branding (portal and customer logos, company name, colour, footer) and per-report options.

Logos are untrusted uploads. ``clean_logo`` accepts only PNG or JPEG, refuses oversized or huge-pixel images
(decompression bombs), and re-encodes to a small PNG with no metadata; the original bytes are never stored or served.
"""

from __future__ import annotations

import io
import re
from dataclasses import dataclass, field
from typing import Any

from rest_framework import serializers

MAX_UPLOAD_BYTES = 2 * 1024 * 1024
MAX_PIXELS = 25_000_000
LOGO_BOX = (800, 300)
HEX = re.compile(r"^#[0-9A-Fa-f]{6}$")
DEFAULT_COMPANY = "Odyssey Kaseya Analytics & Reporting Portal"
DEFAULT_ACCENT = "#1E3A5F"


class LogoError(ValueError):
    pass


def clean_logo(data: bytes) -> bytes:
    """PNG/JPEG in, a re-encoded PNG (at most 800x300, no metadata) out."""
    from PIL import Image, UnidentifiedImageError

    if not data or len(data) > MAX_UPLOAD_BYTES:
        raise LogoError("Upload a PNG or JPEG of at most 2 MB.")
    try:
        with Image.open(io.BytesIO(data)) as probe:
            if probe.format not in ("PNG", "JPEG"):
                raise LogoError("Only PNG or JPEG images are accepted.")
            width, height = probe.size
            if width * height > MAX_PIXELS or width < 1 or height < 1:
                raise LogoError("The image is too large.")
        with Image.open(io.BytesIO(data)) as img:
            img.load()
            img = img.convert("RGBA")
            img.thumbnail(LOGO_BOX)
            out = io.BytesIO()
            img.save(out, format="PNG", optimize=True)
            return out.getvalue()
    except LogoError:
        raise
    except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError) as exc:
        raise LogoError("The file is not a readable PNG or JPEG image.") from exc


class ReportOptionsSerializer(serializers.Serializer):
    """What a report contains and how it looks (all optional; defaults reproduce the standard report)."""

    title = serializers.CharField(max_length=150, required=False, allow_blank=True, default="")
    intro = serializers.CharField(max_length=2000, required=False, allow_blank=True, default="")
    cover = serializers.BooleanField(required=False, default=False)
    details = serializers.BooleanField(required=False, default=True)
    logos = serializers.BooleanField(required=False, default=True)
    columns = serializers.ListField(
        child=serializers.CharField(max_length=64), required=False, default=list, max_length=80
    )
    sections = serializers.ListField(
        child=serializers.CharField(max_length=80), required=False, default=list, max_length=30
    )
    exclude_sections = serializers.ListField(
        child=serializers.CharField(max_length=80), required=False, default=list, max_length=30
    )


def validate_options(report_type: Any, filters: dict[str, Any], raw: Any) -> dict[str, Any]:
    """Validated options with only non-default values kept (so existing definitions stay unchanged)."""
    data = ReportOptionsSerializer(data=raw if isinstance(raw, dict) else {})
    data.is_valid(raise_exception=True)
    opts = dict(data.validated_data)
    columns = report_type.columns_for(filters) if report_type.columns_for else report_type.columns
    unknown = [c for c in opts["columns"] if c not in columns]
    if unknown:
        raise serializers.ValidationError({"columns": f"Not a column of this report: {', '.join(unknown[:5])}"})
    names = report_type.extra.get("section_names", ())
    for key in ("sections", "exclude_sections"):
        bad = [s for s in opts[key] if names and s not in names]
        if bad:
            raise serializers.ValidationError({key: f"Not a part of this report: {', '.join(bad[:5])}"})
    opts["title"], opts["intro"] = opts["title"].strip(), opts["intro"].strip()
    defaults = {"title": "", "intro": "", "cover": False, "details": True, "logos": True}
    return {k: v for k, v in opts.items() if (k in defaults and v != defaults[k]) or (k not in defaults and v)}


@dataclass(frozen=True)
class Look:
    """Everything a renderer needs for branding and layout (defaults = the standard report)."""

    company: str = DEFAULT_COMPANY
    accent: str = DEFAULT_ACCENT
    footer: str = ""
    logo: bytes | None = None
    customer_logo: bytes | None = None
    intro: str = ""
    cover: bool = False
    details: bool = True
    extra: dict[str, Any] = field(default_factory=dict)


def look_for(customer: Any, options: dict[str, Any] | None) -> Look:
    from .models import CustomerReportLogo, ReportBranding

    options = options or {}
    brand = ReportBranding.objects.filter(key="default").first()
    show_logos = options.get("logos", True)
    customer_logo = (
        CustomerReportLogo.objects.filter(customer=customer).values_list("logo", flat=True).first()
        if show_logos
        else None
    )
    return Look(
        company=(brand.company_name if brand and brand.company_name else DEFAULT_COMPANY),
        accent=(brand.accent_color if brand and HEX.match(brand.accent_color or "") else DEFAULT_ACCENT),
        footer=(brand.footer_text if brand else ""),
        logo=(bytes(brand.logo) if brand and brand.logo and show_logos else None),
        customer_logo=bytes(customer_logo) if customer_logo else None,
        intro=options.get("intro", ""),
        cover=bool(options.get("cover", False)),
        details=bool(options.get("details", True)),
    )
