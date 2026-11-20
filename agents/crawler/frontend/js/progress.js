import {
  api,
  escapeHtml,
  formatDuration,
  formatNumber,
  hostOf,
  initChrome,
  pollJob,
  requireJobId,
  routeLabel,
  statusBadge,
  stageLabel,
  timeAgo,
  toast,
  truncateMiddle,
} from "./api.js";
import { renderSiteMap } from "./site-map.js";
import { documentStats, hydrateArticle } from "./markdown.js";

const $ = (selector) => document.querySelector(selector);
const jobId = requireJobId();

const STAGES = [
  {
    key: "fetch_homepage",
    title: "Fetch homepage",
    detail: "Render the entry page through Crawl4AI and extract its content and internal links.",
  },
  {
    key: "discover_urls",
    title: "Discover URLs",
    detail: "Register same-site links and optional sitemap URLs. Normalize, deduplicate, and enforce depth/page limits.",
  },
  {
    key: "crawl_pages",
    title: "Recursive crawl",
    detail: "Runs several Chromium pages at once in URL batches, with per-host pacing, retries, and the configured page cap.",
  },
  {
    key: "aggregate_content",
    title: "Aggregate content",
    detail: "Clean each page, remove only safe repeated boilerplate, and preserve page boundaries and source URLs.",
  },
  {
    key: "synthesize_content",
    title: "Synthesize knowledgebase",
    detail: "Deterministic NLP: filter junk, drop duplicate sentences across pages, normalize headings, and assemble one attributed Markdown document. No model calls.",
  },
  {
    key: "save_knowledgebase",
    title: "Save knowledgebase",
    detail: "Write exactly one Markdown file after extraction and synthesis.",
  },
];

const STAGE_INDEX = {
  queued: 0,
  fetch_homepage: 0,
  discover_urls: 1,
  crawl_pages: 2,
  aggregate_content: 3,
  calculate_tokens: 3,
  generate_single_pass: 4,
  semantic_chunking: 4,
  summarize_chunks: 4,
  evaluate_chunks: 4,
  revise_chunks: 4,
  merge_summaries: 4,
  evaluate_final_document: 4,
  revise_final_document: 4,
  synthesize_content: 4,
  save_knowledgebase: 5,
};

const TERMINAL = new Set(["completed", "needs_review", "failed"]);
let latestJob = null;

function setText(selector, value) {
  const node = $(selector);
  if (node) node.textContent = value;
}

function setStat(name, value) {
  const node = document.querySelector(`[data-stat="${name}"]`);
  if (node) node.textContent = value;
}

function stageState(job) {
  if (job.status === "completed" || job.status === "needs_review") {
    return { current: STAGES.length, failed: false };
  }
  if (job.status === "failed") {
    const history = (job.stage_history || []).filter((event) => event.stage !== "failed");
    let index = 0;
    for (let i = history.length - 1; i >= 0; i -= 1) {
      const candidate = STAGE_INDEX[history[i].stage];
      if (candidate !== undefined) {
        index = candidate;
        break;
      }
    }
    return { current: index, failed: true };
  }
  return { current: STAGE_INDEX[job.stage] ?? 0, failed: false };
}

function renderTimeline(job) {
  const container = $("#stage-timeline");
  if (!container) return;
  const { current, failed } = stageState(job);
  const terminal = TERMINAL.has(job.status);

  container.innerHTML = STAGES.map((stage, index) => {
    let state = "pending";
    if (failed) {
      if (index < current) state = "done";
      else if (index === current) state = "failed";
    } else if (terminal || index < current) {
      state = "done";
    } else if (index === current) {
      state = "current";
    }

    const title = stage.title;
    const detail = stage.detail;

    let dot = String(index + 1).padStart(2, "0");
    if (state === "done") dot = "✓";
    if (state === "failed") dot = "!";
    return `<div class="stage-row is-${state}">
      <span class="stage-dot" aria-hidden="true">${dot}</span>
      <div class="min-w-0 pt-0.5">
        <div class="flex flex-wrap items-baseline gap-x-3 gap-y-1">
          <h3 class="stage-title">${escapeHtml(title)}</h3>
          ${state === "current" ? '<span class="font-mono text-[8px] uppercase tracking-wider text-ink/40">in progress</span>' : ""}
          ${state === "failed" ? '<span class="font-mono text-[8px] uppercase tracking-wider text-rust">failed here</span>' : ""}
        </div>
        <p class="mt-1 text-[11px] leading-relaxed text-ink/45">${escapeHtml(detail)}</p>
      </div>
    </div>`;
  }).join("");
}

function renderStats(job) {
  const progress = job.progress || {};
  setStat("discovered", formatNumber(progress.discovered));
  setStat("crawled", formatNumber(progress.crawled));
  setStat("failed", formatNumber(progress.failed));
  setStat("pending", formatNumber(progress.pending));
  setStat("characters", formatNumber(progress.extracted_characters));
  setStat("tokens", formatNumber(progress.estimated_tokens));
  setStat("depth", formatNumber(job.options?.max_depth));
  setStat("page-limit", formatNumber(job.options?.max_pages || 0));

  const routeBadge = $("#route-badge");
  if (routeBadge) {
    routeBadge.textContent = `${routeLabel(job.route).toLowerCase()} synthesis`;
    routeBadge.className = `badge ${
      job.route === "nlp"
        ? "border-ink bg-acid/60 text-ink"
        : "badge-muted"
    }`;
  }
  setText("#route-label", routeLabel(job.route));
  setText("#elapsed", formatDuration(job.started_at || job.created_at, job.finished_at));
}

let lastTreeSignature = "";
let resultLoaded = false;

function renderTree(job) {
  const container = $("#job-tree");
  if (!container) return;
  const graph = (job.graph || []).filter(
    (node) => node.kind === "section" || node.status !== "pending",
  );
  const pageNodes = graph.filter((node) => node.kind !== "section");
  const count = $("#tree-count");
  if (count) {
    const sections = graph.filter((node) => node.kind === "section").length;
    count.textContent = sections
      ? `${formatNumber(pageNodes.length)} pages · ${sections} sections`
      : `${formatNumber(pageNodes.length)} page${pageNodes.length === 1 ? "" : "s"}`;
  }
  if (!graph.length) return;
  const signature = [
    graph.length,
    pageNodes.filter((node) => node.status === "crawled").length,
    pageNodes.filter((node) => node.status === "failed").length,
    graph
      .filter((node) => node.kind === "section")
      .map((node) => `${node.id}:${node.pages_crawled || 0}`)
      .join(","),
  ].join(":");
  if (signature === lastTreeSignature) return;
  lastTreeSignature = signature;
  const nodes = graph.map((node) => ({
    id: node.id,
    url: node.url,
    title: node.title || "",
    label: node.label || "",
    kind: node.kind || "page",
    order: Number.isFinite(node.order) ? node.order : 10_000,
    depth: node.depth || 0,
    sampled: node.status === "crawled",
    failed: node.status === "failed",
    characters: node.characters || 0,
    estimated_tokens: node.estimated_tokens || 0,
    pages_total: node.pages_total || 0,
    pages_crawled: node.pages_crawled || 0,
    out_links: 0,
  }));
  const known = new Set(nodes.map((node) => node.id));
  const edges = graph
    .filter((node) => node.parent && known.has(node.parent))
    .map((node) => ({ source: node.parent, target: node.id }));
  renderSiteMap(container, {
    nodes,
    edges,
    nodes_truncated: Math.max(0, (job.progress?.discovered || 0) - pageNodes.length),
  });
}

async function loadResult(job) {
  if (resultLoaded || !job.knowledgebase_filename) return;
  resultLoaded = true;
  const card = $("#result-card");
  if (!card) return;
  try {
    const payload = await api(`/crawl/${encodeURIComponent(job.job_id)}/knowledgebase`);
    const article = $("#result-article");
    const markdown = payload.markdown || "";
    if (article) hydrateArticle(article, markdown);
    const stats = documentStats(markdown);
    setText("#result-meta", `${formatNumber(stats.words)} words · ${stats.minutes} min read`);
    const download = $("#result-download");
    if (download) {
      download.href = `/api/crawl/${encodeURIComponent(job.job_id)}/download`;
    }
    card.classList.remove("hidden");
  } catch (error) {
    resultLoaded = false;
    toast(error.message || "Could not load the final knowledgebase", "error");
  }
}

function renderPages(job) {
  const pages = job.pages || [];
  const body = $("#pages-body");
  const sections = new Map(
    (job.graph || [])
      .filter((node) => node.kind === "section")
      .map((node) => [node.id, node.title || node.label || "Section"]),
  );
  const sectionByUrl = new Map();
  for (const node of job.graph || []) {
    if (node.kind === "page" && node.parent && sections.has(node.parent)) {
      sectionByUrl.set(node.url, sections.get(node.parent));
    }
  }
  setText("#pages-count", `${pages.length} page${pages.length === 1 ? "" : "s"}`);
  if (!body) return;
  if (!pages.length) {
    const message = job.status === "failed" ? "No pages were extracted." : "Waiting for the first page…";
    body.innerHTML = `<tr><td colspan="5" class="py-8 text-center text-sm text-ink/40">${message}</td></tr>`;
    return;
  }
  body.innerHTML = pages
    .map((page) => {
      const stateLabel = page.status === "crawled" ? "ok" : page.status;
      const dotClass = page.status === "crawled" ? "is-ready" : "";
      const section = sectionByUrl.get(page.url) || "—";
      return `<tr>
        <td class="max-w-[18rem] sm:max-w-[26rem]">
          <a class="block min-w-0 hover:underline" href="${escapeHtml(page.final_url || page.url)}" target="_blank" rel="noopener noreferrer">
            <span class="block truncate text-[12px] font-medium text-ink">${escapeHtml(page.title || hostOf(page.url))}</span>
            <span class="mt-0.5 block truncate font-mono text-[9px] text-ink/35">${escapeHtml(truncateMiddle(page.url, 68))}</span>
          </a>
        </td>
        <td class="hidden font-mono text-[10px] text-ink/50 sm:table-cell">${escapeHtml(section)}</td>
        <td class="hidden font-mono text-[10px] text-ink/50 md:table-cell">${page.depth}</td>
        <td class="hidden font-mono text-[10px] text-ink/50 lg:table-cell">${formatNumber(page.characters)}</td>
        <td class="text-right"><span class="inline-flex items-center gap-1.5 font-mono text-[9px] uppercase tracking-wider text-ink/50"><span class="status-dot ${dotClass}" aria-hidden="true"></span>${escapeHtml(stateLabel)}</span></td>
      </tr>`;
    })
    .join("");
}

function renderFailures(job) {
  const failures = job.failures || [];
  setText("#failure-count", String(failures.length));
  const container = $("#failure-list");
  if (!container) return;
  if (!failures.length) {
    container.innerHTML = `<p class="text-sm text-ink/45">No page-level failures reported.</p>`;
    return;
  }
  container.innerHTML = `<ul class="space-y-4">${failures
    .map(
      (failure) => `<li class="border-l-2 border-rust pl-3">
        <a class="block truncate font-mono text-[10px] text-ink/60 hover:text-ink" href="${escapeHtml(failure.url)}" target="_blank" rel="noopener noreferrer">${escapeHtml(truncateMiddle(failure.url, 58))}</a>
        <p class="mt-1 text-[11px] leading-relaxed text-ink/55">${escapeHtml(failure.error || "Unknown error")}</p>
        <p class="mt-1 font-mono text-[8px] uppercase tracking-wider text-ink/30">depth ${failure.depth}${failure.status_code ? ` · http ${failure.status_code}` : ""}</p>
      </li>`,
    )
    .join("")}</ul>`;
}

function renderNotes(job) {
  const notes = job.revision_notes || [];
  const container = $("#revision-list");
  if (!container) return;
  if (!notes.length) {
    container.innerHTML = `<p class="text-sm text-ink/45">No run notes.</p>`;
    return;
  }
  container.innerHTML = `<ul class="space-y-3">${notes
    .map(
      (note) => `<li class="flex gap-2 text-[11px] leading-relaxed text-ink/60">
        <span class="mt-1.5 h-1 w-1 shrink-0 bg-ink/30"></span><span>${escapeHtml(note)}</span>
      </li>`,
    )
    .join("")}</ul>`;
}

function renderStageLog(job) {
  const container = $("#stage-log");
  if (!container) return;
  const events = (job.stage_history || []).slice(-12);
  if (!events.length) {
    container.innerHTML = `<li class="text-ink/30">No staged events yet.</li>`;
    return;
  }
  container.innerHTML = events
    .map((event) => {
      const time = event.at
        ? new Date(event.at).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", second: "2-digit" })
        : "—";
      return `<li class="flex gap-3"><span class="shrink-0 text-ink/30">${escapeHtml(time)}</span><span class="min-w-0"><span class="text-ink/50">${escapeHtml(stageLabel(event.stage))}</span> — ${escapeHtml(event.message)}</span></li>`;
    })
    .join("");
}

function setLink(selector, href, enabled) {
  document.querySelectorAll(selector).forEach((link) => {
    if (href) link.href = href;
    link.classList.toggle("hidden", !enabled);
    link.classList.toggle("pointer-events-none", !enabled);
    link.classList.toggle("opacity-40", !enabled);
    if (enabled) link.removeAttribute("aria-disabled");
    else link.setAttribute("aria-disabled", "true");
  });
}

function renderTerminal(job) {
  const banner = $("#terminal-banner");
  const terminal = TERMINAL.has(job.status);
  if (!banner) return;
  if (!terminal) {
    banner.classList.add("hidden");
    banner.classList.remove("flex", "sm:flex");
    return;
  }
  banner.classList.remove("hidden");
  banner.classList.remove("flex");
  banner.classList.add("sm:flex");

  const title = $("#terminal-title");
  const text = $("#terminal-text");
  if (job.status === "completed") {
    if (title) title.textContent = "Knowledgebase saved";
    if (text) {
      text.textContent = "Extraction and deterministic NLP synthesis are complete. The final Markdown is rendered below and available to download.";
    }
  } else if (job.status === "needs_review") {
    if (title) title.textContent = "Saved with review flags";
    if (text) {
      text.textContent = "This older job has review flags. Check its saved evaluation before relying on the document.";
    }
  } else {
    if (title) title.textContent = "Crawl failed";
    if (text) text.textContent = job.error || job.message || "The job stopped before producing a knowledgebase.";
  }

  setLink(
    "[data-terminal-kb]",
    `knowledgebase.html?job=${encodeURIComponent(job.job_id)}`,
    Boolean(job.knowledgebase_filename),
  );
}

function render(job, error = null) {
  if (!job) {
    if (error && !latestJob) {
      const message = $("#job-message");
      if (message) message.textContent = error.message || "Could not reach the crawl status endpoint.";
      const spinner = $("#run-spinner");
      if (spinner) spinner.classList.add("hidden");
      toast(error.message || "Could not load job status", "error");
    }
    return;
  }
  latestJob = job;
  const terminal = TERMINAL.has(job.status);

  setText("#job-host", hostOf(job.homepage_url));
  document.title = `${hostOf(job.homepage_url)} — Live crawl — Sitewright`;
  setText("#job-id", job.job_id.slice(0, 12));
  const idNode = $("#job-id");
  if (idNode) idNode.title = job.job_id;
  const jobUrl = $("#job-url");
  if (jobUrl) {
    jobUrl.href = job.homepage_url;
    jobUrl.textContent = truncateMiddle(job.homepage_url, 72);
  }
  const statusSlot = $("#status-slot");
  if (statusSlot) statusSlot.innerHTML = statusBadge(job.status);

  const spinner = $("#run-spinner");
  if (spinner) spinner.classList.toggle("hidden", terminal);
  setText("#job-message", job.message || stageLabel(job.stage));

  const errorNode = $("#job-error");
  if (errorNode) {
    const errorText = job.error || "";
    errorNode.textContent = errorText;
    errorNode.classList.toggle("hidden", !errorText);
  }

  renderTimeline(job);
  renderStats(job);
  renderTree(job);
  renderPages(job);
  renderFailures(job);
  renderNotes(job);
  renderStageLog(job);
  renderTerminal(job);
  if (TERMINAL.has(job.status) && job.knowledgebase_filename) {
    loadResult(job);
  }

  setLink(
    "[data-kb-link]",
    `knowledgebase.html?job=${encodeURIComponent(job.job_id)}`,
    Boolean(job.knowledgebase_filename),
  );
}

function updateElapsed() {
  if (!latestJob) return;
  setText(
    "#elapsed",
    formatDuration(latestJob.started_at || latestJob.created_at, latestJob.finished_at),
  );
}

initChrome();
renderTimeline({ status: "queued", route: null, stage_history: [] });
const stop = pollJob(jobId, render, { interval: 2000 });
window.setInterval(updateElapsed, 1000);
window.addEventListener("pagehide", stop);
