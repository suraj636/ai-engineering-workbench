# Agents

Agentic systems and applied LLM applications. This track covers planning loops, tool use, retrieval, memory, permissions, orchestration, and real-time voice.

| Project | What it does | Stack | Status |
|---|---|---|---|
| [coding/code-assistant-agent](coding/code-assistant-agent) | Coding agent built in 23 progressive layers: tool loop, skills, memory compaction, subagents, background jobs, permissions, MCP, sessions, and git-worktree isolation. | Python · Anthropic / LiteLLM · MCP | Implemented |
| [data/dbpilot-platform](data/dbpilot-platform) | Natural-language-to-SQL analytics over DuckDB, with a synthetic-data generator and a 500-question LLM-as-a-judge harness. | FastAPI · LangChain · DuckDB · JS | Implemented |
| [media/infographic-media-generator](media/infographic-media-generator) | Google ADK/Gemini agent that turns a blog URL into an infographic, evaluates the result, and regenerates from feedback. | Google ADK · Gemini · FastAPI | Implemented |
| [on-device-memory/ai-assistant](on-device-memory/ai-assistant) | Local-first object memory using CLIP image and Nomic text embeddings in Qdrant Edge, local Whisper ASR, a browser camera UI, and optional YOLOE tracking. | CLIP · Nomic · Whisper · Qdrant Edge · OpenCV | Implemented |
| [voice-agent/telephony-agent](voice-agent/telephony-agent) | Real-time Plivo and browser voice agent with AssemblyAI streaming STT, Sarvam 105B, switchable Sarvam/Inworld/Speechify TTS, barge-in, latency and cost metrics, SQLite history, and Docker deployment. | FastAPI · Plivo · AssemblyAI · Sarvam · SQLite | Implemented |
| [rag/transaction-categorization-agent](rag/transaction-categorization-agent) | Django REST service that categorizes transactions using similarity-retrieved few-shot examples, provider-agnostic LLM clients, JSON validation, and confidence calibration. | Django REST · scikit-learn · LLM clients | Implemented |
| [rag/rag-hybrid-search](rag/rag-hybrid-search) | Placeholder for hybrid retrieval experiments; currently README only. | — | Scaffold |

## Subcategories

- `coding/` — software-engineering and coding agents.
- `data/` — agents that query, analyze, or operate on data.
- `media/` — agents that generate or process media.
- `on-device-memory/` — local-first memory and edge AI assistants.
- `voice-agent/` — real-time voice and telephony agents.
- `rag/` — retrieval-augmented LLM systems. This is a subcategory for now; promote it to a top-level `rag/` track when it has multiple implemented projects.
