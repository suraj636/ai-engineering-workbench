"""Run the real models through all three generation modes.

This bypasses the browser and prints the same metrics the UI receives.

    python scripts/smoke_test.py
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from inference_lab.config import load_config  # noqa: E402
from inference_lab.engine import ModelEngine  # noqa: E402

PROMPT = "Explain prefill and decode in one short paragraph."
MAX_NEW_TOKENS = 8

CASES = (
    ("no_cache", {"use_cache": False, "speculative": False}),
    ("cache", {"use_cache": True, "speculative": False}),
    (
        "speculative",
        {"use_cache": True, "speculative": True, "draft_tokens": 3},
    ),
)


def main() -> int:
    engine = ModelEngine(load_config())
    print("Loading models (this can take a few minutes on first run)...")
    engine.load_in_background()
    if not engine.wait_until_ready(timeout=900):
        print(f"Model did not become ready: {engine.status_message}")
        return 1

    status = engine.status_dict()
    print(
        f"Target: {status['target_parameters']:,} params | "
        f"Draft: {status['draft_parameters']:,} params | "
        f"{status['threads']} threads | {status['dtype']}"
    )
    print(
        f"KV cache: {status['kv_bytes_per_token']:,} bytes/token "
        f"({status['kv_mib_per_1024_tokens']:.1f} MiB per 1024 tokens)"
    )

    for name, kwargs in CASES:
        print(f"\n=== {name} ===")
        text_parts: list[str] = []
        metrics = None
        for event in engine.generate_chat(
            messages=[{"role": "user", "content": PROMPT}],
            max_new_tokens=MAX_NEW_TOKENS,
            temperature=0.0,
            top_p=1.0,
            **kwargs,
        ):
            if event["type"] == "token":
                text_parts.append(event["text"])
            elif event["type"] == "final":
                metrics = event["metrics"]

        print("".join(text_parts).strip() or "(no text)")
        if metrics is None:
            print("No final metrics event.")
            return 1

        print(
            f"mode={metrics['mode']} tokens={metrics['generated_tokens']} "
            f"ttft={metrics['ttft_ms']:.0f} ms "
            f"prefill={metrics['prefill_tokens_per_sec']:.1f} tok/s "
            f"decode={metrics['decode_tokens_per_sec']:.1f} tok/s "
            f"cache={metrics['kv_cache_bytes'] / (1024 * 1024):.1f} MiB "
            f"finish={metrics['finish_reason']}"
        )
        if metrics["mode"] == "speculative":
            print(
                f"draft={metrics['draft_tokens']} "
                f"accepted={metrics['accepted_tokens']} "
                f"rejected={metrics['rejected_tokens']} "
                f"rounds={metrics['verification_steps']} "
                f"acceptance={metrics['acceptance_rate']}"
            )

    print("\nSmoke test complete.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
