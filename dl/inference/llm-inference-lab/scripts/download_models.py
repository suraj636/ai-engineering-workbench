"""Pre-download the SmolLM target and draft models.

Run from the project root:

    python scripts/download_models.py

The files land in the standard Hugging Face cache unless ``HF_HOME`` or
``INFERENCE_CACHE_DIR`` points somewhere else.
"""

from __future__ import annotations

import os
from pathlib import Path

from huggingface_hub import snapshot_download

MODELS = (
    "HuggingFaceTB/SmolLM-1.7B-Instruct",
    "HuggingFaceTB/SmolLM-135M-Instruct",
)

# Skip ONNX, safetensors index shards, and other variants we do not load.
ALLOW_PATTERNS = [
    "config.json",
    "generation_config.json",
    "merges.txt",
    "model.safetensors",
    "special_tokens_map.json",
    "tokenizer.json",
    "tokenizer_config.json",
    "vocab.json",
    "added_tokens.json",
    "chat_template.jinja",
]


def directory_size(path: Path) -> int:
    return sum(
        item.stat().st_size
        for item in path.rglob("*")
        if item.is_file()
    )


def main() -> int:
    cache_dir = os.environ.get("INFERENCE_CACHE_DIR") or None
    for model_id in MODELS:
        print(f"Downloading {model_id} ...")
        path = Path(
            snapshot_download(
                model_id,
                allow_patterns=ALLOW_PATTERNS,
                cache_dir=cache_dir,
            )
        )
        size_mib = directory_size(path) / (1024 * 1024)
        print(f"  {size_mib:,.0f} MiB")
        print(f"  {path}")
    print("Done. Start the app with: python -m uvicorn app:app --reload")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
