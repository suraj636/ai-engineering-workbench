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

| Project | What it does | Stack |
|---|---|---|
| [Code Assistant Agent](agents/coding/code-assistant-agent) | A coding assistant built from scratch in 23 small layers. It can read and edit files, run shell commands, save and resume sessions, use helper agents, and work inside a separate output folder so it doesn't touch your main repo. | Python · Anthropic / LiteLLM · MCP |
| [Sitewright Crawler](agents/crawler) | Give it a website address and it explores the internal pages for you, then turns them into one clean Markdown guide with a table of contents and a source link for every page. It uses fixed rules instead of an LLM, so every crawl stays predictable and easy to trace. | FastAPI · Playwright · Python |
| [DBPilot](agents/data/dbpilot-platform) | Ask questions about a database in plain English and see the answer, the generated SQL, and the result table side by side. It also includes sample data and a 500-question evaluation setup so you can check how accurate the SQL really is. | FastAPI · LangChain · DuckDB · JS |
| [Infographic Generator](agents/media/infographic-media-generator) | Paste a blog post URL and the agent turns it into an infographic image. A second vision model checks the result for accuracy and style, and if something is wrong it feeds that feedback into another try, up to three attempts. | Google ADK · Gemini · FastAPI |
| [On-Device Memory Assistant](agents/on-device-memory/ai-assistant) | A camera app that runs completely offline. Teach it an object by showing it and saying its name, and later ask where it was last seen; it uses local image, text, and speech models to recognise and remember the object. | CLIP · Nomic · Whisper · Qdrant Edge · OpenCV |
| [Telephony Voice Agent](agents/voice-agent/telephony-agent) | A phone agent that listens, thinks, and talks back in real time. Callers can interrupt while it is speaking, and a dashboard shows live transcripts, response times, cost estimates, and both browser and phone call history. | FastAPI · Plivo · AssemblyAI · Sarvam · SQLite |
| [Transaction Categorizer](agents/rag/transaction-categorization-agent) | Send it a transaction description and a company's chart of accounts, and it suggests the right category using similar past examples. It checks the answer against the allowed categories and adjusts confidence instead of trusting the model blindly. | Django REST · scikit-learn · LLM clients |
| [RAG Retrieval Lab](agents/rag/rag-retrieval-lab) | Upload a PDF or pick a starter paper, then ask a question and see how five retrieval methods find the best passages. You can inspect chunks, scores, rankings, and timings side by side to understand why one search method beats another. | Qdrant · BGE-small · BM25 · FastAPI · JS |
| [Chat Bot](agents/chat-bot) | A multi-user chat app with separate conversation threads, streaming replies, compact memory, and tools for web search, weather, jobs, calculations, and more. It can also create real Excel, Word, PDF, CSV, and Markdown files; click a generated file to preview it in an artifact window before downloading. | FastAPI · MongoDB · Groq · React/Vite · SSE · A2UI |
| [NeuralNotes](agents/persistent-agents/neuralnotes) | An always-on research assistant that watches AI blogs and research pages, emails short alerts when new posts appear, and sends one daily briefing with deep notes. It learns from your email feedback, records traces and eval results, and follows safety limits and a pause switch. | FastAPI · SQLite · RSS/HTML · OpenCode Go · OpenAI · Claude · SMTP |

### ML Pipelines

*Classical pipelines from raw data to a served model.*

| Project | What it does | Stack |
|---|---|---|
| [Supervised Pipelines](ml/supervised) | Two complete machine-learning projects with sample financial data: one predicts credit risk with classification, and the other predicts a credit score with regression. Both compare a simple baseline with a stronger ensemble model, save the full pipeline, and include inference scripts. | scikit-learn · pandas · joblib |
| [Unsupervised Pipeline](ml/unsupervised) | A customer-segmentation pipeline that groups similar customers using K-Means. It compares a simple baseline, checks cluster quality with three metrics, saves the fitted preprocessing and model together, and includes a script for assigning new customers to clusters. | scikit-learn · pandas · joblib |
| [Comment Polarity Analyzer](ml/nlp/comment-polarity-analyzer) | A multi-label toxicity classifier trained on the Jigsaw comment dataset using a TensorFlow/Keras BiLSTM model. It has a Gradio demo where you can score two comments side by side and see six labels plus how many were flagged. | TensorFlow/Keras · Gradio |
| [Sentiment Analysis on Social Media](ml/nlp/sentiment-analysis-social-media) | A text-classification project that detects signs of depression in social-media posts. It cleans the text with NLTK, turns it into TF-IDF features, and compares Naive Bayes and Random Forest models. | NLTK · scikit-learn · pandas |
| [Textual Analysis of Articles](ml/nlp/textual-analysis-articles) | A small web-scraping and text-analysis toolkit. It pulls articles from the web and measures things like sentiment polarity, readability with the Fog Index, word statistics, and pronoun counts, then saves the results to a CSV file. | BeautifulSoup · NLTK · pandas |
| [Recommendation Systems](ml/recommenders/recommendation-systems) | Two recommendation engines in one browser app: one suggests movies using TMDB 5000 content similarity, and the other suggests books using Book-Crossing user ratings. You can search a catalog of about 4,800 movies and 3,000 books, pick a title, and get ranked matches with scores and reasons. | pandas · scikit-learn · FastAPI |

### DL Pipelines

*Language models trained from scratch, adapted, and served.*

| Project | What it does | Stack |
|---|---|---|
| [MiniGPT Pretraining](dl/pretraining/jax-pretraining-workflow) | A tiny ~3.5M-parameter GPT model trained from scratch on TinyStories using JAX/Flax NNX. It includes its own BPE tokenizer, training loop, checkpoints, loss curves, and a Gradio demo for generating stories. | JAX/Flax NNX · Orbax · Gradio |
| [Gemma 3 Fine-tuning](dl/fine-tuning/gemma-3-finetuning) | A parameter-efficient fine-tuning recipe for Gemma 3 using LoRA, Unsloth, and 4-bit loading. It trains on the FineTome-100k conversational dataset so you can adapt the model on a single GPU without updating all its weights. | Unsloth · LoRA · Transformers |
| [Inference Lab](dl/inference/llm-inference-lab) | An interactive CPU chat lab running SmolLM. As the model answers, the UI shows prefill and decode timings, live KV-cache size, speculative decoding acceptance, and cache benchmarks, making it easy to see where inference time goes. | PyTorch · Transformers · FastAPI · JS |

## Repository layout

```text
ai-engineering-workbench/
├── assets/                                   # tech-stack graphic
│
├── agents/
│   ├── chat-bot/                             # multi-thread assistant with tools, documents & A2UI
│   ├── coding/code-assistant-agent/          # 23-layer coding agent engine
│   ├── crawler/                              # recursive site crawler → synthesized Markdown
│   ├── data/dbpilot-platform/                # natural-language SQL workbench + evaluation harness
│   ├── media/infographic-media-generator/    # ADK infographic agent with self-critique loop
│   ├── on-device-memory/ai-assistant/        # CLIP + Nomic + Whisper camera memory
│   ├── persistent-agents/neuralnotes/        # always-on AI research desk
│   ├── voice-agent/telephony-agent/          # streaming phone voice agent + call console
│   └── rag/
│       ├── transaction-categorization-agent/ # few-shot transaction categorizer
│       └── rag-retrieval-lab/                # five-way retrieval comparison lab
│
├── ml/
│   ├── supervised/                           # supervised credit-risk / credit-score pipelines
│   │   ├── classification/                   # Gradient Boosting — credit-risk classification
│   │   ├── regression/                       # Random Forest — credit-score regression
│   │   └── inference/                        # classification and regression prediction scripts
│   ├── unsupervised/                         # unsupervised customer-segmentation pipeline
│   │   ├── clustering/                       # K-Means — customer segmentation
│   │   └── inference/                        # cluster prediction script
│   ├── nlp/
│   │   ├── comment-polarity-analyzer/        # BiLSTM toxic-comment multi-label classifier
│   │   ├── sentiment-analysis-social-media/  # TF-IDF depression-text classifier
│   │   └── textual-analysis-articles/        # readability + sentiment web analytics
│   └── recommenders/recommendation-systems/  # TMDB movies + Book-Crossing recommender studio
│
└── dl/
    ├── pretraining/jax-pretraining-workflow/ # MiniGPT from scratch on TinyStories
    ├── fine-tuning/gemma-3-finetuning/       # Gemma 3 LoRA fine-tuning with Unsloth
    └── inference/llm-inference-lab/          # SmolLM CPU inference observatory
```

## Notes

- Every project is self-contained. Install from its own `requirements.txt` (or `pyproject.toml`) and follow its README.
- Model weights and datasets are not committed. Each README covers what to download and where it lands.
- Cloud-backed projects read keys from environment variables; no secrets are committed.
- Python 3.10 is the baseline. The on-device assistant and telephony agent require Python 3.12+.
- Some projects need a GPU, provider credentials, or generated data; their READMEs state the prerequisites.

<sub>Last updated: 2026-12-18</sub>
