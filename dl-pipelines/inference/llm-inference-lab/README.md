# SmolLM Inference Lab

A small, local LLM inference observatory. Chat with **SmolLM-1.7B-Instruct** in the browser while the app exposes the parts most demos hide: prefill, decode, KV-cache growth, and speculative decoding.

The UI is hand-written HTML/CSS/JavaScript served by FastAPI. There is no build step, no frontend framework, and no cloud API. Both models run on the CPU.

## Interface

The homepage at <http://127.0.0.1:8000> has three columns: engine controls on the left, the conversation in the middle (with the composer pinned at the bottom and a session-averages strip above it), and the inference inspector on the right.

![Inference Lab homepage: controls, conversation, session averages, and inspector](docs/homepage.png)

Once a reply streams in, every assistant message carries its own **turn receipt** — TTFT, prefill speed, decode speed, KV-cache size, and token count for that turn — while the black strip above the composer keeps running averages across all turns in the session.

![A completed turn showing its receipt and the updated session averages](docs/chat.png)

- **Left rail** — KV-cache and speculative toggles, sampling sliders, quick prompts.
- **Center** — chat history, per-turn receipts, session averages (turns, avg TTFT/prefill/decode/cache, total tokens), and the composer, always visible without scrolling the page.
- **Right rail** — Timeline, KV cache, Speculative, and Bench inspector tabs.

## What it demonstrates

| Mode | What happens | What to watch |
|---|---|---|
| **KV cache off** | The full prefix is recomputed for every token. | Decode gets slower as the response grows. Prefill cost is paid repeatedly. |
| **KV cache on** | The prompt is prefilled once; each decode step attends to cached keys and values. | Decode stays roughly flat and the cache panel grows by one token per step. |
| **Speculative** | SmolLM-135M proposes several tokens; the 1.7B target verifies them in one forward pass. | Acceptance rate per draft round, corrections, and whether the extra draft work actually pays off. |

Speculative decoding is forced to greedy decoding so verification stays exact. On a CPU laptop it is often **slower** than plain cached decoding; that is a valid result, not a bug.

## Models

| Role | Model | Parameters | Notes |
|---|---|---|---|
| Target | [`HuggingFaceTB/SmolLM-1.7B-Instruct`](https://huggingface.co/HuggingFaceTB/SmolLM-1.7B-Instruct) | 1.7B | 24 layers, 32 KV heads, 2048-token context |
| Draft | [`HuggingFaceTB/SmolLM-135M-Instruct`](https://huggingface.co/HuggingFaceTB/SmolLM-135M-Instruct) | 135M | Same tokenizer family as the target |

Both are loaded in `float32` by default, which needs roughly **8 GB of RAM** for weights and runtime overhead. Close memory-hungry applications before the first run. After loading, the engine warms the cached and uncached forward paths before reporting `ready`, so the first chat turn does not pay the full cold-start cost of paging weights in from disk and initializing kernels.

## Quick start

```powershell
python -m pip install -r requirements.txt
python scripts/download_models.py
python -m uvicorn app:app --host 127.0.0.1 --port 8000
```

Open <http://127.0.0.1:8000>. The server starts immediately; the model loads in a background thread and the status pill changes from `warming up` to `ready`.

The first run downloads about **3.6 GB** of weights from Hugging Face into the standard cache (`~/.cache/huggingface`). `scripts/download_models.py` does the same download up front and prints the cache location. The app also works without pre-downloading, but the first load will take longer.

After the weights are cached, the engine detects complete local snapshots and loads them with `local_files_only=True`, avoiding Hub metadata requests. You can force local-only mode explicitly:

```powershell
$env:INFERENCE_LOCAL_ONLY = "1"
python -m uvicorn app:app --reload
```

The generic `HF_HUB_OFFLINE=1` and `TRANSFORMERS_OFFLINE=1` variables also work. Without any of these, Transformers may spend time retrying Hub requests when the network is unavailable, even though the weights are already on disk.

### Useful environment variables

| Variable | Default | Meaning |
|---|---|---|
| `INFERENCE_TARGET_MODEL` | `HuggingFaceTB/SmolLM-1.7B-Instruct` | Target model ID or local path |
| `INFERENCE_DRAFT_MODEL` | `HuggingFaceTB/SmolLM-135M-Instruct` | Draft model ID or local path |
| `INFERENCE_DEVICE` | `cpu` | Torch device string |
| `INFERENCE_THREADS` | `6` | Torch CPU threads, clamped to 1-16 |
| `INFERENCE_DTYPE` | `float32` | `float32`, `float16`, or `bfloat16` |
| `INFERENCE_CACHE_DIR` | Hugging Face default | Custom model cache directory |
| `INFERENCE_LOCAL_ONLY` | `auto` | `auto` uses cached weights without Hub checks when both models are fully cached; `1` forces local-only, `0` forces online checks |
| `INFERENCE_MAX_NEW_TOKENS` | `64` | Default response cap |
| `INFERENCE_TEMPERATURE` | `0.7` | Default sampling temperature |
| `INFERENCE_TOP_P` | `0.9` | Default nucleus sampling threshold |
| `INFERENCE_DRAFT_TOKENS` | `3` | Default draft length |

Keep `float32` on CPU. Half precision is mainly useful on GPUs with matching support.

## Using the app

1. Wait for the **ready** pill in the top-right corner.
2. Ask a question in the composer, or pick a quick prompt from the left rail.
3. Open the **Inference inspector** tabs:
   - **Timeline** shows the prefill block and one marker per decode step, plus a live SSE event log.
   - **KV cache** shows measured cache bytes, token count, layers, KV heads, head dimension, and bytes per token.
   - **Speculative** shows the acceptance ring, accepted/rejected counts, and the last few draft rounds.
   - **Bench** runs a short cached-vs-no-cache or baseline-vs-speculative comparison.
4. Toggle **KV cache** or **Speculative** between turns to compare the same prompt under different modes.

Speculative mode enables the cache automatically because verification depends on it.

## Flow

Two sequences explain the whole lab: what happens when the server boots, and what happens to a query. Both match `app.py` and `inference_lab/engine.py`; regenerate the diagrams with `python scripts/render_flows.py`.

### 1. Startup: `uvicorn` → ready composer

![Startup flow: uvicorn boot, background loader, weights, warmup, ready](docs/flow-startup.svg)

With weights cached, this laptop reaches `ready` in roughly **25–45 s**, and longer when the OS has to page the weights in from disk: a few seconds of imports and server boot, most of it weight loading, then warmup (2.5–7 s when the weights are hot in the page cache, up to ~24 s after a cold start). The very first run adds the ~3.6 GB download.

- **The server is usable immediately.** `/`, `/health`, and `/api/status` answer while the loader thread is still working; only chat waits.
- **The UI polls every 1.2 s.** While `status == "loading"` the composer stays disabled, `ready` unlocks it, and `error` shows the loader's message and keeps it locked.
- **The loader is idempotent.** `load_in_background()` starts one daemon thread and sets `_loaded` only after warmup succeeds.
- **Cached snapshots load offline.** When both model files are complete in the HF cache, `from_pretrained(..., local_files_only=True)` is used, so no Hub metadata requests are made. `INFERENCE_LOCAL_ONLY=1` forces this; `=0` forces online checks.
- **Warmup touches every path.** No-cache, cached, cached-decode, and draft forward passes run before `ready`, so the first chat turn is not punished by cold-start paging.

### 2. Query: Enter → rendered reply

![Query flow: payload, validation, prompt assembly, prefill, decode branch, SSE, UI](docs/flow-query.svg)

- **No server-side session.** The browser sends the entire conversation on every turn, plus sampling settings and the mode. There is no history trimming, so very long chats can exceed SmolLM's 2048-token context.
- **Validation happens before any model work.** Pydantic caps `max_new_tokens` at 1–256, `temperature` at 0–2, `top_p` at 0–1, and `draft_tokens` at 1–8. A request that arrives before `ready` gets a 503 with the loader status.
- **The lock is held for the whole stream.** Chats and benchmarks run one at a time, so two generations never share the models.
- **The branch changes only the decode loop.** Prefill is one batched pass in every mode; `no_cache` recomputes the prefix per token, `cache` reuses keys and values, and `speculative` drafts then verifies greedily (forcing `temperature=0`).
- **The first token comes from prefill** in `cache` and `no_cache`; in `speculative` it comes after the first draft-verify round, which is why its TTFT is higher.
- **Events stream as they happen:** `token` (text, step, source, latency), `draft` (proposed, accepted, correction, bonus), `final` (metrics plus measured cache bytes), and `error`.
- **The UI updates in place.** Text appends live, the turn receipt updates during the stream and freezes on `final`, session averages include the live turn, and the inspector reads the same metrics.
- **Stopping closes the stream, not the step.** Aborting the browser request may leave the synchronous worker finishing its current forward pass before the lock is released. `finish_reason` is `eos` or `length`.

## HTTP surface

| Endpoint | Method | Purpose |
|---|---|---|
| `/` | GET | The chat and inspector UI |
| `/health` | GET | Lightweight health check |
| `/api/status` | GET | Model, device, cache geometry, load status, warmup time |
| `/api/chat` | POST | Stream a chat completion as SSE events (`token`, `draft`, `final`, `error`) |
| `/api/benchmark` | POST | Run a short cached-vs-no-cache or baseline-vs-speculative comparison |

The request and event schemas are documented in [docs/architecture.md](docs/architecture.md).

## Reading the numbers

- **TTFT** — wall-clock time from request start to the first streamed token. In speculative mode this includes the first draft and verify round.
- **Prefill tok/s** — prompt tokens divided by prefill latency.
- **Decode tok/s** — generated tokens after the first, divided by time spent after prefill. Speculative tokens count when they are emitted, including accepted draft tokens and bonuses.
- **KV cache MiB** — measured from the live cache tensors, not estimated. The per-token estimate uses `2 × layers × KV heads × head dim × bytes_per_element`.
- **Acceptance rate** — accepted draft tokens divided by proposed draft tokens. High acceptance is necessary but not sufficient for speedup; the draft model still has to be cheap.
- **ITL** — in the UI, the timeline markers represent decode steps. In speculative mode one marker is a whole draft-verify round, so per-step time is not per-token inter-token latency.

## Cache benchmark: same prompt, growing context

Same prompt text, same 12 greedy tokens, three prompt lengths, one run each. Measured on an i5-12450H, 16 GB RAM, `float32`, 6 threads with `python scripts/benchmark_cache.py`. Raw metrics and the full table (including first/last token times) are in [docs/cache-benchmark.md](docs/cache-benchmark.md).

| Prompt tokens | Mode | TTFT | Median decode | Decode tok/s | KV cache | 12-token wall time |
|---|---|---|---|---|---|---|
| 41 | no cache | 1.04 s | 1,360 ms | 0.7 | 0 MiB | 15.8 s |
| 41 | cache | 1.16 s | 203 ms | 4.9 | 19.5 MiB | 3.4 s |
| 136 | no cache | 3.18 s | 3,565 ms | 0.3 | 0 MiB | 41.9 s |
| 136 | cache | 3.60 s | 242 ms | 4.0 | 55.1 MiB | 6.4 s |
| 262 | no cache | 6.25 s | 5,636 ms | 0.2 | 0 MiB | 70.7 s |
| 262 | cache | 5.63 s | 185 ms | 5.4 | 102.4 MiB | 7.7 s |

![Median decode time per token with and without KV cache](docs/cache-benchmark.svg)

The single speedup number is not the point — the *widening gap* is:

- **Cached decode is flat**: ~185–242 ms per token whether the prompt is 41 or 262 tokens.
- **No-cache decode grows with the prefix**: 1.36 s → 3.56 s → 5.64 s per token. At a 262-token prompt that is a **30× per-token gap** and 9× less wall time for the same 12 tokens.
- **The cache buys that with memory**: 19.5 → 55.1 → 102.4 MiB, scaling linearly at ~384 KiB/token (the `2 × layers × KV heads × head dim × 4 B` formula).
- **TTFT barely moves** (within run-to-run noise) because the first pass is the same work in both modes. The cache only changes what happens after the first token.

### Speculative decoding on the same laptop

One short 8-token run accepted 4 of 8 drafted tokens over 3 rounds and decoded at 1.4 tok/s versus 3.7 tok/s cached — slower. The 135M draft model re-prefills the whole sequence every round, and on CPU that extra work outweighs the tokens saved. That is a valid negative result, not a bug; the Speculative tab shows acceptance per round so you can see why.

## Project layout

```text
llm-inference-lab/
├── app.py                    # FastAPI routes and SSE streaming
├── inference_lab/
│   ├── config.py             # model IDs and runtime defaults
│   ├── engine.py             # loading, three generation modes, benchmark
│   ├── cache.py              # live KV-cache measurement
│   └── metrics.py            # latency and acceptance metrics
├── static/
│   ├── index.html            # chat + inspector shell
│   ├── styles.css            # paper-and-ink lab-bench design (flat, hard-shadow)
│   └── app.js                # streaming, controls, telemetry rendering
├── scripts/
│   ├── download_models.py    # pre-download both models
│   ├── smoke_test.py         # run all modes without the browser
│   ├── benchmark_cache.py    # context sweep: cache vs no cache + chart
│   └── render_flows.py       # regenerate the startup/query flow diagrams
├── tests/
│   ├── test_cache.py
│   └── test_metrics.py
├── docs/
│   ├── architecture.md
│   ├── cache-benchmark.md     # generated sweep results
│   ├── cache-benchmark.svg    # generated latency chart
│   ├── cache-benchmark.json   # generated raw metrics
│   ├── flow-startup.svg       # boot sequence diagram
│   ├── flow-query.svg         # request sequence diagram
│   ├── homepage.png           # screenshot of the empty lab
│   └── chat.png               # screenshot with a completed turn receipt
├── requirements.txt
├── requirements-dev.txt
└── README.md
```

## Tests

The unit tests do not download models; they exercise metrics and the cache helpers directly.

```powershell
python -m pip install -r requirements-dev.txt
python -m pytest -q
```

For an end-to-end check of the engine on the real weights:

```powershell
python scripts/smoke_test.py
```

This loads both models and runs `no_cache`, `cache`, and `speculative` for a small number of tokens, then prints metrics. Expect the first load to take a while and the no-cache run to be the slowest.

For the cache comparison used in this README:

```powershell
python scripts/benchmark_cache.py
```

This runs the same prompt at three context lengths in both cache modes, then writes `docs/cache-benchmark.md`, `docs/cache-benchmark.svg`, and `docs/cache-benchmark.json`. It takes several minutes because no-cache really is that slow.

## Design notes

- **Why FastAPI instead of Gradio?** Gradio makes it hard to build a bespoke three-column observatory and stream custom telemetry. A small FastAPI app plus vanilla JS keeps the protocol and the visuals explicit.
- **Why SSE?** Token streaming is one-directional. Server-sent events need no WebSocket dependency and are easy to inspect in the browser network panel.
- **Why measure the cache instead of estimating it?** The cache panel reads tensor shapes and element sizes from the live `DynamicCache`, so it reflects what PyTorch actually allocated. The formula panel explains where those bytes come from.
- **Why does speculative mode re-prefill the draft?** It is simpler and easier to audit than maintaining and rolling back a second KV cache. The cost is part of the experiment.
- **One generation at a time.** A lock serializes generation so the two models are not used concurrently. That is fine for a single-user lab.

See [docs/architecture.md](docs/architecture.md) for the request flow, event schema, metrics formulas, and failure modes.

## Limitations

- CPU-only defaults; expect a few tokens per second, not chatbot latency.
- SmolLM's context is 2048 tokens. Chat history is sent in full and is not trimmed, so very long conversations can overflow the context window and fail.
- Speculative decoding is greedy-only in this lab, and the draft model is re-prefilled every round.
- No authentication, rate limiting, persistence, or multi-user support. Bind to `127.0.0.1` for local use.
- Client-side stop aborts the HTTP stream; the synchronous generation worker may take a moment to notice.
- No quantization. The dtype switch is not a substitute for a proper quantized runtime.

## Credits

SmolLM models are by Hugging Face TB. The engine uses Hugging Face Transformers and PyTorch; the server uses FastAPI and Uvicorn. This project is a teaching lab, not a production serving stack.
