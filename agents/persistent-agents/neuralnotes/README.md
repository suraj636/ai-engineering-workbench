# NeuralNotes — an always-on, learning AI research desk

NeuralNotes keeps you precisely informed about AI releases without turning your inbox into a feed reader.

- **Group A (alerts):** watches the news/research pages of Anthropic, OpenAI, LiveKit, Pipecat Labs, Google Gemini, Google DeepMind, Meta AI, and Muse. When a new post appears, it sends a short, precise alert email with the headline, a quick summary, and a link to the full article.
- **Group B (deep reading):** watches AlphaSignal and Daily Dose of Data Science and balances them with the group A sources. Every day at **23:00 Asia/Kolkata** it picks **6–10 unseen articles across different sources**, analyses each in detail, saves the detailed study notes, and emails one compact study-note style briefing.
- **It stays on:** a background scheduler polls alerts, runs a daily deep-reading digest, performs a proactive heartbeat, compacts memory during nightly dreaming, and catches up on missed work after a restart.
- **It gets better:** each email carries a unique feedback link. Your margin notes become durable memory — presentation rules, free-text notes, subject signals, and discoveries from recent runs — and are injected into the prompts for future emails.
- **It is governed:** URL safety checks, hourly model/email budgets, retry caps, a kill switch, traces, online evals, and an audit trail live in deterministic runtime code outside the prompt.

NeuralNotes is built as a persistent agent: goal-oriented, always-on, improving over time through memory, observed with traces and evals, governed by deterministic policy, and reachable across email, web, CLI, and API surfaces.

![NeuralNotes dashboard with sample data](screenshots/dashboard.png)

## What the agent does

```text
config/sources.yaml
   │
   ├── Group A — every 15 min ──► RSS/HTML discovery ──► unseen URL? ──► fetch article
   │                              (blog + research pages)                 │
   │                                                                       ▼
   │                                                     model provider (OpenCode / OpenAI / Claude)
   │                                                                       │
   │                                                           study-note summary
   │                                                                       │
   │                                                                       ▼
   │                                                          email + feedback link
   │
   └── Group B — 23:00 local ───► discover all sources ──► pick 6–10 balanced across sources ──► fetch articles
                                                                           │
                                                                           ▼
                                                                per-article deep analysis
                                                                           │
                                                     ┌─────────────────────┴─────────────────────┐
                                                     ▼                                           ▼
                                       data/digests/YYYY-MM-DD-detailed-analysis.md   synthesized note-style briefing
                                                                                                 │
                                                                                                 ▼
                                                                                         email + feedback link

Feedback link ──► local feedback page ──► SQLite ──► Memory ──► dreaming (03:00) ──► files + next prompts
Scheduler ──► alert poll / digest / heartbeat (30 min) / dream (03:00) ──► SQLite state + traces + audit
```

## Flow

### Scenario A — a new event appears on a group A website

This is the event-driven alert path that runs every 15 minutes (or immediately through `python main.py poll-alerts`).

1. **Discover** — for each group A source, the fetcher reads its RSS feed and/or configured HTML pages (for example OpenAI's research index, DeepMind's research page, Anthropic's research page, and company blog/news pages).
2. **Normalize and compare** — every discovered link is canonicalized (tracking parameters and fragments stripped) and compared against the SQLite `articles` table. On the very first poll, existing posts are stored as `baseline` so the inbox is not flooded with old news.
3. **Queue** — genuinely new links are inserted as `pending`. Each item is deduplicated across feeds and pages.
4. **Fetch and extract** — the article URL passes the policy layer, the page is fetched, navigation/scripts are stripped, and the main text is extracted and capped to `MAX_ARTICLE_CHARS`.
5. **Summarize** — the model receives the article, the standing goal, seed memory, and learned feedback memory. It returns a short alert note: title, 1–2 sentence summary, at most three overview bullets, why it matters, and tags.
6. **Render and send** — the alert email is rendered in the white-and-blue NeuralNotes layout with the logo masthead, title card, short summary, up to three overview bullets, a why-it-matters box, and a "Read the full article" button. SMTP delivers it, or dry-run writes an `.eml` file. A unique feedback token is embedded in the email.
7. **Record and observe** — discovery, fetch, model call, and email delivery are recorded as traces; an audit event is written; evals run; the article moves to `sent`. Failures are retried up to the configured cap.
8. **Learn** — if the reader opens the feedback link, the feedback slip updates memory, which changes the next prompt. Nightly dreaming compacts those signals into human-auditable memory files.

### Scenario B — end of day around 11 pm (group B deep reading)

This is the scheduled digest path that runs at `DIGEST_TIME` (default **23:00 Asia/Kolkata**). If the server was offline at that time, the scheduler catches it up on restart.

1. **Due check and discovery** — the scheduler checks whether today's digest has already completed. It reads the core group B feeds (AlphaSignal and Daily Dose of Data Science) plus, when `DIGEST_INCLUDE_ALERTS=true`, the group A blog/research pages for source balance.
2. **Window filter and source-balanced selection** — entries published since the last successful/skipped digest are collected (first run looks back `DIGEST_LOOKBACK_HOURS`, default 24 hours). Canonical URLs are deduplicated and selection round-robins across sources so one high-volume feed cannot fill the email. The daily target is **6–10 articles** (`DIGEST_MIN_ARTICLES=6`, `DIGEST_MAX_ARTICLES=10`); if fewer than 6 fresh items exist, the desk backfills with recent unseen articles from the same source pool.
3. **Queue unseen articles** — selected canonical URLs are inserted as `pending` group B rows. Selection never re-queues URLs already present in the digest ledger.
4. **Per-article deep analysis** — each article is fetched and analysed individually. The structured deep analysis (thesis, key concepts, deep dive sections, examples/code, takeaways, limitations, interview questions) is persisted on the article row and saved to `data/digests/YYYY-MM-DD-detailed-analysis.md`.
5. **Durable aggregation** — the digest reads all persisted `analyzed` rows, so if the process crashes before sending, the next run resumes without losing completed analyses or re-analysing them.
6. **Synthesis** — the model receives the detailed analyses, goal, seed memory, and learned feedback memory, then produces a single study-note briefing: opening overall summary paragraph, overall summary bullets, point-wise Top News list, themes, summarized news cards with deep-dive links, key takeaways, trade-offs, and interview questions.
7. **Render and send** — the responsive briefing email is rendered with the NeuralNotes masthead/logo, opening summary, bulleted Top News, "Summarized News & Deep Dives" cards with "Read the full deep dive" links, and a feedback slip. It is sent to `EMAIL_TO` (or written to `data/outbox/` in dry-run mode), and a feedback token is attached.
8. **Complete and observe** — the HTML preview is saved to `data/digests/YYYY-MM-DD-briefing.html`, articles move to `included`, `last_digest_date` is updated, traces/audit/evals are recorded, and feedback from the email feeds the next daily cycle.

### Sources

The exact blog and research surfaces are configurable in [`config/sources.yaml`](config/sources.yaml). Multi-page sources combine feeds and research indexes into one canonical article stream.

| Group | Source | Where it reads |
|---|---|---|
| A | Anthropic News & Research | `https://www.anthropic.com/news` + `https://www.anthropic.com/research` |
| A | OpenAI News & Research | `https://openai.com/news/rss.xml` + `https://openai.com/research/index/` |
| A | LiveKit Blog | `https://livekit.com/blog` |
| A | Pipecat Labs | `https://www.pipecat.ai/labs/feed.xml` |
| A | Google Gemini Blog | `https://blog.google/products-and-platforms/products/gemini/rss/` |
| A | Google DeepMind Blog & Research | `https://deepmind.google/blog/rss.xml` + `https://deepmind.google/research/` |
| A | Meta AI Blog | `https://ai.meta.com/blog/` |
| A | Muse Blog | `https://muse.ai/blog` |
| B | AlphaSignal | `https://alphasignal.ai/feed.xml` |
| B | Daily Dose of Data Science | `https://www.dailydoseofds.com/newsletter/rss/` |

Edit `config/sources.yaml` to add, remove, or retarget sources. A source can use `feed_url`, `url` + `pages`, `include_regex` / `exclude_regex`, an optional `link_selector`, and an optional `title_selector`.

### First-run behavior

- On the first Group A poll, existing posts are **baselined silently** — they are recorded as seen but not emailed. Set `BASELINE_ON_FIRST_POLL=false` to mail existing items instead.
- Group B looks back `DIGEST_LOOKBACK_HOURS` (default 24) on its first run, then uses the finish time of the last successful/skipped digest. Each run targets **6–10 articles** (`DIGEST_MIN_ARTICLES=6`, `DIGEST_MAX_ARTICLES=10`) chosen round-robin across available sources, with recent unseen backfill when fresh items fall below the minimum.
- If the process was down at 23:00, the scheduler sees that today has no completed digest and runs it as soon as the server comes back. The same catch-up rule applies to dreams.

### Note style

The email and detailed notes follow an engineering study-note structure: short overview bullets, numbered sections, boxed key points, technical details, checklists, key takeaways, trade-offs/open questions, and interview-style questions for deep briefings. The style guide lives in [`config/note_style.md`](config/note_style.md) and can be edited without touching code.

## Architecture

### Goal-oriented

- The standing goal and measurable targets live in [`config/goal.yaml`](config/goal.yaml): selected articles analysed, dispatches reviewed, useful signal share, production evals, and recent job reliability.
- The dashboard shows goal progress; the goal statement is injected into every model prompt.
- Deterministic guardrails (first-run baselining, digests only for unseen articles, retry caps, budgets) keep the agent aligned without scripting every step.

### Always-on

- **Event-driven:** group A polls on a schedule, group B runs at a daily time, and JSON/CLI surfaces can trigger work on demand.
- **Heartbeat:** every `HEARTBEAT_MINUTES` (default 30) the agent runs a proactive checklist over pending/failed articles, source errors, and recent run failures. It writes `data/memory/heartbeat.md` and stays quiet unless something needs attention.
- **Self-scheduling:** schedules are persisted in SQLite (`schedule.*` state) and can be changed by the agent/operator through `python main.py schedule ...`; the scheduler reads the stored values, with validation bounds.
- **Durable state and recovery:** runs, seen URLs, pending articles, retries, and schedules live in SQLite. On startup, any run left in `running` state is marked `interrupted` and audited, so work resumes from persisted state instead of vanishing.

### Memory and learning

Memory follows the seed → feedback → outcomes → discovery lifecycle:

| Layer | Where it lives | How it is used |
|---|---|---|
| Seed | `config/seed_memory.md` | Durable reader context and default taste loaded into every prompt |
| Feedback | SQLite `feedback` + `feedback_items` + `data/memory/profile.md` | Tags become presentation rules; notes and liked/disliked articles enter prompt context |
| Outcomes | Email records + feedback slips | Feedback rate and useful/negative signals feed goal metrics and evals |
| Discovery | `data/memory/discoveries.md` + `dream-log.md` | Nightly dreaming inspects traces, runs, feedback, and source errors, compacts memory, and records findings |

**Dreaming** runs daily at `DREAM_TIME` (default 03:00). It refreshes `profile.md`, writes discoveries and a dream log, runs evals, and records a trace/audit event. The dashboard shows the current durable memory and dreaming notes.

### Observed behavior

- **Traces:** every tool call (discovery, article fetch), model call, email send, feedback submission, heartbeat, dream, eval run, and job is recorded in SQLite `traces` with actor, surface, status, duration, input/output summary, and metadata.
- **Online evals:** deterministic checks run after jobs and on demand (`python main.py eval`): email integrity, group B article failures, recent run reliability, feedback-to-memory application, and source health.
- **Interfaces:** `GET /api/traces`, `GET /api/evals`, `GET /api/audit`, and `GET /api/status` expose the same state shown on the dashboard. CLI equivalents: `traces`, `evals`, `audit`, `status`.

### Governed behavior

[`config/policy.yaml`](config/policy.yaml) and `app/policy.py` enforce rules outside the prompt:

- URL validation blocks private/loopback/link-local/metadata hosts, unsupported schemes, and credentialed URLs before fetching.
- Hourly caps for model calls and outbound emails; per-article retry caps.
- Kill switch: `python main.py pause` skips scheduled jobs; `python main.py resume` releases them. The dashboard shows kill-switch state.
- Audit trail: `audit_events` records agent starts, email sends, feedback, schedule changes, policy blocks, heartbeat attention, dreaming, and kill-switch actions with actor and surface.
- Credentials stay in environment variables (`.env`), never in prompts or committed files.

### Multi-surface

The agent state lives outside any client: outbound email and feedback pages, the web dashboard, CLI commands, and JSON APIs all read/write the same SQLite state and memory files. Feedback submitted while a digest is running becomes part of memory for subsequent articles in that run.

## Setup

Requires Python 3.10+.

```powershell
cd agents/persistent-agents/neuralnotes
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
Copy-Item .env.example .env
```

### Connect a model provider

NeuralNotes supports **OpenCode Go** (or the local signed-in OpenCode CLI), **OpenAI**, and **Claude (Anthropic)**. Pick one in `.env`; you only need to configure the provider you want to use. With `LLM_PROVIDER=auto`, the desk uses the first configured option in this order: OpenCode Go, OpenAI, Claude, then the local `opencode` CLI.

**OpenCode Go subscription.** Create a Personal API key in the [OpenCode Console](https://opencode.ai/console) under **Account → Personal API keys**:

```dotenv
LLM_PROVIDER=opencode_go
OPENCODE_API_KEY=oc_sk_...
OPENCODE_MODEL=deepseek-v4.1-flash
```

The default base URL is `https://opencode.ai/inference/go/openai/v1`. Set `OPENCODE_ALERT_MODEL` or `OPENCODE_DIGEST_MODEL` to use different models per task. If you prefer not to use a key on this machine, leave `LLM_PROVIDER=local_opencode` to reuse the OpenCode subscription already signed in through the `opencode` CLI; the OpenCode background service must be running.

**OpenAI.**

```dotenv
LLM_PROVIDER=openai
OPENAI_API_KEY=sk-...
OPENAI_MODEL=gpt-4.1-mini
```

Optional overrides: `OPENAI_ALERT_MODEL`, `OPENAI_DIGEST_MODEL`, and `OPENAI_BASE_URL` (for proxies or compatible endpoints). Pick any chat model your OpenAI account can use.

**Claude (Anthropic).**

```dotenv
LLM_PROVIDER=anthropic
ANTHROPIC_API_KEY=sk-ant-...
ANTHROPIC_MODEL=claude-sonnet-4-5
```

Optional overrides: `ANTHROPIC_ALERT_MODEL`, `ANTHROPIC_DIGEST_MODEL`, `ANTHROPIC_BASE_URL` (for proxies), and `ANTHROPIC_MAX_TOKENS` (default `8192`). `claude` is accepted as an alias for `anthropic`.

For a deterministic offline demo or layout checks, set `LLM_PROVIDER=mock`; no network model call is made.

### Email delivery

Emails use a clean white-and-blue rounded design with a blue masthead, inline NeuralNotes logo, rounded cards, and mobile-friendly layout. The layout is table-based with inline styles and mobile media queries for email clients and narrow screens.

Without SMTP settings, the desk is in **dry-run** mode and writes each complete message as a `.eml` file under `data/outbox/`. The dashboard and feedback links still work, so you can inspect every message before wiring up an inbox.

#### Real-time alert email (group A)

When something new appears on a group A blog or research page, the email stays short and precise: the headline, a 2–3 sentence summary, at most three overview bullets, why it matters, and one button to read the full article. A feedback slip sits at the bottom.

![Real-time alert email with sample data](screenshots/alert-email.png)

#### Daily briefing email (group B)

At 23:00, the briefing email rounds up the day's 6–10 articles with Top News, summarized news cards, key takeaways, and feedback.

![Daily briefing email with sample data](screenshots/briefing-email.png)

To send real email, fill in `.env`:

```dotenv
EMAIL_TO=you@example.com
EMAIL_FROM=neuralnotes@example.com
SMTP_HOST=smtp.example.com
SMTP_PORT=587
SMTP_USERNAME=you@example.com
SMTP_PASSWORD=your-app-password
SMTP_STARTTLS=true
```

Set `EMAIL_MODE=smtp` explicitly if you want missing SMTP configuration to fail instead of silently dry-running. Set `FEEDBACK_BASE_URL` to an origin your phone/computer can reach if you open feedback away from localhost (for example a LAN address or tunnel).

The email identity defaults to `NeuralNotes <briefing@neuralnotes.ai>` with the inline NeuralNotes logo. With SMTP, use a sender address your provider authenticates; for a Gmail account with two-factor authentication, create an app password and use:

```dotenv
EMAIL_MODE=smtp
EMAIL_FROM=NeuralNotes <your-gmail@gmail.com>
SMTP_HOST=smtp.gmail.com
SMTP_PORT=465
SMTP_SSL=true
SMTP_STARTTLS=false
SMTP_USERNAME=your-gmail@gmail.com
SMTP_PASSWORD=your-16-character-app-password
```

## Run

```powershell
.venv\Scripts\python main.py serve
```

Open <http://127.0.0.1:8010>. That is all you need after connecting one model provider: while the server is running, NeuralNotes keeps watch on its own. It checks the group A sites every 15 minutes and emails you when a new post appears, sends the daily 23:00 briefing, runs heartbeat checks, compacts memory overnight, and catches up on missed jobs after a restart. State lives in SQLite, so restarts do not duplicate emails or miss a late briefing.

To keep it running across reboots, launch that command under a process supervisor (for example Windows Task Scheduler at logon, NSSM, or systemd).

Optional manual controls are available if you want to trigger a job or inspect state:

```powershell
.venv\Scripts\python main.py poll-alerts
.venv\Scripts\python main.py digest --force
.venv\Scripts\python main.py heartbeat
.venv\Scripts\python main.py dream
.venv\Scripts\python main.py eval
.venv\Scripts\python main.py pause
.venv\Scripts\python main.py resume
.venv\Scripts\python main.py schedule --alerts-poll 30 --digest-time 23:00 --heartbeat-minutes 30 --dream-time 03:00 --reason "slower cadence"
.venv\Scripts\python main.py traces --limit 20
.venv\Scripts\python main.py evals --limit 20
.venv\Scripts\python main.py audit --limit 20
.venv\Scripts\python main.py status
.venv\Scripts\python main.py serve --no-scheduler
```

Run the tests (no network, model, GPU, or API key required):

```powershell
.venv\Scripts\python -m pip install -r requirements-dev.txt
.venv\Scripts\python -m pytest -q
```

## How the feedback loop learns

Each alert and briefing gets a random, unguessable token embedded in its feedback URL: `FEEDBACK_BASE_URL/feedback/<token>`.

![Feedback slip page](screenshots/feedback.png)

On the feedback page you can:

- pick presentation signals: **useful**, **too long**, **not technical enough**, **too technical**, **too hypey**, **off topic**;
- mark individual articles **more like this** or **less like this**;
- write a free-text note in your own words.

Submitting records a trace and audit event, stores the slip, and rebuilds `Memory` in SQLite plus `data/memory/profile.md`:

| Memory item | Used in the next prompt |
|---|---|
| `style_directives` | deterministic rules derived from selected tags (for example, "too long" → make briefings shorter and denser) |
| `recent_notes` | your latest free-text notes, verbatim |
| `liked_articles` | titles you marked more like this |
| `disliked_articles` | titles you marked less like this |
| `discoveries` | operational notes from the last dreaming run |

The memory block is added to every alert summary, per-article deep analysis, and daily digest synthesis prompt. Feedback never edits source code or trains a model; it is an inspectable local memory that changes the next email.

## Configuration

All settings read from `.env` (see [`.env.example`](.env.example)).

| Variable | Default | Purpose |
|---|---|---|
| `TIMEZONE` | `Asia/Kolkata` | Timezone for the daily briefing, dream, and timestamps |
| `ALERTS_POLL_MINUTES` | `15` | Group A polling cadence |
| `DIGEST_TIME` | `23:00` | Daily Group B briefing time (24-hour local) |
| `HEARTBEAT_MINUTES` | `30` | Proactive heartbeat cadence |
| `DREAM_TIME` | `03:00` | Daily memory compaction time |
| `BASELINE_ON_FIRST_POLL` | `true` | Record existing Group A posts silently on first poll |
| `DIGEST_LOOKBACK_HOURS` | `24` | Lookback on first/forced digest run |
| `DIGEST_MIN_ARTICLES` | `6` | Minimum articles per daily digest (with backfill) |
| `DIGEST_MAX_ARTICLES` | `10` | Maximum articles per daily digest |
| `DIGEST_INCLUDE_ALERTS` | `true` | Mix group A sources into the digest for source diversity |
| `MAX_ARTICLE_CHARS` | `18000` | Article text limit sent to the model |
| `LLM_PROVIDER` | `auto` | `auto`, `opencode_go`, `openai`, `anthropic` (alias `claude`), `local_opencode`, or `mock` |
| `OPENCODE_API_KEY` | — | OpenCode Go Console API key (`oc_sk_...`) |
| `OPENCODE_BASE_URL` | Go endpoint | Hosted Go OpenAI-compatible base URL |
| `OPENCODE_MODEL` | `deepseek-v4.1-flash` | OpenCode model for alerts and digests |
| `OPENAI_API_KEY` | — | OpenAI API key |
| `OPENAI_BASE_URL` | `https://api.openai.com/v1` | OpenAI or compatible endpoint |
| `OPENAI_MODEL` | `gpt-4.1-mini` | OpenAI model for alerts and digests |
| `ANTHROPIC_API_KEY` | — | Claude (Anthropic) API key |
| `ANTHROPIC_MODEL` | `claude-sonnet-4-5` | Claude model for alerts and digests |
| `ANTHROPIC_MAX_TOKENS` | `8192` | Output token limit for Claude responses |
| `EMAIL_TO`, `EMAIL_FROM`, `SMTP_*` | dry-run if no host | SMTP delivery settings |
| `EMAIL_MODE` | `auto` | `auto`, `smtp`, or `dry_run` |
| `FEEDBACK_BASE_URL` | `http://127.0.0.1:8010` | Public origin used in feedback links |
| `SCHEDULER_ENABLED` | `true` | Run the always-on background loop with the server |

Guardrails live in `config/policy.yaml`; goal targets live in `config/goal.yaml`; seed knowledge lives in `config/seed_memory.md`.

## Project layout

```text
neuralnotes/
├── main.py                     # CLI entrypoint
├── config/
│   ├── sources.yaml            # group A / group B source definitions
│   ├── note_style.md           # study-note style guide injected into prompts
│   ├── seed_memory.md          # persistent seed memory
│   ├── goal.yaml               # standing goal + measurable targets
│   └── policy.yaml             # URL, budget, and retry guardrails
├── app/
│   ├── config.py               # settings + source config validation
│   ├── db.py                   # SQLite schema, runs, traces, evals, audit
│   ├── fetchers.py             # RSS/HTML discovery, research pages, extraction
│   ├── policy.py               # deterministic URL and budget guardrails
│   ├── goals.py                # goal snapshot + metric progress
│   ├── evals.py                # deterministic online evals
│   ├── llm.py                  # OpenCode Go, local OpenCode, OpenAI, Claude, mock providers
│   ├── prompts.py              # alert / analysis / digest prompt builders
│   ├── memory.py               # feedback + discoveries → memory files
│   ├── render.py               # email and detailed-note renderers
│   ├── emailer.py              # SMTP / dry-run .eml delivery
│   ├── service.py              # job harness, heartbeat, dreaming, feedback
│   ├── scheduler.py            # always-on asyncio scheduler
│   ├── web.py                  # dashboard, feedback, previews, traces/evals/audit API
│   ├── templates/              # web pages + email HTML
│   └── static/                 # desk.css / desk.js
├── tests/                      # offline tests covering the whole persistent loop
├── screenshots/                # UI previews with sample data
├── requirements.txt
├── requirements-dev.txt
└── .env.example
```

Runtime data (ignored): `data/neuralnotes.db`, `data/outbox/*.eml`, `data/digests/*`, and `data/memory/{profile,discoveries,dream-log,heartbeat}.md`.
