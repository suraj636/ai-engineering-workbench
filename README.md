<div align="center">

# AI Engineering Workbench

**A hands-on portfolio of AI systems — agents, machine learning, and deep learning.**

**19 projects** · **3 tracks** · **12 browser demos** · **local-first**

</div>

## What this is

A single, runnable AI engineering portfolio. The projects span agentic systems, classical ML pipelines, and deep-learning workflows, and each one keeps its own README, setup, and run commands. Most run entirely on a laptop; the cloud-backed projects read their keys from environment variables. Twelve projects ship custom browser interfaces, each designed around its own workflow.

- **Agents** — planning, tool use, retrieval, memory, permissions, real-time voice, and always-on monitoring.
- **ML pipelines** — data preparation, training, evaluation, artifact serialization, and inference.
- **DL workflows** — pretraining, fine-tuning, and CPU inference optimization.

## Tech stack

<img src="assets/tech-stack.svg" alt="Technology icons grouped by category: languages, web, and notebooks; agent frameworks and protocols; backend, APIs and services; model providers; ASR and TTS voice services; machine learning, data and inference tools." width="100%" />

<sub>Grouped by <strong>languages, web &amp; notebooks</strong>, <strong>agent frameworks &amp; protocols</strong>, <strong>backend &amp; services</strong>, <strong>model providers</strong>, <strong>voice services</strong>, and <strong>ML, data &amp; inference</strong>.</sub>

## Frontend demos

Twelve projects ship a browser interface. The table links to each project.

| # | Demo | Project | What you can do |
|---|---|---|---|
| 01 | Live inference chat | [Inference Lab](dl/inference/llm-inference-lab) | Chat with SmolLM on CPU; inspect prefill, decode, turn receipts, live KV-cache bytes, and speculative acceptance |
| 02 | Natural-language analytics | [DBPilot](agents/data/dbpilot-platform) | Connect a DuckDB database and ask questions in plain English; see the generated SQL and results |
| 03 | Blog → infographic | [Infographic Generator](agents/media/infographic-media-generator) | Paste a blog URL and get a generated infographic, evaluated and regenerated from feedback |
| 04 | Real-time voice console | [Telephony Agent](agents/voice-agent/telephony-agent) | Place browser or phone calls, watch live transcripts, and review latency and cost |
| 05 | Camera memory | [On-Device Memory Assistant](agents/on-device-memory/ai-assistant) | Teach objects from the camera, then ask where and when it last saw them |
| 06 | Story generation | [MiniGPT Pretraining](dl/pretraining/jax-pretraining-workflow) | Prompt a ~3.5M-parameter model trained from scratch on TinyStories |
| 07 | Toxicity scoring | [Comment Polarity Analyzer](ml/nlp/comment-polarity-analyzer) | Score two comments side by side; see six label verdicts and a flagged-label count for each |
| 08 | Recommendations | [Recommendation Studio](ml/recommenders/recommendation-systems) | Search TMDB 5000 movies or Book-Crossing books; pick a title and get ranked recommendations with match scores and reasons |
| 09 | Site crawler | [Sitewright Crawler](agents/crawler) | Crawl an internal site and read the generated navigation-structured Markdown knowledgebase |
| 10 | Retrieval lab | [RAG Retrieval Lab](agents/rag/rag-retrieval-lab) | Load a starter paper or upload a PDF; watch indexing, run suggested queries, and compare dense, dense+rerank, BM25, hybrid RRF, and hybrid+rerank chunks |
| 11 | Neural notes desk | [NeuralNotes](agents/persistent-agents/neuralnotes) | Review alert and daily briefing dispatches, see what the desk remembers from feedback, and leave margin notes from email previews |
| 12 | Multi-thread AI chat | [Chat Bot](agents/chat-bot) | Sign in, keep multiple threads with streamed replies and memory summaries, use web/tool lookups, generate and preview downloadable Excel/PDF/Word files in an artifact window, and pick options in validated A2UI cards |

The rebuilt interfaces are responsive. On phones, the dashboards switch between compact panels (for example Ask/Inspect, Pick/Selected/Picks, Brief/Artboard, or Desk/Dispatches/Margin Notes) instead of stacking long pages.

## Run one now

Every project is self-contained. These three cover the range: a fully local CPU app, a cloud-backed agent, and an offline on-device app.

```bash
# Inference Lab — CPU-only, no API key
cd dl/inference/llm-inference-lab
python -m pip install -r requirements.txt
python scripts/download_models.py
python -m uvicorn app:app --host 127.0.0.1 --port 8000

# DBPilot — needs OPENAI_API_KEY and generated DuckDB datasets
cd agents/data/dbpilot-platform
python -m pip install -r requirements.txt
uvicorn main:app --reload

# On-Device Memory Assistant — Python 3.12+, uv
cd agents/on-device-memory/ai-assistant
uv sync
uv run python app.py
```

## Projects

### Agents

*Systems that plan, call tools, retrieve, and act.*

| Project | What it does | Stack | Status |
|---|---|---|---|
| [Code Assistant Agent](agents/coding/code-assistant-agent) | Coding agent built in 23 layers: tool loop, skills, memory compaction, subagents, background jobs, permissions, MCP, sessions, and git-worktree isolation. | Python · Anthropic / LiteLLM · MCP | Implemented |
| [Sitewright Crawler](agents/crawler) | Recursive crawler that synthesizes internal pages into one source-attributed, navigation-structured Markdown knowledgebase with deterministic NLP. | FastAPI · Playwright · Python | Implemented |
| [DBPilot](agents/data/dbpilot-platform) | Plain-English analytics over DuckDB, with a synthetic-data generator and a 500-question LLM-as-a-judge harness. | FastAPI · LangChain · DuckDB · JS | Implemented |
| [Infographic Generator](agents/media/infographic-media-generator) | Turns a blog URL into an infographic, judges its own output with a vision model, and regenerates from the critique. | Google ADK · Gemini · FastAPI | Implemented |
| [On-Device Memory Assistant](agents/on-device-memory/ai-assistant) | Learns objects from the camera and recalls where they were seen — CLIP + Nomic + Whisper, fully offline. | CLIP · Nomic · Whisper · Qdrant Edge · OpenCV | Implemented |
| [Telephony Voice Agent](agents/voice-agent/telephony-agent) | Real-time phone agent: streaming STT → LLM → switchable TTS, with barge-in, playout tracking, and per-call cost accounting. | FastAPI · Plivo · AssemblyAI · Sarvam · SQLite | Implemented |
| [Transaction Categorizer](agents/rag/transaction-categorization-agent) | Django REST service that labels transactions from similarity-retrieved few-shot examples and calibrates its own confidence. | Django REST · scikit-learn · LLM clients | Implemented |
| [RAG Retrieval Lab](agents/rag/rag-retrieval-lab) | Local PDF ingestion with recursive sentence-aware chunking, a visible chunk/embed/store pipeline and chunk inspector, three auto-downloaded starter papers, ten suggested queries, and five-way chunk retrieval over Qdrant + BM25: dense, dense+rerank, BM25, hybrid RRF, and hybrid+rerank. | Qdrant · BGE-small · BM25 · FastAPI · JS | Implemented |
| [Chat Bot](agents/chat-bot) | Authenticated multi-user, multi-thread AI assistant with streamed Groq `openai/gpt-oss-120b` replies, MongoDB persistence, versioned thread and latest-10 user memory, agentic web/tool lookups, downloadable Excel/Word/PDF/CSV documents with a designed artifact preview window, attachments, and server-validated A2UI v1.0 interactive cards. | FastAPI · MongoDB · Groq · React/Vite · SSE · A2UI | Implemented |
| [NeuralNotes](agents/persistent-agents/neuralnotes) | Always-on, goal-oriented research desk: watches blog and research pages, emails short alerts for new group A posts, analyses group B articles and sends a daily 11 pm briefing, learns from email feedback through nightly dreaming, and records traces, evals, budget guardrails, kill switch, and audit trails. | FastAPI · SQLite · RSS/HTML · OpenCode Go · OpenAI · Claude · SMTP | Implemented |

### ML Pipelines

*Classical pipelines from raw data to a served model.*

| Project | What it does | Stack | Status |
|---|---|---|---|
| [Supervised Pipelines](ml/supervised) | Credit-risk classification and credit-score regression with baselines, metrics, joblib artifacts, and inference scripts. | scikit-learn · pandas · joblib | Implemented |
| [Unsupervised Pipeline](ml/unsupervised) | K-Means customer segmentation with silhouette, Calinski-Harabasz, and Davies-Bouldin validation. | scikit-learn · pandas · joblib | Implemented |
| [Comment Polarity Analyzer](ml/nlp/comment-polarity-analyzer) | TensorFlow/Keras BiLSTM multi-label toxic-comment classifier trained on Jigsaw data, with a Gradio demo. | TensorFlow/Keras · Gradio | Implemented |
| [Sentiment Analysis on Social Media](ml/nlp/sentiment-analysis-social-media) | Depression-text classification with NLTK preprocessing, TF-IDF features, and Naive Bayes / Random Forest models. | NLTK · scikit-learn · pandas | Implemented |
| [Textual Analysis of Articles](ml/nlp/textual-analysis-articles) | Web-scraping and readability analytics: sentiment polarity, Fog Index, word statistics, and pronoun counts into a structured CSV. | BeautifulSoup · NLTK · pandas | Implemented |
| [Recommendation Systems](ml/recommenders/recommendation-systems) | TMDB 5000 content-based movies and Book-Crossing collaborative books in a two-mode studio with server-side search across ~4,800 movies and ~3,000 books. | pandas · scikit-learn · FastAPI | Implemented |

### DL Pipelines

*Language models trained from scratch, adapted, and served.*

| Project | What it does | Stack | Status |
|---|---|---|---|
| [MiniGPT Pretraining](dl/pretraining/jax-pretraining-workflow) | A ~3.5M-parameter transformer pretrained from scratch on TinyStories in JAX/Flax NNX, with a custom BPE tokenizer, checkpoints, loss curves, and a Gradio demo. | JAX/Flax NNX · Orbax · Gradio | Implemented |
| [Gemma 3 Fine-tuning](dl/fine-tuning/gemma-3-finetuning) | Parameter-efficient LoRA fine-tuning of Gemma 3 with Unsloth and 4-bit loading on the FineTome-100k conversational dataset. | Unsloth · LoRA · Transformers | Implemented |
| [Inference Lab](dl/inference/llm-inference-lab) | CPU SmolLM chat and inference observatory: prefill/decode telemetry, live KV-cache measurement, speculative decoding, SSE streaming, and a cache benchmark. | PyTorch · Transformers · FastAPI · JS | Implemented |

## Repository layout

```text
ai-engineering-workbench/
├── assets/                       # tech-stack graphic
│
├── agents/
│   ├── chat-bot/
│   ├── coding/code-assistant-agent/
│   ├── crawler/
│   ├── data/dbpilot-platform/
│   ├── media/infographic-media-generator/
│   ├── on-device-memory/ai-assistant/
│   ├── persistent-agents/neuralnotes/
│   ├── voice-agent/telephony-agent/
│   └── rag/
│       ├── transaction-categorization-agent/
│       └── rag-retrieval-lab/
│
├── ml/
│   ├── supervised/
│   ├── unsupervised/
│   ├── nlp/
│   │   ├── comment-polarity-analyzer/
│   │   ├── sentiment-analysis-social-media/
│   │   └── textual-analysis-articles/
│   └── recommenders/recommendation-systems/
│
└── dl/
    ├── pretraining/jax-pretraining-workflow/
    ├── fine-tuning/gemma-3-finetuning/
    └── inference/llm-inference-lab/
```

## Notes

- Every project is self-contained. Install from its own `requirements.txt` (or `pyproject.toml`) and follow its README.
- Model weights and datasets are not committed. Each README covers what to download and where it lands.
- Cloud-backed projects read keys from environment variables; no secrets are committed.
- Python 3.10 is the baseline. The on-device assistant and telephony agent require Python 3.12+.
- Some projects need a GPU, provider credentials, or generated data; their READMEs state the prerequisites.

<sub>Last updated: 2026-12-17</sub>
