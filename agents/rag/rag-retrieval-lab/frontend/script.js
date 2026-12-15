/* RAG Retrieval Lab - vanilla JS client. */

const FALLBACK_STEPS = [
    { key: "read", title: "Read PDF", detail: "Validate page limit and extract text", status: "pending" },
    { key: "chunk", title: "Chunk text", detail: "Recursive sentences per page, sentence overlap", status: "pending" },
    { key: "embed", title: "Embed chunks", detail: "Create dense vectors on CPU", status: "pending" },
    { key: "store", title: "Store in Qdrant", detail: "Vectors + BM25 metadata payload", status: "pending" },
    { key: "index", title: "Build BM25 index", detail: "Lexical index from stored payloads", status: "pending" },
];

function modeExplain(mode) {
    const rerankK = (state.status && state.status.rerank_candidates) || 6;
    const poolK = (state.status && state.status.candidate_k) || 20;
    return {
        embedding: "Dense mode: embed the query, then take the nearest chunks by cosine similarity.",
        embedding_rerank: `Dense + rerank: take the top ${rerankK} dense candidates, then re-order them with the cross-encoder.`,
        bm25: "BM25 mode: lexical scoring only — term frequency, inverse document frequency, and length normalization. RRF is not used here.",
        hybrid_rrf: `Hybrid RRF: merge dense top-${poolK} and BM25 top-${poolK} with reciprocal rank fusion (k=${(state.status && state.status.rrf_k) || 60}).`,
        hybrid_rerank: `Hybrid + rerank: fuse dense + BM25 with RRF, take the top ${rerankK} fused candidates, then re-order them with the cross-encoder.`,
    }[mode] || "";
}

const MODE_EMPTY = {
    embedding: "Dense retrieval only — closest vectors to the question.",
    embedding_rerank: "Dense candidates re-ordered by the cross-encoder.",
    bm25: "Lexical BM25 retrieval only — exact term overlap and document length.",
    hybrid_rrf: "Dense + BM25 rankings combined with reciprocal rank fusion.",
    hybrid_rerank: "RRF candidates re-ordered by the cross-encoder.",
};

const MODE_SHORT = {
    embedding: "DENSE",
    embedding_rerank: "DENSE+RK",
    bm25: "BM25",
    hybrid_rrf: "HYBRID",
    hybrid_rerank: "HYB+RK",
};

const state = {
    status: null,
    file: null,
    uploading: false,
    jobId: null,
    querying: false,
    result: null,
    mode: "embedding",
    view: "ingest",
    bootRetries: 0,
};

const els = {
    consoleMain: document.getElementById("console-main"),
    mobileTabs: Array.from(document.querySelectorAll(".mobile-tab")),
    modeTabs: Array.from(document.querySelectorAll(".mode-tab")),
    sysLed: document.querySelector(".status-led"),
    sysStatus: document.getElementById("sys-status"),
    tagStore: document.getElementById("tag-store"),
    tagEmbed: document.getElementById("tag-embed"),
    tagRerank: document.getElementById("tag-rerank"),
    pageLimitBadge: document.getElementById("page-limit-badge"),
    dropzone: document.getElementById("dropzone"),
    fileInput: document.getElementById("file-input"),
    fileMeta: document.getElementById("file-meta"),
    sampleRow: document.getElementById("sample-row"),
    uploadBtn: document.getElementById("upload-btn"),
    uploadBtnLabel: document.getElementById("upload-btn-label"),
    uploadError: document.getElementById("upload-error"),
    steps: document.getElementById("steps"),
    jobState: document.getElementById("job-state"),
    successPanel: document.getElementById("success-panel"),
    successNote: document.getElementById("success-note"),
    statPages: document.getElementById("stat-pages"),
    statChunks: document.getElementById("stat-chunks"),
    statDims: document.getElementById("stat-dims"),
    statBm25: document.getElementById("stat-bm25"),
    goQuery: document.getElementById("go-query"),
    inspectBtn: document.getElementById("inspect-btn"),
    inspector: document.getElementById("inspector"),
    inspectorClose: document.getElementById("inspector-close"),
    inspectorMeta: document.getElementById("inspector-meta"),
    inspectorBody: document.getElementById("inspector-body"),
    inspectorConfig: document.getElementById("inspector-config"),
    inspectorDoc: document.getElementById("inspector-doc"),
    footEmbed: document.getElementById("foot-embed"),
    footMeta: document.getElementById("foot-meta"),
    corpusBadge: document.getElementById("corpus-badge"),
    queryForm: document.getElementById("query-form"),
    queryInput: document.getElementById("query-input"),
    queryBtn: document.getElementById("query-btn"),
    queryHint: document.getElementById("query-hint"),
    latency: document.getElementById("latency"),
    suggestionPanel: document.getElementById("suggestion-panel"),
    suggestionList: document.getElementById("suggestion-list"),
    modeExplain: document.getElementById("mode-explain"),
    comparePanel: document.getElementById("compare-panel"),
    compareGrid: document.getElementById("compare-grid"),
    resultsEmpty: document.getElementById("results-empty"),
    resultsLoading: document.getElementById("results-loading"),
    resultsList: document.getElementById("results-list"),
    footTopk: document.getElementById("foot-topk"),
    footRerank: document.getElementById("foot-rerank"),
    footRight: document.getElementById("foot-right"),
    toast: document.getElementById("toast"),
};

let toastTimer = null;
let inspectorHideTimer = null;
let inspectorPreviousFocus = null;
let inspectorRequest = 0;

document.addEventListener("DOMContentLoaded", init);

async function init() {
    bindEvents();
    renderSteps(FALLBACK_STEPS, "IDLE");
    applyMode("embedding", false);
    setMobileView("ingest");
    syncControls();
    await loadStatus();
    await loadSamples();
}

function bindEvents() {
    els.mobileTabs.forEach((tab) => {
        tab.addEventListener("click", () => setMobileView(tab.dataset.view));
    });

    els.modeTabs.forEach((tab) => {
        tab.addEventListener("click", () => {
            applyMode(tab.dataset.mode, true);
            if (state.result) renderResult();
            else renderReadyEmpty();
        });
    });

    els.fileInput.addEventListener("change", () => {
        const file = els.fileInput.files && els.fileInput.files[0];
        if (file) selectFile(file);
    });

    ["dragenter", "dragover"].forEach((eventName) => {
        els.dropzone.addEventListener(eventName, (event) => {
            event.preventDefault();
            els.dropzone.classList.add("dragging");
        });
    });
    ["dragleave", "drop"].forEach((eventName) => {
        els.dropzone.addEventListener(eventName, (event) => {
            event.preventDefault();
            els.dropzone.classList.remove("dragging");
        });
    });
    els.dropzone.addEventListener("drop", (event) => {
        const file = event.dataTransfer && event.dataTransfer.files && event.dataTransfer.files[0];
        if (file) selectFile(file);
    });

    els.uploadBtn.addEventListener("click", uploadFile);
    els.queryForm.addEventListener("submit", runQuery);
    els.inspectBtn.addEventListener("click", openInspector);
    els.inspectorClose.addEventListener("click", closeInspector);
    document.querySelectorAll("[data-inspector-close]").forEach((node) => {
        node.addEventListener("click", closeInspector);
    });
    document.addEventListener("keydown", (event) => {
        if (event.key === "Escape" && !els.inspector.classList.contains("hidden")) {
            closeInspector();
        }
    });
    els.goQuery.addEventListener("click", () => {
        setMobileView("query");
        if (state.status && state.status.indexed && !state.uploading) {
            els.queryInput.focus();
        }
    });
}

/* ---------------------------------------------------------------- status */

async function loadStatus(options = {}) {
    try {
        const response = await fetch("/api/status", { cache: "no-store" });
        const data = await response.json().catch(() => ({}));
        if (!response.ok) {
            throw new Error(data.detail || `API error (${response.status})`);
        }
        state.status = data;
        state.bootRetries = 0;
        applyStatus(data, options);
        return data;
    } catch (error) {
        if (!state.status && !state.uploading) {
            setSystemStatus("BOOTING", "busy");
            state.bootRetries += 1;
            if (state.bootRetries === 1) {
                showUploadError(`API not ready: ${error.message}`);
            }
            if (state.bootRetries <= 12) {
                setTimeout(() => loadStatus(options), 1500);
            } else {
                setSystemStatus("OFFLINE", "error");
            }
        }
        return null;
    }
}

function applyStatus(status, options = {}) {
    const whenReady = Boolean(status.indexed) && !state.uploading;
    els.pageLimitBadge.textContent = `MAX ${status.max_pages} PAGES`;
    els.tagStore.textContent = "QDRANT LOCAL";
    els.tagEmbed.textContent = shortModel(status.embed_model, "embed");
    els.tagRerank.textContent = shortModel(status.rerank_model, "rerank");
    els.footEmbed.textContent = `CHUNK: RECURSIVE ${status.chunk_words}W / ${status.chunk_overlap}W OV`;
    els.footMeta.textContent = `PAGE-AWARE / ${status.embed_dim}D`;
    els.footTopk.textContent = `TOP ${status.top_k} / POOL ${status.candidate_k} / RERANK ${status.rerank_candidates ?? 6} / RRF ${status.rrf_k}`;
    els.footRerank.textContent = `RERANK: ${shortModel(status.rerank_model, "rerank")}`;
    applyMode(state.mode, false);

    if (status.indexed && status.document) {
        renderSuccess(status);
        renderSuggestions(status);
        els.corpusBadge.textContent = `${status.chunk_count} CHUNKS`;
        els.queryHint.textContent = `READY / TOP ${status.top_k} / RRF K=${status.rrf_k}`;
        els.footRight.textContent = "INDEX READY";
        els.fileMeta.textContent = `${status.document.filename} / INDEXED`;
        if (!options.keepSteps) {
            renderSteps(stepsFromStatus(status), "DONE");
        }
        setSystemStatus("ONLINE", "ready");
        if (!state.result && !state.querying) {
            setEmptyState(
                "[ INDEX READY ]",
                "AWAITING QUERY",
                "Ask a question above to fetch chunks from all five retrieval modes."
            );
        }
        if (!options.preserveError) clearUploadError();
    } else {
        els.successPanel.classList.add("hidden");
        els.comparePanel.classList.add("hidden");
        els.suggestionPanel.classList.add("hidden");
        els.suggestionList.replaceChildren();
        els.corpusBadge.textContent = "NO INDEX";
        els.queryHint.textContent = "AWAITING INDEXED PDF";
        els.latency.textContent = "-- MS";
        els.footRight.textContent = "READY";
        if (!options.keepSteps) {
            renderSteps(status.pipeline || FALLBACK_STEPS, "IDLE");
        }
        setSystemStatus("ONLINE", "ready");
    }
    syncControls();
}

function stepsFromStatus(status) {
    const doc = status.document || {};
    const chunks = status.chunk_count || 0;
    const pages = doc.pages || 0;
    return [
        { key: "read", title: "Read PDF", detail: `${pages} pages extracted`, status: "done" },
        { key: "chunk", title: "Chunk text", detail: `${chunks} chunks / recursive / ${status.chunk_words}w cap / ${status.chunk_overlap}w overlap`, status: "done" },
        { key: "embed", title: "Embed chunks", detail: `${chunks} vectors / ${status.embed_dim} dims`, status: "done" },
        { key: "store", title: "Store in Qdrant", detail: `${chunks} points / vectors + metadata`, status: "done" },
        { key: "index", title: "Build BM25 index", detail: `${status.bm25_docs} docs in BM25`, status: "done" },
    ];
}

function setSystemStatus(text, mode) {
    els.sysStatus.textContent = text;
    els.sysLed.classList.remove("busy", "error");
    if (mode === "busy") els.sysLed.classList.add("busy");
    if (mode === "error") els.sysLed.classList.add("error");
}

/* --------------------------------------------------------------- pipeline */

function renderSteps(steps, jobState) {
    els.steps.replaceChildren();
    (steps || []).forEach((step, index) => {
        const status = step.status || "pending";
        const item = document.createElement("li");
        item.className = `step ${status}`;
        if (status === "active") item.setAttribute("aria-current", "step");

        const glyph = document.createElement("span");
        glyph.className = "step-glyph";
        glyph.setAttribute("aria-hidden", "true");
        glyph.textContent =
            status === "done" ? "[x]" :
            status === "active" ? "[>]" :
            status === "error" ? "[!]" : "[ ]";

        const copy = document.createElement("div");
        const title = document.createElement("span");
        title.className = "step-title";
        title.textContent = `${String(index + 1).padStart(2, "0")} / ${step.title || step.key}`;
        const detail = document.createElement("span");
        detail.className = "step-detail";
        detail.textContent = step.detail || "";
        copy.append(title, detail);
        item.append(glyph, copy);
        els.steps.appendChild(item);
    });

    if (jobState !== undefined) {
        els.jobState.textContent = jobState;
        els.jobState.className = "";
        if (jobState === "RUNNING" || jobState === "QUEUED") els.jobState.classList.add("active");
        if (jobState === "DONE") els.jobState.classList.add("done");
        if (jobState === "ERROR") els.jobState.classList.add("error");
    }
}

function renderSuccess(status) {
    const doc = status.document || {};
    els.statPages.textContent = String(doc.pages ?? 0);
    els.statChunks.textContent = String(status.chunk_count ?? 0);
    els.statDims.textContent = String(status.embed_dim ?? 0);
    els.statBm25.textContent = String(status.bm25_docs ?? 0);
    els.successNote.textContent =
        `${doc.filename || "document.pdf"} / ${doc.pages || 0} pages / ${status.chunk_count || 0} chunks ready for search.`;
    els.successPanel.classList.remove("hidden");
}

/* ------------------------------------------------------------------ upload */

function selectFile(file, label = null) {
    clearUploadError();
    if (!file.name.toLowerCase().endsWith(".pdf")) {
        state.file = null;
        els.fileMeta.textContent = "NO FILE LOADED / DROP OR SELECT";
        showUploadError("Only .pdf files are accepted.");
        syncControls();
        return;
    }
    const maxMb = (state.status && state.status.max_upload_mb) || 25;
    if (file.size > maxMb * 1024 * 1024) {
        state.file = null;
        els.fileMeta.textContent = "NO FILE LOADED / DROP OR SELECT";
        showUploadError(`That file is larger than the ${maxMb} MB limit.`);
        syncControls();
        return;
    }
    state.file = file;
    const displayName = label || file.name;
    els.fileMeta.textContent = `${displayName} / ${formatBytes(file.size)} / READY TO INGEST`;
    syncControls();
}

async function loadSamples() {
    try {
        const response = await fetch("/api/samples", { cache: "no-store" });
        if (!response.ok) throw new Error(`Starter papers unavailable (${response.status})`);
        const data = await response.json();
        const samples = Array.isArray(data.samples) ? data.samples : [];
        els.sampleRow.replaceChildren();
        if (!samples.length) {
            const empty = document.createElement("span");
            empty.className = "sample-loading";
            empty.textContent = "STARTER PAPERS UNAVAILABLE / UPLOAD YOUR OWN PDF";
            els.sampleRow.appendChild(empty);
            return;
        }
        samples.forEach((sample, index) => {
            const button = document.createElement("button");
            button.type = "button";
            button.className = "sample-chip";
            button.title = `${sample.title} · ${sample.authors} · ${sample.pages} pages${sample.excerpt ? " (starter excerpt)" : ""}`;
            const id = document.createElement("span");
            id.className = "sample-id";
            id.textContent = `S${index + 1}`;
            const name = document.createElement("strong");
            name.textContent = sample.short || sample.title;
            const meta = document.createElement("span");
            meta.textContent = `${sample.pages}P${sample.excerpt ? " EXCERPT" : ""}`;
            button.append(id, name, meta);
            button.addEventListener("click", () => loadSample(sample, button));
            els.sampleRow.appendChild(button);
        });
    } catch (error) {
        els.sampleRow.replaceChildren();
        const empty = document.createElement("span");
        empty.className = "sample-loading";
        empty.textContent = "STARTER PAPERS UNAVAILABLE / UPLOAD YOUR OWN PDF";
        els.sampleRow.appendChild(empty);
        if (!state.status) showUploadError(error.message);
    }
}

async function loadSample(sample, button) {
    if (state.uploading || !sample) return;
    button.disabled = true;
    try {
        const response = await fetch(`/api/samples/${encodeURIComponent(sample.id)}`, {
            cache: "no-store",
        });
        if (!response.ok) throw new Error(`Could not load ${sample.short} (${response.status})`);
        const blob = await response.blob();
        const file = new File([blob], sample.filename, { type: "application/pdf" });
        selectFile(file, sample.title);
        showToast(`SAMPLE READY / ${sample.short} / ${sample.pages}P${sample.excerpt ? " EXCERPT" : ""}`);
    } catch (error) {
        showUploadError(error.message);
    } finally {
        button.disabled = false;
    }
}

async function uploadFile() {
    if (!state.file || state.uploading) return;
    clearUploadError();
    state.uploading = true;
    state.jobId = null;
    state.result = null;
    closeInspector();
    els.comparePanel.classList.add("hidden");
    els.suggestionPanel.classList.add("hidden");
    els.queryInput.value = "";
    els.latency.textContent = "-- MS";
    els.successPanel.classList.add("hidden");
    els.corpusBadge.textContent = "INDEXING";
    setEmptyState(
        "[ INGESTING ]",
        "NEW INDEX IN PROGRESS",
        "Follow the pipeline trace on the ingest panel, then query the new index."
    );
    renderSteps(FALLBACK_STEPS, "QUEUED");
    setSystemStatus("INGESTING", "busy");
    syncControls();

    try {
        const form = new FormData();
        form.append("file", state.file, state.file.name);
        const response = await fetch("/api/upload", { method: "POST", body: form });
        const data = await response.json().catch(() => ({}));
        if (!response.ok) {
            throw new Error(data.detail || `Upload failed (${response.status})`);
        }
        state.jobId = data.id;
        renderSteps(data.steps, "RUNNING");
        await pollJob(data.id);
    } catch (error) {
        state.uploading = false;
        state.jobId = null;
        showUploadError(error.message);
        setSystemStatus("ERROR", "error");
        els.jobState.textContent = "ERROR";
        els.jobState.className = "error";
        syncControls();
        await loadStatus({ keepSteps: true, preserveError: true });
    }
}

async function pollJob(jobId) {
    let consecutiveFailures = 0;
    for (;;) {
        let job;
        try {
            const response = await fetch(`/api/jobs/${encodeURIComponent(jobId)}`, {
                cache: "no-store",
            });
            job = await response.json().catch(() => ({}));
            if (!response.ok) {
                throw new Error(job.detail || `Job lookup failed (${response.status})`);
            }
            consecutiveFailures = 0;
        } catch (error) {
            // A polling fetch can fail transiently while the local model is
            // busy; retry before surfacing an error for the whole ingest.
            consecutiveFailures += 1;
            if (consecutiveFailures >= 8) throw error;
            await sleep(500);
            continue;
        }
        if (job.status === "done") {
            state.uploading = false;
            state.jobId = null;
            renderSteps(job.steps, "DONE");
            let status = await loadStatus({ keepSteps: true });
            for (let attempt = 0; !status && attempt < 4; attempt += 1) {
                await sleep(400);
                status = await loadStatus({ keepSteps: true });
            }
            showToast(`INDEX READY / ${job.filename} / ${job.result ? job.result.chunks : 0} CHUNKS`);
            syncControls();
            return;
        }
        if (job.status === "error") {
            state.uploading = false;
            state.jobId = null;
            renderSteps(job.steps, "ERROR");
            showUploadError(job.error || "Ingestion failed.");
            setSystemStatus("ERROR", "error");
            await loadStatus({ keepSteps: true, preserveError: true });
            els.jobState.textContent = "ERROR";
            els.jobState.className = "error";
            setSystemStatus("ERROR", "error");
            syncControls();
            return;
        }
        renderSteps(job.steps, job.status === "queued" ? "QUEUED" : "RUNNING");
        await sleep(280);
    }
}

function openInspector() {
    if (!state.status || !state.status.indexed) return;
    inspectorPreviousFocus = document.activeElement;
    clearTimeout(inspectorHideTimer);
    els.inspector.classList.remove("hidden");
    els.inspector.setAttribute("aria-hidden", "false");
    els.inspectorClose.focus();
    window.requestAnimationFrame(() => els.inspector.classList.add("open"));
    els.inspectorMeta.replaceChildren(makeSpan("", "LOADING STORED CHUNKS..."));
    els.inspectorBody.replaceChildren(makeSpan("inspector-empty", "Reading the Qdrant payloads..."));
    loadInspectorChunks();
}

function closeInspector() {
    if (els.inspector.classList.contains("hidden")) return;
    els.inspector.classList.remove("open");
    els.inspector.setAttribute("aria-hidden", "true");
    clearTimeout(inspectorHideTimer);
    inspectorHideTimer = window.setTimeout(() => {
        els.inspector.classList.add("hidden");
    }, 190);
    if (inspectorPreviousFocus && typeof inspectorPreviousFocus.focus === "function") {
        inspectorPreviousFocus.focus();
    }
}

async function loadInspectorChunks() {
    const request = ++inspectorRequest;
    try {
        const response = await fetch("/api/chunks?limit=500", { cache: "no-store" });
        const data = await response.json().catch(() => ({}));
        if (!response.ok) throw new Error(data.detail || `Chunk request failed (${response.status})`);
        if (request !== inspectorRequest) return;
        renderInspector(data);
    } catch (error) {
        if (request !== inspectorRequest) return;
        els.inspectorMeta.replaceChildren(makeSpan("", "INSPECTOR ERROR"));
        els.inspectorBody.replaceChildren(
            makeSpan("inspector-empty", error.message || "Could not load stored chunks.")
        );
    }
}

function renderInspector(data) {
    const doc = data.document || {};
    const chunking = data.chunking || {};
    const embedding = data.embedding || {};
    const strategy = String(chunking.strategy || "recursive").toUpperCase();
    els.inspectorMeta.replaceChildren(
        makeSpan("", `${data.total || 0} CHUNKS STORED`),
        makeSpan("", `${strategy} / ${chunking.chunk_words || "?"}W CAP / ${chunking.chunk_overlap || "?"}W OVERLAP`),
        makeSpan("", `${shortModel(embedding.model, "embed")} / ${embedding.dim || "?"}D`),
        makeSpan("", `${(data.payload_fields || []).length} PAYLOAD FIELDS`)
    );
    els.inspectorConfig.textContent =
        `${strategy} / ${chunking.chunk_words || "?"}W CAP / ${chunking.chunk_overlap || "?"}W OVERLAP / SENTENCE-ALIGNED / PAGE-AWARE / ${data.total || 0} RECORDS`;
    els.inspectorDoc.textContent = `${doc.filename || "document.pdf"} / ${data.bm25?.engine || "BM25"} / QDRANT`;

    const body = els.inspectorBody;
    body.replaceChildren();

    const schema = document.createElement("div");
    schema.className = "inspector-schema";
    const schemaLabel = document.createElement("strong");
    schemaLabel.textContent = "STORED PAYLOAD FIELDS";
    schema.appendChild(schemaLabel);
    (data.payload_fields || []).forEach((field) => {
        const chip = document.createElement("span");
        chip.textContent = field;
        schema.appendChild(chip);
    });
    body.appendChild(schema);

    if (!data.chunks || !data.chunks.length) {
        body.appendChild(makeSpan("inspector-empty", "No stored chunks yet."));
        return;
    }

    data.chunks.forEach((chunk) => {
        const card = document.createElement("article");
        card.className = "inspector-chunk";

        const head = document.createElement("div");
        head.className = "inspector-chunk-head";
        const tags = document.createElement("div");
        tags.className = "inspector-chunk-tags";
        tags.append(
            makeSpan("tag-page", `PAGE ${chunk.page ?? "?"}`),
            makeSpan("tag-id", `CHUNK ${String((chunk.chunk_index ?? 0) + 1).padStart(3, "0")}`),
            makeSpan("", `${chunk.word_count ?? "?"} WORDS`),
            makeSpan("", `${chunk.char_count ?? "?"} CHARS`),
            makeSpan("tag-sentences", `${chunk.sentence_count ?? "?"} SENTENCES`),
            makeSpan("", `${chunk.paragraph_count ?? "?"} PARA`),
            makeSpan("tag-tokens", `${chunk.token_count ?? 0} BM25 TOKENS`)
        );
        const id = document.createElement("span");
        id.className = "inspector-chunk-id";
        id.textContent = `ID ${chunk.id}`;
        head.append(tags, id);

        const text = document.createElement("p");
        text.className = "inspector-chunk-text";
        text.textContent = chunk.text || "";

        const tokens = document.createElement("div");
        tokens.className = "token-list";
        const tokenLabel = document.createElement("b");
        tokenLabel.textContent = "TOKENS";
        tokens.appendChild(tokenLabel);
        (chunk.token_preview || []).forEach((token) => {
            const chip = document.createElement("span");
            chip.textContent = token;
            tokens.appendChild(chip);
        });
        if ((chunk.token_count || 0) > (chunk.token_preview || []).length) {
            const more = document.createElement("span");
            more.textContent = `+${chunk.token_count - chunk.token_preview.length}`;
            tokens.appendChild(more);
        }

        card.append(head, text, tokens);
        body.appendChild(card);
    });
}

function showUploadError(message) {
    els.uploadError.textContent = message;
    els.uploadError.classList.remove("hidden");
}

function clearUploadError() {
    els.uploadError.textContent = "";
    els.uploadError.classList.add("hidden");
}

/* ------------------------------------------------------------------ query */

async function runQuery(event) {
    if (event && typeof event.preventDefault === "function") event.preventDefault();
    const query = els.queryInput.value.trim();
    if (!query) {
        showToast("ENTER A QUESTION FIRST.");
        els.queryInput.focus();
        return;
    }
    if (!state.status || !state.status.indexed) {
        showToast("INDEX A PDF BEFORE RUNNING A QUERY.");
        return;
    }
    if (state.querying) return;

    state.querying = true;
    state.result = null;
    state.query = query;
    els.queryHint.textContent = "SEARCHING ALL MODES";
    els.latency.textContent = "...";
    els.resultsEmpty.classList.add("hidden");
    els.resultsList.classList.add("hidden");
    els.resultsLoading.classList.remove("hidden");
    els.comparePanel.classList.add("hidden");
    setSystemStatus("RETRIEVING", "busy");
    syncControls();

    try {
        const response = await fetch("/api/query", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
                query,
                top_k: (state.status && state.status.top_k) || 5,
            }),
        });
        const data = await response.json().catch(() => ({}));
        if (!response.ok) {
            throw new Error(data.detail || `Query failed (${response.status})`);
        }
        state.result = data;
        setSystemStatus("ONLINE", "ready");
        renderResult();
    } catch (error) {
        state.result = null;
        els.resultsLoading.classList.add("hidden");
        els.resultsEmpty.classList.remove("hidden");
        els.comparePanel.classList.add("hidden");
        setEmptyState("[ QUERY ERROR ]", "RETRIEVAL FAILED", error.message);
        els.queryHint.textContent = "QUERY FAILED";
        els.latency.textContent = "-- MS";
        setSystemStatus("ERROR", "error");
    } finally {
        state.querying = false;
        syncControls();
    }
}

function applyMode(mode, announce = true) {
    state.mode = mode;
    els.modeTabs.forEach((tab) => {
        const active = tab.dataset.mode === mode;
        tab.classList.toggle("active", active);
        tab.setAttribute("aria-selected", String(active));
    });
    els.modeExplain.textContent = modeExplain(mode);
}

function renderReadyEmpty() {
    els.comparePanel.classList.add("hidden");
    const copy = state.status && state.status.indexed
        ? MODE_EMPTY[state.mode] || ""
        : "Index a PDF, then ask a question to compare dense, hybrid RRF, and reranked chunks.";
    setEmptyState("[ AWAITING QUERY ]", "NO CHUNKS FETCHED", copy);
}

function renderResult() {
    if (!state.result) {
        renderReadyEmpty();
        return;
    }
    const modeData = (state.result.modes && state.result.modes[state.mode]) || { chunks: [] };
    const chunks = modeData.chunks || [];
    const totalMs = state.result.timings && state.result.timings.total_ms;

    renderCompare();
    els.resultsLoading.classList.add("hidden");
    els.resultsEmpty.classList.add("hidden");
    els.resultsList.classList.remove("hidden");
    els.resultsList.replaceChildren();
    els.latency.textContent = totalMs != null ? `${totalMs} MS` : "-- MS";
    els.queryHint.textContent = `${String(modeData.label || state.mode).toUpperCase()} / ${chunks.length} CHUNKS`;

    if (!chunks.length) {
        els.resultsList.classList.add("hidden");
        els.resultsEmpty.classList.remove("hidden");
        setEmptyState("[ NO MATCH ]", "NO CHUNKS RETURNED", "Try a more specific question or another retrieval mode.");
        return;
    }

    chunks.forEach((chunk) => {
        els.resultsList.appendChild(buildChunkCard(chunk, state.mode));
    });
}

function renderSuggestions(status) {
    const queries = Array.isArray(status.suggested_queries) ? status.suggested_queries.slice(0, 10) : [];
    els.suggestionList.replaceChildren();
    if (!queries.length) {
        els.suggestionPanel.classList.add("hidden");
        return;
    }
    queries.forEach((query) => {
        const button = document.createElement("button");
        button.type = "button";
        button.className = "suggestion-chip";
        button.textContent = query;
        button.title = `Run: ${query}`;
        button.addEventListener("click", () => {
            if (state.querying || !state.status || !state.status.indexed) return;
            els.queryInput.value = query;
            runQuery();
        });
        els.suggestionList.appendChild(button);
    });
    els.suggestionPanel.classList.remove("hidden");
}

function renderCompare() {    const result = state.result;
    if (!result || !result.modes) {
        els.comparePanel.classList.add("hidden");
        return;
    }
    const order = ["embedding", "embedding_rerank", "bm25", "hybrid_rrf", "hybrid_rerank"];
    const hasChunks = order.some((mode) => {
        const payload = result.modes[mode];
        return payload && payload.chunks && payload.chunks.length;
    });
    if (!hasChunks) {
        els.comparePanel.classList.add("hidden");
        return;
    }
    els.compareGrid.replaceChildren();
    order.forEach((mode) => {
        const payload = result.modes[mode] || { chunks: [] };
        const col = document.createElement("div");
        col.className = `compare-col${mode === state.mode ? " active" : ""}`;
        const label = document.createElement("span");
        label.className = "compare-mode";
        label.textContent = MODE_SHORT[mode] || mode;
        const items = document.createElement("span");
        items.className = "compare-items";
        items.textContent = (payload.chunks || [])
            .slice(0, 3)
            .map((chunk) => `P${chunk.page}/C${String((chunk.chunk_index ?? 0) + 1).padStart(2, "0")}`)
            .join(" > ");
        col.append(label, items);
        els.compareGrid.appendChild(col);
    });
    els.comparePanel.classList.remove("hidden");
}

function buildChunkCard(chunk, mode) {
    const card = document.createElement("article");
    card.className = "chunk-card";

    const top = document.createElement("div");
    top.className = "chunk-top";

    const tags = document.createElement("div");
    tags.className = "chunk-tags";
    tags.append(
        makeSpan("rank-badge", `#${chunk.rank}`),
        makeSpan("tag page", `PAGE ${chunk.page ?? "?"}`),
        makeSpan("tag chunk", `CHUNK ${String((chunk.chunk_index ?? 0) + 1).padStart(2, "0")}`)
    );

    const scoreBox = document.createElement("div");
    scoreBox.className = "score-box";
    scoreBox.append(
        makeSpan("score-value", formatPrimaryScore(chunk.score, chunk.score_label)),
        makeSpan("score-label", chunk.score_label || "score")
    );
    top.append(tags, scoreBox);

    const text = document.createElement("p");
    text.className = "chunk-text";
    text.textContent = chunk.text || "";

    const foot = document.createElement("div");
    foot.className = "chunk-foot";

    if (mode === "embedding") {
        foot.append(
            makeSpan("rank-pill dense", `DENSE #${chunk.dense_rank}`),
            makeSpan("rank-pill dense", `COSINE ${formatMetric(chunk.dense_score, "cosine")}`)
        );
    } else if (mode === "embedding_rerank") {
        foot.append(
            makeSpan("rank-pill dense", `DENSE #${chunk.dense_rank}`),
            makeSpan("rank-pill dense", `DENSE ${formatMetric(chunk.dense_score, "cosine")}`),
            makeSpan("rank-pill rerank", `RERANK ${formatMetric(chunk.rerank_score, "rerank")}`)
        );
        appendShift(foot, chunk.rank_change);
    } else if (mode === "bm25") {
        foot.append(
            makeSpan("rank-pill bm25", `BM25 #${chunk.bm25_rank}`),
            makeSpan("rank-pill bm25", `BM25 ${formatMetric(chunk.bm25_score, "bm25")}`)
        );
    } else if (mode === "hybrid_rrf") {
        foot.append(
            makeSpan("rank-pill dense", `DENSE #${chunk.dense_rank ?? "-"}`),
            makeSpan("rank-pill bm25", `BM25 #${chunk.bm25_rank ?? "-"}`),
            makeSpan("rank-pill rrf", `RRF ${formatMetric(chunk.rrf_score, "rrf")}`)
        );
    } else {
        foot.append(
            makeSpan("rank-pill rrf", `RRF #${chunk.rrf_rank ?? "-"}`),
            makeSpan("rank-pill dense", `DENSE #${chunk.dense_rank ?? "-"}`),
            makeSpan("rank-pill bm25", `BM25 #${chunk.bm25_rank ?? "-"}`),
            makeSpan("rank-pill rerank", `RERANK ${formatMetric(chunk.rerank_score, "rerank")}`)
        );
        appendShift(foot, chunk.rank_change);
    }

    const source = document.createElement("span");
    source.className = "chunk-source";
    source.textContent = chunk.filename || "document.pdf";
    foot.append(source);

    card.append(top, text, foot);
    return card;
}

function appendShift(foot, change) {
    if (change == null) return;
    const value = Number(change);
    if (value > 0) {
        foot.append(makeSpan("rank-pill move", `UP ${value}`));
    } else if (value < 0) {
        foot.append(makeSpan("rank-pill down", `DOWN ${Math.abs(value)}`));
    } else {
        foot.append(makeSpan("rank-pill move", "HOLD"));
    }
}

function setEmptyState(mark, title, copy) {
    els.resultsEmpty.replaceChildren(
        makeSpan("ascii-mark", mark),
        makeSpan("empty-title", title),
        makeSpan("", copy)
    );
}

function makeSpan(className, text) {
    const span = document.createElement("span");
    if (className) span.className = className;
    span.textContent = text;
    return span;
}

/* ---------------------------------------------------------------- controls */

function syncControls() {
    const ready = Boolean(state.status && state.status.indexed) && !state.uploading;
    els.queryInput.disabled = !ready;
    els.queryBtn.disabled = !ready || state.querying;
    els.queryInput.placeholder = ready
        ? "Ask something about the document..."
        : "Upload a PDF to enable search";
    els.uploadBtn.disabled = !state.file || state.uploading;
    els.uploadBtn.classList.toggle("busy", state.uploading);
    els.uploadBtnLabel.textContent = state.uploading ? "INGESTING..." : "UPLOAD TO VECTOR DB";
    els.queryBtn.textContent = state.querying ? "SEARCHING..." : "RUN QUERY";
    if (els.inspectBtn) els.inspectBtn.disabled = !ready;
    els.sampleRow.querySelectorAll(".sample-chip").forEach((button) => {
        button.disabled = state.uploading;
    });
    els.suggestionList.querySelectorAll(".suggestion-chip").forEach((button) => {
        button.disabled = !ready || state.querying;
    });
}

function setMobileView(view) {
    if (!view) return;
    state.view = view;
    els.consoleMain.dataset.view = view;
    els.mobileTabs.forEach((tab) => {
        const active = tab.dataset.view === view;
        tab.classList.toggle("active", active);
        tab.setAttribute("aria-selected", String(active));
    });
}

/* ------------------------------------------------------------------ utils */

function formatPrimaryScore(value, label) {
    if (value == null) return "--";
    const number = Number(value);
    if (label === "rrf") return number.toFixed(5);
    if (label === "bm25") return number.toFixed(3);
    return number.toFixed(4);
}

function formatMetric(value, label) {
    if (value == null) return "--";
    const number = Number(value);
    if (label === "rrf") return number.toFixed(5);
    if (label === "bm25") return number.toFixed(3);
    return number.toFixed(4);
}

function formatBytes(bytes) {
    if (bytes < 1024) return `${bytes} B`;
    if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
    return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

function shortModel(name, kind) {
    const base = String(name || "").toLowerCase();
    if (base.includes("bge-small")) return "BGE-SMALL";
    if (base.includes("ms-marco-minilm")) return "MINILM RERANK";
    const tail = base.split("/").pop() || "unknown";
    return tail.toUpperCase().slice(0, kind === "embed" ? 12 : 14);
}

function showToast(message) {
    els.toast.textContent = message;
    els.toast.classList.add("show");
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => els.toast.classList.remove("show"), 3200);
}

function sleep(ms) {
    return new Promise((resolve) => setTimeout(resolve, ms));
}
