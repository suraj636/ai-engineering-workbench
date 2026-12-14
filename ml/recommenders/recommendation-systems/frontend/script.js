/* Recommendation Studio frontend — real TMDB 5000 + Book-Crossing catalogs. */

const state = {
    kind: "movies",
    catalog: [],
    total: 0,
    selectedId: null,
    query: "",
    mobileView: "picker",
};

const els = {
    tabs: Array.from(document.querySelectorAll(".tab")),
    mobileTabs: Array.from(document.querySelectorAll(".mobile-tab")),
    bento: document.querySelector("#bento"),
    mobileRecCount: document.querySelector("#mobile-rec-count"),
    movieCount: document.querySelector("#movie-count"),
    bookCount: document.querySelector("#book-count"),
    datasetStamp: document.querySelector("#dataset-stamp"),
    datasetFooter: document.querySelector("#dataset-footer"),
    pickerTitle: document.querySelector("#picker-title"),
    catalogCount: document.querySelector("#catalog-count"),
    catalogList: document.querySelector("#catalog-list"),
    search: document.querySelector("#search-input"),
    searchHint: document.querySelector("#search-hint"),
    selectedCard: document.querySelector("#selected-card"),
    recTitle: document.querySelector("#rec-title"),
    recCount: document.querySelector("#rec-count"),
    recList: document.querySelector("#rec-list"),
    modeChip: document.querySelector("#mode-chip"),
    modeNote: document.querySelector("#mode-note"),
    methodNote: document.querySelector("#method-note"),
    signalMethod: document.querySelector("#signal-method"),
    signalSignals: document.querySelector("#signal-signals"),
    signalRanked: document.querySelector("#signal-ranked"),
    toast: document.querySelector("#toast"),
};

const COPY = {
    movies: {
        picker: "Movies",
        recTitle: "Because you picked",
        chip: "content-based",
        note: "TMDB 5000 · overview + genres + keywords + cast + crew",
        method:
            "<strong>How it ranks</strong><span>Movies: cosine similarity over the notebook's tag soup (overview, genres, keywords, cast, crew).</span>",
        methodLabel: "content cosine",
        signals: "overview · genres · cast",
    },
    books: {
        picker: "Books",
        recTitle: "Readers also liked",
        chip: "collaborative",
        note: "Book-Crossing · item-item collaborative filtering",
        method:
            "<strong>How it ranks</strong><span>Books: cosine similarity over the ratings pivot (users &gt;200 ratings, books ≥20 ratings).</span>",
        methodLabel: "item-item CF",
        signals: "readers · co-ratings",
    },
};

let toastTimer = null;
let searchTimer = null;
let requestSeq = 0;

document.addEventListener("DOMContentLoaded", init);

async function init() {
    els.tabs.forEach((tab) => {
        tab.addEventListener("click", () => switchKind(tab.dataset.kind));
    });
    els.mobileTabs.forEach((tab) => {
        tab.addEventListener("click", () => setMobileView(tab.dataset.view));
    });
    els.search.addEventListener("input", () => {
        state.query = els.search.value.trim();
        clearTimeout(searchTimer);
        searchTimer = setTimeout(() => loadCatalog(state.kind, false), 260);
    });
    els.search.addEventListener("keydown", async (event) => {
        if (event.key !== "Enter") return;
        event.preventDefault();
        clearTimeout(searchTimer);
        state.query = els.search.value.trim();
        await loadCatalog(state.kind, false);
        if (state.catalog.length) {
            selectItem(state.catalog[0].id);
        } else if (state.query) {
            selectCustom(state.query);
        }
    });
    await loadMeta();
    await loadCatalog("movies", true);
}

function setMobileView(view) {
    if (!view) return;
    state.mobileView = view;
    if (els.bento) els.bento.dataset.view = view;
    els.mobileTabs.forEach((tab) => {
        const active = tab.dataset.view === view;
        tab.classList.toggle("active", active);
        tab.setAttribute("aria-selected", String(active));
    });
}

function isPhoneLayout() {
    return window.matchMedia("(max-width: 1020px)").matches;
}

async function loadMeta() {
    try {
        const response = await fetch("/api/meta", { cache: "no-store" });
        if (!response.ok) return;
        const meta = await response.json();
        if (els.movieCount) {
            els.movieCount.textContent = meta.movies.count.toLocaleString();
        }
        if (els.bookCount) {
            els.bookCount.textContent = meta.books.count.toLocaleString();
        }
        if (els.datasetStamp) els.datasetStamp.textContent = meta.movies.name;
        if (els.datasetFooter) {
            els.datasetFooter.innerHTML =
                `<b>${escapeHtml(meta.movies.name)}</b> · ${meta.movies.count.toLocaleString()} movies` +
                ` &nbsp;|&nbsp; <b>${escapeHtml(meta.books.name)}</b> · ${meta.books.count.toLocaleString()} books`;
        }
    } catch (_) {
        /* catalog call will report connectivity */
    }
}

function switchKind(kind) {
    if (!kind || kind === state.kind) return;
    state.kind = kind;
    state.query = "";
    state.selectedId = null;
    els.search.value = "";
    els.tabs.forEach((tab) => {
        const active = tab.dataset.kind === kind;
        tab.classList.toggle("active", active);
        tab.setAttribute("aria-selected", String(active));
    });
    const copy = COPY[kind];
    els.pickerTitle.textContent = copy.picker;
    els.recTitle.textContent = copy.recTitle;
    els.modeChip.textContent = copy.chip;
    els.modeNote.textContent = copy.note;
    els.methodNote.innerHTML = copy.method;
    els.signalMethod.textContent = copy.methodLabel;
    els.signalSignals.textContent = copy.signals;
    clearSelection();
    setMobileView("picker");
    loadCatalog(kind, true);
}

async function loadCatalog(kind, reset) {
    const seq = ++requestSeq;
    els.catalogList.innerHTML = '<p class="catalog-empty">Searching…</p>';
    try {
        const params = new URLSearchParams({ q: state.query, limit: "40" });
        const response = await fetch(`/api/catalog/${kind}?${params}`, {
            cache: "no-store",
        });
        if (!response.ok) throw new Error(`Catalog request failed (${response.status})`);
        const data = await response.json();
        if (seq !== requestSeq || kind !== state.kind) return;

        state.catalog = data.items || [];
        state.total = data.total || state.catalog.length;
        const noun = kind === "movies" ? "movies" : "books";
        els.catalogCount.textContent = state.total.toLocaleString();
        els.signalRanked.textContent = `${state.total.toLocaleString()} titles · 6 picks`;
        els.search.placeholder = `Search ${state.total.toLocaleString()} ${noun} or type any title…`;
        els.searchHint.textContent = `Showing ${state.catalog.length} of ${state.total.toLocaleString()} ${noun}. Click one, or type any name and press Enter.`;
        renderCatalog();

        const stillVisible =
            state.selectedId &&
            state.catalog.some((item) => item.id === state.selectedId);
        if (reset || !stillVisible) {
            clearSelection();
        }
    } catch (error) {
        if (seq !== requestSeq) return;
        els.catalogList.innerHTML =
            '<p class="catalog-empty">Could not reach the API. Start it with <code>uvicorn app:app --reload</code>.</p>';
        els.selectedCard.innerHTML = `<div class="empty-panel">${escapeHtml(
            error.message,
        )}</div>`;
        els.recList.innerHTML =
            '<div class="empty-panel">Could not load recommendations.</div>';
        showToast("Could not reach the recommendation API.");
    }
}

function renderCatalog() {
    const items = state.catalog;
    if (!items.length) {
        els.catalogList.innerHTML = "";
        const message = document.createElement("p");
        message.className = "catalog-empty";
        const typed = els.search.value.trim();
        message.textContent = typed
            ? `No titles match “${typed}” in the ${state.total.toLocaleString()} ${state.kind}. Try it as a custom title or clear the search.`
            : "This catalog is empty.";
        els.catalogList.appendChild(message);
        if (typed) {
            const custom = document.createElement("button");
            custom.type = "button";
            custom.className = "catalog-custom";
            custom.textContent = `Use “${typed}” as a custom title →`;
            custom.addEventListener("click", () => selectCustom(typed));
            els.catalogList.appendChild(custom);
        }
        return;
    }
    els.catalogList.innerHTML = "";
    items.forEach((item) => {
        const button = document.createElement("button");
        button.type = "button";
        button.className = "catalog-item";
        button.setAttribute("role", "listitem");
        if (item.id === state.selectedId) button.classList.add("active");
        button.addEventListener("click", () => selectItem(item.id));

        const cover = document.createElement("span");
        cover.className = "catalog-cover";
        cover.style.background = item.color;
        cover.textContent = item.initial;

        const copy = document.createElement("span");
        copy.className = "catalog-copy";
        const title = document.createElement("span");
        title.className = "catalog-title";
        title.textContent = item.title;
        const meta = document.createElement("span");
        meta.className = "catalog-meta";
        meta.textContent = item.meta;
        copy.append(title, meta);

        button.append(cover, copy);
        els.catalogList.appendChild(button);
    });
}

function clearSelection() {
    state.selectedId = null;
    const label = state.kind === "movies" ? "movie" : "book";
    els.selectedCard.innerHTML = `<div class="empty-panel">Choose a ${label} from the catalog to see its profile.</div>`;
    els.recList.innerHTML =
        '<div class="empty-panel">Pick a title to see ranked recommendations.</div>';
    els.recCount.textContent = "0";
    if (els.mobileRecCount) els.mobileRecCount.textContent = "0";
}

async function selectItem(id) {
    state.selectedId = id;
    renderCatalog();
    els.selectedCard.innerHTML = '<div class="empty-panel">Reading…</div>';
    els.recList.innerHTML = '<div class="empty-panel">Ranking…</div>';
    try {
        const response = await fetch(`/api/recommend/${state.kind}/${id}`, {
            cache: "no-store",
        });
        if (!response.ok) throw new Error(`Recommendation request failed (${response.status})`);
        const data = await response.json();
        renderSelected(data.selected);
        renderRecommendations(data.recommendations || []);
        if (isPhoneLayout()) setMobileView("selection");
    } catch (error) {
        els.selectedCard.innerHTML = `<div class="empty-panel">${escapeHtml(
            error.message,
        )}</div>`;
        els.recList.innerHTML =
            '<div class="empty-panel">Could not load recommendations.</div>';
        showToast("Could not load recommendations.");
    }
}

async function selectCustom(title) {
    state.selectedId = null;
    renderCatalog();
    els.selectedCard.innerHTML =
        '<div class="empty-panel">Looking up your title…</div>';
    els.recList.innerHTML = '<div class="empty-panel">Ranking…</div>';
    try {
        const response = await fetch(
            `/api/custom/${state.kind}?title=${encodeURIComponent(title)}`,
            { cache: "no-store" },
        );
        if (!response.ok) throw new Error(`Custom title request failed (${response.status})`);
        const data = await response.json();
        renderSelected(data.selected);
        renderRecommendations(data.recommendations || []);
        if (isPhoneLayout()) setMobileView("selection");
        if (data.custom) {
            showToast(
                `“${title}” is not in the ${state.kind} dataset — showing popular picks.`,
            );
        }
    } catch (error) {
        els.selectedCard.innerHTML = `<div class="empty-panel">${escapeHtml(
            error.message,
        )}</div>`;
        els.recList.innerHTML =
            '<div class="empty-panel">Could not load recommendations.</div>';
        showToast("Could not load that title.");
    }
}

function renderSelected(item) {
    const card = document.createElement("div");
    card.className = "selected-card";

    const cover = document.createElement("div");
    cover.className = "big-cover";
    cover.style.background = item.color;
    const initial = document.createElement("strong");
    initial.textContent = item.initial;
    cover.appendChild(initial);

    const copy = document.createElement("div");
    copy.className = "selected-copy";
    const title = document.createElement("h3");
    title.textContent = item.title;
    const meta = document.createElement("p");
    meta.className = "selected-meta";
    meta.textContent = item.meta;
    const tags = document.createElement("div");
    tags.className = "tag-row";
    (item.tags || []).forEach((tag) => {
        const chip = document.createElement("span");
        chip.className = "tag";
        chip.textContent = tag;
        tags.appendChild(chip);
    });
    const description = document.createElement("p");
    description.className = "selected-desc";
    description.textContent = item.description;
    const why = document.createElement("span");
    why.className = "why-stamp";
    why.textContent = item.custom
        ? "FALLBACK PICKS"
        : state.kind === "movies"
          ? "CONTENT MATCH"
          : "READER SIGNAL";
    copy.append(title, meta, tags, description, why);
    card.append(cover, copy);
    els.selectedCard.innerHTML = "";
    els.selectedCard.appendChild(card);
}

function renderRecommendations(items) {
    els.recCount.textContent = String(items.length);
    if (els.mobileRecCount) els.mobileRecCount.textContent = String(items.length);
    if (!items.length) {
        els.recList.innerHTML =
            '<div class="empty-panel">No recommendations for this item.</div>';
        return;
    }
    els.recList.innerHTML = "";
    items.forEach((item, index) => {
        const card = document.createElement("div");
        card.className = "rec-card";

        const cover = document.createElement("div");
        cover.className = "rec-cover";
        cover.style.background = item.color;
        cover.textContent = item.initial;

        const copy = document.createElement("div");
        copy.className = "rec-copy";
        const title = document.createElement("span");
        title.className = "rec-title";
        title.textContent = `${index + 1}. ${item.title}`;
        const meta = document.createElement("span");
        meta.className = "rec-meta";
        meta.textContent = item.meta;
        const tags = document.createElement("div");
        tags.className = "rec-tags";
        (item.tags || []).slice(0, 3).forEach((tag) => {
            const chip = document.createElement("span");
            chip.textContent = tag;
            tags.appendChild(chip);
        });
        copy.append(title, meta, tags);

        const score = document.createElement("div");
        score.className = "rec-score";
        const value = document.createElement("strong");
        value.textContent = `${item.match}%`;
        const bar = document.createElement("div");
        bar.className = "score-bar";
        const fill = document.createElement("span");
        fill.style.width = `${Math.max(4, item.match)}%`;
        bar.appendChild(fill);
        const reason = document.createElement("span");
        reason.className = `rec-reason ${reasonClass(item.reason)}`;
        reason.textContent = item.reason;
        score.append(value, bar, reason);

        card.append(cover, copy, score);
        els.recList.appendChild(card);
    });
}

function reasonClass(reason) {
    if (reason === "readers also liked") return "collab";
    if (reason.startsWith("popular")) return "popular";
    return "";
}

function escapeHtml(value) {
    return String(value)
        .replaceAll("&", "&amp;")
        .replaceAll("<", "&lt;")
        .replaceAll(">", "&gt;")
        .replaceAll('"', "&quot;");
}

function showToast(message) {
    els.toast.textContent = message;
    els.toast.classList.add("show");
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => {
        els.toast.classList.remove("show");
    }, 3800);
}
