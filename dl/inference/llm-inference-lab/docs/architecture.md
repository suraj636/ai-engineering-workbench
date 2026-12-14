# Architecture

This lab is deliberately small: one FastAPI process, one model engine, one browser page. Everything is synchronous apart from the background model loader and the SSE response. The README's [Flow section](../README.md#flow) shows the startup and query sequences as diagrams; this document goes deeper on each stage.

## Request flow

```text
Browser
  │  POST /api/chat  {messages, sampling, mode}
  ▼
FastAPI route (threadpool)
  │  validate with Pydantic
  ▼
ModelEngine.generate_chat
  │  apply_chat_template → tokenizer → tensor
  │  acquire generation lock
  ├── no_cache:    full forward pass per token
  ├── cache:       one prefill + one forward pass per token
  └── speculative: prefill + draft rounds + verification
  │
  │  yields dict events
  ▼
StreamingResponse
  │  data: {json}\n\n per event
  ▼
Browser EventSource-style reader (fetch + ReadableStream)
  │  token → append to bubble
  │  draft → update speculative panel
  │  final → render metrics and cache
  ▼
UI
```

`GET /api/status` is polled every 1.2 s while the model is loading. The model loads on a background thread so the page and health endpoint are available immediately.

## Prompt construction

The target tokenizer applies the model's chat template:

```python
prompt = tokenizer.apply_chat_template(
    messages,
    tokenize=False,
    add_generation_prompt=True,
)
inputs = tokenizer(prompt, return_tensors="pt", add_special_tokens=False)
```

The full conversation is sent from the browser on every turn. There is no server-side session state and no history trimming. With SmolLM's 2048-token context, a long chat will eventually overflow; the model will raise an error rather than silently summarize.

## The three generation paths

### 1. No cache (`use_cache=False`)

```text
for each new token:
    logits = target(full_sequence, use_cache=False)
    sample next token
    append token to full_sequence
```

Every step recomputes the entire prefix. This is intentionally wasteful and makes the cost of attention over a growing sequence visible. The first step is recorded as prefill; later steps are decode.

### 2. Cached (`use_cache=True`)

```text
prefill_output = target(prompt, use_cache=True)
past = prefill_output.past_key_values
sample first token from prefill logits

for each later token:
    output = target(previous_token, past_key_values=past)
    past = output.past_key_values
    sample next token
```

The first token is produced by the prefill pass, so decode throughput counts only the tokens after it. The cache panel reads `past.layers[i].keys` and `.values` to measure real allocation.

### 3. Speculative

```text
pre = target(prompt, use_cache=True)     # one prefill
next_logits = pre.logits[:, -1, :]
past = pre.past_key_values

while tokens < max_new_tokens:
    draft = draft_model.generate(prefix, max_new_tokens=k, greedy)
    verify = target(draft_tokens, past_key_values=past)  # one pass
    accept the longest matching prefix
    if all accepted:
        emit draft tokens + one bonus token from the target
    else:
        emit accepted prefix + target correction
        past.crop(-(k - accepted))       # drop rejected draft states
        target(correction, past)         # advance cache one step
```

Important details:

- Verification is **greedy**. The engine forces `temperature=0` and `top_p=1` in speculative mode so the target's argmax is a valid acceptance test. Mixing sampled tokens into this loop without a proper acceptance rule would change the distribution.
- The draft model re-prefills the current sequence each round. Maintaining a second KV cache and rolling it back would be faster but harder to audit; the extra cost is part of the experiment.
- Transformers 5.x `DynamicCache.crop` takes a **negative** delta. `past.crop(-n)` removes `n` tokens. Older 4.x versions used a positive value here; this project targets Transformers 5.x.
- When all draft tokens are accepted, the target also returns one bonus token from the logits following the last draft token.
- A draft can stop early at EOS or produce fewer than `k` tokens. The loop falls back to a normal target decode step in that case.
- The final leftover token (when only one slot remains in `max_new_tokens`) is taken directly from the current target logits without another forward pass. The measured cache can therefore be one token shorter than the text suggests.

## SSE event schema

Every event is a single `data:` line containing JSON, followed by a blank line.

### `token`

```json
{
  "type": "token",
  "text": "Hello",
  "token_id": 1234,
  "step": 0,
  "source": "prefill",
  "latency_ms": 42.1
}
```

`source` is `prefill`, `decode`, `draft`, `target`, or `correction`. In speculative mode `latency_ms` is the whole round time for every token in that round, not a per-token measurement.

### `draft`

Sent once per speculative round, before the accepted tokens:

```json
{
  "type": "draft",
  "proposed": ["The", " answer", " is"],
  "accepted": 2,
  "rejected": 1,
  "correction": " a",
  "bonus": null,
  "draft_ms": 31.4,
  "verify_ms": 88.2
}
```

`bonus` is non-null only when every proposed token was accepted.

### `final`

```json
{
  "type": "final",
  "metrics": {
    "mode": "cache",
    "prompt_tokens": 48,
    "generated_tokens": 64,
    "prefill_ms": 812.4,
    "ttft_ms": 840.1,
    "total_ms": 9120.5,
    "decode_times_ms": [102.1, 98.7],
    "prefill_tokens_per_sec": 59.1,
    "decode_tokens_per_sec": 6.9,
    "total_tokens_per_sec": 7.0,
    "itl_mean_ms": 100.4,
    "itl_p95_ms": 102.1,
    "kv_cache_bytes": 44040192,
    "kv_cache_tokens": 112,
    "kv_cache_layers": 24,
    "draft_tokens": 0,
    "accepted_tokens": 0,
    "rejected_tokens": 0,
    "verification_steps": 0,
    "acceptance_rate": null,
    "finish_reason": "length"
  }
}
```

The `decode_times_ms` array is truncated in this example; a real run contains one entry per decode step (or per speculative round).

### `error`

```json
{ "type": "error", "message": "Model is not loaded" }
```

HTTP-level errors (503 while loading) return a normal JSON error before the stream starts.

## Metrics definitions

Let `P` be prompt tokens, `G` generated tokens, `T_pre` prefill milliseconds, and `T_total` total milliseconds.

| Metric | Formula | Notes |
|---|---|---|
| Prefill tok/s | `P / (T_pre / 1000)` | One batched pass |
| TTFT | measured | Includes queueing, prefill, and (in speculative mode) the first draft round |
| Decode tok/s | `(G - 1) / ((T_total - T_pre) / 1000)` for cached/no-cache | Excludes the token produced by prefill |
| Decode tok/s (spec) | `G / ((T_total - T_pre) / 1000)` | First token comes from a decode round, not prefill |
| Total tok/s | `G / (T_total / 1000)` | Includes prefill |
| ITL mean / p95 | mean / 95th percentile of `decode_times_ms` | In speculative mode these are per-round times |
| Acceptance rate | `accepted_tokens / draft_tokens` | `null` when no drafts were proposed |
| Cache bytes | sum of key/value tensor bytes | Measured from `DynamicCache` |

Percentiles use linear interpolation and do not require NumPy.

## Concurrency and lifecycle

- The model loader runs on a daemon thread. `status` is one of `idle`, `loading`, `ready`, or `error`.
- Before loading, the engine checks the Hugging Face cache for `config.json`, `tokenizer.json`, and `model.safetensors` for both models. If both snapshots are complete, it calls `from_pretrained(..., local_files_only=True)` and avoids Hub requests. `INFERENCE_LOCAL_ONLY=1` forces this, `=0` forces online checks, and `auto` is the default.
- After loading the weights, the engine warms the no-cache, cached, cached-decode, and draft forward paths (`status_message = "Warming up..."`). This pages weights in from disk and initializes CPU kernels; `warmup_ms` is exposed in `/api/status`. Reporting `ready` before this pass makes the first chat turn dramatically slower.
- A `threading.Lock` serializes all generation and benchmark calls. The UI allows one stream at a time.
- FastAPI serves the sync `POST /api/chat` route in its threadpool. The generator yields SSE strings until it finishes or the client disconnects.
- Aborting the browser request closes the stream, but Python generation may run until its current step completes.

## Benchmark semantics

`POST /api/benchmark` runs fixed short generations with `temperature=0`:

- `compare="cache"`: cached first, then no-cache.
- `compare="speculative"`: cached baseline first, then speculative with 3 draft tokens.

The first result is the baseline for relative throughput in the UI. These are micro-benchmarks on a shared CPU; run them a few times and treat small differences as noise. Speculative speed depends on draft acceptance, draft cost, and target batch efficiency.

For a reproducible cache comparison, use `scripts/benchmark_cache.py` instead of the UI button. It sweeps several prompt lengths in both cache modes, records per-token medians, and writes `docs/cache-benchmark.{md,svg,json}`. Unlike the one-shot UI benchmark, it makes the context-length scaling visible.

## Failure modes and debugging

| Symptom | Likely cause | Fix |
|---|---|---|
| Status stays `loading` | Download, disk read, or warmup in progress | Watch the server console; check disk and network |
| Status becomes `error` | Missing model, OOM, incompatible Transformers | Read `status_message` in the UI or `/api/status` |
| Load fails only in local-only mode | Cache is incomplete | Set `INFERENCE_LOCAL_ONLY=0` and let it download, or run `scripts/download_models.py` |
| `503` on chat | Model is not ready | Wait for the ready pill |
| Speculative `crop` error | Transformers 4.x cache semantics | Use `transformers>=5.0` |
| Conversation fails mid-chat | 2048-token context exceeded | Start a new chat; history is not trimmed |
| Very slow no-cache mode | Expected quadratic recomputation | Compare with cached mode |
| Speculative slower than cache | Low acceptance or CPU draft overhead | Reduce draft tokens or use cached mode |

## Security and scope

This is a local teaching tool. It has no authentication, no sandbox, no rate limiting, and no prompt-injection defenses. Do not expose it to the public internet. Model weights and chat text stay on the machine; no external inference API is called.
