# Chat Bot — multi-thread AI assistant with memory, tools, documents & A2UI

A ChatGPT-style, multi-user assistant: sign in, keep multiple conversation threads, stream replies from Groq's `openai/gpt-oss-120b` model, and render validated interactive cards through an [A2UI v1.0](https://github.com/a2ui-project/a2ui) surface.

The app is self-contained: FastAPI backend, MongoDB persistence, React + Vite frontend served by the backend, and an offline mock mode for demos and tests.

## Screenshots

| Thinking state | Completed reply with follow-ups |
| --- | --- |
| ![Assistant thinking pill with animated dots, a pulsing avatar ring, and the stop control](docs/images/thinking-state.png) | ![Assistant reply with styled bullets, staggered follow-up chips, TTFT footer, and message actions](docs/images/chat-response.png) |
| **Generated document download** | **Memory editor** |
| ![Assistant reply with a downloadable Excel card and tool-trace chip](docs/images/document-download.png) | ![Structured memory panel with category chips and fact rows](docs/images/memory-panel.png) |
| **Artifact preview window** | **Artifact preview in dark mode** |
| ![Artifact window showing a styled spreadsheet preview for budget.xlsx with download action](docs/images/artifact-window.png) | ![Dark-mode artifact window showing a rendered Markdown paper preview with download action](docs/images/artifact-window-dark.png) |

## Highlights

- **Accounts and sessions** — email/password sign-up and sign-in, Argon2id password hashing, revocable server-side sessions in HTTP-only `SameSite=Lax` cookies, CSRF validation on every state-changing request, per-IP/per-user rate limits.
- **Threads and messages** — create, reopen, paginate and delete conversations. Every query is scoped by the authenticated `user_id`. Messages and partial/failed stream output are persisted in MongoDB.
- **Streaming** — `POST /api/threads/{thread_id}/messages/stream` returns versioned SSE events (`message_start`, `text_delta`, `a2ui_message`, `search_status`, `generated_file`, `message_complete`, `error`, plus heartbeat comments). The browser consumes the POST stream with `fetch()`, not `EventSource`. Replies carry 3 clickable `suggested_questions`, web `sources`, persisted tool `tool_trace`, and `ttft_ms` shown at the end of each response.
- **Agentic tools** — before streaming, a non-streaming Groq tool-decision call drives a bounded multi-step loop (`TOOL_MAX_STEPS`, default 3) with repeat-signature protection: `tavily_search` (allowlisted domains + `time_range`), `get_jobs` (job boards + recency), `get_weather` (Open-Meteo), `get_stock_quote` (Stooq), `convert_currency` (Frankfurter/ECB), `get_current_time`, `fetch_url` (Tavily Extract), and `calculate` (safe AST arithmetic). Each step emits a live `search_status` pill, injects numbered/untrusted tool results, and persists a trace chip (`tool · duration · sources`); failures degrade to a normal answer. `TAVILY_API_KEY` enables live web search, with mock tools in mock-LLM mode.
- **Document skills & artifact window** — when asked, the assistant creates real downloadable files (Excel `.xlsx`, Word `.docx`, PDF, CSV, Markdown/text, and JSON) using validated generation tools. Files are stored owner-scoped, attached to the assistant message, and shown as cards in the chat. Clicking a card opens a designed artifact preview window — spreadsheet grid with row numbers and sheet tab, paper-style Word/PDF/Markdown views, line-numbered JSON code view — with a separate download button on the card and in the window. `.doc` and `.xls` requests produce modern `.docx`/`.xlsx` files.
- **Message actions & attachments** — every assistant reply supports Copy, Listen (read-aloud with Markdown markers stripped so it never says “asterisk asterisk”), Regenerate, 👍/👎 feedback, and Edit-and-resend on user turns. Attach PDF/TXT/Markdown/CSV/log files (5 MB default); the server extracts and chunks their text, injects the attached file into context, and keyword-retrieves relevant chunks on later turns. Browser voice dictation fills the composer where supported, and the header button exports the conversation as Markdown.
- **Sidebar panels** — Memory opens a structured fact editor (category chips, inline input, add/remove, version-checked saves) for global and active-thread summaries. Alerts saves search/watch queries (auto job boards for job-ish queries) and checks only fresh URLs on demand. Usage aggregates messages, assistants, threads, average TTFT, tool calls, and searches.
- **Two-level memory** — each thread keeps an asynchronous versioned summary of targeted bullets (likes/preferences, dislikes/avoid, goals/tasks, constraints/context, decisions, open loops); a user-level summary is recomputed from the latest 10 active thread summaries and records `included_thread_ids`. Context assembly uses the system prompt, both summaries, and a bounded window of recent messages. Trivial greetings skip memory, memory is framed as background-only, and search/tool decisions never see it.
- **A2UI v1.0** — the model may append one fenced `a2ui` JSON block. The server validates the envelope, component catalog, bindings, actions, tree shape and size before forwarding `a2ui_message` events. The browser owns a trusted React renderer and only renders allowlisted components. Invalid payloads are rejected with a safe text fallback.
- **Safety and resilience** — idempotent `request_id` submissions, one active generation per thread, cancellation, upstream error normalization, startup cleanup of interrupted generations, request logging with request/thread/model/token fields, and owner-scoped downloads for generated files.
- **Responsive UI & motion** — light Material 3 Expressive interface in a teal & cream tonal scheme with a white shadowed composer, persisted dark mode, collapsible desktop sidebar (persisted), mobile drawer, sticky composer, and accessible focus states. Motion is considered rather than generic: a dotted-particle wave welcome hero, a serif “Thinking” pill with colored staggered dots and a sweeping underline while a reply starts, pulsing live assistant avatar rings, a blinking streaming caret, a dot-grid transcript surface, active thread sliding indicator, and a `prefers-reduced-motion` fallback that disables animations and transitions. Includes a mock A2UI trip-planning card.

## Stack

- **Backend:** Python 3.10+, FastAPI, Pydantic v2, httpx, PyMongo async, argon2-cffi
- **Inference:** Groq OpenAI-compatible Chat Completions API (`openai/gpt-oss-120b`), plus a deterministic offline `MockLLM`
- **Persistence:** MongoDB (users, sessions, threads, messages, user_memory, alerts, attachments, generated_files) with required indexes; in-memory store for development/tests
- **Document generation:** openpyxl (Excel), python-docx (Word), ReportLab (PDF), plus built-in CSV/Markdown/text/JSON writers
- **Frontend:** React 18, TypeScript, Vite, bundled Manrope + Instrument Serif fonts, custom A2UI v1.0 renderer

## Quickstart (Windows PowerShell)

```powershell
cd agents\chat-bot
python -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements-dev.txt
cd frontend
npm install
npm run build
cd ..
Copy-Item .env.example .env
.\.venv\Scripts\python main.py
```

Open <http://127.0.0.1:8000>. With the default `.env.example` values:

- `STORE_BACKEND=auto` and no `MONGODB_URI` → the in-memory store is used. Data lasts until the process exits.
- `LLM_PROVIDER=auto` and no `GROQ_API_KEY` → the deterministic mock model is used. Try the suggestion "Plan a weekend trip from Delhi" to see streaming text and an interactive A2UI card, or ask "Create an Excel file named budget.xlsx with columns: Item, Cost; rows: Rent, 20000 | Food, 12000" to generate a real downloadable file.

After changing frontend code, run `npm run build` in `frontend/` and refresh the browser. Restart the Python server (or keep `--reload` running with `--reload-dir app`) after backend edits.

Equivalent uvicorn command:

```powershell
.\.venv\Scripts\python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

### API docs

Interactive OpenAPI docs are at <http://127.0.0.1:8000/api/docs>.

## Enable Groq

Set these values in `.env`:

```dotenv
LLM_PROVIDER=auto          # picks groq when GROQ_API_KEY is set
GROQ_API_KEY=gsk_...
GROQ_MODEL=openai/gpt-oss-120b
GROQ_BASE_URL=https://api.groq.com/openai/v1
GROQ_TEMPERATURE=0.7
GROQ_MAX_COMPLETION_TOKENS=2048
# Optional: low | medium | high
GROQ_REASONING_EFFORT=
```

The backend calls `POST https://api.groq.com/openai/v1/chat/completions` with `stream: true`. The key never reaches the browser. Set `LLM_PROVIDER=groq` if you want a missing key to fail fast instead of falling back to mock; set `LLM_PROVIDER=mock` to force offline mode.

## Enable MongoDB

Provide either a local MongoDB instance or a MongoDB Atlas connection string:

```dotenv
STORE_BACKEND=auto          # picks mongo when MONGODB_URI is set
MONGODB_URI=mongodb://127.0.0.1:27017
MONGODB_DB=chatbot
```

If Docker is available, a local MongoDB 7 service is included:

```powershell
docker compose up -d mongo
```

The app creates these indexes on startup:

- `users`: unique `user_id`, unique `email`
- `sessions`: unique `token_hash`, TTL index on `expires_at`
- `threads`: unique `thread_id`, compound `(user_id, updated_at desc, thread_id desc)`
- `messages`: unique `message_id`, `(thread_id, created_at asc, message_id asc)`, `(user_id, thread_id, created_at asc, message_id asc)`, request lookup index
- `user_memory`: unique `user_id`
- `alerts`: unique `alert_id`, `(user_id, created_at desc)`
- `attachments`: unique `attachment_id`, `(user_id, thread_id)`
- `generated_files`: unique `file_id`, `(user_id, thread_id, message_id, created_at asc)`

On startup, any assistant messages left in `pending`/`streaming` state are marked `failed` (`error_code: interrupted`). Uploaded attachment text/chunks and generated file bytes live in their respective collections; generated downloads are served only to the owning user.

## Tests

All tests are offline: they use the in-memory store and a deterministic mock model. They do not need MongoDB, a Groq key, or network access.

```powershell
.\.venv\Scripts\python -m pytest -q
```

Frontend type-check and production build:

```powershell
cd frontend
npm run build
```

The suite covers sign-up/sign-in/out, cookie flags, CSRF, rate limits, cross-user ownership isolation, thread/message cursor pagination, SSE event contracts, duplicate `request_id` replay, invalid A2UI rejection, upstream failures with partial persistence, A2UI validation rules, action continuation, versioned thread/global summaries, bounded context assembly, secret redaction, multi-step tool traces, calculator/jobs tools, attachment upload + retrieval, feedback/memory/alerts/stats endpoints, and generated Excel/Word/PDF/CSV/text/JSON downloads and artifact previews (including owner-only access and byte-based fallback previews for older files).

## Architecture

```text
React + Vite SPA
  ├─ Auth screen / session boot (/api/auth/me)
  ├─ Collapsible thread sidebar + Memory / Alerts / Usage panels
  ├─ Chat timeline + composer (attachments, dictation, voice, export)
  ├─ Message actions (copy / listen / regenerate / feedback / edit)
  ├─ fetch() SSE reducer (POST stream) + generated-file cards + sources/trace chips
  └─ Trusted A2UI v1.0 renderer (allowlisted catalog)
                 │ HTTPS / SSE (same-origin /api)
                 ▼
FastAPI backend
  ├─ Auth + CSRF + rate limits
  ├─ Thread / message / action / feedback / memory / alerts / attachments / stats routes
  ├─ Agentic tool loop (search, jobs, weather, stock, currency, time, fetch, calculate, documents)
  ├─ Context builder (system + global summary + thread summary + recent window + attachment RAG)
  ├─ Groq OpenAI-compatible streaming adapter (or deterministic mock)
  ├─ A2UI validation (envelope, catalog, tree, size, action allowlist)
  ├─ Document generators (openpyxl, python-docx, ReportLab, CSV/MD/TXT/JSON)
  ├─ SummaryService (thread summary versioning + latest-10 global summary)
  └─ Store interface: MongoStore (pymongo async) / MemoryStore (tests & local demo)
                 │                 │
                 ▼                 ▼
             MongoDB           Groq API / Tavily / tool APIs
```

The frontend is built into `frontend/dist` and served by FastAPI at `/`. For UI development you can run `npm run dev` in `frontend/` (port 5173); Vite proxies `/api` to `http://127.0.0.1:8000`. Start the backend with `--reload` if you are editing Python.

## API overview

All endpoints are under `/api`.

| Method | Endpoint | Purpose |
|---|---|---|
| `GET` | `/health` | Store/provider/model status |
| `POST` | `/auth/sign-up` | Create account and start a session |
| `POST` | `/auth/sign-in` | Authenticate and start a session |
| `POST` | `/auth/sign-out` | Revoke session and clear cookies |
| `GET` | `/auth/me` | Current user and CSRF token |
| `GET` | `/threads` | List active threads (cursor pagination, newest updated first) |
| `POST` | `/threads` | Create a thread |
| `GET` | `/threads/{thread_id}` | Thread metadata + summary |
| `DELETE` | `/threads/{thread_id}` | Archive thread and refresh global memory |
| `GET` | `/threads/{thread_id}/messages` | Message history (latest page or older cursor; ascending order) |
| `POST` | `/threads/{thread_id}/messages/stream` | Submit user message and stream assistant response (SSE) |
| `PATCH` | `/threads/{thread_id}/messages/{message_id}/feedback` | Save or clear a 👍/👎 rating on an assistant message |
| `GET` | `/threads/{thread_id}/messages/{message_id}/files/{file_id}` | Download a generated document attached to an assistant message (owner-only) |
| `GET` | `/threads/{thread_id}/messages/{message_id}/files/{file_id}/preview` | Structured artifact preview (table, document blocks, Markdown/text, or JSON; owner-only) |
| `POST` | `/threads/{thread_id}/actions` | Submit validated A2UI interaction and continue conversation |
| `POST` | `/threads/{thread_id}/attachments` | Upload PDF/TXT/MD/CSV file; extract + chunk its text |
| `GET` | `/threads/{thread_id}/attachments` | List files attached to a thread |
| `GET` | `/memory` | Global memory summary + version |
| `PATCH` | `/memory` | Replace global memory (version-checked) |
| `PATCH` | `/threads/{thread_id}/summary` | Replace active-thread summary (version-checked) |
| `POST` | `/alerts` | Create a saved search alert |
| `GET` | `/alerts` | List saved alerts |
| `DELETE` | `/alerts/{alert_id}` | Delete a saved alert |
| `POST` | `/alerts/{alert_id}/check` | Check an alert and return only new URLs |
| `GET` | `/stats` | Aggregate messages, threads, TTFT, tool calls, and searches |

State-changing routes require the `X-CSRF-Token` header returned by `/auth/sign-in`, `/auth/sign-up`, or `/auth/me`.

### SSE contract

```text
event: message_start
data: {"request_id":"...","message_id":"msg_...","thread_id":"th_..."}

event: search_status
data: {"status":"searching","query":"latest AI news today","tool":"tavily_search"}

event: text_delta
data: {"delta":"Hello"}

event: a2ui_message
data: {"protocol_version":"1.0","payload":{"version":"1.0","createSurface":{...}}}

event: generated_file
data: {"file":{"file_id":"gen_...","name":"budget.xlsx","mime_type":"application/vnd.openxmlformats-officedocument.spreadsheetml.sheet","size_bytes":4914,"download_url":"/api/threads/th_.../messages/msg_.../files/gen_...","preview_url":"/api/threads/th_.../messages/msg_.../files/gen_.../preview"}}

event: message_complete
data: {"message_id":"msg_...","usage":{"input_tokens":123,"output_tokens":45},"summary_due":false,"suggested_questions":["...","...","..."],"sources":[{"title":"...","url":"https://...","snippet":"...","published_date":"...","score":0.9}],"tool_trace":[{"tool":"tavily_search","label":"latest AI news today","status":"done","duration_ms":412,"sources_count":5}],"generated_files":[],"ttft_ms":450}

event: error
data: {"code":"UPSTREAM_ERROR","message":"Response generation failed. Please try again."}
```

Long waits emit SSE comments (`: ping`). Duplicate `request_id` submissions replay the stored response events (with `replayed: true`) instead of generating again. Only one generation may run per thread at a time; a competing request receives `409`. Each tool step emits `search_status` (`searching` then `done` with optional `sources`/`generated_files`); document tools also persist `generated_file` parts and re-emit `generated_file` events when a reply is replayed. Assistant replies carry `tool_trace`, `sources`, `suggested_questions` (3 clickable follow-ups), and `ttft_ms`.

### Web search & document skills (agentic tools)

Assistant messages carry `suggested_questions` (up to 3 clickable follow-ups, from a hidden ```` ```suggestions ```` block), `sources` (web citations), and `tool_trace` (one entry per executed tool step). Before streaming, a short non-streaming Groq call decides via tool calling which tool the turn needs. The loop is bounded by `TOOL_MAX_STEPS` (default 3) and stops on a repeated decision signature so it cannot loop forever.

Available tools:

| Tool | Purpose |
|---|---|
| `tavily_search` | Live web/news/finance search with allowlisted `include_domains` and `time_range` |
| `get_jobs` | Recent postings from job domains (LinkedIn, Indeed, Glassdoor, Internshala, Naukri) |
| `get_weather` | Current weather + short forecast via Open-Meteo (no key) |
| `get_stock_quote` | Delayed quote via Stooq (`AAPL`, `RELIANCE.NS`, …) |
| `convert_currency` | Frankfurter/ECB reference-rate conversion |
| `get_current_time` | Current date/time for a named IANA timezone |
| `fetch_url` | Readable page extraction via Tavily Extract |
| `calculate` | Safe AST evaluator for explicit arithmetic |
| `generate_excel` / `generate_docx` / `generate_pdf` / `generate_csv` / `generate_text` | Downloadable `.xlsx`, `.docx`, `.pdf`, `.csv`, `.md`, `.txt`, `.json` documents |

Each step emits `search_status` (`searching` → `done` with sources/files), appends its result as untrusted context for the next decision/model turn, and records a `tool_trace` entry (`tool`, `label`, `status`, `duration_ms`, `sources_count`, and file metadata for documents). Answers using search results cite inline as `[1](url)`. Tool failures are caught and degrade to a normal answer. Card actions and summary generation never call tools. Set `TAVILY_API_KEY=tvly-...` to enable live search (`SEARCH_ENABLED=auto` uses Tavily when a key exists, mock tools in mock-LLM mode, off otherwise). Note the decision call adds a small fixed Groq cost per message even when no tool triggers.

The document tools validate and bound arguments server-side (table rows/columns, block count/text length, filename, valid JSON) before openpyxl/python-docx/ReportLab build the real bytes. `.doc` requests produce `.docx` (opens in Word and Google Docs) and `.xls` requests produce `.xlsx`. Each file is stored in `generated_files` with its owning `user_id`/`thread_id`/`message_id` and a bounded structured `preview`; metadata is persisted as a `generated_file` part on the assistant message and rendered as a card that opens the artifact preview window. Downloads and previews are owner-only via `GET /api/threads/{thread_id}/messages/{message_id}/files/{file_id}` and `.../preview`; older generated files without stored preview metadata fall back to building a preview from their bytes (`openpyxl`, `python-docx`, `pypdf`, CSV/JSON/text decoders). The mock model recognizes common “create a … Excel/Word/PDF/CSV/Markdown/JSON” prompts offline so demos and tests exercise the full path. Examples: “Create an Excel file named budget.xlsx with columns Item, Cost and rows Rent 20000, Food 12000”, “Make a PDF trip plan”, or “Turn the preceding table into a CSV” (after a search step in the same turn).

## A2UI catalog

The app pins **A2UI v1.0**. The model wraps an array of protocol messages in a fenced `a2ui` block:

````text
Here is a card for you:

```a2ui
[
  {"version":"1.0","createSurface":{"surfaceId":"trip_plan","catalogId":"https://chat-bot.local/a2ui/catalog/v1"}},
  {"version":"1.0","updateComponents":{"surfaceId":"trip_plan","components":[...]}},
  {"version":"1.0","updateDataModel":{"surfaceId":"trip_plan","path":"/","value":{"selectedDestination":"rishikesh"}}}
]
```
````

The catalog id is `https://chat-bot.local/a2ui/catalog/v1`. Supported components:

| Component | Properties |
|---|---|
| `Column` | `children`, optional `gap` (`sm`/`md`/`lg`), `align` (`start`/`center`/`stretch`) |
| `Row` | `children`, optional `gap`, `align`, `wrap` |
| `Card` | `child`, optional `tone` (`plain`/`tinted`/`accent`) |
| `Text` | `text` (string or `{"@path": "/..."}` binding), optional `variant` (`h1`–`h3`, `body`, `caption`) |
| `Button` | `label`, optional `variant` (`primary`/`secondary`/`ghost`), required `action.event` |
| `ChoiceCards` | 2–6 `options` (`id`, `title`, optional `subtitle`, `description`, `meta`, `accent`, `art`), optional `value` binding |
| `Divider` | no extra properties |

Allowed action event names: `show_itinerary`, `compare_options`, `select_option`, `continue_chat`. The tree must start at `root` and be acyclic/reachable within depth/size limits (`MAX_A2UI_DEPTH`, `MAX_A2UI_COMPONENTS`, `MAX_A2UI_PAYLOAD_BYTES`). Unknown components, properties, actions, catalog ids, bindings, malformed JSON and unclosed blocks are rejected; the assistant falls back to a short visible note.

The browser renderer also resolves `{"@path": "..."}` bindings against the surface data model, lets `ChoiceCards` update that model, resolves action context bindings, and posts the resolved context to the action endpoint. Only UI payloads generated by the server and validated against the allowlist reach the renderer; arbitrary HTML/JS is never rendered.

## Memory design

- **Thread summary:** stored on the thread with `summary_version`, `summary_updated_at`, and `summarized_message_count`. When completed messages since the last summary reach `SUMMARY_MESSAGE_THRESHOLD` (default 10), a FastAPI background task summarizes the thread. Summaries are **targeted Markdown bullets, not paragraphs**, using labels such as `**Likes / preferences:**`, `**Dislikes / avoid:**`, `**Goals / tasks:**`, `**Constraints / context:**`, `**Decisions:**`, and `**Open loops:**`; empty categories are omitted and unsupported facts are never invented. Updates use an expected-version filter so concurrent refreshes cannot overwrite newer summaries; failures keep the previous valid summary.
- **Global summary:** stored in `user_memory` with `global_summary`, `included_thread_ids`, `summary_version`, `updated_at`. Built from the latest `GLOBAL_SUMMARY_MAX_THREADS` (default 10) active threads that have a non-empty summary, ordered by `updated_at` descending. It follows the same pointed bullet format with cross-thread labels (`**Goals & ongoing work:**`, etc.) and is refreshed after a thread summary changes and after a thread is deleted/archived.
- **Context assembly:** `build_context_messages` injects the system prompt, global memory and thread memory, then the most recent messages bounded by `RECENT_MESSAGE_LIMIT` and `CONTEXT_TOKEN_BUDGET`. Oldest history is dropped first; the current user turn is always included.

## Message actions, attachments & panels

- **Reply actions:** every completed assistant reply has **Copy**, **Listen** (browser speech synthesis), **Regenerate** (re-sends the preceding user turn), and 👍/👎 feedback. Feedback toggles `up`/`down`/`null` through `PATCH /api/threads/{thread_id}/messages/{message_id}/feedback` and is persisted on the message. Read-aloud runs a `speakableText()` normalization first so code fences, backticks, link syntax, headings, bold/italic/strikethrough markers, blockquotes, horizontal rules, and list bullets are spoken as plain prose — never “asterisk asterisk” — while snake_case identifiers like `user_id` stay intact.
- **User turns:** each user bubble has **Edit**; editing opens a textarea and “Send edited copy” submits the edited text as a new turn (existing history is preserved). Clicking one of the 3 follow-up chips sends that question as the next turn.
- **Attachments (mini-RAG):** the composer paperclip accepts PDF, TXT, MD/Markdown, CSV, and LOG files up to `MAX_ATTACHMENT_BYTES` (5 MB default). `POST /api/threads/{thread_id}/attachments` extracts text (`pypdf` for PDF, UTF-8 decode otherwise), truncates at `MAX_ATTACHMENT_CHARS`, and splits it into overlapping chunks. The upload shows as a pending chip and a `file` part on the sent user message; the attached turn injects the extracted file text (first 12,000 chars) into context, and later turns without an attachment keyword-retrieve the 3 best-matching chunks from thread attachments.
- **Voice dictation & export:** where the browser exposes `SpeechRecognition`/`webkitSpeechRecognition`, a mic button dictates into the composer. The header download button exports the active conversation as Markdown (`chat-{thread_id}.md`), including message text, source links, and generated file links.
- **Memory panel:** displays the global summary and active thread summary as editable fact rows (category chip + inline input + remove, plus an “Add a fact” row). Saves serialize back to the stored `- **Label:** text` bullet format via version-checked `PATCH /api/memory` and `PATCH /api/threads/{thread_id}/summary`. Fact categories include Likes / preferences, Dislikes / avoid, Goals & ongoing work, Goals / tasks, Constraints / context, Decisions, Open loops, and Note.
- **Alerts panel:** create a saved query with optional location and recency (`day`/`week`/`month`), list or delete alerts, and press **Check** to re-run the search on demand. Job-like queries restrict to job boards; already-seen URLs are stored (`seen_urls`, capped at 500) so repeated checks return only fresh results.
- **Usage panel:** `GET /api/stats` aggregates your message count, assistant replies, active threads, average first-token latency, tool calls, and web searches.

## UI & motion design

The visual direction is **Teal & Cream Material 3 Expressive**: a cream canvas, white elevated surfaces, teal primary actions, pill radii, Manrope sans with Instrument Serif accents, and a soft teal-to-amber accent ribbon. The welcome empty state uses an animated dotted-particle wave canvas instead of a large static headline.

Deliberate motion details added in the polish pass:

- **Replying state:** before the first token arrives, the assistant shows a serif italic **“Thinking”** pill with three colored, staggered dots, a sweeping underline, and two expanding pulse rings around the live avatar mark. Once text streams, a blinking caret follows the latest text; follow-up chips and tool chips enter with short, offset pops.
- **Threads & navigation:** the active desktop thread has a sliding teal indicator bar; thread rows and icons shift slightly on hover; the sidebar collapses/expands and its preference persists. The chat header has a fine gradient hairline and a faint dot-grid transcript surface for texture.
- **Artifact preview window:** clicking a generated file card opens a content-sized modal with dark/light chrome and a light paper stage that stays readable in both themes. Spreadsheets get a sticky-header table with row numbers, numeric alignment, row/column counts, and a sheet tab; Word/PDF get serif titles, body blocks, and wrapped tables; Markdown renders rich text; JSON gets a line-numbered dark code panel. The modal has a header download action, focus trap + focus return, Escape/backdrop close, loading skeleton, retryable error state, and becomes a bottom sheet on phones.
- **Generated files & actions:** cards lift on hover with a diagonal sheen sweep and a separate circular download button that fills solid teal; tool chips show a status dot (danger-styled when failed); thumbs-up/down, Copy, and Listen buttons pop when active.
- **Theme:** light/dark mode is persisted via `localStorage` (`chatbot_theme`), updates `<meta name="theme-color">`, and sets `color-scheme`; the light-mode composer is white with a layered soft shadow, deep teal buttons, and white text on primary actions.
- **Accessibility & reduced motion:** icon-only controls have `aria-label`s, modals close on Escape/backdrop, primary buttons and icon controls keep generous touch targets, phone composer inputs use 16 px text, and `prefers-reduced-motion: reduce` forces animations/transitions to finish immediately while keeping all states usable. The screenshots in [docs/images](docs/images) show the thinking state, completed chat, generated-document card, memory editor, and artifact preview window in light and dark themes.

## Configuration

Copy `.env.example` to `.env` and adjust:

| Variable | Default | Notes |
|---|---|---|
| `STORE_BACKEND` | `auto` | `auto`, `mongo`, or `memory` |
| `MONGODB_URI` / `MONGODB_DB` | empty / `chatbot` | Required when using Mongo |
| `LLM_PROVIDER` | `auto` | `auto`, `groq`, or `mock` |
| `GROQ_API_KEY` | empty | Backend-only secret |
| `GROQ_MODEL` | `openai/gpt-oss-120b` | Deployment-dependent |
| `GROQ_REASONING_EFFORT` | empty | Optional `low`/`medium`/`high` |
| `TAVILY_API_KEY` | empty | Enables live web search/extract; leave empty for mock/off |
| `SEARCH_ENABLED` | `auto` | `auto`, `on`, or `off` |
| `SEARCH_MAX_RESULTS` | `5` | Max results per search tool call |
| `TOOL_MAX_STEPS` | `3` | Max agentic tool steps per turn |
| `SESSION_TTL_HOURS` | `168` | Session lifetime |
| `COOKIE_SECURE` | `false` | Set `true` behind HTTPS; production env forces it |
| `SUMMARY_MESSAGE_THRESHOLD` | `10` | Messages per thread summary refresh |
| `GLOBAL_SUMMARY_MAX_THREADS` | `10` | Source window for user summary |
| `RECENT_MESSAGE_LIMIT` | `14` | Max history messages in context |
| `CONTEXT_TOKEN_BUDGET` | `8000` | Approximate context budget |
| `MAX_MESSAGE_CHARS` | `8000` | Per-message limit |
| `MAX_ATTACHMENT_BYTES` | `5000000` | Uploaded file size cap |
| `MAX_ATTACHMENT_CHARS` | `60000` | Extracted attachment text cap |
| `MAX_A2UI_PAYLOAD_BYTES` / `MAX_A2UI_COMPONENTS` / `MAX_A2UI_DEPTH` | `65536` / `60` / `8` | A2UI validation limits |
| `RATE_LIMIT_*` | see `.env.example` | Auth/chat/action limits |
| `HOST` / `PORT` | `127.0.0.1` / `8000` | `python main.py` bind address |

## Production notes / MVP boundaries

- In-memory store is for demos/tests only; use MongoDB for persistence.
- Rate limiting and the per-thread generation lock are in-process for this MVP; use Redis/Mongo-backed equivalents for multi-worker deployments.
- Summary refreshes run through FastAPI background tasks (not durable across a crash); the version filters keep state consistent and a future queue worker can replace this interface.
- Alerts are **check-on-demand** (no background daemon, email, or webhook delivery yet); the alert check route runs one search and dedupes seen URLs.
- Attachment retrieval is lightweight keyword-overlap chunk retrieval, not embedding/vector search, and PDF extraction depends on `pypdf` (no OCR). Generated files are stored inline in MongoDB (`generated_files`) with server-side size caps; object storage would suit large multi-worker deployments.
- Document generators build clean downloadable files from validated structured input (no macros, scripts, or arbitrary embedded objects). `.doc`/`.xls` requests are intentionally produced as modern `.docx`/`.xlsx` files.
- Avatars generated from initials, the orb motif, motion details, and option illustrations are original CSS/SVG assets bundled with the project.
