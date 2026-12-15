# RAG Retrieval Lab

A local retrieval-augmented generation **retrieval** lab. Upload a PDF (up to 15 pages), watch the ingest pipeline run step by step, then ask a question and compare the fetched chunks across five retrieval modes:

1. Dense embedding search
2. Dense embedding + cross-encoder rerank
3. BM25 lexical search only
4. Hybrid dense + BM25 with Reciprocal Rank Fusion (RRF)
5. Hybrid RRF + cross-encoder rerank

The starter stops at retrieval: no answer is generated. The goal is to make chunking, embeddings, lexical search, rank fusion, and reranking visible and comparable.

![RAG console after indexing: pipeline trace, stats, and ready query panel](screenshots/ingest.png)

## Working demo

The screenshot below is the live console after indexing **Attention Is All You Need** and running the suggested query **“How does scaled dot-product attention work?”**

- 74 chunks indexed from the 15-page paper using recursive sentence-aware chunking
- Hybrid + rerank mode selected
- Rank-comparison strip showing the top three chunk IDs for all five modes
- Per-chunk dense, BM25, RRF, and rerank signals
- Ten suggested questions surfaced for the indexed paper
- `CHUNK: RECURSIVE 110W / 24W OV` shown permanently in the ingest footer

![RAG console showing hybrid RRF plus rerank results for a question](screenshots/search.png)

### Stored-chunk inspector

The ingest panel always shows the active chunk profile, and **VIEW CHUNKS** opens an animated payload window. It reads the actual Qdrant payloads and shows:

- page, chunk index, word count, character count, sentence count, paragraph count, and BM25 token count per chunk
- the stored text and a preview of the exact `bm25_tokens` used by the lexical index
- the 13 payload fields stored with every vector
- document name, embedding model/dimensions, and BM25 engine

![Stored chunk inspector showing payload fields, chunk metadata, and BM25 tokens](screenshots/inspector.png)

<img src="screenshots/phone-search.png" alt="RAG console on a phone showing hybrid rerank results" width="300" />

The screenshots are captured from the local app; the query and chunks are real output from the demo pipeline, not mock data.

## Stack

| Layer | Choice |
|---|---|
| Vector DB | **Qdrant** in embedded local mode (`qdrant-client`, persisted under `data/qdrant/`) |
| Dense embedding | **BAAI/bge-small-en-v1.5** via `sentence-transformers` (384-d, CPU) |
| Lexical search | **BM25Okapi** via `rank-bm25`, built from token metadata stored in Qdrant payloads |
| Hybrid fusion | Reciprocal Rank Fusion, `k = 60` |
| Reranker | **cross-encoder/ms-marco-MiniLM-L-6-v2** via `sentence-transformers` (CPU) |
| PDF parsing | `pypdf` |
| Backend | FastAPI + Uvicorn |
| Frontend | Vanilla HTML/CSS/JS, Retro Pixel Console style |

All models and libraries are open source and run locally. The embedding and reranker weights download from Hugging Face on first startup and are cached in the standard Hugging Face cache.

## Quick start

Requires Python 3.10+ and network access on the first run so the starter papers and Hugging Face models can download.

```bash
cd agents/rag/rag-retrieval-lab
python -m pip install -r requirements.txt
python -m uvicorn app:app --host 127.0.0.1 --port 8040
```

Open <http://127.0.0.1:8040>.

1. Pick one of the three **starter paper** chips (or upload your own PDF). On first server start the papers are downloaded automatically into `data/samples/` (git-ignored).
2. Click **Upload to Vector DB** and watch the five pipeline steps.
3. The query console shows **10 suggested questions** based on the indexed document; click one to run it, or type your own.
4. Compare the five retrieval modes. Each chunk shows its page, chunk index, score, dense rank, BM25 rank, RRF rank, and rerank score when relevant. The rank-comparison strip shows the top three page/chunk IDs for all five modes at once.

If the machine is offline, the app still runs; the starter chips simply show as unavailable. Generate an offline sample instead with `python scripts/make_sample_pdf.py` and upload `samples/hybrid-retrieval-notes.pdf`.

First startup loads both Hugging Face models and takes roughly 20-40 seconds on CPU (faster once cached). A 15-page paper ingests in a few seconds; reranking adds roughly 0.3-0.8 seconds per query on CPU.

## Starter papers

| Chip | Paper | Source | Stored pages |
|---|---|---|---|
| `ATTENTION` | [Attention Is All You Need](https://arxiv.org/abs/1706.03762) | Vaswani et al., 2017 | 15 |
| `RAG` | [Retrieval-Augmented Generation for Knowledge-Intensive NLP Tasks](https://arxiv.org/abs/2005.11401) | Lewis et al., 2020 | 15-page excerpt (source: 19) |
| `LORA` | [LoRA: Low-Rank Adaptation of Large Language Models](https://arxiv.org/abs/2106.09685) | Hu et al., 2021 | 15-page excerpt (source: 26) |

The downloader validates each PDF, trims longer papers to the 15-page starter limit, and records the source page count in `data/samples/manifest.json`. Curated question sets are provided for all three starter papers; uploaded documents get ten generic document questions instead.


## Ingestion pipeline

The frontend polls a background job and displays each stage with live status and counts:

| Step | What happens |
|---|---|
| **Read PDF** | Validate extension, size, encryption, and the 15-page ceiling; extract text per page with `pypdf`. Image-only/scanned PDFs return a clear error because OCR is out of scope. |
| **Chunk text** | Recursive sentence-aware packing per page: paragraphs are split into sentences, sentences are packed up to a 110-word target, and whole trailing sentences are carried over within a 24-word overlap budget. Oversized sentences fall back to word windows. Chunks never cross a page boundary. |
| **Embed chunks** | Encode all chunks on CPU with `BAAI/bge-small-en-v1.5` (normalized 384-d vectors). |
| **Store in Qdrant** | Recreate the local collection and upsert each point with its dense vector plus payload: filename, page, chunk index, text, word range, counts, sentence/paragraph counts, and `bm25_tokens`. |
| **Build BM25 index** | Rebuild `BM25Okapi` directly from the stored payloads, so the lexical index survives restarts and stays aligned with the vector store. |

Uploading another PDF **replaces** the current collection. Indexed data lives in `data/` and is git-ignored.

### Chunking strategy

`backend/chunking.py` uses **recursive, page-aware chunking** instead of blind fixed-size windows:

1. **Paragraph** - blank lines separate paragraphs; PDF line wraps are rejoined and hyphenated line breaks are healed during normalization.
2. **Sentence** - each paragraph is split at sentence punctuation while keeping common abbreviations (`et al.`, `e.g.`, `Fig.`, `Eq.`) intact.
3. **Pack** - whole sentences are packed into a chunk until the next sentence would exceed the 110-word target. No sentence is cut in the middle.
4. **Overlap** - the next chunk starts with trailing whole sentences from the previous chunk while they fit inside the 24-word overlap budget. If the overlap cannot fit with any new sentence, it is dropped rather than emitting an overlap-only duplicate chunk.
5. **Fallback** - a single sentence longer than 110 words is split into overlapping word windows.
6. **Page boundary** - a chunk never spans two pages, so `page` in every Qdrant payload is exact.

Every stored chunk carries `word_start`, `word_end`, `word_count`, `char_count`, `sentence_count`, `paragraph_count`, and `bm25_tokens`, so the inspector can show why the chunk looks the way it does. For the 15-page Attention paper this yields **74 chunks** averaging 91 words, with a maximum of 110 words.

## Retrieval modes

For every query the backend embeds the question once, runs dense retrieval and BM25, and returns five chunks per mode. First-stage pools hold 20 candidates per retriever; each reranked mode re-scores its top 6 candidates. RRF uses `k = 60`.

| Mode | Ranking | Score shown |
|---|---|---|
| Dense | Cosine similarity over BGE vectors | `cosine` |
| Dense + rerank | Cross-encoder re-scores the dense top 6 candidates | sigmoid `rerank` score |
| BM25 | Lexical BM25Okapi scoring only — no dense vectors or RRF | `bm25` |
| Hybrid RRF | Fuse dense top-20 and BM25 top-20 with `1 / (60 + rank)` from each list | `rrf` |
| Hybrid + rerank | Cross-encoder re-scores the top 6 RRF-fused candidates | sigmoid `rerank` score |

**Mode contract:** RRF only exists in the two hybrid modes. Dense and dense+rerank use vectors and the cross-encoder, never BM25 or RRF. BM25-only uses lexical scores and no dense vectors. Hybrid modes are the only place where dense and BM25 rankings are merged.

Signal checks from the live app: dense+rerank cards show only dense and rerank signals, while BM25-only cards show only lexical signals.

<p>
  <img src="screenshots/dense-rerank.png" alt="Dense plus rerank results: dense and rerank signals only, no RRF" width="49%" />
  <img src="screenshots/bm25.png" alt="BM25-only results with lexical scores" width="49%" />
</p>

RRF combines ranks rather than raw scores because cosine similarity and BM25 are on different scales. Reranked modes keep the earlier dense/RRF rank and show `UP` / `DOWN` / `HOLD` movement so the effect of the reranker is visible per chunk. A compact **cross-mode snapshot** shows the top three page/chunk IDs for all five modes, making agreements and differences visible without switching tabs; it is a comparison strip only, not a score added to the selected mode.

## Scope and limits

- PDFs only, up to **15 pages** and **25 MB**.
- Text extraction only; scanned/image-only PDFs are rejected (no OCR).
- One active document at a time; uploading again replaces the index.
- Recursive sentence-aware chunking with a 110-word cap and 24-word sentence overlap (word-window fallback for oversized sentences), top 5 chunks per mode, rerank top 6 candidates.
- Returns fetched chunks only — no LLM answer generation.
- CPU-only by default; model names can be overridden with `RAG_EMBED_MODEL`, `RAG_RERANK_MODEL`, and `RAG_QUERY_PREFIX`.

## API

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/api/status` | Models, vector store, indexed document, chunk counts, suggested queries, pipeline metadata |
| `GET` | `/api/chunks` | Stored chunk payloads, payload-field names, chunking profile, and token previews for the inspector |
| `GET` | `/api/samples` | Available starter papers, page counts, excerpt flags, and curated query sets |
| `GET` | `/api/samples/{sample_id}` | Download one starter PDF as a stream |
| `POST` | `/api/upload` | Multipart PDF upload; starts an ingest job and returns it |
| `GET` | `/api/jobs/{job_id}` | Poll job status, step states/details, result, and errors |
| `POST` | `/api/query` | `{"query": "...", "top_k": 5}` → five retrieval modes with chunks and timings |
| `GET` | `/health` | Liveness and engine-ready flag |

## Project layout

```text
rag-retrieval-lab/
├── app.py                  # FastAPI routes, upload jobs, static frontend
├── backend/
│   ├── config.py           # models, limits, pipeline step definitions
│   ├── samples.py          # first-run arXiv paper library + suggested queries
│   ├── chunking.py         # PDF extraction, recursive chunking, BM25 tokens
│   ├── store.py            # Qdrant local store + BM25 index
│   ├── search.py           # RRF fusion, sigmoid
│   └── engine.py           # model loading, ingest, five-mode retrieval
├── frontend/
│   ├── index.html
│   ├── style.css           # bright Retro Pixel Console + inspector window
│   └── script.js           # upload polling, pipeline trace, query results, inspector
├── samples/hybrid-retrieval-notes.pdf
├── scripts/make_sample_pdf.py
├── screenshots/
└── tests/test_pipeline.py
```

## Tests

```bash
python -m pytest -q
```

Install test tooling first with `python -m pip install -r requirements-dev.txt`. Tests cover text normalization/tokenization, PDF page-limit enforcement, recursive sentence packing and overlap, word-window fallback, paragraph metadata, RRF scoring/ranks, and score conversion. The sample PDF generator can also create an over-limit file:

```bash
python scripts/make_sample_pdf.py --pages 16 --out temp/huge.pdf
```
