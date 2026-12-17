"""Tests for generated document files and their download endpoint."""

from __future__ import annotations

import io

from docx import Document
from openpyxl import load_workbook

from app.documents import DocumentError, generate_document, preview_stored_file
from app.llm import SearchDecision, _decision_from_tool_call


# Fake model that asks for one Excel file, then confirms it in the reply.
class ExcelFakeLLM:
    """Fake model returning one deterministic Excel generation decision."""

    provider_name = "fake"
    model = "fake-docs-model"

    def __init__(self) -> None:
        """Start with no decision calls or captured prompt."""
        self.calls = 0
        self.captured_messages = None

    async def decide_search(self, messages):
        """Return the Excel decision once, then stop calling tools."""
        self.calls += 1
        if self.calls == 1:
            return SearchDecision(
                query="Creating Excel file budget.xlsx",
                tool="generate_excel",
                arguments={
                    "filename": "budget.xlsx",
                    "sheet_title": "Budget",
                    "headers": ["Item", "Cost"],
                    "rows": [["Rent", 20000], ["Food", 12000]],
                },
            )
        return None

    async def stream(self, messages, *, max_tokens=None):
        """Capture the tool context and stream a short confirmation."""
        self.captured_messages = messages
        yield {"type": "text", "text": "I created budget.xlsx for you."}
        yield {"type": "usage", "usage": {"input_tokens": 20, "output_tokens": 8}}


def test_document_builders_create_real_files():
    """Build every supported format and verify its real file signature/content."""
    excel = generate_document(
        "generate_excel",
        {
            "filename": "Budget.xlsx",
            "sheet_title": "Budget",
            "headers": ["Item", "Cost"],
            "rows": [["Rent", 20000]],
        },
    )
    workbook = load_workbook(io.BytesIO(excel.data))
    sheet = workbook.active
    assert excel.name == "budget.xlsx"
    assert sheet["A1"].value == "Item"
    assert sheet["B2"].value == 20000.0
    assert excel.preview["kind"] == "spreadsheet"
    assert excel.preview["sheet_name"] == "Budget"
    assert excel.preview["headers"] == ["Item", "Cost"]
    assert excel.preview["rows"][0][0] == "Rent"

    docx = generate_document(
        "generate_docx",
        {
            "filename": "notes.docx",
            "title": "Trip notes",
            "blocks": [
                {"type": "heading1", "text": "Plan"},
                {"type": "paragraph", "text": "Leave early."},
                {"type": "bullet", "text": "Pack light."},
            ],
        },
    )
    document = Document(io.BytesIO(docx.data))
    assert docx.name == "notes.docx"
    assert "Trip notes" in [paragraph.text for paragraph in document.paragraphs]
    assert docx.preview["kind"] == "document"
    assert docx.preview["title"] == "Trip notes"
    assert [block["type"] for block in docx.preview["blocks"]] == [
        "heading1",
        "paragraph",
        "bullet",
    ]

    pdf = generate_document(
        "generate_pdf",
        {
            "filename": "report.pdf",
            "title": "Budget <report>",
            "blocks": [{"type": "paragraph", "text": "Summary & next steps"}],
            "table_headers": ["Item", "Cost"],
            "table_rows": [["Rent", 20000]],
        },
    )
    assert pdf.name == "report.pdf"
    assert pdf.data.startswith(b"%PDF")
    assert pdf.preview["kind"] == "document"
    assert pdf.preview["headers"] == ["Item", "Cost"]
    assert pdf.preview["rows"][0][0] == "Rent"

    csv_file = generate_document(
        "generate_csv",
        {"filename": "data.csv", "headers": ["Item", "Cost"], "rows": [["Rent", 20000]]},
    )
    assert csv_file.data.decode("utf-8").splitlines() == ["Item,Cost", "Rent,20000.0"]
    assert csv_file.preview["kind"] == "table"
    assert csv_file.preview["headers"] == ["Item", "Cost"]

    text_file = generate_document(
        "generate_text",
        {"filename": "notes.md", "title": "Notes", "format": "md", "content": "Remember milk."},
    )
    assert text_file.data.decode("utf-8").startswith("# Notes")
    assert text_file.preview["kind"] == "markdown"
    assert "# Notes" in text_file.preview["content"]

    json_file = generate_document(
        "generate_text",
        {"filename": "data.json", "format": "json", "content": '{"ok": true}'},
    )
    assert json_file.name == "data.json"
    assert '"ok": true' in json_file.data.decode("utf-8")
    assert json_file.preview["kind"] == "json"
    assert '"ok": true' in json_file.preview["content"]


def test_stored_file_preview_fallback_reads_real_bytes():
    """Older generated files without preview metadata still preview from their bytes."""
    excel = generate_document(
        "generate_excel",
        {"headers": ["Item", "Cost"], "rows": [["Rent", 20000]], "sheet_title": "Budget"},
    )
    preview = preview_stored_file(excel.name, excel.mime, excel.data)
    assert preview["kind"] == "spreadsheet"
    assert preview["sheet_name"] == "Budget"
    assert preview["headers"] == ["Item", "Cost"]
    assert preview["rows"][0][0] == "Rent"

    docx = generate_document(
        "generate_docx",
        {
            "title": "Notes",
            "blocks": [{"type": "heading1", "text": "Plan"}, {"type": "bullet", "text": "Pack"}],
        },
    )
    docx_preview = preview_stored_file(docx.name, docx.mime, docx.data)
    assert docx_preview["kind"] == "document"
    assert docx_preview["title"] == "Notes"
    assert "Plan" in [block["text"] for block in docx_preview["blocks"]]


def test_document_validation_rejects_bad_json_and_nested_cells():
    """Reject invalid JSON text and nested spreadsheet cells at the decision layer."""
    assert (
        _decision_from_tool_call(
            "generate_text", {"filename": "bad.json", "format": "json", "content": "{nope"}
        )
        is None
    )
    assert (
        _decision_from_tool_call(
            "generate_excel",
            {"headers": ["Item"], "rows": [[{"nested": True}]]},
        )
        is None
    )
    try:
        generate_document(
            "generate_text", {"filename": "bad.json", "format": "json", "content": "{nope"}
        )
    except DocumentError:
        pass
    else:  # pragma: no cover
        raise AssertionError("expected DocumentError")


def test_excel_generation_stream_and_download_are_owner_scoped(make_app, make_api):
    """Generate an Excel file in-stream, persist its part, and serve only to its owner."""
    fake_llm = ExcelFakeLLM()
    app = make_app(llm=fake_llm, search_client=None, tool_clients=None)
    api = make_api(app)
    api.signup()
    thread_id = api.create_thread()["thread_id"]

    events = api.send_message(
        thread_id, "Create an Excel file named budget.xlsx with monthly costs"
    )
    complete = dict(events)["message_complete"]
    assert complete["tool_trace"][0]["tool"] == "generate_excel"
    assert complete["tool_trace"][0]["file_name"] == "budget.xlsx"
    assert complete["generated_files"][0]["name"] == "budget.xlsx"
    assert "spreadsheetml" in complete["generated_files"][0]["mime_type"]

    captured = "\n".join(str(m.get("content", "")) for m in fake_llm.captured_messages)
    assert "downloadable file named budget.xlsx" in captured

    assistant = api.messages(thread_id)["items"][1]
    generated_parts = [p for p in assistant["parts"] if p["type"] == "generated_file"]
    assert len(generated_parts) == 1
    download_url = generated_parts[0]["payload"]["download_url"]

    downloaded = api.client.get(download_url)
    assert downloaded.status_code == 200, downloaded.text
    assert "budget.xlsx" in downloaded.headers["content-disposition"]
    workbook = load_workbook(io.BytesIO(downloaded.content))
    assert workbook.active["A2"].value == "Rent"
    assert workbook.active["B2"].value == 20000.0

    preview_url = f"{download_url}/preview"
    preview_response = api.client.get(preview_url)
    assert preview_response.status_code == 200, preview_response.text
    preview = preview_response.json()
    assert preview["kind"] == "spreadsheet"
    assert preview["sheet_name"] == "Budget"
    assert preview["headers"] == ["Item", "Cost"]
    assert preview["rows"][0][0] == "Rent"
    assert preview["rows"][0][1] == 20000
    assert preview["row_count"] == 2

    other = make_api(app)
    other.signup(email="other-docs@example.com", name="Other")
    assert other.client.get(download_url).status_code == 404
    assert other.client.get(preview_url).status_code == 404
