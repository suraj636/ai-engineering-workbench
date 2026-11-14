<div align="center">

# AI Engineering Workbench

**14 runnable AI projects — autonomous agents, classical ML pipelines, and deep-learning training runs. Every project is complete, measured, and runnable in place.**

</div>

<div align="center">

| Projects | Tracks | Lines of code | Model providers | Serving stacks |
|:--------:|:------:|:-------------:|:--------------:|:---------------|
| **14** | **3** | **32,400+** | **9** | **7** |

</div>

---

## ⚡ Run one now

Every project is self-contained — clone, install its one `requirements.txt`, run it.

```bash
git clone https://github.com/suraj636/ai-engineering-workbench.git
cd ai-engineering-workbench
```

```bash
# 🤖 Ask a DuckDB in plain English
cd agents/data/dbpilot-platform && pip install -r requirements.txt && uvicorn main:app --reload

# 💳 Categorise a transaction with retrieved few-shot examples (runs fully offline)
cd agents/rag/transaction-categorization-agent && pip install -r requirements.txt && python manage.py runserver

# 👁️ Camera app that learns your objects — no cloud, no API key
cd agents/on-device-memory/ai-assistant && uv sync && uv run python app.py

# 📈 Train a credit-risk model end to end
cd ml/supervised && pip install -r requirements.txt && python classification/train.py
```

---

## 📂 All projects

### 🤖 Agents — *systems that plan, call tools, retrieve, and act*

*   [🛠️ Code Assistant Agent](agents/coding/code-assistant-agent/) - A coding agent built from zero in 23 progressive layers: tool loop → skills → memory compaction → subagents → background jobs → permissions → MCP → git-worktree isolation
*   [📊 DBPilot](agents/data/dbpilot-platform/) - Plain-English analytics over DuckDB, shipped with a 500-question LLM-as-judge harness across 5 synthetic domains and 5 difficulty tiers
*   [🖼️ Infographic Generator](agents/media/infographic-media-generator/) - Turns a blog URL into an infographic, judges its own output with a vision model, and regenerates from the critique
*   [👁️ On-Device Memory Assistant](agents/on-device-memory/ai-assistant/) - Learns your objects from the camera and recalls where you saw them — CLIP + Nomic + Whisper, fully offline, zero API key
*   [💳 Transaction Categorizer](agents/rag/transaction-categorization-agent/) - Django REST service that labels transactions from similarity-retrieved few-shot examples and calibrates its own confidence
*   [📞 Telephony Voice Agent](agents/voice-agent/telephony-agent/) - Real-time phone agent: Plivo → streaming STT → LLM → switchable TTS, with barge-in, playout tracking, and per-call cost accounting

### 📈 ML — *classical pipelines from raw data to a served model*

*   [📈 Supervised Pipelines](ml/supervised/) - Gradient Boosting credit-risk classification and Random Forest credit-score regression, each with baselines, metrics, joblib artifacts, and inference scripts
*   [🎯 Unsupervised Pipeline](ml/unsupervised/) - K-Means customer segmentation with silhouette, Calinski-Harabasz, and Davies-Bouldin validation
*   [🧪 Comment Polarity Analyzer](ml/nlp/comment-polarity-analyzer/) - TensorFlow/Keras BiLSTM multi-label toxic-comment classifier on Jigsaw data, with a Gradio demo
*   [💭 Sentiment Analysis on Social Media](ml/nlp/sentiment-analysis-social-media/) - NLTK preprocessing and TF-IDF features into Naive Bayes and Random Forest depression-text classifiers
*   [📄 Textual Analysis of Articles](ml/nlp/textual-analysis-articles/) - Web scraping and readability analytics: sentiment polarity, Fog Index, syllable counts, and pronoun statistics into a structured CSV
*   [🎬 Recommendation Systems](ml/recommenders/recommendation-systems/) - Movie content similarity with CountVectorizer, plus a book popularity and collaborative-filtering recommender

### 🧠 DL — *language models trained from scratch and adapted*

*   [🧠 MiniGPT Pretraining](dl/pretraining/jax-pretraining-workflow/) - A ~3.5M-parameter transformer pretrained from scratch on TinyStories in JAX/Flax NNX, with a custom BPE tokenizer, checkpoints, loss curves, and a Gradio demo
*   [🦙 Gemma 3 Fine-tuning](dl/fine-tuning/gemma-3-finetuning/) - Parameter-efficient LoRA fine-tuning of Gemma 3 with Unsloth and 4-bit loading on the FineTome-100k conversational dataset

<details>
<summary>🔬 Scaffold</summary>

*   [🧪 RAG Hybrid Search](agents/rag/rag-hybrid-search/) - reserved for dense + sparse retrieval fusion

</details>

---

## 🗂 Repository structure

```text
ai-engineering-workbench/
├── agents/                            # 🤖 agentic systems
│   ├── coding/code-assistant-agent/
│   ├── data/dbpilot-platform/
│   ├── media/infographic-media-generator/
│   ├── on-device-memory/ai-assistant/
│   ├── voice-agent/telephony-agent/
│   └── rag/
│       ├── transaction-categorization-agent/
│       └── rag-hybrid-search/          # scaffold
│
├── ml/                                # 📈 classical machine learning
│   ├── supervised/                    # classification + regression
│   ├── unsupervised/                  # clustering
│   ├── nlp/                           # 3 NLP projects
│   └── recommenders/                  # recommendation systems
│
└── dl/                                # 🧠 deep learning
    ├── pretraining/jax-pretraining-workflow/
    └── fine-tuning/gemma-3-finetuning/
```

---

## 🏗 Architecture by folder

### 🤖 `agents/`

Seven projects, each a self-contained application with its own entry point, dependencies, and configuration. They share three architectural habits:

1. **Layered boundaries** — transport never decides, services never render, brain never imports the camera.
2. **Pluggable providers** — every external model sits behind one interface with a factory (`llm_provider/factory.py`, `tts_factory.py`), so swapping Gemini for Groq or Sarvam for Inworld is a config change.
3. **Self-critique loops** — the infographic generator, the coding agent, and the categorizer all evaluate their own output and feed the critique back in.

```text
agents/
├── coding/code-assistant-agent/
│   └── code-assistant-agent/
│       ├── core.py                    # top-level entry
│       ├── litellm_config.yaml        # route any OpenAI model through Anthropic SDK
│       └── layer/
│           ├── core.py                # ★ shared engine: tools, permissions, stream_loop
│           ├── config/                # permissions.yaml, mcp_config.yaml
│           ├── skills/                # 5 SKILL.md files, loaded lazily
│           ├── 1. the_basic_loop/             # 01 perception → 04 subagents
│           ├── 2. memory_and_knowledge/       # 05 skills → 07 task DAG
│           ├── 3. teamwork_and_background_jobs/# 08 background → 12 worktrees
│           ├── 4. getting_ready_for_real_users/# 13 streaming → 17 sessions
│           ├── 5. making_it_super_fast/       # 18 parallel → 21 MCP
│           └── 6. final_enterprise_upgrades/  # 22 Redis mailbox → 23 worktrees
│
├── data/dbpilot-platform/
│   ├── main.py                        # FastAPI + static SPA
│   ├── backend/
│   │   ├── api/endpoints.py           # POST /api/query
│   │   ├── models/dbpilot_models.py
│   │   └── pipeline/
│   │       ├── agents.py              # ★ schema → SQL → execute → synthesise
│   │       ├── schema_extractor.py
│   │       └── executor.py            # DuckDB
│   ├── eval/                          # ★ the evaluation harness
│   │   ├── generate_datasets.py       # 5 synthetic domains, seeded
│   │   ├── generate_qa.py             # 100 QAs per domain, 5 tiers
│   │   ├── llm_judge.py               # 4-dimension rubric
│   │   └── orchestrator.py            # HTTP client + scorer
│   └── frontend/                      # vanilla JS, no build step
│
├── media/infographic-media-generator/
│   ├── main.py                        # POST /api/generate
│   ├── backend/agent.py               # ★ ADK agent + generate/evaluate/regenerate
│   └── frontend/
│
├── on-device-memory/ai-assistant/
│   ├── app.py                         # CLI + headless replay
│   ├── assistant/
│   │   ├── brain/                     # decisions only — no camera, no HTTP
│   │   │   ├── memory.py              # ★ Qdrant Edge, 2 named vectors
│   │   │   ├── models.py              # lazy CLIP / Nomic / Whisper
│   │   │   ├── robot.py               # teach / recognise / ask / forget
│   │   │   └── labels.py
│   │   ├── vision/                    # perception + drawing only
│   │   │   ├── focus.py               # YOLOE + BoT-SORT, centre-crop fallback
│   │   │   └── draw.py
│   │   └── web/                       # transport only — MJPEG, TLS, audio
│   │       ├── server.py
│   │       └── page.html
│   └── testdata/                      # 7 replay photos (CC BY-SA 4.0)
│
├── voice-agent/telephony-agent/
│   ├── main.py                        # FastAPI, 3 routers, startup warm-up
│   └── backend/
│       ├── agents/voice_agent.py      # ★ state machine, turns, barge-in, metrics
│       ├── routes/
│       │   ├── plivo_routes.py        # /plivo/inbound, /answer, /outbound
│       │   ├── websocket_routes.py    # /ws/plivo, /ws/browser, /ws/events
│       │   └── api_routes.py          # /api/config, /stats, /history, /warmup
│       ├── services/
│       │   ├── assemblyai_stt.py      # streaming STT
│       │   ├── sarvam_llm.py          # SSE chat completions
│       │   ├── sarvam_tts.py          # ★ default TTS
│       │   ├── inworld_tts.py         # alternate TTS
│       │   ├── speechify_tts.py       # alternate TTS
│       │   ├── tts_factory.py         # one contract, three providers
│       │   ├── plivo_service.py
│       │   ├── warmup.py              # background provider warm-up
│       │   └── network_check.py       # DNS/TCP/TLS/jitter probe
│       ├── session_store.py           # in-memory registry + event bus
│       ├── call_db.py                 # SQLite history
│       ├── config.py                  # Settings + RuntimeConfig
│       └── utils/                     # μ-law codec, resampler, logging
│
└── rag/
    ├── transaction-categorization-agent/
    │   ├── manage.py
    │   ├── categorizer/
    │   │   ├── views.py, urls.py, schemas.py, serializers.py
    │   │   ├── services/
    │   │   │   ├── categorizer.py     # ★ the 7-step pipeline
    │   │   │   ├── retrieval.py       # SequenceMatcher + exact-payee pinning
    │   │   │   ├── context_builder.py
    │   │   │   ├── response_parser.py # JSON parse + salvage
    │   │   │   └── confidence.py      # ★ calibration
    │   │   ├── llm_provider/          # base, factory, gemini, groq, mock
    │   │   ├── few_shot/few_shot.py   # 50 labelled + 13 held-out samples
    │   │   └── tests/                 # 6 modules, no network needed
    │   └── config/
    └── rag-hybrid-search/             # scaffold
```

### 📈 `ml/`

Pipelines that follow one shape — **load → preprocess → baseline → train → validate → serialise → infer** — with the fitted `Pipeline` (not just the model) persisted as a joblib artifact so inference scales and encodes exactly as training did.

```text
ml/
├── supervised/
│   ├── classification/train.py        # GradientBoostingClassifier
│   ├── regression/train.py            # RandomForestRegressor
│   ├── inference/test_classification.py
│   ├── inference/test_regression.py
│   └── weights/                       # created on first run
│
├── unsupervised/
│   ├── clustering/train.py            # KMeans(k=4)
│   ├── inference/test_clustering.py
│   └── weights/                       # created on first run
│
├── nlp/
│   ├── comment-polarity-analyzer/     # BiLSTM multi-label, Gradio demo
│   ├── sentiment-analysis-social-media/ # TF-IDF + NB/RF
│   └── textual-analysis-articles/     # scraping + readability CSV
│
└── recommenders/
    └── recommendation-systems/        # 2 notebooks
```

### 🧠 `dl/`

Language-model training at two scales: **from scratch** and **adapted**. Both are small enough to read end to end on one screen.

```text
dl/
├── pretraining/jax-pretraining-workflow/
│   ├── src/
│   │   ├── config.py                  # every hyperparameter in one file
│   │   ├── data.py                    # ByteLevel BPE + PyGrain loaders
│   │   ├── model.py                   # MiniGPT: embeds → N blocks → head
│   │   ├── train.py                   # nnx.jit loop, AdamW, Orbax checkpoint
│   │   ├── infer.py                   # top-k sampling + Gradio
│   │   └── test_queries.py            # 10 sample generations
│   └── training_loss.png
│
└── fine-tuning/gemma-3-finetuning/
    ├── finetune_gemma3.py             # 4-bit load → LoRA → train → save
    ├── data/sample_conversations.jsonl
    └── tests/
```

---

## ▶ Running each project

| Project | Install | Run |
|---|---|---|
| `agents/coding/code-assistant-agent` | `pip install -r requirements.txt` | `cd code-assistant-agent/layer && PYTHONPATH=. python "4. getting_ready_for_real_users/17_session_management.py"` |
| `agents/data/dbpilot-platform` | `pip install -r requirements.txt` | `uvicorn main:app --reload` |
| `agents/media/infographic-media-generator` | `pip install -r requirements.txt` | `uvicorn main:app --reload` |
| `agents/on-device-memory/ai-assistant` | `uv sync --extra detect` | `uv run python app.py` |
| `agents/rag/transaction-categorization-agent` | `pip install -r requirements.txt` | `python manage.py runserver` |
| `agents/voice-agent/telephony-agent` | `pip install -r requirements.txt` | `uvicorn main:app --host 0.0.0.0 --port 8000` |
| `ml/supervised` | `pip install -r requirements.txt` | `python classification/train.py` |
| `ml/unsupervised` | `pip install -r requirements.txt` | `python clustering/train.py` |
| `ml/nlp/comment-polarity-analyzer` | `pip install tensorflow pandas matplotlib scikit-learn gradio` | open `Comment_polarity_checker.ipynb` |
| `ml/nlp/sentiment-analysis-social-media` | `pip install nltk pandas scikit-learn seaborn wordcloud` | open `SentimentAnalysis.ipynb` |
| `ml/nlp/textual-analysis-articles` | `pip install requests beautifulsoup4 pandas nltk numpy` | unzip `Textual Analysis.zip`, then open `SentimentAnalysis.ipynb` |
| `ml/recommenders/recommendation-systems` | `pip install pandas scikit-learn matplotlib` | open either notebook |
| `dl/pretraining/jax-pretraining-workflow` | `pip install -r requirements.txt` | `python -m src.train` |
| `dl/fine-tuning/gemma-3-finetuning` | `pip install -r requirements.txt` | `python finetune_gemma3.py` |

Each project keeps its own `.env` — copy the `.env.example` next to it and fill in the keys. Two projects run with **no API key at all**: `transaction-categorization-agent` falls back to a deterministic mock provider, and `ai-assistant` never leaves the machine.

---

## 💡 Why this workbench exists

This is a **working notebook, not a list of links**. Every project here was built to answer a concrete engineering question, and the answer is visible in the code and in the measured output — not in a description of someone else's work.

**The through-line is evaluation.** A lot of AI code demos well and measures nothing. Here, each project carries its own proof:

- `dbpilot-platform` generates 500 questions across 5 synthetic domains and 5 difficulty tiers, then scores every answer with both a deterministic check and a 4-dimension LLM judge.
- `transaction-categorization-agent` ships 6 test modules that run with no network and no key, plus a 13-sample held-out benchmark scored at **13/13, average confidence 0.96**.
- `supervised` and `unsupervised` persist baselines *and* production models side by side, so the jump from Logistic Regression to Gradient Boosting is a number, not a claim.
- `jax-pretraining-workflow` charts train and validation loss separately — and the curve shows the overfit honestly.
- `gemma-3-finetuning` is the counter-example kept on purpose: it ships **no** eval, because that is the gap worth noticing.

**The second through-line is that the hard parts are in the repo.** Barge-in handling, cross-chunk audio resampling, provider failover, confidence calibration, permission enforcement, MCP transport, git-worktree isolation — these are the parts that decide whether an agent works in production, and they are all here in readable form rather than hidden behind a framework.

**The third is deliberate strangeness.** Every project works standalone with no shared abstraction, because learning something means running it, breaking it, and reading the whole thing. The workbench gives that: clone one folder, install one file, run it.

**What it is not.** Not a framework, not a library, and not a product. There is no `pip install ai-engineering-workbench`, no plugin API, and no orchestration layer across the tracks. It is 14 self-contained systems that share a directory and a standard of proof.

---

## 🗺 Roadmap

- **Inference optimisation** — `dl/` gains an `inference/` subcategory for quantization, KV-cache optimisation, continuous batching, speculative decoding, and latency/throughput benchmarks.
- **Evaluation & observability** — promote `dbpilot-platform`'s harness into a standalone evaluation repository that any project in the workbench can plug into.
- **Production LLM infrastructure** — deployment patterns, guardrails, cost controls, rate limiting, and monitoring, shared across the agent track.
- **Hybrid retrieval** — implement `rag-hybrid-search` as dense + sparse score fusion, then point `transaction-categorization-agent`'s retrieval at it.
- **RAG as a top-level track** — promote `agents/rag/` once it holds more than one implemented retrieval system.

---

## 📄 Credits & licence

Each project originates from an upstream repository authored here and linked from its own folder README; several were adopted from external projects and are credited in place. The original repositories remain the source of truth for their history.

This workbench is published for learning and reuse.
