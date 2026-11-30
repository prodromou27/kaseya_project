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

CONTENT_TYPES = {
    "csv": "text/csv",
    "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "pdf": "application/pdf",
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


def render_csv(title: str, provenance: dict[str, str], columns: Sequence[str], rows: Sequence[Sequence[Any]]) -> bytes:
    buffer = io.StringIO(newline="")
    writer = csv.writer(buffer, quoting=csv.QUOTE_MINIMAL)
    for key, value in provenance.items():
        writer.writerow([f"# {key}: {value}"])
    writer.writerow(columns)
    for row in rows:
        writer.writerow([neutralize_cell(v) for v in row])
    return buffer.getvalue().encode("utf-8-sig")


def render_xlsx(title: str, provenance: dict[str, str], columns: Sequence[str], rows: Sequence[Sequence[Any]]) -> bytes:
    wb = Workbook(write_only=True)
    data = wb.create_sheet("Data")
    header_font, header_fill = Font(bold=True, color="FFFFFF"), PatternFill("solid", fgColor="1E3A5F")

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
    title: str, provenance: dict[str, str], sheets: Sequence[tuple[str, Sequence[str], Sequence[Sequence[Any]]]]
) -> bytes:
    """Multi-tab workbook (VSA2-04). Same cell safety as :func:`render_xlsx`; provenance is the first tab's head."""
    wb = Workbook(write_only=True)
    header_font, header_fill = Font(bold=True, color="FFFFFF"), PatternFill("solid", fgColor="1E3A5F")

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


def _p(text: Any, style: ParagraphStyle) -> Paragraph:
    return Paragraph(escape(str("" if text is None else text)), style)


def render_pdf(
    title: str,
    provenance: dict[str, str],
    columns: Sequence[str],
    rows: Sequence[Sequence[Any]],
    *,
    before: Sequence[Section] = (),
    after: Sequence[Section] = (),
    main_heading: str = "",
) -> bytes:
    if any(len(r) > PDF_MAX_ROWS for r in [rows, *[sec.rows for sec in (*before, *after)]]):
        raise RenderLimitError("too_many_rows_for_pdf")
    styles = getSampleStyleSheet()
    small = ParagraphStyle("small", parent=styles["BodyText"], fontSize=7, leading=8.5)
    head = ParagraphStyle("head", parent=small, textColor=colors.white, fontName="Helvetica-Bold")
    label = ParagraphStyle("label", parent=styles["BodyText"], fontSize=8, leading=10, fontName="Helvetica-Bold")
    body = ParagraphStyle("body", parent=styles["BodyText"], fontSize=8, leading=10)
    customer = provenance.get("Customer", "")
    generated = provenance.get("Generated", "")
    basis = provenance.get("Data basis", "")

    def on_page(canvas: Any, doc: Any) -> None:
        canvas.saveState()
        w, h = landscape(A4)
        canvas.setFillColor(colors.HexColor("#1E3A5F"))
        canvas.rect(0, h - 14 * mm, w, 14 * mm, stroke=0, fill=1)
        canvas.setFillColor(colors.white)
        canvas.setFont("Helvetica-Bold", 10)
        canvas.drawString(12 * mm, h - 9 * mm, BRAND)
        canvas.setFont("Helvetica", 9)
        canvas.drawRightString(w - 12 * mm, h - 9 * mm, f"{customer}"[:110])
        canvas.setFillColor(colors.HexColor("#475569"))
        canvas.setFont("Helvetica", 7)
        canvas.drawString(
            12 * mm, 8 * mm, f"Generated {generated} · data basis: {basis} · Confidential — customer scoped"[:200]
        )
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
        author=BRAND,
    )
    story: list[Any] = [_p(title, styles["Title"]), Spacer(1, 4 * mm)]
    prov_table = Table([[_p(k, label), _p(v, body)] for k, v in provenance.items()], colWidths=[55 * mm, 210 * mm])
    prov_table.setStyle(
        TableStyle(
            [
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LINEBELOW", (0, 0), (-1, -1), 0.25, colors.HexColor("#CBD5E1")),
            ]
        )
    )
    story += [prov_table, PageBreak()]
    heading = ParagraphStyle("section", parent=styles["Heading2"], fontSize=12, spaceAfter=2 * mm)

    def table_for(cols: Sequence[str], data_rows: Sequence[Sequence[Any]]) -> Any:
        width = (landscape(A4)[0] - 24 * mm) / max(len(cols), 1)
        data = [[_p(str(c).replace("_", " "), head) for c in cols]] + [[_p(v, small) for v in row] for row in data_rows]
        table = LongTable(data, repeatRows=1, colWidths=[width] * len(cols))
        table.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1E3A5F")),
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


RENDERERS = {"csv": render_csv, "xlsx": render_xlsx, "pdf": render_pdf}


def render_sectioned(
    fmt: str,
    title: str,
    provenance: dict[str, str],
    columns: Sequence[str],
    rows: Sequence[Sequence[Any]],
    sections: Sequence[Section],
    main_name: str,
    pdf_columns: Sequence[str] = (),
) -> bytes:
    """A report with extra parts (PRP-01): Excel gets one sheet per part, PDF gets headed sections around the main
    table, CSV stays the main table only (one table per file)."""
    if fmt == "csv":
        return render_csv(title, provenance, columns, rows)
    before = [sec for sec in sections if sec.place == "before"]
    after = [sec for sec in sections if sec.place == "after"]
    if fmt == "xlsx":
        sheets: list[tuple[str, Sequence[str], Sequence[Sequence[Any]]]] = [("Report", (), ())]
        sheets += [(sec.name, sec.columns, sec.rows) for sec in before]
        sheets.append((main_name, columns, rows))
        sheets += [(sec.name, sec.columns, sec.rows) for sec in after]
        return render_xlsx_sheets(title, provenance, sheets)
    if pdf_columns:  # a narrower main table fits a landscape page; Excel/CSV keep every column
        keep = [list(columns).index(c) for c in pdf_columns]
        columns, rows = list(pdf_columns), [[r[i] for i in keep] for r in rows]
    return render_pdf(
        title, provenance, columns, rows, before=before, after=[sec for sec in after if sec.pdf], main_heading=main_name
    )
