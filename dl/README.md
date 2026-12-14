# 🧠 DL

Deep-learning workflows: pretraining, fine-tuning, and local inference optimization.

Three projects, each small enough to read end to end on one screen — the point of this track is that you can hold the whole training loop in your head.

---

## 🗂 Folder structure

```text
dl/
├── pretraining/
│   └── jax-pretraining-workflow/      # MiniGPT from scratch on TinyStories
│       ├── src/
│       │   ├── config.py              # every hyperparameter in one file
│       │   ├── data.py                # ByteLevel BPE + PyGrain loaders
│       │   ├── model.py               # MiniGPT: embeddings → N blocks → head
│       │   ├── train.py               # jit'd training loop + Orbax checkpoint
│       │   ├── infer.py               # top-k sampling + Gradio demo
│       │   └── test_queries.py        # 10 sample generations
│       └── training_loss.png
│
├── fine-tuning/
│   └── gemma-3-finetuning/            # LoRA on Gemma 3
│       ├── finetune_gemma3.py         # 4-bit load → LoRA → train → save
│       ├── data/sample_conversations.jsonl
│       └── tests/
│
└── inference/
    └── llm-inference-lab/             # CPU inference observatory
        ├── app.py
        ├── inference_lab/             # engine, cache, metrics
        ├── static/                    # streaming inspector UI
        └── tests/
```

---

## 📦 Projects

### 🧠 [jax-pretraining-workflow](pretraining/jax-pretraining-workflow/)

**Motive** — Fine-tuning teaches you to use someone else's tokenizer and someone else's weights. Pretraining teaches you what those actually are — so this project trains a transformer from raw text up, with nothing pre-trained in the room.

**Result** — A ~3.5M-parameter MiniGPT in JAX/Flax NNX: token + position embeddings, 6 pre-norm transformer blocks (6 heads, 192-dim, GELU feed-forward), and a tied-free output head. Every stage is explicit — a custom `ByteLevelBPETokenizer` trained on the train split only, PyGrain for shuffling and batching, a pad-masked cross-entropy loss, AdamW with warmup-cosine decay and gradient clipping, Orbax checkpoints, and top-k sampling for generation. The loss curve is committed, and it shows the overfit honestly: train reaches 5.70 while validation plateaus at 5.92. Ships a Gradio demo for free-form story generation.

### 🦙 [gemma-3-finetuning](fine-tuning/gemma-3-finetuning/)

**Motive** — Full fine-tuning does not fit on consumer hardware and usually does not need to. This project exists to show how little has to change to adapt a pretrained model.

**Result** — Gemma 3 loaded in 4-bit through Unsloth, adapted with LoRA (r=16 across all attention and MLP projections), and trained on the FineTome-100k conversational dataset with TRL's `SFTTrainer` — 60 steps at 2e-4, bf16/fp16 auto-detected. The dataset is normalised to ShareGPT format and rendered through the Gemma 3 chat template before training. Ships the LoRA adapter as `finetuned_model/`.

**Kept as the counter-example.** This project deliberately ships **no** evaluation — no held-out split, no metrics, no loss curve. That gap is the point: it sits next to `dbpilot-platform` and `transaction-categorization-agent`, which measure everything, so the contrast is visible rather than argued.

### 🔬 [llm-inference-lab](inference/llm-inference-lab/)

**Motive** — Quantization and serving papers are hard to reason about without seeing the bytes and timings move. This lab makes those costs visible on a CPU, where every trade-off is honest.

**Result** — CPU SmolLM-1.7B-Instruct with a 135M draft model, streaming tokens through a custom inspector. It exposes prefill/decode latency and throughput, measured KV-cache bytes, speculative draft acceptance and corrections, three generation modes, SSE streaming, and cached-vs-no-cache micro-benchmarks. A teaching and observability tool, not a production server.

---

## 🔁 Shared patterns

| Pattern | Where it shows up |
|---|---|
| All hyperparameters in one file | `src/config.py` |
| Trainer state persisted, not just weights | Orbax checkpoint in pretraining, `outputs/` in fine-tuning |
| Train and validation loss tracked separately | pretraining's `training_loss.png` |
| Tests that run without a GPU | `tests/test_finetune_config.py` uses `importorskip` |
