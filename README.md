<div align="center">

# AI Engineering Workbench

**A hands-on collection of AI projects spanning agents, machine learning, and deep-learning workflows.**

</div>

<div align="center">

**10+ runnable projects + 1 scaffold** · Agents · ML · Deep Learning

</div>

## 🧰 Tech stack

<div align="center">

<img src="assets/tech-stack.svg" alt="Static technology icons grouped by category: programming languages, HTML/CSS, SQL and notebooks; agent frameworks and protocols; backend, APIs and services; model providers; ASR and TTS voice services; machine learning, data and inference tools." width="100%" />

<sub>Grouped by **languages, web, queries & notebooks**, **agentic frameworks & protocols**, **backend & services**, **model providers**, **voice services (ASR/TTS)**, and **ML & data**.</sub>

</div>

---

## ⚡ Run one now

Every project is self-contained — follow its own setup, install, and run instructions.

```bash
git clone https://github.com/suraj636/ai-engineering-workbench.git
cd ai-engineering-workbench
```

```bash
# 🤖 Ask a DuckDB in plain English
cd agents/data/dbpilot-platform && pip install -r requirements.txt && uvicorn main:app --reload

# 🕸️ Crawl a website into one navigation-structured knowledgebase
cd agents/crawler && python3 -m venv .venv && .venv/bin/pip install -r requirements.txt && .venv/bin/playwright install chromium && bash setup-local.sh && .venv/bin/uvicorn main:app --host 127.0.0.1 --port 8000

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
*   [🕸️ Sitewright Crawler](agents/crawler/) - Recursively crawls internal pages and synthesizes them into one source-attributed, navigation-structured Markdown knowledgebase with deterministic NLP — no LLM involved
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
│   ├── crawler/                        # recursive crawl → navigation-structured Markdown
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

Eight entries, including seven runnable projects and one README-only scaffold. Each runnable project is a self-contained application with its own entry point, dependencies, and configuration. They share three architectural habits:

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
├── crawler/
│   ├── main.py                         # FastAPI + static dashboard
│   ├── backend/
│   │   ├── agents/                     # LangGraph crawl/extract/synthesize graph
│   │   ├── api/                        # job, status, download, settings endpoints
│   │   └── services/                   # Crawl4AI, URL policy, NLP synthesis
│   └── frontend/                       # responsive vanilla-JS dashboard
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
