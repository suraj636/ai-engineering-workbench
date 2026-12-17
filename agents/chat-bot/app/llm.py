"""Model adapters (Groq live, mock offline) behind one streaming interface."""
from __future__ import annotations

import asyncio
import json
import logging
import math
import re
import time
from dataclasses import dataclass, field
from typing import Any, AsyncIterator, Protocol

import httpx

from .a2ui import A2UI_VERSION, CATALOG_ID_DEFAULT
from .config import Settings

logger = logging.getLogger("chatbot.llm")


class LLMError(RuntimeError):
    """Normalised model failure; keeps provider details server-side."""
    def __init__(self, message: str, *, partial_text: str = "") -> None:
        """Keep the safe message plus any partial text already streamed."""
        super().__init__(message)
        self.partial_text = partial_text


@dataclass(frozen=True)
class SearchDecision:
    """One validated tool call the model wants run before answering."""

    query: str
    topic: str = "general"
    time_range: str | None = None
    tool: str = "tavily_search"
    arguments: dict[str, Any] = field(default_factory=dict)


_ALLOWED_SEARCH_DOMAINS = {
    "linkedin.com",
    "indeed.com",
    "glassdoor.com",
    "internshala.com",
    "naukri.com",
    "alphasignal.ai",
}

SEARCH_TOOL_SCHEMA: dict[str, Any] = {
    "type": "function",
    "function": {
        "name": "tavily_search",
        "description": (
            "Search the live web for current, recent, or factual information that is "
            "not in the conversation (news, scores, latest releases, recent events, "
            "job postings). Base the decision only on the latest user message and "
            "this thread — never on user-wide memory. Do not call it for greetings, "
            "opinions, coding help, math, or facts already given in the conversation. "
            "Prefer get_weather for weather and get_stock_quote for stock prices."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "query": {
                    "type": "string",
                    "description": "Standalone search query, resolving references from the conversation.",
                },
                "topic": {
                    "type": "string",
                    "enum": ["general", "news", "finance"],
                    "description": "news for breaking/current events, finance for markets.",
                },
                "time_range": {
                    "type": "string",
                    "enum": ["day", "week", "month", "year"],
                    "description": "Recency filter, e.g. day for 'last 48 hours' requests.",
                },
                "include_domains": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": (
                        "Only when the user names a site/source (LinkedIn, Indeed, "
                        "AlphaSignal...), restrict to those domains."
                    ),
                },
            },
            "required": ["query"],
        },
    },
}

WEATHER_TOOL_SCHEMA: dict[str, Any] = {
    "type": "function",
    "function": {
        "name": "get_weather",
        "description": "Get current weather and a short daily forecast for a named place. Use for any weather/forecast question with a location.",
        "parameters": {
            "type": "object",
            "properties": {
                "location": {"type": "string", "description": "City/place name from the latest user message."},
                "days": {"type": "integer", "description": "Forecast days, 1-7 (default 3)."},
            },
            "required": ["location"],
        },
    },
}

STOCK_TOOL_SCHEMA: dict[str, Any] = {
    "type": "function",
    "function": {
        "name": "get_stock_quote",
        "description": "Get the latest delayed stock quote for a ticker symbol. Use for share/stock price questions.",
        "parameters": {
            "type": "object",
            "properties": {
                "symbol": {"type": "string", "description": "Ticker like AAPL, TSLA, RELIANCE.NS."},
            },
            "required": ["symbol"],
        },
    },
}

CURRENCY_TOOL_SCHEMA: dict[str, Any] = {
    "type": "function",
    "function": {
        "name": "convert_currency",
        "description": "Convert an amount between currencies using ECB reference rates.",
        "parameters": {
            "type": "object",
            "properties": {
                "amount": {"type": "number"},
                "from_currency": {"type": "string", "description": "3-letter code like USD."},
                "to_currency": {"type": "string", "description": "3-letter code like INR."},
            },
            "required": ["amount", "from_currency", "to_currency"],
        },
    },
}

TIME_TOOL_SCHEMA: dict[str, Any] = {
    "type": "function",
    "function": {
        "name": "get_current_time",
        "description": "Get the current date/time. Use for 'what time/day is it' questions, optionally for a named IANA timezone.",
        "parameters": {
            "type": "object",
            "properties": {
                "timezone": {"type": "string", "description": "IANA name like Asia/Kolkata, default UTC."},
            },
        },
    },
}

CALCULATOR_TOOL_SCHEMA: dict[str, Any] = {
    "type": "function",
    "function": {
        "name": "calculate",
        "description": "Evaluate an arithmetic expression exactly (numbers, + - * / // % **, parentheses, sqrt/abs/min/max/round). Use for any explicit calculation.",
        "parameters": {
            "type": "object",
            "properties": {
                "expression": {"type": "string", "description": "e.g. (1200*0.18)+45 or sqrt(144)+10% — plain arithmetic only."},
            },
            "required": ["expression"],
        },
    },
}

JOBS_TOOL_SCHEMA: dict[str, Any] = {
    "type": "function",
    "function": {
        "name": "get_jobs",
        "description": "Find recent job postings for a role/location/experience. Use instead of generic search when the user asks hiring openings, jobs, careers, or applies-to roles.",
        "parameters": {
            "type": "object",
            "properties": {
                "role": {"type": "string", "description": "Job title/role, e.g. Flutter Developer."},
                "location": {"type": "string", "description": "City/place, e.g. Mohali."},
                "experience": {"type": "string", "description": "Experience range if given, e.g. '3 to 5 years'."},
                "time_range": {"type": "string", "enum": ["day", "week", "month"], "description": "day for last 24-48 hours, week otherwise."},
            },
            "required": ["role"],
        },
    },
}

FETCH_TOOL_SCHEMA: dict[str, Any] = {
    "type": "function",
    "function": {
        "name": "fetch_url",
        "description": "Fetch readable content of a specific public URL the user referenced or that search should open in depth.",
        "parameters": {
            "type": "object",
            "properties": {
                "url": {"type": "string", "description": "Full https URL from the conversation."},
            },
            "required": ["url"],
        },
    },
}

# Excel generation tool for downloadable .xlsx spreadsheets.
EXCEL_TOOL_SCHEMA: dict[str, Any] = {
    "type": "function",
    "function": {
        "name": "generate_excel",
        "description": (
            "Create a downloadable Excel .xlsx spreadsheet. Use when the user asks for Excel, a spreadsheet, "
            ".xls/.xlsx, or a table as a file. Populate headers and rows from the request and any prior tool "
            "results; use numbers (not strings) for numeric cells and keep the table concise."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "filename": {"type": "string", "description": "Safe .xlsx filename with no directories."},
                "sheet_title": {"type": "string", "description": "Worksheet tab name."},
                "headers": {
                    "type": "array",
                    "items": {},
                    "description": "Column headers, e.g. [\"Item\", \"Cost\"].",
                },
                "rows": {
                    "type": "array",
                    "items": {"type": "array", "items": {}},
                    "description": "Data rows aligned with headers; numbers stay numeric.",
                },
            },
            "required": ["headers", "rows"],
        },
    },
}

# Word generation tool for downloadable .docx documents.
DOCX_TOOL_SCHEMA: dict[str, Any] = {
    "type": "function",
    "function": {
        "name": "generate_docx",
        "description": (
            "Create a downloadable Word .docx document. Use when the user asks for Word, a .doc/.docx file, or a "
            "document file. The .docx opens in Word and Google Docs. Blocks may be strings or objects with "
            "type heading1, heading2, paragraph, or bullet plus text."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "filename": {"type": "string", "description": "Safe .docx filename with no directories."},
                "title": {"type": "string", "description": "Document title."},
                "blocks": {
                    "type": "array",
                    "items": {
                        "oneOf": [
                            {"type": "string"},
                            {
                                "type": "object",
                                "properties": {
                                    "type": {
                                        "type": "string",
                                        "enum": ["heading1", "heading2", "paragraph", "bullet"],
                                    },
                                    "text": {"type": "string"},
                                },
                                "required": ["text"],
                            },
                        ]
                    },
                    "description": "Ordered headings, paragraphs, and bullets.",
                },
            },
            "required": ["blocks"],
        },
    },
}

# PDF generation tool for downloadable documents with optional tables.
PDF_TOOL_SCHEMA: dict[str, Any] = {
    "type": "function",
    "function": {
        "name": "generate_pdf",
        "description": (
            "Create a downloadable PDF. Use when the user asks for a PDF file. Supply blocks like the Word tool "
            "and, when the content is tabular, table_headers plus table_rows in the same call."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "filename": {"type": "string", "description": "Safe .pdf filename with no directories."},
                "title": {"type": "string", "description": "Document title."},
                "blocks": DOCX_TOOL_SCHEMA["function"]["parameters"]["properties"]["blocks"],
                "table_headers": {
                    "type": "array",
                    "items": {},
                    "description": "Optional table column headers.",
                },
                "table_rows": {
                    "type": "array",
                    "items": {"type": "array", "items": {}},
                    "description": "Optional table data rows aligned with table_headers.",
                },
            },
            "required": ["title"],
        },
    },
}

# CSV generation tool for downloadable raw data files.
CSV_TOOL_SCHEMA: dict[str, Any] = {
    "type": "function",
    "function": {
        "name": "generate_csv",
        "description": (
            "Create a downloadable .csv data file. Use when the user asks for CSV or raw spreadsheet data; "
            "populate headers and rows from the request and prior tool results."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "filename": {"type": "string", "description": "Safe .csv filename with no directories."},
                "headers": {"type": "array", "items": {}, "description": "Column headers."},
                "rows": {
                    "type": "array",
                    "items": {"type": "array", "items": {}},
                    "description": "Data rows aligned with headers.",
                },
            },
            "required": ["headers", "rows"],
        },
    },
}

# Text generation tool for downloadable Markdown, text, and JSON files.
TEXT_TOOL_SCHEMA: dict[str, Any] = {
    "type": "function",
    "function": {
        "name": "generate_text",
        "description": (
            "Create a downloadable Markdown, plain-text, or JSON file. Use when the user asks for .md, .txt, "
            "or .json output. For JSON, content must be valid JSON text."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "filename": {"type": "string", "description": "Safe filename with the requested extension."},
                "title": {"type": "string", "description": "Optional title for Markdown/text files."},
                "format": {
                    "type": "string",
                    "enum": ["md", "markdown", "txt", "json"],
                    "description": "File format; default md.",
                },
                "content": {"type": "string", "description": "Complete file content."},
            },
            "required": ["content"],
        },
    },
}

TOOL_SCHEMAS: list[dict[str, Any]] = [
    SEARCH_TOOL_SCHEMA,
    WEATHER_TOOL_SCHEMA,
    STOCK_TOOL_SCHEMA,
    CURRENCY_TOOL_SCHEMA,
    TIME_TOOL_SCHEMA,
    FETCH_TOOL_SCHEMA,
    CALCULATOR_TOOL_SCHEMA,
    JOBS_TOOL_SCHEMA,
    EXCEL_TOOL_SCHEMA,
    DOCX_TOOL_SCHEMA,
    PDF_TOOL_SCHEMA,
    CSV_TOOL_SCHEMA,
    TEXT_TOOL_SCHEMA,
]


def _clean_document_cell(value: Any) -> tuple[bool, Any]:
    """Return one bounded scalar table cell, or mark nested values invalid."""
    if value is None or isinstance(value, bool):
        return True, value
    if isinstance(value, float):
        return True, value if math.isfinite(value) else str(value)
    if isinstance(value, int):
        return True, value
    if isinstance(value, str):
        return True, re.sub(r"\s+", " ", value).strip()[:500]
    return False, None


def _clean_document_table(
    headers: Any, rows: Any
) -> tuple[list[Any], list[list[Any]]] | None:
    """Validate model-supplied headers and rows into bounded table data."""
    if not isinstance(headers, list) or not headers or len(headers) > 20:
        return None
    if not isinstance(rows, list) or len(rows) > 200:
        return None
    clean_headers: list[Any] = []
    for index, header in enumerate(headers):
        valid, cell = _clean_document_cell(header)
        if not valid:
            return None
        clean_headers.append(cell if cell not in (None, "") else f"Column {index + 1}")
    clean_rows: list[list[Any]] = []
    for row in rows:
        if not isinstance(row, list) or len(row) > 20:
            return None
        clean_row: list[Any] = []
        for value in row:
            valid, cell = _clean_document_cell(value)
            if not valid:
                return None
            clean_row.append(cell)
        while len(clean_row) < len(clean_headers):
            clean_row.append("")
        clean_rows.append(clean_row)
    return clean_headers, clean_rows


def _clean_document_blocks(blocks: Any) -> list[dict[str, str]] | None:
    """Validate model-supplied document blocks into typed text blocks."""
    if not isinstance(blocks, list) or not blocks or len(blocks) > 100:
        return None
    cleaned: list[dict[str, str]] = []
    for block in blocks:
        if isinstance(block, str):
            kind, text = "paragraph", block
        elif isinstance(block, dict):
            kind = str(block.get("type") or "paragraph").strip().lower()
            if kind == "heading":
                kind = "heading1"
            if kind not in {"heading1", "heading2", "paragraph", "bullet"}:
                kind = "paragraph"
            text_value = block.get("text")
            if not isinstance(text_value, str):
                return None
            text = text_value
        else:
            return None
        text = re.sub(r"\s+", " ", text).strip()[:5000]
        if text:
            cleaned.append({"type": kind, "text": text})
    return cleaned or None


def _clean_document_filename(value: Any) -> str:
    """Keep a short model-supplied filename for the document builders to sanitize."""
    return re.sub(r"\s+", " ", str(value or "")).strip()[:120]


def _decision_from_tool_call(name: str, args: Any) -> SearchDecision | None:
    """Validate one model tool call into a dispatchable decision, or None."""
    if not isinstance(args, dict):
        return None
    if name == "tavily_search":
        query = re.sub(r"\s+", " ", str(args.get("query") or "")).strip()
        if len(query) < 3:
            return None
        topic = str(args.get("topic") or "general")
        if topic not in {"general", "news", "finance"}:
            topic = "general"
        time_range = args.get("time_range")
        if time_range not in {"day", "week", "month", "year", "d", "w", "m", "y"}:
            time_range = None
        domains_raw = args.get("include_domains") or []
        domains = [
            str(d).strip().lower()
            for d in domains_raw
            if isinstance(d, str) and str(d).strip().lower() in _ALLOWED_SEARCH_DOMAINS
        ][:5] if isinstance(domains_raw, list) else []
        return SearchDecision(
            query=query[:400],
            topic=topic,
            time_range=time_range,
            tool="tavily_search",
            arguments={"include_domains": domains},
        )
    if name == "get_weather":
        location = re.sub(r"\s+", " ", str(args.get("location") or "")).strip()
        if len(location) < 2:
            return None
        try:
            days = int(args.get("days") or 3)
        except (TypeError, ValueError):
            days = 3
        return SearchDecision(
            query=f"weather in {location}",
            tool="get_weather",
            arguments={"location": location[:120], "days": max(1, min(days, 7))},
        )
    if name == "get_stock_quote":
        symbol = str(args.get("symbol") or "").strip().upper()
        if not re.fullmatch(r"[A-Z0-9.\-]{1,16}", symbol):
            return None
        return SearchDecision(
            query=f"{symbol} stock quote",
            tool="get_stock_quote",
            arguments={"symbol": symbol},
        )
    if name == "convert_currency":
        try:
            amount = float(args.get("amount"))
        except (TypeError, ValueError):
            return None
        from_ccy = str(args.get("from_currency") or "").strip().upper()
        to_ccy = str(args.get("to_currency") or "").strip().upper()
        if not re.fullmatch(r"[A-Z]{3}", from_ccy) or not re.fullmatch(r"[A-Z]{3}", to_ccy):
            return None
        return SearchDecision(
            query=f"{amount:g} {from_ccy} to {to_ccy}",
            tool="convert_currency",
            arguments={"amount": amount, "from_currency": from_ccy, "to_currency": to_ccy},
        )
    if name == "get_current_time":
        tz_name = str(args.get("timezone") or "UTC").strip() or "UTC"
        return SearchDecision(
            query=f"current time in {tz_name}",
            tool="get_current_time",
            arguments={"timezone": tz_name[:60]},
        )
    if name == "calculate":
        expression = re.sub(r"\s+", " ", str(args.get("expression") or "")).strip()
        if not expression or len(expression) > 200 or not re.search(r"\d", expression):
            return None
        return SearchDecision(
            query=f"calculate {expression}",
            tool="calculate",
            arguments={"expression": expression},
        )
    if name == "get_jobs":
        role = re.sub(r"\s+", " ", str(args.get("role") or "")).strip()
        if len(role) < 2:
            return None
        location = re.sub(r"\s+", " ", str(args.get("location") or "")).strip()[:80]
        experience = re.sub(r"\s+", " ", str(args.get("experience") or "")).strip()[:60]
        time_range = args.get("time_range")
        if time_range not in {"day", "week", "month"}:
            time_range = "week"
        bits = [role, "jobs"]
        if location:
            bits.append(f"in {location}")
        if experience:
            bits.append(experience)
        return SearchDecision(
            query=" ".join(bits)[:400],
            tool="get_jobs",
            arguments={
                "role": role[:120],
                "location": location,
                "experience": experience,
                "time_range": time_range,
            },
        )
    if name in {"generate_excel", "generate_csv"}:
        table = _clean_document_table(args.get("headers"), args.get("rows"))
        if table is None:
            return None
        headers, rows = table
        filename = _clean_document_filename(args.get("filename"))
        if name == "generate_excel":
            sheet_title = re.sub(r"\s+", " ", str(args.get("sheet_title") or "")).strip()[:60]
            return SearchDecision(
                query=f"Creating Excel file {filename}".strip(),
                tool="generate_excel",
                arguments={
                    "filename": filename,
                    "sheet_title": sheet_title,
                    "headers": headers,
                    "rows": rows,
                },
            )
        return SearchDecision(
            query=f"Creating CSV file {filename}".strip(),
            tool="generate_csv",
            arguments={"filename": filename, "headers": headers, "rows": rows},
        )
    if name in {"generate_docx", "generate_doc", "generate_word"}:
        blocks = _clean_document_blocks(args.get("blocks"))
        if blocks is None:
            return None
        title = re.sub(r"\s+", " ", str(args.get("title") or "")).strip()[:200]
        return SearchDecision(
            query=f"Creating Word document {title}".strip(),
            tool="generate_docx",
            arguments={
                "filename": _clean_document_filename(args.get("filename")),
                "title": title,
                "blocks": blocks,
            },
        )
    if name == "generate_pdf":
        blocks = _clean_document_blocks(args.get("blocks")) if args.get("blocks") else []
        table = None
        if args.get("table_headers") is not None:
            table = _clean_document_table(
                args.get("table_headers"), args.get("table_rows") or []
            )
        if blocks is None:
            return None
        if not blocks and table is None:
            return None
        title = re.sub(r"\s+", " ", str(args.get("title") or "")).strip()[:200]
        table_headers, table_rows = table if table is not None else ([], [])
        return SearchDecision(
            query=f"Creating PDF {title}".strip(),
            tool="generate_pdf",
            arguments={
                "filename": _clean_document_filename(args.get("filename")),
                "title": title,
                "blocks": blocks,
                "table_headers": table_headers,
                "table_rows": table_rows,
            },
        )
    if name == "generate_text":
        file_format = str(args.get("format") or "md").strip().lower()
        if file_format not in {"md", "markdown", "txt", "json"}:
            return None
        content = str(args.get("content") or "")
        if not content.strip() or len(content) > 50_000:
            return None
        if file_format == "json":
            try:
                json.loads(content)
            except (TypeError, ValueError):
                return None
        filename = _clean_document_filename(args.get("filename"))
        title = re.sub(r"\s+", " ", str(args.get("title") or "")).strip()[:200]
        return SearchDecision(
            query=f"Creating {file_format.upper()} file {filename}".strip(),
            tool="generate_text",
            arguments={
                "filename": filename,
                "title": title,
                "format": file_format,
                "content": content,
            },
        )
    if name == "fetch_url":
        url = str(args.get("url") or "").strip()
        if not url.startswith("https://") or len(url) > 2000:
            return None
        return SearchDecision(
            query=url,
            tool="fetch_url",
            arguments={"url": url},
        )
    return None


class LLMClient(Protocol):
    """Streaming interface both model adapters implement."""
    provider_name: str
    model: str

    def stream(
        self, messages: list[dict[str, str]], *, max_tokens: int | None = None
    ) -> AsyncIterator[dict[str, Any]]:
        """Yield text deltas and a final usage chunk for one prompt."""
        ...

    async def decide_search(
        self, messages: list[dict[str, str]]
    ) -> SearchDecision | None:
        """Decide whether this turn needs live web search, and with what query."""
        ...


def estimate_tokens(text: str) -> int:
    """Rough token estimate (~4 chars/token) for budgets."""
    if not text:
        return 0
    return max(1, math.ceil(len(text) / 4))


def estimate_messages_tokens(messages: list[dict[str, str]]) -> int:
    """Estimate the token cost of a whole prompt."""
    return sum(estimate_tokens(str(message.get("content", ""))) for message in messages)


async def collect_stream(
    llm: LLMClient,
    messages: list[dict[str, str]],
    *,
    max_tokens: int | None = None,
    on_first_token: Any = None,
) -> tuple[str, dict[str, int]]:
    """Drain a stream into full text + usage (used for summaries/actions)."""
    pieces: list[str] = []
    usage = {"input_tokens": 0, "output_tokens": 0}
    got_usage = False
    started_at = time.perf_counter()
    first_token_seen = False
    try:
        async for chunk in llm.stream(messages, max_tokens=max_tokens):
            if chunk.get("type") == "text":
                text = str(chunk.get("text") or "")
                if text:
                    if not first_token_seen:
                        first_token_seen = True
                        if callable(on_first_token):
                            on_first_token(
                                int((time.perf_counter() - started_at) * 1000)
                            )
                    pieces.append(text)
            elif chunk.get("type") == "usage":
                raw = chunk.get("usage") or {}
                usage = {
                    "input_tokens": int(raw.get("input_tokens", 0)),
                    "output_tokens": int(raw.get("output_tokens", 0)),
                }
                got_usage = True
    except LLMError as exc:
        if not exc.partial_text:
            exc.partial_text = "".join(pieces)
        raise
    except Exception as exc:  # noqa: BLE001
        raise LLMError(
            f"Model stream failed: {exc}", partial_text="".join(pieces)
        ) from exc
    text = "".join(pieces)
    if not got_usage or (usage["input_tokens"] == 0 and usage["output_tokens"] == 0):
        usage = {
            "input_tokens": estimate_messages_tokens(messages),
            "output_tokens": estimate_tokens(text),
        }
    return text, usage


def _extract_project(user_text: str) -> str:
    """Guess the trip origin city from the user's wording (mock only)."""
    match = re.search(r"\bfrom\s+([A-Za-z][A-Za-z ]{1,30}?)(?:[.,!?]|$)", user_text)
    if match:
        return match.group(1).strip().title()
    return "Delhi"


def _extract_destination(user_text: str) -> str:
    """Guess the chosen destination from the user's wording (mock only)."""
    match = re.search(r"\bfor\s+([A-Za-z][A-Za-z ]{1,30})", user_text)
    if match:
        return match.group(1).strip().rstrip(".,!?").title()
    return "Rishikesh"


def _mock_number_or_text(value: str) -> Any:
    """Convert a numeric mock table cell to a number and keep other cells as text."""
    text = value.strip()
    if re.fullmatch(r"-?\d+", text):
        return int(text)
    if re.fullmatch(r"-?\d+\.\d+", text):
        return float(text)
    return text


def _mock_table_from_text(user_text: str) -> tuple[list[Any], list[list[Any]]]:
    """Parse simple mock headers/rows from the prompt, or return a small sample table."""
    headers_match = re.search(r"(?:columns?|headers?)\s*[:=]\s*([^;\n]+)", user_text, flags=re.I)
    rows_match = re.search(r"rows?\s*[:=]\s*(.+)$", user_text, flags=re.I | re.S)
    if headers_match:
        headers: list[Any] = [
            _mock_number_or_text(part)
            for part in re.split(r",|\band\b", headers_match.group(1), flags=re.I)
            if part.strip()
        ] or ["Item", "Details"]
    else:
        headers = ["Item", "Details", "Notes"]
    rows: list[list[Any]] = []
    if rows_match:
        for row_text in re.split(r"\||;", rows_match.group(1).strip()):
            cells = [_mock_number_or_text(part) for part in row_text.split(",") if part.strip() != ""]
            if cells:
                rows.append(cells)
    if not rows:
        topic = re.sub(r"\s+", " ", user_text).strip()[:160]
        rows = [[topic, "Generated from your request", "Review and edit as needed"]]
    return headers, rows


def _mock_document_decision(user_text: str) -> SearchDecision | None:
    """Recognize explicit offline document requests and build a sample generation call."""
    lowered = user_text.lower()
    if not re.search(r"\b(make|create|generate|export|convert|turn|save|prepare|download)\b", lowered):
        return None
    filename_match = re.search(
        r"([A-Za-z0-9][A-Za-z0-9._-]{0,100}?\.(?:xlsx|xls|docx|doc|pdf|csv|md|markdown|txt|json))\b",
        user_text,
        flags=re.I,
    )
    filename = filename_match.group(1) if filename_match else ""
    extension = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    title = filename.rsplit(".", 1)[0].replace("-", " ").replace("_", " ").strip().title() if filename else "Generated document"
    prompt_text = re.sub(r"\s+", " ", user_text).strip()
    blocks = [
        {"type": "heading1", "text": "Overview"},
        {"type": "paragraph", "text": prompt_text},
        {"type": "bullet", "text": "Replace this mock sample content with your final details."},
    ]
    if extension in {"xlsx", "xls"} or re.search(r"\b(xlsx|xls|excel|spreadsheet)\b", lowered):
        headers, rows = _mock_table_from_text(user_text)
        return _decision_from_tool_call(
            "generate_excel",
            {
                "filename": filename or "generated.xlsx",
                "sheet_title": title,
                "headers": headers,
                "rows": rows,
            },
        )
    if extension in {"docx", "doc"} or re.search(r"\b(docx|word\s+(?:document|file|doc))\b", lowered) or re.search(r"\.doc\b", lowered):
        return _decision_from_tool_call(
            "generate_docx",
            {"filename": filename or "generated.docx", "title": title, "blocks": blocks},
        )
    if extension == "pdf" or re.search(r"\bpdf\b", lowered):
        headers, rows = _mock_table_from_text(user_text)
        return _decision_from_tool_call(
            "generate_pdf",
            {
                "filename": filename or "generated.pdf",
                "title": title,
                "blocks": blocks,
                "table_headers": headers,
                "table_rows": rows,
            },
        )
    if extension == "csv" or re.search(r"\bcsv\b", lowered):
        headers, rows = _mock_table_from_text(user_text)
        return _decision_from_tool_call(
            "generate_csv",
            {"filename": filename or "generated.csv", "headers": headers, "rows": rows},
        )
    if extension == "json" or re.search(r"\bjson\b", lowered):
        return _decision_from_tool_call(
            "generate_text",
            {
                "filename": filename or "generated.json",
                "format": "json",
                "content": json.dumps({"request": user_text}, ensure_ascii=False, indent=2),
            },
        )
    if extension == "txt" or re.search(r"(\.txt\b|text\s+file)", lowered):
        return _decision_from_tool_call(
            "generate_text",
            {
                "filename": filename or "generated.txt",
                "title": title,
                "format": "txt",
                "content": user_text,
            },
        )
    if extension in {"md", "markdown"} or re.search(r"(\bmarkdown\b|\.md\b)", lowered):
        return _decision_from_tool_call(
            "generate_text",
            {
                "filename": filename or "generated.md",
                "title": title,
                "format": "md",
                "content": user_text,
            },
        )
    return None


class MockLLM:
    """Deterministic offline provider for tests, layout checks, and demos."""

    provider_name = "mock"

    def __init__(
        self,
        *,
        catalog_id: str = CATALOG_ID_DEFAULT,
        delay: float = 0.0,
        model: str = "mock-gpt-oss-120b",
    ) -> None:
        """Configure the fake model with catalog id and pacing."""
        self.catalog_id = catalog_id
        self.delay = delay
        self.model = model

    def _trip_a2ui(self, origin: str) -> list[dict[str, Any]]:
        """Build the demo trip-planning card messages."""
        components = [
            {"id": "root", "component": "Column", "children": ["trip_card"], "gap": "md"},
            {"id": "trip_card", "component": "Card", "child": "trip_body", "tone": "plain"},
            {
                "id": "trip_body",
                "component": "Column",
                "children": [
                    "trip_title",
                    "trip_subtitle",
                    "destinations",
                    "trip_actions",
                ],
                "gap": "md",
            },
            {
                "id": "trip_title",
                "component": "Text",
                "text": f"Weekend Getaway from {origin}",
                "variant": "h2",
            },
            {
                "id": "trip_subtitle",
                "component": "Text",
                "text": "Choose a destination to see a detailed plan.",
                "variant": "caption",
            },
            {
                "id": "destinations",
                "component": "ChoiceCards",
                "options": [
                    {
                        "id": "rishikesh",
                        "title": "Rishikesh",
                        "subtitle": "Nature · Adventure · Cafés",
                        "meta": "Uttarakhand",
                        "accent": "emerald",
                        "art": "river",
                    },
                    {
                        "id": "mussoorie",
                        "title": "Mussoorie",
                        "subtitle": "Hills · Scenic · Food",
                        "meta": "Uttarakhand",
                        "accent": "amber",
                        "art": "ridge",
                    },
                    {
                        "id": "nainital",
                        "title": "Nainital",
                        "subtitle": "Lakes · Nature · Relax",
                        "meta": "Uttarakhand",
                        "accent": "blue",
                        "art": "lake",
                    },
                ],
                "value": {"@path": "/selectedDestination"},
            },
            {
                "id": "trip_actions",
                "component": "Row",
                "children": ["btn_itinerary", "btn_compare"],
                "gap": "sm",
                "wrap": True,
            },
            {
                "id": "btn_itinerary",
                "component": "Button",
                "label": "Show 2-Day Itinerary",
                "variant": "primary",
                "action": {
                    "event": {
                        "name": "show_itinerary",
                        "context": {
                            "destination": {"@path": "/selectedDestination"},
                            "origin": origin,
                        },
                    }
                },
            },
            {
                "id": "btn_compare",
                "component": "Button",
                "label": "Compare Options",
                "variant": "secondary",
                "action": {
                    "event": {
                        "name": "compare_options",
                        "context": {
                            "destination": {"@path": "/selectedDestination"},
                            "origin": origin,
                        },
                    }
                },
            },
        ]
        return [
            {
                "version": A2UI_VERSION,
                "createSurface": {
                    "surfaceId": "trip_plan",
                    "catalogId": self.catalog_id,
                    "sendDataModel": False,
                },
            },
            {
                "version": A2UI_VERSION,
                "updateComponents": {
                    "surfaceId": "trip_plan",
                    "components": components,
                },
            },
            {
                "version": A2UI_VERSION,
                "updateDataModel": {
                    "surfaceId": "trip_plan",
                    "path": "/",
                    "value": {"selectedDestination": "rishikesh"},
                },
            },
        ]

    def _reply_for_chat(self, messages: list[dict[str, str]]) -> str:
        """Pick a deterministic demo reply based on the last user text."""
        user_text = ""
        for message in reversed(messages):
            if message.get("role") == "user":
                user_text = message.get("content", "")
                break
        lowered = user_text.lower()
        tool_context = "\n".join(
            str(message.get("content", ""))
            for message in messages
            if message.get("role") == "system"
        )
        file_match = re.search(r"downloadable file named ([A-Za-z0-9._-]+)", tool_context)
        if file_match:
            return (
                f"I created **{file_match.group(1)}** for you. "
                "Use the download card below to save it."
            )
        if "itinerary" in lowered:
            destination = _extract_destination(user_text)
            return (
                f"Here's a relaxed 2-day plan for {destination}:\n\n"
                "**Day 1 — Arrive and settle in.** Check in, take a short walk by the river or lake, "
                "and keep the evening light with a local café dinner.\n\n"
                "**Day 2 — Explore early, leave unhurried.** Start with a morning viewpoint or walk, "
                "try a small adventure activity if you're in the mood, and head back after lunch.\n\n"
                "Want me to turn this into a packing list or compare it with another option?"
            )
        if "compare" in lowered:
            return (
                "Here's a quick comparison of the three options:\n\n"
                "- **Rishikesh** — river views, rafting, and plenty of cafés. Best if you want a mix of "
                "adventure and relaxed food stops.\n"
                "- **Mussoorie** — hill walks, bakeries, and cool air. Best for an easy scenic break.\n"
                "- **Nainital** — lake boating and viewpoints. Best for a slower, calmer pace.\n\n"
                "Pick the mood you're after and I can turn it into a short itinerary."
            )
        if any(word in lowered for word in ("weekend", "trip", "getaway")):
            origin = _extract_project(user_text)
            a2ui = json.dumps(self._trip_a2ui(origin), ensure_ascii=False)
            return (
                f"Great! Here's a weekend trip plan from {origin} that balances nature, "
                "adventure, and good food. I've picked a few curated options for you:\n\n"
                f"```a2ui\n{a2ui}\n```"
            )
        if "mongodb" in lowered and "index" in lowered:
            return (
                "MongoDB indexes work like a lookup table for queries:\n\n"
                "- A **single-field index** speeds up filters and sorts on one field.\n"
                "- A **compound index** follows the order of its fields, so prefix fields matter most.\n"
                "- A **unique index** enforces uniqueness — great for `email` or `thread_id`.\n"
                "- Keep indexes aligned with real query patterns; every extra index adds write cost.\n\n"
                "For a chat app, typical indexes are: unique thread IDs, threads by `(user_id, updated_at)`, "
                "and messages by `(thread_id, created_at)`."
            )
        snippet = user_text.strip().replace("\n", " ")[:240]
        return (
            "I'm running in offline mock mode, so this is a deterministic demo reply. "
            f"You said: \"{snippet}\". Add `GROQ_API_KEY` to switch to `openai/gpt-oss-120b`."
        )

    def _bullets_from_thread_summary(self, combined: str) -> str:
        """Merge thread bullets into global-summary bullets (mock)."""
        categories = [
            "Likes / preferences",
            "Dislikes / avoid",
            "Goals & ongoing work",
            "Goals / tasks",
            "Constraints / context",
            "Decisions",
            "Open loops",
        ]
        collected: dict[str, list[str]] = {label: [] for label in categories}
        order: list[str] = []
        pattern = re.compile(
            r"\*\*(" + "|".join(re.escape(label) for label in categories) + r"):\*\*\s*([^\n]+)"
        )
        for label, value in pattern.findall(combined):
            value = re.sub(r"\s+", " ", value).strip(" ;")
            if not value or value.lower().startswith("no durable facts"):
                continue
            normalized = "Goals & ongoing work" if label == "Goals / tasks" else label
            if normalized not in order:
                order.append(normalized)
            if value not in collected[normalized]:
                collected[normalized].append(value)
        if not order:
            return "- **No durable facts yet.**"
        lines = []
        for label in order:
            joined = "; ".join(collected[label])
            if len(joined) > 220:
                joined = joined[:219].rstrip() + "…"
            lines.append(f"- **{label}:** {joined}")
        return "\n".join(lines[:12])

    def _reply_for_summary(self, combined: str) -> str:
        """Produce targeted bullet summaries offline (mock)."""
        if "TASK: THREAD_SUMMARY" in combined:
            conversation = combined.split("Conversation:", 1)[-1]
            raw_lines = [
                line.strip()
                for line in conversation.splitlines()
                if line.strip()
            ]
            cleaned_lines: list[str] = []
            for line in raw_lines:
                if line.startswith(("TASK:", "Thread title:", "Message count:", "Existing summary:")):
                    continue
                if line.startswith(("{", "```", "[", "|")):
                    continue
                line = re.sub(r"^(?:user|assistant):\s*", "", line, flags=re.I)
                line = re.sub(r"\s+", " ", line).strip()
                if line:
                    cleaned_lines.append(line)
            joined = " ".join(cleaned_lines)
            lowered = joined.lower()
            bullets: list[str] = []

            likes: list[str] = []
            for keyword, label in (
                ("nature", "nature"),
                ("adventure", "adventure"),
                ("good food", "good food"),
                ("food", "good food"),
                ("café", "cafés"),
                ("cafe", "cafés"),
                ("lake", "lakes"),
                ("hill", "hills"),
                ("quiet", "calm trips"),
                ("calm", "calm trips"),
            ):
                if keyword in lowered and label not in likes:
                    likes.append(label)
            for phrase in re.findall(
                r"(?:i like|i love|i prefer|i enjoy)\s+([^.!?\n]+)", joined, flags=re.I
            ):
                snippet = phrase.strip()[:80]
                if snippet and snippet not in likes:
                    likes.append(snippet)
            if likes:
                bullets.append("- **Likes / preferences:** " + "; ".join(likes))

            dislikes: list[str] = []
            for phrase in re.findall(
                r"(?:i don't like|i do not like|i dislike|i hate|avoid)\s+([^.!?\n]+)",
                joined,
                flags=re.I,
            ):
                snippet = phrase.strip()[:80]
                if snippet and snippet not in dislikes:
                    dislikes.append(snippet)
            if dislikes:
                bullets.append("- **Dislikes / avoid:** " + "; ".join(dislikes))

            goals: list[str] = []
            if "weekend" in lowered or "trip" in lowered or "getaway" in lowered:
                goals.append("plan a weekend trip")
            if "itinerary" in lowered:
                destination_match = re.search(
                    r"itinerary for ([A-Za-z][A-Za-z ]{1,30})", joined, flags=re.I
                )
                destination = destination_match.group(1).strip().title() if destination_match else ""
                goals.append(
                    f"get 2-day itinerary for {destination}" if destination else "get 2-day itinerary"
                )
            if "compare" in lowered:
                goals.append("compare options")
            if "mongodb" in lowered and "index" in lowered:
                goals.append("understand MongoDB indexes")
            if goals:
                bullets.append(
                    "- **Goals / tasks:** " + "; ".join(dict.fromkeys(goals))
                )

            context: list[str] = []
            origin_match = re.search(r"\bfrom ([A-Z][A-Za-z]+)\b", joined)
            if origin_match:
                context.append(f"starts from {origin_match.group(1)}")
            if "delhi" in lowered and not origin_match:
                context.append("near Delhi")
            if "kid friendly" in lowered:
                context.append("kid friendly")
            if "backpack" in lowered or "budget" in lowered:
                context.append("budget conscious")
            if context:
                bullets.append(
                    "- **Constraints / context:** " + "; ".join(dict.fromkeys(context))
                )

            decisions: list[str] = []
            for match in re.findall(
                r"itinerary for ([A-Za-z][A-Za-z ]{1,30})", joined, flags=re.I
            ):
                name = match.group(1).strip().title()
                if name and f"selected {name}" not in decisions:
                    decisions.append(f"selected {name}")
            if decisions:
                bullets.append("- **Decisions:** " + "; ".join(decisions))

            if not bullets:
                return "- **No durable facts yet.**"
            if ("weekend" in lowered or "trip" in lowered) and not decisions:
                bullets.append("- **Open loops:** choose a destination; compare options")
            return "\n".join(bullets[:12])
        if "TASK: GLOBAL_SUMMARY" in combined:
            return self._bullets_from_thread_summary(combined)
        return "Summary unavailable."

    def _suggestions_for_chat(self, messages: list[dict[str, str]], response: str) -> list[str]:
        """Pick 3 demo follow-ups that match the canned reply just given."""
        user_text = ""
        for message in reversed(messages):
            if message.get("role") == "user":
                user_text = message.get("content", "")
                break
        lowered = user_text.lower()
        if "itinerary" in lowered or "2-day plan for" in response:
            return [
                "Make a packing list for the trip",
                "Compare this with Mussoorie",
                "Plan a budget-friendly version",
            ]
        if "compare" in lowered:
            return [
                "Show the 2-day itinerary for Rishikesh",
                "Which option is best for food?",
                "Plan a trip to Nainital instead",
            ]
        if any(word in lowered for word in ("weekend", "trip", "getaway")):
            return [
                "Show the 2-day itinerary for Rishikesh",
                "Compare the three destinations",
                "Plan a budget-friendly version under ₹10,000",
            ]
        if "mongodb" in lowered and "index" in lowered:
            return [
                "Show a compound index example in MongoDB",
                "When should I avoid too many indexes?",
                "How do indexes affect write performance?",
            ]
        return [
            "Explain that in simpler words",
            "Give me a practical example",
            "What should I do next?",
        ]

    async def decide_search(
        self, messages: list[dict[str, str]]
    ) -> SearchDecision | None:
        """Heuristic demo decision: trigger on words that imply fresh facts."""
        user_text = ""
        for message in reversed(messages):
            if message.get("role") == "user":
                user_text = message.get("content", "")
                break
        lowered = user_text.lower()
        document_decision = _mock_document_decision(user_text)
        if document_decision is not None:
            return document_decision
        if "weather" in lowered:
            match = re.search(
                r"weather (?:in|for|at) ([A-Za-z][A-Za-z ]{1,30})", user_text, flags=re.I
            )
            if match:
                location = match.group(1).strip().rstrip("?.!,")
                return _decision_from_tool_call(
                    "get_weather", {"location": location, "days": 3}
                )
            return None
        if "what time" in lowered or "current time" in lowered or "what day is" in lowered:
            return _decision_from_tool_call("get_current_time", {"timezone": "UTC"})
        arithmetic = re.search(r"\d\s*(?:\+|\-|\*|/|//|%|\*\*)\s*\d", user_text)
        if arithmetic and any(w in lowered for w in ("calculate", "what is", "compute", "solve")):
            expr_match = re.search(r"[\d\s()+\-*/%.]+", user_text)
            if expr_match:
                return _decision_from_tool_call(
                    "calculate", {"expression": expr_match.group(0).strip()}
                )
        if "job" in lowered and any(w in lowered for w in ("hiring", "jobs in", "job in", "opening")):
            role_match = re.search(
                r"(?:for|as) (?:a |an )?([A-Za-z][A-Za-z ]{1,30}?)(?:\s+developer|\s+engineer|\s+jobs|\s+in\s|\?|$)",
                user_text,
                flags=re.I,
            )
            role = role_match.group(1).strip() if role_match else "Developer"
            loc_match = re.search(r"\bin ([A-Za-z][A-Za-z ]{1,30})", user_text, flags=re.I)
            location = loc_match.group(1).strip().rstrip("?.!,") if loc_match else ""
            return _decision_from_tool_call(
                "get_jobs",
                {"role": role, "location": location, "time_range": "week"},
            )
        symbol_match = re.search(
            r"(?:stock|share) price (?:of|for) ([A-Za-z0-9.\-]{1,16})", user_text, flags=re.I
        )
        if symbol_match:
            return _decision_from_tool_call(
                "get_stock_quote", {"symbol": symbol_match.group(1)}
            )
        triggers = (
            "latest",
            "current",
            "today",
            "news",
            "weather",
            "price",
            "stock",
            "recent",
            "breaking",
            "this week",
            "this month",
            "who won",
            "election",
            "score",
        )
        if not any(word in lowered for word in triggers):
            return None
        topic = "news" if any(w in lowered for w in ("news", "today", "breaking")) else "general"
        time_range = "week" if ("this week" in lowered or "today" in lowered) else None
        return SearchDecision(query=user_text.strip()[:400], topic=topic, time_range=time_range)

    async def stream(
        self, messages: list[dict[str, str]], *, max_tokens: int | None = None
    ) -> AsyncIterator[dict[str, Any]]:
        """Replay the canned reply in small chunks like a real stream."""
        combined = "\n".join(str(message.get("content", "")) for message in messages)
        if "TASK: THREAD_SUMMARY" in combined or "TASK: GLOBAL_SUMMARY" in combined:
            response = self._reply_for_summary(combined)
        else:
            response = self._reply_for_chat(messages)
            suggestions = self._suggestions_for_chat(messages, response)
            response = (
                response
                + "\n\n```suggestions\n"
                + json.dumps(suggestions, ensure_ascii=False)
                + "\n```"
            )
        chunk_size = 28
        for index in range(0, len(response), chunk_size):
            if self.delay:
                await asyncio.sleep(self.delay)
            yield {"type": "text", "text": response[index : index + chunk_size]}
        yield {
            "type": "usage",
            "usage": {
                "input_tokens": estimate_messages_tokens(messages),
                "output_tokens": estimate_tokens(response),
            },
        }


class GroqLLM:
    """Live Groq streaming via its OpenAI-compatible API."""
    provider_name = "groq"

    def __init__(self, settings: Settings) -> None:
        """Check the key/reasoning setting and remember the Groq endpoint."""
        if not settings.groq_api_key.strip():
            raise LLMError("GROQ_API_KEY is required when LLM_PROVIDER=groq")
        effort = settings.groq_reasoning_effort.strip().lower()
        if effort and effort not in {"low", "medium", "high"}:
            raise LLMError("GROQ_REASONING_EFFORT must be low, medium, or high")
        self.settings = settings
        self.model = settings.groq_model
        self._effort = effort
        self._base_url = settings.groq_base_url.rstrip("/")

    async def decide_search(
        self, messages: list[dict[str, str]]
    ) -> SearchDecision | None:
        """Ask Groq (non-streaming) whether this turn needs any tool call."""
        payload: dict[str, Any] = {
            "model": self.model,
            "messages": messages,
            "stream": False,
            "temperature": 0.0,
            "max_completion_tokens": 4096,
            "tools": TOOL_SCHEMAS,
            "tool_choice": "auto",
            "parallel_tool_calls": False,
        }
        if self._effort:
            payload["reasoning_effort"] = self._effort
        headers = {
            "Authorization": f"Bearer {self.settings.groq_api_key.strip()}",
            "Content-Type": "application/json",
        }
        timeout = httpx.Timeout(30.0, connect=10.0, write=10.0, pool=5.0)
        try:
            async with httpx.AsyncClient(timeout=timeout) as client:
                response = await client.post(
                    f"{self._base_url}/chat/completions", headers=headers, json=payload
                )
        except httpx.HTTPError as exc:
            raise LLMError("Groq search-decision request failed") from exc
        if response.status_code >= 400:
            logger.warning(
                "groq_search_decision_failed status=%s model=%s",
                response.status_code,
                self.model,
            )
            raise LLMError(f"Groq search decision failed with HTTP {response.status_code}")
        try:
            data = response.json()
        except ValueError as exc:
            raise LLMError("Groq search decision returned invalid JSON") from exc
        choices = data.get("choices") or [] if isinstance(data, dict) else []
        if not choices:
            return None
        message = choices[0].get("message") or {}
        tool_calls = message.get("tool_calls") or []
        if not tool_calls:
            return None
        function = tool_calls[0].get("function") or {}
        try:
            args = json.loads(str(function.get("arguments") or "{}"))
        except json.JSONDecodeError:
            return None
        return _decision_from_tool_call(str(function.get("name") or ""), args)

    async def stream(
        self, messages: list[dict[str, str]], *, max_tokens: int | None = None
    ) -> AsyncIterator[dict[str, Any]]:
        """Stream Groq chat completions, yielding text deltas + usage."""
        payload: dict[str, Any] = {
            "model": self.model,
            "messages": messages,
            "stream": True,
            "temperature": self.settings.groq_temperature,
            "max_completion_tokens": int(
                max_tokens or self.settings.groq_max_completion_tokens
            ),
        }
        if self._effort:
            payload["reasoning_effort"] = self._effort
        headers = {
            "Authorization": f"Bearer {self.settings.groq_api_key.strip()}",
            "Content-Type": "application/json",
        }
        timeout = httpx.Timeout(
            self.settings.groq_timeout_seconds, connect=10.0, write=20.0, pool=10.0
        )
        usage: dict[str, int] | None = None
        try:
            async with httpx.AsyncClient(timeout=timeout) as client:
                async with client.stream(
                    "POST",
                    f"{self._base_url}/chat/completions",
                    headers=headers,
                    json=payload,
                ) as response:
                    if response.status_code >= 400:
                        await response.aread()
                        logger.warning(
                            "groq_request_failed status=%s model=%s",
                            response.status_code,
                            self.model,
                        )
                        raise LLMError(
                            f"Groq API request failed with HTTP {response.status_code}"
                        )
                    async for line in response.aiter_lines():
                        line = line.strip()
                        if not line or not line.startswith("data:"):
                            continue
                        data = line[5:].strip()
                        if not data or data == "[DONE]":
                            if data == "[DONE]":
                                break
                            continue
                        try:
                            event = json.loads(data)
                        except json.JSONDecodeError:
                            continue
                        if not isinstance(event, dict):
                            continue
                        if "error" in event:
                            raise LLMError("Groq returned an error response")
                        usage_block = event.get("usage")
                        if isinstance(usage_block, dict):
                            usage = {
                                "input_tokens": int(usage_block.get("prompt_tokens", 0)),
                                "output_tokens": int(
                                    usage_block.get("completion_tokens", 0)
                                ),
                            }
                        choices = event.get("choices") or []
                        if not choices:
                            continue
                        delta = choices[0].get("delta") or {}
                        content = delta.get("content")
                        if isinstance(content, str) and content:
                            yield {"type": "text", "text": content}
        except httpx.HTTPError as exc:
            logger.warning("groq_transport_error model=%s error=%s", self.model, exc)
            raise LLMError("Groq API request failed") from exc
        if usage is None or (
            usage["input_tokens"] == 0 and usage["output_tokens"] == 0
        ):
            usage = {
                "input_tokens": estimate_messages_tokens(messages),
                "output_tokens": 0,
            }
        yield {"type": "usage", "usage": usage}


def create_llm(settings: Settings) -> LLMClient:
    """Build the model client the settings ask for."""
    provider = settings.resolved_provider()
    if provider == "groq":
        return GroqLLM(settings)
    if provider == "mock":
        return MockLLM(
            catalog_id=settings.a2ui_catalog_id,
            delay=0.0 if settings.app_env == "test" else 0.012,
        )
    raise LLMError(f"Unsupported LLM provider: {provider}")
