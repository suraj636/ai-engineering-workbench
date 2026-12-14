# Inference Optimization & Serving

Local inference experiments: latency, KV cache, speculative decoding, and serving patterns.

| Project | What it does | Stack | Status |
|---|---|---|---|
| [llm-inference-lab](llm-inference-lab) | CPU SmolLM chat lab with prefill/decode telemetry, live KV-cache measurement, three generation modes (no cache, cache, speculative), SSE streaming, and a custom inspector UI. | PyTorch · Transformers · FastAPI · JS | Implemented |

## About the lab

`llm-inference-lab` runs `SmolLM-1.7B-Instruct` with `SmolLM-135M-Instruct` as a draft model on CPU. The browser UI streams tokens and exposes:

- prompt prefill latency and prefill throughput;
- per-step decode timing and inter-token latency;
- measured KV-cache bytes and tokens;
- draft acceptance, rejection, and corrections;
- cached-vs-no-cache and baseline-vs-speculative micro-benchmarks.

It is a teaching and observability tool, not a production server. There is no authentication, quantization, continuous batching, or multi-user scheduling. Model weights download from Hugging Face on first run and are not committed.

Quick start:

```powershell
python -m pip install -r requirements.txt
python scripts/download_models.py
python -m uvicorn app:app --reload
```

See [llm-inference-lab/README.md](llm-inference-lab/README.md) for modes, metrics, and limitations, and [llm-inference-lab/docs/architecture.md](llm-inference-lab/docs/architecture.md) for the request flow and SSE schema.

## Planned topics

- Quantization and low-precision inference
- KV-cache optimization beyond the baseline cache
- Continuous batching and throughput tuning
- Speculative decoding variants and acceptance rules
- Latency and throughput benchmarking
- Model serving and deployment
