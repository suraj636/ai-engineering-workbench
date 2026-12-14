"""Context-length sweep: KV cache vs no cache.

Loads both SmolLM models once, then runs the same prompt at several context
lengths in both modes. Writes:

  docs/cache-benchmark.md   - results table + methodology
  docs/cache-benchmark.svg  - median decode ms/token vs context length
  docs/cache-benchmark.json - raw metrics

Run from the project root:

    python scripts/benchmark_cache.py
"""

from __future__ import annotations

import json
import statistics
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from inference_lab.config import load_config  # noqa: E402
from inference_lab.engine import ModelEngine  # noqa: E402

BASE_TEXT = (
    "A language model reads a prompt and then writes a reply one token at a "
    "time. During prefill it processes the whole prompt in a single batched "
    "pass. During decode it produces one token per forward pass. A KV cache "
    "keeps the keys and values from earlier positions so each decode step only "
    "has to process the newest token instead of the entire prefix. "
)

TARGET_PROMPT_TOKENS = (32, 128, 256)
NEW_TOKENS = 12


def build_prompt(tokenizer, target_tokens: int) -> str:
    """Build user text whose tokenized length is close to target_tokens."""

    ids: list[int] = []
    while len(ids) < target_tokens:
        ids.extend(
            tokenizer(BASE_TEXT, add_special_tokens=False).input_ids
        )
    return tokenizer.decode(ids[:target_tokens])


def summarize(metrics: dict) -> dict:
    times = [value for value in metrics["decode_times_ms"] if value > 0]
    if not times:
        return {
            "median_ms": 0.0,
            "first_ms": 0.0,
            "last_ms": 0.0,
            "growth": 0.0,
        }
    first = times[:3]
    last = times[-3:]
    first_ms = sum(first) / len(first)
    last_ms = sum(last) / len(last)
    return {
        "median_ms": statistics.median(times),
        "first_ms": first_ms,
        "last_ms": last_ms,
        "growth": (last_ms / first_ms) if first_ms else 0.0,
    }


def render_svg(rows: list[dict]) -> str:
    width, height = 900, 460
    left, right, top, bottom = 84, 40, 46, 100
    plot_w = width - left - right
    plot_h = height - top - bottom

    contexts = sorted({row["prompt_tokens"] for row in rows})
    values = [row["median_ms"] for row in rows]
    max_y = max(values) * 1.12 if values else 1.0

    def x_pos(context: float) -> float:
        if len(contexts) == 1:
            return left + plot_w / 2
        idx = contexts.index(context)
        return left + (idx / (len(contexts) - 1)) * plot_w

    def y_pos(value: float) -> float:
        return top + plot_h - (value / max_y) * plot_h

    def polyline(mode: str, colour: str) -> str:
        points = [
            (x_pos(row["prompt_tokens"]), y_pos(row["median_ms"]))
            for row in rows
            if row["mode"] == mode
        ]
        if not points:
            return ""
        joined = " ".join(f"{x:.1f},{y:.1f}" for x, y in points)
        circles = "".join(
            f'<circle cx="{x:.1f}" cy="{y:.1f}" r="5.5" fill="{colour}" '
            f'stroke="#171410" stroke-width="2.5"/>'
            for x, y in points
        )
        return (
            f'<polyline points="{joined}" fill="none" stroke="{colour}" '
            f'stroke-width="4" stroke-linejoin="round" stroke-linecap="round"/>'
            + circles
        )

    labels = []
    for row in rows:
        x = x_pos(row["prompt_tokens"])
        y = y_pos(row["median_ms"])
        anchor = "middle"
        tx = x
        if row["prompt_tokens"] == contexts[0]:
            anchor, tx = "start", x + 8
        elif row["prompt_tokens"] == contexts[-1]:
            anchor, tx = "end", x - 8
        colour = "#ff4d00" if row["mode"] == "no_cache" else "#6c4cf1"
        labels.append(
            f'<text x="{tx:.1f}" y="{y - 14:.1f}" text-anchor="{anchor}" '
            f'font-family="Space Mono, monospace" font-size="15" '
            f'font-weight="700" fill="{colour}">'
            f'{row["median_ms"]:.0f} ms</text>'
        )

    grid = []
    for step in range(5):
        value = max_y * step / 4
        y = y_pos(value)
        grid.append(
            f'<line x1="{left}" y1="{y:.1f}" x2="{left + plot_w}" y2="{y:.1f}" '
            f'stroke="#171410" stroke-width="1" stroke-dasharray="4 6" opacity="0.25"/>'
            f'<text x="{left - 10}" y="{y + 5:.1f}" text-anchor="end" '
            f'font-family="Space Mono, monospace" font-size="13" fill="#6f675a">'
            f"{value:.0f}</text>"
        )

    ticks = []
    for context in contexts:
        x = x_pos(context)
        ticks.append(
            f'<line x1="{x:.1f}" y1="{top + plot_h}" x2="{x:.1f}" '
            f'y2="{top + plot_h + 8}" stroke="#171410" stroke-width="2"/>'
            f'<text x="{x:.1f}" y="{top + plot_h + 32}" text-anchor="middle" '
            f'font-family="Space Mono, monospace" font-size="15" '
            f'font-weight="700" fill="#171410">{context}</text>'
        )

    return f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" role="img" aria-label="Median decode time per token with and without KV cache">
  <rect width="{width}" height="{height}" fill="#fffdf6"/>
  <rect x="1.5" y="1.5" width="{width - 3}" height="{height - 3}" fill="none" stroke="#171410" stroke-width="3"/>
  <text x="{left}" y="30" font-family="Archivo Black, Arial Black, sans-serif" font-size="20" fill="#171410" letter-spacing="1">MEDIAN DECODE TIME PER TOKEN</text>
  <text x="{width - right}" y="30" text-anchor="end" font-family="Space Mono, monospace" font-size="12" fill="#6f675a">SmolLM-1.7B · CPU float32 · greedy</text>
  {"".join(grid)}
  <line x1="{left}" y1="{top + plot_h}" x2="{left + plot_w}" y2="{top + plot_h}" stroke="#171410" stroke-width="3"/>
  <line x1="{left}" y1="{top}" x2="{left}" y2="{top + plot_h}" stroke="#171410" stroke-width="3"/>
  {"".join(ticks)}
  <text x="{left + plot_w / 2}" y="{height - 12}" text-anchor="middle" font-family="Space Mono, monospace" font-size="14" fill="#171410">PROMPT TOKENS</text>
  <text x="22" y="{top + plot_h / 2}" text-anchor="middle" font-family="Space Mono, monospace" font-size="14" fill="#171410" transform="rotate(-90 22 {top + plot_h / 2})">MS / TOKEN</text>
  {polyline("no_cache", "#ff4d00")}
  {polyline("cache", "#6c4cf1")}
  {"".join(labels)}
  <g font-family="Space Mono, monospace" font-size="14" font-weight="700">
    <rect x="{left}" y="{height - 52}" width="18" height="8" fill="#ff4d00" stroke="#171410" stroke-width="2"/>
    <text x="{left + 26}" y="{height - 44}" fill="#171410">no cache</text>
    <rect x="{left + 140}" y="{height - 52}" width="18" height="8" fill="#6c4cf1" stroke="#171410" stroke-width="2"/>
    <text x="{left + 166}" y="{height - 44}" fill="#171410">kv cache</text>
  </g>
</svg>
"""


def main() -> int:
    engine = ModelEngine(load_config())
    print("Loading models...", flush=True)
    engine.load_in_background()
    if not engine.wait_until_ready(timeout=900):
        print("Model did not load:", engine.status_message)
        return 1

    tokenizer = engine.tokenizer
    rows: list[dict] = []

    for target in TARGET_PROMPT_TOKENS:
        prompt = build_prompt(tokenizer, target)
        for mode in ("no_cache", "cache"):
            use_cache = mode == "cache"
            label = f"{target:>3} ctx / {'cache' if use_cache else 'no cache'}"
            started = time.perf_counter()
            final = None
            for event in engine.generate_chat(
                messages=[{"role": "user", "content": prompt}],
                max_new_tokens=NEW_TOKENS,
                temperature=0.0,
                top_p=1.0,
                use_cache=use_cache,
                speculative=False,
            ):
                if event["type"] == "final":
                    final = event["metrics"]
            wall = time.perf_counter() - started
            if final is None:
                print(label, "no metrics")
                return 1

            stats = summarize(final)
            row = {
                "mode": mode,
                "target_tokens": target,
                "prompt_tokens": final["prompt_tokens"],
                "generated_tokens": final["generated_tokens"],
                "ttft_ms": final["ttft_ms"],
                "prefill_ms": final["prefill_ms"],
                "total_ms": final["total_ms"],
                "wall_ms": wall * 1000.0,
                "decode_tokens_per_sec": final["decode_tokens_per_sec"],
                "median_ms": stats["median_ms"],
                "first_ms": stats["first_ms"],
                "last_ms": stats["last_ms"],
                "growth": stats["growth"],
                "kv_cache_bytes": final["kv_cache_bytes"],
                "kv_cache_tokens": final["kv_cache_tokens"],
                "finish_reason": final["finish_reason"],
            }
            rows.append(row)
            print(
                f"{label}: prompt={row['prompt_tokens']} tok, "
                f"ttft={row['ttft_ms']:.0f} ms, "
                f"median={row['median_ms']:.0f} ms/tok, "
                f"decode={row['decode_tokens_per_sec']:.1f} tok/s, "
                f"wall={wall:.1f} s",
                flush=True,
            )

    docs = Path(__file__).resolve().parents[1] / "docs"
    docs.mkdir(exist_ok=True)

    (docs / "cache-benchmark.json").write_text(
        json.dumps(rows, indent=2), encoding="utf-8"
    )
    (docs / "cache-benchmark.svg").write_text(
        render_svg(rows), encoding="utf-8"
    )
    (docs / "cache-benchmark.md").write_text(
        render_markdown(rows), encoding="utf-8"
    )

    print("Wrote docs/cache-benchmark.{md,svg,json}", flush=True)
    return 0


def render_markdown(rows: list[dict]) -> str:
    lines = [
        "# KV cache benchmark",
        "",
        "Same prompt, same 12 greedy tokens, two modes, three context lengths.",
        "Generated by `scripts/benchmark_cache.py` on the local CPU.",
        "",
        "| Prompt tokens | Mode | TTFT | Prefill | Median decode | First 3 | Last 3 | Decode tok/s | Cache |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for row in rows:
        cache_mib = row["kv_cache_bytes"] / (1024 * 1024)
        lines.append(
            f"| {row['prompt_tokens']} | {row['mode']} | "
            f"{row['ttft_ms']:.0f} ms | {row['prefill_ms']:.0f} ms | "
            f"{row['median_ms']:.0f} ms | {row['first_ms']:.0f} ms | "
            f"{row['last_ms']:.0f} ms | {row['decode_tokens_per_sec']:.1f} | "
            f"{cache_mib:.1f} MiB |"
        )

    speedups = []
    for prompt_tokens in sorted({row["prompt_tokens"] for row in rows}):
        no_cache = next(
            row
            for row in rows
            if row["prompt_tokens"] == prompt_tokens
            and row["mode"] == "no_cache"
        )
        cached = next(
            row
            for row in rows
            if row["prompt_tokens"] == prompt_tokens
            and row["mode"] == "cache"
        )
        factor = no_cache["median_ms"] / cached["median_ms"]
        speedups.append(f"{factor:.1f}× at {prompt_tokens} tokens")
    lines += [
        "",
        "Median decode speedup: " + " · ".join(speedups) + ".",
        "",
        "## Why this shape",
        "",
        "- TTFT is nearly identical because the first pass is the same work in",
        "  both modes; the difference is what happens after the first token.",
        "- No-cache step time rises with the prefix length, because every token",
        "  re-reads the whole sequence.",
        "- Cached step time stays roughly flat; the cache pays for itself in",
        "  memory instead of compute.",
        "",
    ]
    return "\n".join(lines)


if __name__ == "__main__":
    raise SystemExit(main())
