# 🤖 Agents

Agentic systems and applied LLM applications: planning loops, tool use, retrieval, memory, permissions, and orchestration.

Seven projects are implemented and runnable, plus one scaffold. Each runnable project is a complete application with its own entry point, dependencies, and configuration — nothing here depends on anything else in the workbench.

---

## 🗂 Folder structure

```text
agents/
├── coding/
│   └── code-assistant-agent/          # 23-layer agent engine + 5 skills
├── crawler/                           # recursive crawl → synthesized Markdown
├── data/
│   └── dbpilot-platform/              # NL → SQL service + eval harness
├── media/
│   └── infographic-media-generator/    # ADK agent + self-critique loop
├── on-device-memory/
│   └── ai-assistant/                  # local vision, local memory, no LLM
├── voice-agent/
│   └── telephony-agent/               # real-time speech over PSTN
└── rag/
    ├── transaction-categorization-agent/  # retrieval + confidence calibration
    └── rag-hybrid-search/                 # scaffold
```

---

## 📦 Projects

### 🛠️ [code-assistant-agent](coding/code-assistant-agent/)

**Motive** — Build a coding agent from scratch rather than wrapping one, so every capability is explicit and debuggable instead of hidden inside a framework.

**Result** — 23 runnable layers over a single shared engine. One `core.py` holds the tools, the permission checker, and the streaming loop; each layer adds capability by extending one cumulative dispatch map. Covers the tool loop, lazy skill loading, context compaction, subagents, background jobs, agent teams, permissions, an event bus, session persistence, prompt caching, MCP, and git-worktree isolation. Runs against Anthropic directly or any OpenAI model through a LiteLLM proxy.

### 🕸️ [crawler](crawler/)

**Motive** — A website-to-notes pipeline should not turn into an unbounded scrape or present a plausible summary as verified knowledge. URL discovery and crawl limits should be deterministic; the generated document should remain traceable to the pages it came from.

**Result** — Sitewright crawls same-site pages with Crawl4AI, optional sitemap discovery, robots.txt, retries, and configurable limits. The default **Complete navigation** level follows every homepage/menu link (up to 400 pages), seeds every top-level section before filling the cap, and runs 12 Chromium pages in parallel with 50-URL batches; Deep crawl and Everything extend depth and page count. The live site map streams in during the crawl, grouped by the homepage's top-level menu with crawled/discovered counts per section, and the final Markdown follows the same structure. Synthesis is deterministic NLP — junk blocks, duplicate sentences, and boilerplate are filtered and pages are assembled into one attributed Markdown file — so the whole pipeline runs without any model, API key, or GPU. FastAPI serves a responsive vanilla-JS dashboard, status and download APIs, and one `.md` artifact per completed job. The 38-test suite includes real-browser integration tests against a local site, plus a `crawl_url.py` CLI that prints timings and saves the Markdown and tree graph for any URL.

### 📊 [dbpilot-platform](data/dbpilot-platform/)

**Motive** — Text-to-SQL demos usually stop at "the query returned rows". This one exists to answer the harder question: *is the generated query actually right?*

**Result** — A four-stage pipeline (schema extraction → SQL generation → DuckDB execution → natural-language synthesis) behind a FastAPI + vanilla-JS UI, shipped with a full evaluation harness: 5 synthetic domains with seeded imperfections, 100 questions per domain across 5 difficulty tiers, a 4-dimension LLM judge, and a deterministic exact-match check on top.

### 🖼️ [infographic-media-generator](media/infographic-media-generator/)

**Motive** — Image generation prompts fail quietly. Adding a self-review step turns a one-shot call into a loop that actually converges.

**Result** — A Google ADK agent whose single tool implements the whole loop: fetch the blog → generate the image → judge it with a vision model against factual accuracy, spelling, and aesthetic fit → feed the critique into the next generation. Passes only on an exact `PASS`; up to 3 attempts.

### 👁️ [ai-assistant](on-device-memory/ai-assistant/)

**Motive** — Prove that a useful vision assistant needs no cloud at all: no API key, no data leaving the machine, and no generative model in the answer path.

**Result** — A camera app that learns objects by name, recognises them later, and answers *where you saw it* from stored payload fields. Two vector spaces in one Qdrant Edge shard — CLIP (image) and Nomic (text) — with Whisper for speech. Answers are templated, not generated. Ships a headless replay mode and a self-signed TLS path for phone use.

### 💳 [transaction-categorization-agent](rag/transaction-categorization-agent/)

**Motive** — Classification APIs return a label and leave you to guess how much to trust it. This one treats confidence as a first-class output.

**Result** — A Django REST service that retrieves similar historical examples, prompts a provider-agnostic LLM (Gemini / Groq / offline mock), validates the JSON, and then **calibrates** the confidence — capping it when the category is invalid and boosting it on an exact payee match. Ships 6 test modules that need no network and no key, plus a 13-sample held-out benchmark at 13/13, average confidence 0.96.

### 📞 [telephony-agent](voice-agent/telephony-agent/)

**Motive** — Voice is where agent frameworks stop working. Latency, barge-in, and audio format are the whole problem, and none of them are optional.

**Result** — A production-shaped telephony agent: Plivo for PSTN, AssemblyAI for streaming STT, Sarvam for the LLM, and three interchangeable TTS providers behind one contract. Handles barge-in (mute before clearing, so no syllable leaks), tracks playout and time-to-first-audio, accounts cost per call, warms providers at startup, and ships a live dashboard with a network check.

### 🧪 [rag-hybrid-search](rag/rag-hybrid-search/) — *scaffold*

**Motive** — Reserved for dense + sparse retrieval fusion.

**Result** — README only. No implementation yet.

---

## 🔁 Shared patterns

| Pattern | Where it shows up |
|---|---|
| Pluggable providers behind one factory | `llm_provider/factory.py`, `tts_factory.py` |
| Strict layering — transport never decides | `brain/` ← `vision/` ← `web/` in the on-device assistant |
| Self-critique loop | infographic generator, coding agent, categoriser |
| Evaluation as a first-class citizen | `dbpilot-platform/eval/`, `categorizer/tests/` |
| Deterministic decisions around model calls | crawler URL registry, page limits, and token routing |
| Progressive capability build-up | the coding agent's 23 layers |
