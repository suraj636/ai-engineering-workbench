"""Document generators (Excel/Word/PDF/CSV/text) behind validate-then-build helpers."""

from __future__ import annotations

import csv
import io
import json
import math
import re
from dataclasses import dataclass, field
from typing import Any


class DocumentError(RuntimeError):
    """Raised when document arguments are invalid or generation fails."""


@dataclass
class GeneratedFile:
    """One generated file ready to store and offer as a download."""

    name: str
    mime: str
    data: bytes
    preview: dict[str, Any] = field(default_factory=dict)


MAX_ROWS = 200
MAX_COLS = 20
MAX_BLOCKS = 100
MAX_TEXT_CHARS = 100_000
PREVIEW_ROW_LIMIT = 100


def _clean_filename(filename: Any, default_name: str, suffix: str) -> str:
    """Make a safe download filename, forcing the right extension."""
    raw = re.sub(r"\s+", "-", str(filename or "").strip().lower())
    raw = re.sub(r"[^a-z0-9._-]", "", raw).strip("._-")[:80] or default_name.removesuffix(suffix)
    if not raw.endswith(suffix):
        raw = f"{raw}{suffix}"
    return raw


def _clean_cell(value: Any) -> Any:
    """Coerce one spreadsheet cell to a safe scalar value."""
    if value is None or isinstance(value, bool):
        return value
    if isinstance(value, (dict, list, tuple, set)):
        raise DocumentError("Table cells must be text, numbers, booleans, or empty")
    if isinstance(value, float):
        return value if math.isfinite(value) else str(value)
    if isinstance(value, int):
        return float(value)
    text = re.sub(r"\s+", " ", str(value)).strip()[:500]
    return text


def _clean_table(headers: Any, rows: Any) -> tuple[list[Any], list[list[Any]]]:
    """Validate headers/rows into a bounded, cell-safe table."""
    if not isinstance(headers, list) or not headers:
        raise DocumentError("A table needs at least one column header")
    clean_headers = [_clean_cell(h) or f"Column {i + 1}" for i, h in enumerate(headers[:MAX_COLS])]
    if not isinstance(rows, list):
        raise DocumentError("Table rows must be a list")
    clean_rows: list[list[Any]] = []
    for row in rows[:MAX_ROWS]:
        if not isinstance(row, list):
            raise DocumentError("Each table row must be a list of cells")
        cells = [_clean_cell(c) for c in row[:MAX_COLS]]
        while len(cells) < len(clean_headers):
            cells.append("")
        clean_rows.append(cells)
    return clean_headers, clean_rows


def _table_preview(headers: list[Any], rows: list[list[Any]]) -> dict[str, Any]:
    """Build a bounded table preview (first rows) for the artifact window."""
    return {
        "headers": list(headers),
        "rows": [list(row) for row in rows[:PREVIEW_ROW_LIMIT]],
        "row_count": len(rows),
    }


def _blocks_preview(blocks: list[tuple[str, str]]) -> list[dict[str, str]]:
    """Convert cleaned (kind, text) block tuples into JSON-friendly preview blocks."""
    return [{"type": kind, "text": text} for kind, text in blocks]


def create_excel(
    *,
    filename: Any = None,
    sheet_title: Any = None,
    headers: Any = None,
    rows: Any = None,
) -> GeneratedFile:
    """Build an .xlsx workbook with a styled teal header row."""
    try:
        from openpyxl import Workbook
        from openpyxl.styles import Alignment, Font, PatternFill
        from openpyxl.utils import get_column_letter
    except ImportError as exc:  # pragma: no cover - dependency is in requirements.txt
        raise DocumentError("Excel generation is not available on this server") from exc
    clean_headers, clean_rows = _clean_table(headers, rows)
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = re.sub(r"[^A-Za-z0-9 _-]", "", str(sheet_title or "Sheet1"))[:31] or "Sheet1"
    header_fill = PatternFill(fill_type="solid", fgColor="0F766E")
    header_font = Font(bold=True, color="FFFFFF")
    for col_idx, header in enumerate(clean_headers, start=1):
        cell = sheet.cell(row=1, column=col_idx, value=header)
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = Alignment(horizontal="center", vertical="center")
    for row_idx, row in enumerate(clean_rows, start=2):
        for col_idx, value in enumerate(row, start=1):
            sheet.cell(row=row_idx, column=col_idx, value=value)
    sheet.freeze_panes = "A2"
    for col_idx, header in enumerate(clean_headers, start=1):
        width = max(12, min(42, len(str(header)) + 6))
        sheet.column_dimensions[get_column_letter(col_idx)].width = width
    buffer = io.BytesIO()
    workbook.save(buffer)
    return GeneratedFile(
        name=_clean_filename(filename, "spreadsheet.xlsx", ".xlsx"),
        mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        data=buffer.getvalue(),
        preview={
            "kind": "spreadsheet",
            "title": sheet.title,
            "sheet_name": sheet.title,
            **_table_preview(clean_headers, clean_rows),
        },
    )


def _clean_blocks(blocks: Any) -> list[tuple[str, str]]:
    """Validate body blocks into (kind, text) pairs."""
    if not isinstance(blocks, list) or not blocks:
        raise DocumentError("Document needs at least one paragraph, heading, or bullet")
    cleaned: list[tuple[str, str]] = []
    for block in blocks[:MAX_BLOCKS]:
        if isinstance(block, str):
            kind, text = "paragraph", block
        elif isinstance(block, dict):
            kind = str(block.get("type") or "paragraph").strip().lower()
            if kind not in {"heading", "heading1", "heading2", "paragraph", "bullet"}:
                kind = "paragraph"
            text = str(block.get("text") or "")
        else:
            raise DocumentError("Each document block must be text or an object")
        text = re.sub(r"\s+", " ", text).strip()[:2000]
        if kind == "heading":
            kind = "heading1"
        if text:
            cleaned.append((kind, text))
    if not cleaned:
        raise DocumentError("Document body is empty")
    return cleaned


def create_docx(
    *,
    filename: Any = None,
    title: Any = None,
    blocks: Any = None,
) -> GeneratedFile:
    """Build a .docx with a title, headings, paragraphs, and bullets."""
    try:
        from docx import Document
    except ImportError as exc:  # pragma: no cover - dependency is in requirements.txt
        raise DocumentError("Word generation is not available on this server") from exc
    clean_title = re.sub(r"\s+", " ", str(title or "")).strip()[:200] or "Document"
    clean_blocks = _clean_blocks(blocks)
    document = Document()
    document.core_properties.title = clean_title
    document.add_heading(clean_title, level=0)
    for kind, text in clean_blocks:
        if kind == "heading1":
            document.add_heading(text, level=1)
        elif kind == "heading2":
            document.add_heading(text, level=2)
        elif kind == "bullet":
            document.add_paragraph(text, style="List Bullet")
        else:
            document.add_paragraph(text)
    buffer = io.BytesIO()
    document.save(buffer)
    return GeneratedFile(
        name=_clean_filename(filename, "document.docx", ".docx"),
        mime="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        data=buffer.getvalue(),
        preview={
            "kind": "document",
            "title": clean_title,
            "blocks": _blocks_preview(clean_blocks),
        },
    )


def create_pdf(
    *,
    filename: Any = None,
    title: Any = None,
    blocks: Any = None,
    table_headers: Any = None,
    table_rows: Any = None,
) -> GeneratedFile:
    """Build a .pdf with title, styled paragraphs/bullets, and an optional table."""
    try:
        from reportlab.lib import colors
        from reportlab.lib.enums import TA_LEFT
        from reportlab.lib.pagesizes import A4
        from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
        from reportlab.lib.units import mm
        from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
    except ImportError as exc:  # pragma: no cover - dependency is in requirements.txt
        raise DocumentError("PDF generation is not available on this server") from exc
    clean_title = re.sub(r"\s+", " ", str(title or "")).strip()[:200] or "Document"
    clean_blocks = _clean_blocks(blocks) if blocks else []
    buffer = io.BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        leftMargin=18 * mm,
        rightMargin=18 * mm,
        topMargin=16 * mm,
        bottomMargin=16 * mm,
        title=clean_title,
    )
    styles = getSampleStyleSheet()
    title_style = ParagraphStyle(
        "DocTitle", parent=styles["Title"], alignment=TA_LEFT, textColor=colors.HexColor("#0B3B36")
    )
    heading_style = ParagraphStyle(
        "DocHeading", parent=styles["Heading2"], textColor=colors.HexColor("#0F766E"), spaceBefore=10
    )
    body_style = ParagraphStyle(
        "DocBody", parent=styles["BodyText"], fontSize=11, leading=15, textColor=colors.HexColor("#22302B")
    )
    escaped_title = clean_title.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    story: list[Any] = [Paragraph(escaped_title, title_style), Spacer(1, 4 * mm)]
    for kind, text in clean_blocks:
        escaped = (
            text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
        )
        if kind in {"heading1", "heading2"}:
            story.append(Paragraph(escaped, heading_style))
        elif kind == "bullet":
            story.append(Paragraph(f"• {escaped}", body_style))
        else:
            story.append(Paragraph(escaped, body_style))
    if table_headers:
        clean_headers, clean_rows = _clean_table(table_headers, table_rows or [])
        table_data = [[str(h) for h in clean_headers]] + [
            ["" if cell is None else str(cell) for cell in row] for row in clean_rows
        ]
        table = Table(table_data, repeatRows=1)
        table.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#0F766E")),
                    ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                    ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                    ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#D9CFB2")),
                    ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F6EFDD")]),
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                    ("TOPPADDING", (0, 0), (-1, -1), 5),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
                ]
            )
        )
        story.append(Spacer(1, 4 * mm))
        story.append(table)
    if not clean_blocks and not table_headers:
        raise DocumentError("PDF needs body text or a table")
    preview = {
        "kind": "document",
        "title": clean_title,
        "blocks": _blocks_preview(clean_blocks),
    }
    if table_headers:
        preview.update(_table_preview(clean_headers, clean_rows))
    doc.build(story)
    return GeneratedFile(
        name=_clean_filename(filename, "document.pdf", ".pdf"),
        mime="application/pdf",
        data=buffer.getvalue(),
        preview=preview,
    )


def create_csv(
    *,
    filename: Any = None,
    headers: Any = None,
    rows: Any = None,
) -> GeneratedFile:
    """Build a .csv file from headers and rows."""
    clean_headers, clean_rows = _clean_table(headers, rows)
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(clean_headers)
    writer.writerows(clean_rows)
    return GeneratedFile(
        name=_clean_filename(filename, "data.csv", ".csv"),
        mime="text/csv; charset=utf-8",
        data=buffer.getvalue().encode("utf-8"),
        preview={
            "kind": "table",
            "title": "CSV data",
            **_table_preview(clean_headers, clean_rows),
        },
    )


def create_text_file(
    *,
    filename: Any = None,
    title: Any = None,
    content: Any = None,
    file_format: Any = "md",
) -> GeneratedFile:
    """Build a Markdown or plain-text file from raw content."""
    fmt = str(file_format or "md").strip().lower()
    if fmt not in {"md", "txt", "markdown", "json"}:
        raise DocumentError("Text files must be md, txt, or json")
    body = str(content or "").strip()
    if not body:
        raise DocumentError("Text file content is empty")
    if len(body) > MAX_TEXT_CHARS:
        raise DocumentError("Text file content is too long")
    if fmt == "json":
        try:
            body = json.dumps(json.loads(body), ensure_ascii=False, indent=2)
        except (TypeError, ValueError) as exc:
            raise DocumentError("JSON file content must be valid JSON") from exc
    clean_title = re.sub(r"\s+", " ", str(title or "")).strip()[:200]
    suffix = ".txt" if fmt == "txt" else ".json" if fmt == "json" else ".md"
    mime = {
        "txt": "text/plain; charset=utf-8",
        "json": "application/json; charset=utf-8",
    }.get(fmt, "text/markdown; charset=utf-8")
    if clean_title and fmt != "json" and not body.startswith("#"):
        body = f"# {clean_title}\n\n{body}" if fmt != "txt" else f"{clean_title}\n\n{body}"
    preview_kind = {
        "markdown": "markdown",
        "md": "markdown",
        "txt": "text",
        "json": "json",
    }[fmt]
    return GeneratedFile(
        name=_clean_filename(filename, f"document{suffix}", suffix),
        mime=mime,
        data=body.encode("utf-8"),
        preview={
            "kind": preview_kind,
            "title": clean_title or ("JSON data" if fmt == "json" else "Text document"),
            "content": body,
        },
    )


def generate_document(tool: str, args: dict[str, Any]) -> GeneratedFile:
    """Dispatch one validated generate_* tool call to its builder."""
    args = args or {}
    if tool == "generate_excel":
        return create_excel(
            filename=args.get("filename"),
            sheet_title=args.get("sheet_title"),
            headers=args.get("headers"),
            rows=args.get("rows"),
        )
    if tool in {"generate_docx", "generate_doc", "generate_word"}:
        return create_docx(
            filename=args.get("filename"), title=args.get("title"), blocks=args.get("blocks")
        )
    if tool == "generate_pdf":
        return create_pdf(
            filename=args.get("filename"),
            title=args.get("title"),
            blocks=args.get("blocks"),
            table_headers=args.get("table_headers"),
            table_rows=args.get("table_rows"),
        )
    if tool == "generate_csv":
        return create_csv(
            filename=args.get("filename"), headers=args.get("headers"), rows=args.get("rows")
        )
    if tool == "generate_text":
        return create_text_file(
            filename=args.get("filename"),
            title=args.get("title"),
            content=args.get("content"),
            file_format=args.get("format"),
        )
    raise DocumentError(f"Unknown document tool: {tool}")


def _preview_cell(value: Any) -> Any:
    """Make one stored table cell JSON-safe for artifact previews."""
    if value is None or isinstance(value, (bool, int, str)):
        return value[:500] if isinstance(value, str) else value
    if isinstance(value, float):
        return value if math.isfinite(value) else ""
    return str(value)[:500]


def _preview_title(name: str) -> str:
    """Make a readable fallback title from a filename."""
    stem = name.rsplit(".", 1)[0] if "." in name else name
    return re.sub(r"[_-]+", " ", stem).strip().title() or "Document"


def preview_stored_file(name: str, mime_type: str, data: bytes) -> dict[str, Any]:
    """Build a fallback artifact preview from stored bytes for older generated files."""
    lower = name.lower()
    title = _preview_title(name)
    try:
        if lower.endswith((".xlsx", ".xls")):
            from openpyxl import load_workbook

            workbook = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
            try:
                sheet = workbook.active
                raw_rows = [
                    [_preview_cell(cell) for cell in row[:MAX_COLS]]
                    for row in sheet.iter_rows(values_only=True)
                ][: MAX_ROWS + 1]
                sheet_name = sheet.title or "Sheet1"
            finally:
                workbook.close()
            headers = raw_rows[0] if raw_rows else []
            rows = raw_rows[1:] if len(raw_rows) > 1 else []
            while len(headers) < max((len(row) for row in rows), default=0):
                headers.append(f"Column {len(headers) + 1}")
            rows = [row + [""] * (len(headers) - len(row)) for row in rows]
            return {
                "kind": "spreadsheet",
                "title": sheet_name,
                "sheet_name": sheet_name,
                **_table_preview(headers, rows),
            }
        if lower.endswith(".csv"):
            text = data.decode("utf-8", errors="replace")
            parsed = list(csv.reader(io.StringIO(text)))[: MAX_ROWS + 1]
            headers = parsed[0] if parsed else []
            rows = parsed[1:] if len(parsed) > 1 else []
            return {
                "kind": "table",
                "title": "CSV data",
                **_table_preview(headers, rows),
            }
        if lower.endswith((".docx", ".doc")):
            from docx import Document

            document = Document(io.BytesIO(data))
            preview_title = (document.core_properties.title or "").strip() or title
            blocks: list[dict[str, str]] = []
            for paragraph in document.paragraphs:
                text = re.sub(r"\s+", " ", paragraph.text).strip()
                if not text:
                    continue
                style_name = (paragraph.style.name if paragraph.style else "") or ""
                style_lower = style_name.lower()
                if style_lower == "title":
                    if not document.core_properties.title:
                        preview_title = text
                    continue
                if style_lower.startswith("heading 1"):
                    kind = "heading1"
                elif style_lower.startswith("heading 2"):
                    kind = "heading2"
                elif "list bullet" in style_lower:
                    kind = "bullet"
                else:
                    kind = "paragraph"
                blocks.append({"type": kind, "text": text[:5000]})
                if len(blocks) >= MAX_BLOCKS:
                    break
            return {"kind": "document", "title": preview_title, "blocks": blocks}
        if lower.endswith(".pdf"):
            from pypdf import PdfReader

            reader = PdfReader(io.BytesIO(data))
            extracted = "\n".join((page.extract_text() or "") for page in reader.pages)
            paragraphs = [
                re.sub(r"\s+", " ", part).strip()
                for part in re.split(r"\n\s*\n", extracted)
                if part.strip()
            ]
            blocks = [
                {"type": "paragraph", "text": paragraph[:5000]}
                for paragraph in paragraphs[:MAX_BLOCKS]
            ] or [{"type": "paragraph", "text": "No extractable text was found in this PDF."}]
            return {"kind": "document", "title": title, "blocks": blocks}
        if lower.endswith(".json"):
            text = data.decode("utf-8", errors="replace")
            try:
                parsed_json = json.dumps(json.loads(text), ensure_ascii=False, indent=2)
            except (TypeError, ValueError):
                return {"kind": "text", "title": title, "content": text}
            return {"kind": "json", "title": title, "content": parsed_json}
        if lower.endswith((".md", ".markdown")):
            return {"kind": "markdown", "title": title, "content": data.decode("utf-8", errors="replace")}
        if mime_type.startswith("text/") or lower.endswith((".txt", ".log")):
            return {"kind": "text", "title": title, "content": data.decode("utf-8", errors="replace")}
    except Exception:  # noqa: BLE001 - preview is best-effort, never breaks download
        return {"kind": "unsupported", "title": title, "content": ""}
    return {"kind": "unsupported", "title": title, "content": ""}
