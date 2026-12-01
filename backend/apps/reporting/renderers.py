"""Report file renderers (P2-04). Every renderer receives the same provenance block and row set, so CSV, XLSX and
PDF artifacts of one run contain identical records.

Injection defences:
* CSV/XLSX — every cell is neutralised (formula prefixes), written as an explicit *string* cell, and XML-illegal
  control characters are removed (SECURITY.md §4, REP-02).
* PDF — all text is XML-escaped before reaching ReportLab's paragraph markup parser (SEC-02).
"""

from __future__ import annotations

import csv
import io
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any
from xml.sax.saxutils import escape

from openpyxl import Workbook
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE, WriteOnlyCell
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import LongTable, PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from apps.core.csv_safety import neutralize_cell

from .branding import Look

CONTENT_TYPES = {
    "csv": "text/csv",
    "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "pdf": "application/pdf",
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
}
PDF_MAX_ROWS = 5000


@dataclass(frozen=True)
class Section:
    """An extra table in a report: a sheet in Excel, a headed section in PDF (``place`` before/after the main table;
    ``pdf=False`` keeps a long detail list out of the PDF)."""

    name: str
    columns: tuple[str, ...]
    rows: list[list[Any]]
    place: str = "after"
    pdf: bool = True


BRAND = "Odyssey Kaseya Analytics & Reporting Portal"


class RenderLimitError(Exception):
    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


def _cell(value: Any) -> str:
    return ILLEGAL_CHARACTERS_RE.sub("", neutralize_cell(value))


def render_csv(
    title: str,
    provenance: dict[str, str],
    columns: Sequence[str],
    rows: Sequence[Sequence[Any]],
    *,
    look: Look | None = None,
) -> bytes:
    buffer = io.StringIO(newline="")
    writer = csv.writer(buffer, quoting=csv.QUOTE_MINIMAL)
    for key, value in provenance.items():
        writer.writerow([f"# {key}: {value}"])
    writer.writerow(columns)
    for row in rows:
        writer.writerow([neutralize_cell(v) for v in row])
    return buffer.getvalue().encode("utf-8-sig")


def render_xlsx(
    title: str,
    provenance: dict[str, str],
    columns: Sequence[str],
    rows: Sequence[Sequence[Any]],
    *,
    look: Look | None = None,
) -> bytes:
    look = look or Look()
    wb = Workbook(write_only=True)
    data = wb.create_sheet("Data")
    header_font = Font(bold=True, color="FFFFFF")
    header_fill = PatternFill("solid", fgColor=look.accent.lstrip("#").upper())

    def string_cell(ws: Any, value: Any, *, header: bool = False) -> WriteOnlyCell:
        c = WriteOnlyCell(ws, value=_cell(value))
        c.data_type = "s"  # never a formula, never coerced
        if header:
            c.font, c.fill = header_font, header_fill
        return c

    data.freeze_panes = "A2"
    for i, _col in enumerate(columns):
        data.column_dimensions[get_column_letter(i + 1)].width = 22
    data.append([string_cell(data, c, header=True) for c in columns])
    for row in rows:
        data.append([string_cell(data, v) for v in row])

    prov = wb.create_sheet("Provenance")
    prov.column_dimensions["A"].width = 34
    prov.column_dimensions["B"].width = 120
    title_cell = WriteOnlyCell(prov, value=_cell(title))
    title_cell.font = Font(bold=True, size=14)
    prov.append([title_cell])
    for line in _branding_lines(look):
        prov.append([string_cell(prov, line[0]), string_cell(prov, line[1])])
    for key, value in provenance.items():
        k = string_cell(prov, key)
        k.font = Font(bold=True)
        v = string_cell(prov, value)
        v.alignment = Alignment(wrap_text=True, vertical="top")
        prov.append([k, v])
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


def render_xlsx_sheets(
    title: str,
    provenance: dict[str, str],
    sheets: Sequence[tuple[str, Sequence[str], Sequence[Sequence[Any]]]],
    *,
    look: Look | None = None,
) -> bytes:
    """Multi-tab workbook (VSA2-04). Same cell safety as :func:`render_xlsx`; provenance is the first tab's head."""
    look = look or Look()
    wb = Workbook(write_only=True)
    header_font = Font(bold=True, color="FFFFFF")
    header_fill = PatternFill("solid", fgColor=look.accent.lstrip("#").upper())

    def string_cell(ws: Any, value: Any, *, header: bool = False) -> WriteOnlyCell:
        c = WriteOnlyCell(ws, value=_cell(value))
        c.data_type = "s"
        if header:
            c.font, c.fill = header_font, header_fill
        return c

    for index, (name, columns, rows) in enumerate(sheets):
        ws = wb.create_sheet(_cell(name)[:31])
        if index == 0:
            ws.column_dimensions["A"].width = 34
            ws.column_dimensions["B"].width = 90
            title_cell = WriteOnlyCell(ws, value=_cell(title))
            title_cell.font = Font(bold=True, size=14)
            ws.append([title_cell])
            for line in _branding_lines(look):
                ws.append([string_cell(ws, line[0]), string_cell(ws, line[1])])
            for key, value in provenance.items():
                k = string_cell(ws, key)
                k.font = Font(bold=True)
                ws.append([k, string_cell(ws, value)])
            ws.append([])
        else:
            ws.freeze_panes = "A2"
            for i in range(len(columns)):
                ws.column_dimensions[get_column_letter(i + 1)].width = 22
        if columns:
            ws.append([string_cell(ws, c, header=True) for c in columns])
        for row in rows:
            ws.append([string_cell(ws, v) for v in row])
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


def _branding_lines(look: Look) -> list[tuple[str, str]]:
    """Excel has no logo (write-only workbooks); it names the company and shows the intro instead."""
    from .branding import DEFAULT_COMPANY

    lines = [("Prepared by", look.company)] if look.company != DEFAULT_COMPANY else []
    return lines + ([("About this report", look.intro)] if look.intro else [])


def _p(text: Any, style: ParagraphStyle) -> Paragraph:
    return Paragraph(escape(str("" if text is None else text)), style)


def _logo_flowable(data: bytes | None, max_w: float, max_h: float) -> Any:
    """A ReportLab image scaled into the box (logos are re-encoded PNGs, see branding.clean_logo)."""
    from reportlab.lib.utils import ImageReader
    from reportlab.platypus import Image

    if not data:
        return None
    w, h = ImageReader(io.BytesIO(data)).getSize()
    scale = min(max_w / w, max_h / h)
    return Image(io.BytesIO(data), width=w * scale, height=h * scale)


def _draw_logo(
    canvas: Any, data: bytes | None, x: float, top: float, max_w: float, max_h: float, *, right: bool
) -> float:
    """Draw a logo on a white plate sized to it (dark logos stay visible on the coloured bar), vertically centred
    in the bar whose top is ``top``. ``x`` is the left edge, or the right edge when ``right``. Returns the width."""
    from reportlab.lib.utils import ImageReader

    if not data:
        return 0.0
    reader = ImageReader(io.BytesIO(data))
    w, h = reader.getSize()
    scale = min(max_w / w, max_h / h)
    dw, dh = w * scale, h * scale
    pad = 1.5 * mm
    left = x - dw - pad if right else x + pad
    bar_mid = top - 7 * mm
    canvas.setFillColor(colors.white)
    canvas.roundRect(left - pad, bar_mid - dh / 2 - pad, dw + 2 * pad, dh + 2 * pad, 1.5 * mm, stroke=0, fill=1)
    canvas.drawImage(reader, left, bar_mid - dh / 2, width=dw, height=dh, mask="auto")
    return dw + 2 * pad


def render_pdf(
    title: str,
    provenance: dict[str, str],
    columns: Sequence[str],
    rows: Sequence[Sequence[Any]],
    *,
    before: Sequence[Section] = (),
    after: Sequence[Section] = (),
    main_heading: str = "",
    look: Look | None = None,
) -> bytes:
    look = look or Look()
    if any(len(r) > PDF_MAX_ROWS for r in [rows, *[sec.rows for sec in (*before, *after)]]):
        raise RenderLimitError("too_many_rows_for_pdf")
    accent = colors.HexColor(look.accent)
    styles = getSampleStyleSheet()
    small = ParagraphStyle("small", parent=styles["BodyText"], fontSize=7, leading=8.5)
    head = ParagraphStyle("head", parent=small, textColor=colors.white, fontName="Helvetica-Bold")
    label = ParagraphStyle("label", parent=styles["BodyText"], fontSize=8, leading=10, fontName="Helvetica-Bold")
    body = ParagraphStyle("body", parent=styles["BodyText"], fontSize=8, leading=10)
    intro_style = ParagraphStyle("intro", parent=styles["BodyText"], fontSize=10, leading=14)
    customer = provenance.get("Customer", "")
    generated = provenance.get("Generated", "")
    basis = provenance.get("Data basis", "")

    def on_page(canvas: Any, doc: Any) -> None:
        canvas.saveState()
        w, h = landscape(A4)
        canvas.setFillColor(accent)
        canvas.rect(0, h - 14 * mm, w, 14 * mm, stroke=0, fill=1)
        left = 12 * mm
        if look.logo:
            left += _draw_logo(canvas, look.logo, left - 1.5 * mm, h, 34 * mm, 8 * mm, right=False) + 3 * mm
        right = w - 12 * mm
        if look.customer_logo:
            right -= _draw_logo(canvas, look.customer_logo, right + 1.5 * mm, h, 34 * mm, 8 * mm, right=True) + 3 * mm
        canvas.setFillColor(colors.white)
        canvas.setFont("Helvetica-Bold", 10)
        canvas.drawString(left, h - 9 * mm, look.company[:90])
        canvas.setFont("Helvetica", 9)
        canvas.drawRightString(right, h - 9 * mm, f"{customer}"[:80])
        canvas.setFillColor(colors.HexColor("#475569"))
        canvas.setFont("Helvetica", 7)
        footer = look.footer or "Confidential — customer scoped"
        canvas.drawString(12 * mm, 8 * mm, f"Generated {generated} · data basis: {basis} · {footer}"[:220])
        canvas.drawRightString(w - 12 * mm, 8 * mm, f"Page {doc.page}")
        canvas.restoreState()

    out = io.BytesIO()
    doc = SimpleDocTemplate(
        out,
        pagesize=landscape(A4),
        leftMargin=12 * mm,
        rightMargin=12 * mm,
        topMargin=20 * mm,
        bottomMargin=14 * mm,
        title=title,
        author=look.company,
    )
    story: list[Any] = []
    if look.cover:
        logos = [
            x
            for x in (_logo_flowable(look.logo, 70 * mm, 28 * mm), _logo_flowable(look.customer_logo, 70 * mm, 28 * mm))
            if x
        ]
        if logos:
            row = Table([logos], colWidths=[90 * mm] * len(logos))
            row.setStyle(TableStyle([("ALIGN", (0, 0), (-1, -1), "CENTER"), ("VALIGN", (0, 0), (-1, -1), "MIDDLE")]))
            story += [Spacer(1, 18 * mm), row]
        cover_title = ParagraphStyle("cover", parent=styles["Title"], fontSize=26, leading=32, spaceBefore=16 * mm)
        sub = ParagraphStyle("sub", parent=styles["BodyText"], fontSize=12, leading=16, alignment=1)
        when = f"Generated {generated[:16].replace('T', ' ')} UTC"
        story += [_p(title, cover_title), _p(customer, sub), _p(when, sub)]
        if look.intro:
            centred = ParagraphStyle("cover_intro", parent=intro_style, alignment=1)
            box = Table([[_p(look.intro, centred)]], colWidths=[180 * mm])
            story += [Spacer(1, 10 * mm), box]
        story.append(PageBreak())
    else:
        story += [_p(title, styles["Title"]), Spacer(1, 2 * mm)]
        if look.intro:
            story += [_p(look.intro, intro_style), Spacer(1, 4 * mm)]
    if look.details:
        prov_table = Table([[_p(k, label), _p(v, body)] for k, v in provenance.items()], colWidths=[55 * mm, 210 * mm])
        prov_table.setStyle(
            TableStyle(
                [
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                    ("LINEBELOW", (0, 0), (-1, -1), 0.25, colors.HexColor("#CBD5E1")),
                ]
            )
        )
        if look.cover:
            story.append(_p("Report details", styles["Heading2"]))
        story += [prov_table, PageBreak()]
    heading = ParagraphStyle("section", parent=styles["Heading2"], fontSize=12, spaceAfter=2 * mm)

    def table_for(cols: Sequence[str], data_rows: Sequence[Sequence[Any]]) -> Any:
        width = (landscape(A4)[0] - 24 * mm) / max(len(cols), 1)
        data = [[_p(str(c).replace("_", " "), head) for c in cols]] + [[_p(v, small) for v in row] for row in data_rows]
        table = LongTable(data, repeatRows=1, colWidths=[width] * len(cols))
        table.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, 0), accent),
                    ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F1F5F9")]),
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                    ("GRID", (0, 0), (-1, -1), 0.25, colors.HexColor("#CBD5E1")),
                ]
            )
        )
        return table

    for sec in before:
        story += [_p(sec.name, heading), table_for(sec.columns, sec.rows) if sec.rows else _p("None.", body)]
        story.append(Spacer(1, 6 * mm))
    if before:
        story.append(PageBreak())
    if main_heading:
        story.append(_p(main_heading, heading))
    story.append(table_for(columns, rows) if rows else _p("No records match this report's filters.", body))
    for sec in after:
        story += [PageBreak(), _p(sec.name, heading)]
        story.append(table_for(sec.columns, sec.rows) if sec.rows else _p("None.", body))
    doc.build(story, onFirstPage=on_page, onLaterPages=on_page)
    return out.getvalue()


DOCX_MAX_ROWS = 5000


def _docx_text(value: Any) -> str:
    """Plain text for Word: XML-illegal control characters removed (python-docx escapes the rest)."""
    return ILLEGAL_CHARACTERS_RE.sub("", "" if value is None else str(value))


def render_docx(
    title: str,
    provenance: dict[str, str],
    columns: Sequence[str],
    rows: Sequence[Sequence[Any]],
    *,
    before: Sequence[Section] = (),
    after: Sequence[Section] = (),
    main_heading: str = "",
    look: Look | None = None,
) -> bytes:
    """RPT-02: an editable Word document with the same parts as the PDF (cover, intro, details, tables)."""
    from docx import Document
    from docx.enum.section import WD_ORIENT
    from docx.enum.table import WD_TABLE_ALIGNMENT
    from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_BREAK
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    from docx.shared import Mm, Pt, RGBColor

    look = look or Look()
    if any(len(r) > DOCX_MAX_ROWS for r in [rows, *[sec.rows for sec in (*before, *after)]]):
        raise RenderLimitError("too_many_rows_for_word")
    accent_hex = look.accent.lstrip("#").upper()
    accent = RGBColor.from_string(accent_hex)
    doc = Document()
    doc.core_properties.title = _docx_text(title)[:250]
    doc.core_properties.author = _docx_text(look.company)[:250]
    section = doc.sections[0]
    section.orientation = WD_ORIENT.LANDSCAPE
    section.page_width, section.page_height = Mm(297), Mm(210)
    section.left_margin = section.right_margin = Mm(12)
    section.top_margin, section.bottom_margin = Mm(18), Mm(14)
    normal = doc.styles["Normal"]
    normal.font.name, normal.font.size = "Calibri", Pt(9)
    customer = provenance.get("Customer", "")
    generated = provenance.get("Generated", "")

    # Header: portal logo + company name, then the customer (and its logo).
    header = section.header.paragraphs[0]
    if look.logo:
        header.add_run().add_picture(io.BytesIO(look.logo), height=Mm(8))
        header.add_run("  ")
    company = header.add_run(_docx_text(look.company))
    company.bold, company.font.color.rgb = True, accent
    header.add_run("  ·  " + _docx_text(customer))
    if look.customer_logo:
        header.add_run("  ")
        header.add_run().add_picture(io.BytesIO(look.customer_logo), height=Mm(8))
    footer_text = f"Generated {generated} · {look.footer or 'Confidential — customer scoped'}"
    section.footer.paragraphs[0].add_run(_docx_text(footer_text)).font.size = Pt(7)

    def shade(cell: Any, hex_color: str) -> None:
        props = cell._tc.get_or_add_tcPr()
        shd = OxmlElement("w:shd")
        shd.set(qn("w:val"), "clear")
        shd.set(qn("w:color"), "auto")
        shd.set(qn("w:fill"), hex_color)
        props.append(shd)

    def page_break() -> None:
        doc.add_paragraph().add_run().add_break(WD_BREAK.PAGE)

    def table(cols: Sequence[str], data_rows: Sequence[Sequence[Any]]) -> None:
        if not data_rows:
            doc.add_paragraph("None.")
            return
        t = doc.add_table(rows=1, cols=len(cols))
        t.style = "Table Grid"
        t.alignment = WD_TABLE_ALIGNMENT.CENTER
        for cell, name in zip(t.rows[0].cells, cols, strict=True):
            shade(cell, accent_hex)
            run = cell.paragraphs[0].add_run(_docx_text(str(name).replace("_", " ")))
            run.bold, run.font.size, run.font.color.rgb = True, Pt(8), RGBColor(0xFF, 0xFF, 0xFF)
        # Repeat the header row on every page.
        repeat = OxmlElement("w:tblHeader")
        repeat.set(qn("w:val"), "true")
        t.rows[0]._tr.get_or_add_trPr().append(repeat)
        for row in data_rows:
            cells = t.add_row().cells
            for cell, value in zip(cells, row, strict=False):
                cell.paragraphs[0].add_run(_docx_text(value)).font.size = Pt(7.5)

    if look.cover:
        logos = doc.add_paragraph()
        logos.alignment = WD_ALIGN_PARAGRAPH.CENTER
        for data in (look.logo, look.customer_logo):
            if data:
                logos.add_run().add_picture(io.BytesIO(data), height=Mm(25))
                logos.add_run("      ")
        doc.add_heading(_docx_text(title), level=0).alignment = WD_ALIGN_PARAGRAPH.CENTER
        for text in (customer, f"Generated {generated[:16].replace('T', ' ')} UTC"):
            doc.add_paragraph(_docx_text(text)).alignment = WD_ALIGN_PARAGRAPH.CENTER
        if look.intro:
            doc.add_paragraph(_docx_text(look.intro))
        page_break()
    else:
        doc.add_heading(_docx_text(title), level=0)
        if look.intro:
            doc.add_paragraph(_docx_text(look.intro))
    if look.details:
        doc.add_heading("Report details", level=2)
        details = doc.add_table(rows=0, cols=2)
        details.style = "Table Grid"
        for key, value in provenance.items():
            cells = details.add_row().cells
            cells[0].paragraphs[0].add_run(_docx_text(key)).bold = True
            cells[1].paragraphs[0].add_run(_docx_text(value))
        page_break()
    for sec in before:
        doc.add_heading(_docx_text(sec.name), level=2)
        table(sec.columns, sec.rows)
    if main_heading:
        doc.add_heading(_docx_text(main_heading), level=2)
    if rows:
        table(columns, rows)
    else:
        doc.add_paragraph("No records match this report's filters.")
    for sec in after:
        page_break()
        doc.add_heading(_docx_text(sec.name), level=2)
        table(sec.columns, sec.rows)
    out = io.BytesIO()
    doc.save(out)
    return out.getvalue()


RENDERERS = {"csv": render_csv, "xlsx": render_xlsx, "pdf": render_pdf, "docx": render_docx}


def render_sectioned(
    fmt: str,
    title: str,
    provenance: dict[str, str],
    columns: Sequence[str],
    rows: Sequence[Sequence[Any]],
    sections: Sequence[Section],
    main_name: str,
    pdf_columns: Sequence[str] = (),
    *,
    look: Look | None = None,
) -> bytes:
    """A report with extra parts (PRP-01): Excel gets one sheet per part, PDF and Word get headed sections around the
    main table, CSV stays the main table only (one table per file)."""
    if fmt == "csv":
        return render_csv(title, provenance, columns, rows)
    before = [sec for sec in sections if sec.place == "before"]
    after = [sec for sec in sections if sec.place == "after"]
    if fmt == "xlsx":
        sheets: list[tuple[str, Sequence[str], Sequence[Sequence[Any]]]] = [("Report", (), ())]
        sheets += [(sec.name, sec.columns, sec.rows) for sec in before]
        sheets.append((main_name, columns, rows))
        sheets += [(sec.name, sec.columns, sec.rows) for sec in after]
        return render_xlsx_sheets(title, provenance, sheets, look=look)
    if pdf_columns:  # a narrower main table fits a landscape page; Excel/CSV keep every column
        keep = [list(columns).index(c) for c in pdf_columns]
        columns, rows = list(pdf_columns), [[r[i] for i in keep] for r in rows]
    page = render_docx if fmt == "docx" else render_pdf
    return page(
        title,
        provenance,
        columns,
        rows,
        before=before,
        after=[sec for sec in after if sec.pdf],
        main_heading=main_name,
        look=look,
    )
