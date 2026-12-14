"""Render the startup and query flow diagrams as SVG.

Both diagrams use the same paper-and-ink visual language as the UI and
the cache benchmark chart. Run from the project root:

    python scripts/render_flows.py

Writes docs/flow-startup.svg and docs/flow-query.svg.
"""

from __future__ import annotations

from pathlib import Path

WIDTH = 900
MARGIN = 60
CARD_W = WIDTH - 2 * MARGIN
TEXT_X = MARGIN + 78
TEXT_W = CARD_W - 98
TITLE_Y = 44
START_Y = 96
GAP = 26
FOOTER = 44

INK = "#171410"
PAPER = "#fffdf6"
PAPER_2 = "#f3eee3"
MUTED = "#6f675a"
ORANGE = "#ff4d00"
YELLOW = "#ffc700"
LIME = "#b9e62e"
VIOLET = "#6c4cf1"
FONT_DISPLAY = "Archivo Black, Arial Black, sans-serif"
FONT_MONO = "Space Mono, Consolas, monospace"


def esc(text: str) -> str:
    return (
        text.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
    )


def card_height(details: list[str]) -> int:
    return 64 + (len(details) - 1) * 19


def card(y: int, index: int, step: dict) -> str:
    details = step["details"]
    height = card_height(details)
    accent = step["accent"]
    parts = [
        f'<rect x="{MARGIN + 4}" y="{y + 4}" width="{CARD_W}" height="{height}" '
        f'fill="{INK}"/>',
        f'<rect x="{MARGIN}" y="{y}" width="{CARD_W}" height="{height}" '
        f'fill="{PAPER}" stroke="{INK}" stroke-width="2.5"/>',
        f'<rect x="{MARGIN}" y="{y}" width="9" height="{height}" fill="{accent}"/>',
        f'<rect x="{MARGIN + 18}" y="{y + (height - 42) / 2:.1f}" width="42" '
        f'height="42" fill="{INK}"/>',
        f'<text x="{MARGIN + 39}" y="{y + (height - 42) / 2 + 29:.1f}" '
        f'text-anchor="middle" font-family="{FONT_DISPLAY}" font-size="18" '
        f'fill="{YELLOW}">{index:02d}</text>',
        f'<text x="{TEXT_X}" y="{y + 28}" font-family="{FONT_DISPLAY}" '
        f'font-size="15" fill="{INK}" letter-spacing="0.2">{esc(step["title"])}</text>',
    ]
    for line_no, detail in enumerate(details):
        parts.append(
            f'<text x="{TEXT_X}" y="{y + 50 + line_no * 19}" '
            f'font-family="{FONT_MONO}" font-size="12.5" fill="{MUTED}">'
            f"{esc(detail)}</text>"
        )
    return "".join(parts)


def branch_card(y: int, index: int, step: dict) -> str:
    height = 148
    parts = [
        f'<rect x="{MARGIN + 4}" y="{y + 4}" width="{CARD_W}" height="{height}" '
        f'fill="{INK}" opacity="0.9"/>',
        f'<rect x="{MARGIN}" y="{y}" width="{CARD_W}" height="{height}" '
        f'fill="{INK}" stroke="{INK}" stroke-width="2.5"/>',
        f'<rect x="{MARGIN + 18}" y="{y + 18}" width="42" height="42" '
        f'fill="{LIME}"/>',
        f'<text x="{MARGIN + 39}" y="{y + 47}" text-anchor="middle" '
        f'font-family="{FONT_DISPLAY}" font-size="18" fill="{INK}">'
        f"{index:02d}</text>",
        f'<text x="{TEXT_X}" y="{y + 32}" font-family="{FONT_DISPLAY}" '
        f'font-size="15" fill="{PAPER}" letter-spacing="0.2">'
        f'{esc(step["title"])}</text>',
        f'<text x="{TEXT_X}" y="{y + 50}" font-family="{FONT_MONO}" '
        f'font-size="12.5" fill="#b8b09c">'
        f"{esc(step['details'][0])}</text>",
    ]
    rows = step["rows"]
    for row_no, (label, colour, detail) in enumerate(rows):
        row_y = y + 64 + row_no * 26
        width = 12 + len(label) * 7.2
        parts.append(
            f'<rect x="{TEXT_X}" y="{row_y}" width="{width:.0f}" height="19" '
            f'fill="{colour}" stroke="{PAPER}" stroke-width="1.2"/>'
            f'<text x="{TEXT_X + width / 2:.1f}" y="{row_y + 14}" '
            f'text-anchor="middle" font-family="{FONT_MONO}" font-size="11.5" '
            f'font-weight="700" fill="{INK}">{esc(label)}</text>'
            f'<text x="{TEXT_X + width + 14:.1f}" y="{row_y + 14}" '
            f'font-family="{FONT_MONO}" font-size="12.5" fill="{PAPER}">'
            f"{esc(detail)}</text>"
        )
    return "".join(parts)


def arrow(y_from: int, y_to: int) -> str:
    x = MARGIN + 39
    return (
        f'<line x1="{x}" y1="{y_from + 4}" x2="{x}" y2="{y_to - 9}" '
        f'stroke="{INK}" stroke-width="2.5"/>'
        f'<path d="M{x - 6} {y_to - 11} L{x} {y_to - 1} L{x + 6} {y_to - 11} Z" '
        f'fill="{INK}"/>'
    )


def build(title: str, subtitle: str, steps: list[dict]) -> str:
    heights = [
        branch_card(0, 0, step) and 148 if step.get("rows") else card_height(step["details"])
        for step in steps
    ]
    total = START_Y + sum(heights) + GAP * (len(steps) - 1) + FOOTER
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {WIDTH} {total}" '
        f'role="img" aria-label="{esc(title)}">',
        f'<rect width="{WIDTH}" height="{total}" fill="{PAPER}"/>',
        f'<rect x="1.5" y="1.5" width="{WIDTH - 3}" height="{total - 3}" '
        f'fill="none" stroke="{INK}" stroke-width="3"/>',
        f'<text x="{MARGIN}" y="{TITLE_Y}" font-family="{FONT_DISPLAY}" '
        f'font-size="24" fill="{INK}" letter-spacing="0.5">{esc(title)}</text>',
        f'<text x="{WIDTH - MARGIN}" y="{TITLE_Y}" text-anchor="end" '
        f'font-family="{FONT_MONO}" font-size="11.5" fill="{MUTED}">'
        f"{esc(subtitle)}</text>",
    ]
    y = START_Y
    for index, step in enumerate(steps, start=1):
        if step.get("rows"):
            parts.append(branch_card(y, index, step))
            height = 148
        else:
            parts.append(card(y, index, step))
            height = card_height(step["details"])
        y += height
        if index < len(steps):
            parts.append(arrow(y, y + GAP))
            y += GAP
    parts.append(
        f'<text x="{MARGIN}" y="{total - 18}" font-family="{FONT_MONO}" '
        f'font-size="11" fill="{MUTED}">Generated by scripts/render_flows.py '
        f"· the same sequence is described in docs/architecture.md</text>"
    )
    parts.append("</svg>")
    return "".join(parts)


STARTUP = [
    {
        "title": "Uvicorn boots",
        "details": [
            "Binds 127.0.0.1:8000, loads the FastAPI app, runs the lifespan hook.",
        ],
        "accent": ORANGE,
    },
    {
        "title": "Background loader starts",
        "details": [
            "load_in_background() spawns a daemon thread; the server answers at once.",
        ],
        "accent": ORANGE,
    },
    {
        "title": "Browser starts polling",
        "details": [
            "GET /api/status returns loading every 1.2 s; the composer stays disabled.",
        ],
        "accent": ORANGE,
    },
    {
        "title": "Weights load",
        "details": [
            "Tokenizer → 1.7B target (float32) → 135M draft. Cached snapshots load",
            "local-only, so no Hub requests are made once both are on disk.",
        ],
        "accent": YELLOW,
    },
    {
        "title": "Warmup",
        "details": [
            "No-cache pass, cached pass, one cached decode, draft pass; cold disk slows it.",
        ],
        "accent": YELLOW,
    },
    {
        "title": "Status flips to ready",
        "details": [
            "Geometry exposed: 24 layers · 32 KV heads · 64 head dim · 384 KiB/token.",
        ],
        "accent": LIME,
    },
    {
        "title": "Composer unlocks",
        "details": [
            "Pill turns lime, prompt box and Send activate; the first query can run.",
        ],
        "accent": LIME,
    },
]

QUERY = [
    {
        "title": "Enter pressed",
        "details": [
            "Browser builds the payload: full history, sampling, mode, max_new_tokens.",
        ],
        "accent": ORANGE,
    },
    {
        "title": "POST /api/chat",
        "details": [
            "Pydantic validates the body; 503 if the engine is not ready.",
        ],
        "accent": ORANGE,
    },
    {
        "title": "Prompt assembly",
        "details": [
            "apply_chat_template → tokenizer → input_ids on the CPU.",
        ],
        "accent": ORANGE,
    },
    {
        "title": "Generation lock",
        "details": [
            "One stream at a time; benchmarks and chats queue behind the lock.",
        ],
        "accent": ORANGE,
    },
    {
        "title": "Prefill",
        "details": [
            "One batched forward pass over the prompt; first token and the KV cache.",
        ],
        "accent": VIOLET,
    },
    {
        "title": "Decode loop — branch by mode",
        "details": ["The lock stays held for the whole stream."],
        "accent": LIME,
        "rows": [
            ("no cache", ORANGE, "Recompute the full prefix every token."),
            ("cache", VIOLET, "One token per pass, reusing keys and values."),
            ("speculative", LIME, "Draft 3 → verify once → accept or crop + correct."),
        ],
    },
    {
        "title": "SSE stream",
        "details": [
            "token · draft · final events flush as they happen; errors become an event.",
        ],
        "accent": LIME,
    },
    {
        "title": "UI renders",
        "details": [
            "Text appends live; receipt, session averages and inspector update in place.",
        ],
        "accent": LIME,
    },
    {
        "title": "Done",
        "details": [
            "Lock released. finish_reason is eos or length; cache bytes are measured.",
        ],
        "accent": LIME,
    },
]


def main() -> int:
    docs = Path(__file__).resolve().parents[1] / "docs"
    docs.mkdir(exist_ok=True)
    (docs / "flow-startup.svg").write_text(
        build(
            "STARTUP FLOW",
            "uvicorn app:app → ready composer",
            STARTUP,
        ),
        encoding="utf-8",
    )
    (docs / "flow-query.svg").write_text(
        build(
            "QUERY FLOW",
            "Enter → rendered reply",
            QUERY,
        ),
        encoding="utf-8",
    )
    print("Wrote docs/flow-startup.svg and docs/flow-query.svg")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
