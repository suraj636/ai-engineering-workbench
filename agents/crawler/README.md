# Sitewright — agentic website crawler

Turn one homepage URL into exactly one clean, source-attributed Markdown
knowledgebase. Sitewright uses deterministic Python rules for URL identity,
site scope, queue order, limits, and retries, and deterministic NLP filtering
for content synthesis — junk blocks, duplicate sentences, and repeated
boilerplate are removed and headings are normalized. **No LLM, API key, or
model download is involved anywhere in the pipeline.**

## Interface

The dashboard shows backend readiness, aggregate crawl metrics, and recent jobs. The history view keeps every run's status, route, page counts, and links to its progress page, knowledgebase, and Markdown download.

![Sitewright dashboard showing readiness and aggregate crawl metrics for the todemy.com run](screenshots/dashboard.png)

![Sitewright crawl history with the completed todemy.com crawl](screenshots/history.png)

### Real crawl: todemy.com

The screenshots below were captured from the real Crawl4AI + Playwright + LangGraph stack, not mocked API responses. The run crawled **https://todemy.com/** to depth 2 with a 30-page cap:

- **24 pages** crawled, 0 failed
- **24-node site graph** with parent/child edges
- **322,113 characters** extracted from 24 pages
- **159,214-character / 25,107-word Markdown** synthesized and saved as `todemy-com_3acd8969_knowledgebase.md`
- deterministic NLP route (`nlp`), no model calls

The progress page keeps the live site map, stage timeline, counters, and the rendered final Markdown on the same screen:

![Sitewright progress page with the todemy.com site graph, crawl timeline, and final Markdown](screenshots/progress.png)

The same artifact is available in the standalone knowledgebase reader, with the table of contents, source-page list, and Markdown download:

![Sitewright knowledgebase reader showing the generated todemy.com Markdown](screenshots/knowledgebase.png)

*Crawl artifacts are git-ignored runtime data under `data/`; the screenshots are the checked-in evidence. A live crawl requires the Playwright/Crawl4AI stack installed by `setup-local.sh`.*

## Run locally

Requirements: Python 3.10+ and Chromium for Playwright. The frontend is static
HTML, JavaScript, and checked-in Tailwind CSS; Node.js/npm is not needed.
The default Complete navigation level crawls every internal link on the
homepage — which includes every item in the site menu — and caps a run at 400
pages. Sitemap seeding, full-page scrolling, and tab clicks stay off for speed.
Choose Deep crawl or Everything for more depth. These tradeoffs can be changed
in `.env`, Settings, or per crawl.

```bash
cd agents/crawler
bash setup-local.sh
```

The setup script creates `.venv`, installs Python and browser dependencies,
attempts an optional NLTK punkt download (the pipeline works offline without
it), and aligns crawl defaults in `.env`. It is designed for first-time
setup and is safe to run again.

The precompiled Tailwind stylesheet is shipped at `frontend/css/tailwind.css`;
there is no frontend build step.

Start the app from the project directory:

```bash
.venv/bin/uvicorn main:app --host 127.0.0.1 --port 8000
```

Open <http://127.0.0.1:8000>. The interactive API docs are at
<http://127.0.0.1:8000/docs>.

Startup warms the Crawl4AI browser and reports readiness at
`/api/health/ready` across configuration, storage, crawl4ai, playwright, and
LangGraph. New jobs are rejected until all required components are ready.

Server logs are human-readable, colourised lines by default, with one tag per
workflow stage (`FETCH`, `DISCOVER`, `CRAWL`, `MEASURE`, `SYNTHESIS`, `SAVE`),
job separators, and request timing. Set `LOG_FORMAT=json` for one-line machine
events instead. Text mode respects `NO_COLOR` and non-TTY output.

**Speed (measured on a heavy public site, ~55k characters per page):**

| Configuration | 50-page cold run | Throughput |
|---|---|---|
| 8 tabs, images blocked | 76.5s | 39 pages/min |
| 12 tabs, images blocked | 50.9s | 59 pages/min |

Defaults are 12 Chromium tabs with images blocked (`TEXT_MODE=true`) and
50-URL batches; pages are cached between runs. The 289-page menu crawl at
8 tabs took **380.8s** and produced 2.3 MB / 303k words of Markdown. At 12
tabs the same work finishes faster; repeat pages are served from cache. Full
menu runs scale with the number of section links, so the UI prices each level
against its page cap.

## Concurrency and Crawl4AI limits

Crawling is parallel already: the worker takes a batch of URLs (50 by default)
and runs up to `concurrency` Chromium pages at the same time through one shared
Crawl4AI browser. The batch is the progress checkpoint; it is not a sequential
queue.

Opening all 400 at once is a different problem from sending 400 HTTP requests.
Each URL is a Chromium page with its own DOM, JavaScript runtime, and network
state. A typical page costs tens to hundreds of MB; 50–100 live pages can
consume several GB, and 400 can exhaust RAM and CPU, trigger render timeouts,
and get the crawler rate-limited or blocked. Crawl4AI can do concurrent
`arun` calls and also ships `SemaphoreDispatcher` / `MemoryAdaptiveDispatcher`
for `arun_many`; this app keeps per-page retries, robots policy, and optional
tab capture, so it uses `arun` behind an `asyncio.Semaphore`.

Raise **Browser concurrency** in Settings (up to 24) if the machine has spare
RAM. Raising **URLs per crawl batch** to 50–100 changes how often progress is
saved, not how many tabs are open. For very large sites, a memory-adaptive
dispatcher is the right next step rather than an unbounded tab count.

## Crawl one URL from the CLI

`crawl_url.py` runs the real pipeline without the browser UI and writes both
artifacts next to each other:

```bash
.venv/bin/python crawl_url.py https://example.com --level minimal
# optional: --level medium|full --max-pages 10 --out /tmp/sitewright
```

It prints status, total time, per-stage timings, the final knowledgebase path,
and the crawled tree. Two files are produced:

- `<slug>_<job>_knowledgebase.md` — the final Markdown
- `<slug>_<job>_knowledgebase.graph.json` — the tree graph
  (`nodes` with url, title, depth, parent, status, characters, tokens)

## Crawl levels and the live map

There is **no separate preview stage**. The New Crawl page shows the URL field
and three crawl levels side by side:

| Level | Depth | Page cap | Parallel tabs | Batch |
|---|---|---|---|---|
| Complete navigation | 1 | 400 | 12 | 50 |
| Deep crawl | 3 | 900 | 16 | 100 |
| Everything | 5 | 2000 | 20 | 200 |

Picking a level and starting the crawl takes you straight to the live page.
Times on the cards are upper bounds for each level's page cap (smaller sites
finish sooner).

During the crawl the progress page renders the site tree live from the job's
registry: page cards colored by link depth, measured/failed states, and the
same zoom/pan controls. When the crawl finishes, the final Markdown is rendered
inline on the same page (with word count and a download link), so the map and
the result are visible together.

`POST /api/crawl/estimate` remains available for API clients that want a
sampled site map before crawling; the dashboard no longer calls it.

## Navigation-aware structure

The homepage's top-level menu is read from its rendered HTML and carried
through the run. If the menu has dropdown groups, the live tree becomes:

```text
homepage
├── Services        (216 of 216 crawled)
│   ├── AI Solutions
│   ├── Online Communities
│   └── ...
├── Solutions       (16 of 16 crawled)
├── Resources
├── Products
├── Company
├── Careers
└── Contact Us
```

Section cards are dark with a `crawled / discovered` count, so a capped run
visibly shows what is still pending. The queue seeds one page from each menu
section before filling the rest of the page cap, so even an interrupted run is
representative instead of spending every slot in the first mega-menu. Pages
that do not belong to a menu group fall under **Other pages**. Sites without a dropdown menu keep the plain depth tree.

The Markdown follows the same order:

```markdown
# Knowledgebase: example.com

## Site map
- **Home** — 1 page
  - [Homepage](...)
- **Services** — 18 pages
  - [AI Solutions](...)

## Home
### Homepage
Source: ...

## Services
### AI Solutions
Source: ...
```

Every outline entry links to its source. A section with zero crawled pages is
still listed, so missing coverage is obvious rather than silently skipped.

## Crawl and output contract

- Crawl scope is the homepage host and its `www` equivalent. External links,
  common login/account paths, binary assets, tracking parameters, and
  duplicate canonical identities are excluded.
- Internal links are discovered breadth-first. Sitemap discovery is optional
  (`DISCOVER_SITEMAPS=true`); it is off in Complete navigation because sitemap
  entries do not express link depth.
- `robots.txt` is respected by default. Per-host pacing, request timeout,
  retries, page cap, depth, and concurrency are configurable.
- Complete navigation crawls every internal link on the homepage (all menu
  entries) and caps the run at 400 pages. It does not scroll every page to
  trigger lazy loading and leaves interactive tab capture disabled. URLs beyond
  the page/depth limits are not fetched.
- Dynamic capture is best-effort and limited to tab-like controls. Ordinary
  buttons and links are not clicked.
- Synthesis is deterministic NLP: junk blocks (cookie/consent/nav), link-only
  menus, and fragments are filtered; sentences duplicated anywhere on the
  site are merged; page headings sit under `### Page` inside the homepage's
  `## Section` groups, and each page carries its `Source:` URL. No model calls
  are made. When no menu is detected, pages use the flat `## Page` format.
- Each successful job writes exactly one file to
  `data/knowledgebases/{slug}_{job-id}_knowledgebase.md`. Job state, page
  metadata, the live graph, and run notes are stored as JSON in
  `data/crawl_jobs/`; full page bodies stay in memory and in the Markdown
  artifact. Runtime output is gitignored.

Settings in the dashboard change crawl defaults only. Crawler policy and
service limits are configured through environment variables in `.env`.

## API

| Method | Endpoint | Purpose |
|---|---|---|
| `GET` | `/api/health` | Process health and active job count |
| `GET` | `/api/health/ready` | Readiness by configuration, storage, browser, and LangGraph |
| `GET` | `/api/crawl/profiles` | Crawl levels without fetching the site (times are page-cap upper bounds) |
| `POST` | `/api/crawl/estimate` | Optional sampled site map + tier estimates for API clients |
| `POST` | `/api/crawl/start` | Start a background crawl; omitted options use saved defaults |
| `GET` | `/api/crawl/history` | List jobs, optionally filtered by status |
| `GET` | `/api/crawl/{job_id}/status` | Progress, live graph, page list, failures, and stage history |
| `GET` | `/api/crawl/{job_id}/knowledgebase` | Final Markdown as JSON |
| `GET` | `/api/crawl/{job_id}/download` | Download the single `.md` artifact |
| `GET` / `POST` | `/api/settings` | Read or save crawl defaults |

## Checks

Run the offline suite from this directory:

```bash
.venv/bin/pip install -r requirements-dev.txt
.venv/bin/pytest -q
```

The 38-test suite covers URL normalization and scope, content synthesis
(junk filtering, cross-page dedupe, heading normalization), site estimation
tiers, safe persistence, API contracts, job completion, and two real-browser
integration tests (API and CLI runner, skipped when Chromium is unavailable).
The other tests use a fake crawler, so no external network, model weights, or
API keys are needed.

## Project structure

```text
crawler/
├── main.py
├── crawl_url.py      # one-URL CLI: Markdown + tree graph + timings
├── backend/
│   ├── agents/       # LangGraph nodes and per-job workflow
│   ├── api/          # FastAPI routes and Pydantic contracts
│   ├── services/     # crawling, discovery, NLP synthesis, estimation
│   └── storage/      # JSON records and one-Markdown persistence
├── frontend/         # responsive HTML, Tailwind, and vanilla JavaScript
├── data/             # runtime JSON/Markdown output (gitignored)
└── tests/            # offline unit and integration tests
```
