import {
  api,
  copyText,
  escapeHtml,
  formatNumber,
  hostOf,
  initChrome,
  requireJobId,
  statusBadge,
  toast,
  truncateMiddle,
} from "./api.js";
import {
  buildToc,
  documentStats,
  extractUrls,
  hydrateArticle,
  initScrollSpy,
} from "./markdown.js";

const $ = (selector) => document.querySelector(selector);
const jobId = requireJobId();
let markdownText = "";
let destroyScrollSpy = null;

function setText(selector, value) {
  const node = $(selector);
  if (node) node.textContent = value;
}

function setEnabledLink(selector, href, enabled) {
  const link = $(selector);
  if (!link) return;
  link.href = href || "#";
  link.classList.toggle("pointer-events-none", !enabled);
  link.classList.toggle("opacity-40", !enabled);
  if (enabled) link.removeAttribute("aria-disabled");
  else link.setAttribute("aria-disabled", "true");
}

function renderSources(urls) {
  const list = $("#source-list");
  if (!list) return;
  setText("#source-count", String(urls.length));
  if (!urls.length) {
    list.innerHTML = `<p class="text-sm text-ink/45">No source URLs were found in the document.</p>`;
    return;
  }
  list.innerHTML = `<ol class="space-y-3">${urls
    .map((url, index) => {
      let host = url;
      let path = "";
      try {
        const parsed = new URL(url);
        host = parsed.host.replace(/^www\./, "");
        path = parsed.pathname === "/" ? "" : parsed.pathname;
      } catch {
        // Keep malformed-but-visible source strings as their own label.
      }
      return `<li class="flex gap-3">
        <span class="pt-0.5 font-mono text-[8px] text-ink/30">${String(index + 1).padStart(2, "0")}</span>
        <a class="min-w-0 text-[11px] leading-relaxed text-ink/65 hover:text-ink hover:underline" href="${escapeHtml(url)}" target="_blank" rel="noopener noreferrer">
          <span class="block truncate font-mono font-semibold">${escapeHtml(host)}</span>
          ${path ? `<span class="block truncate font-mono text-[9px] text-ink/35">${escapeHtml(path)}</span>` : ""}
        </a>
      </li>`;
    })
    .join("")}</ol>`;
}

function renderJob(job, payload) {
  const host = hostOf(job.homepage_url);
  setText("#kb-host", host);
  document.title = `${host} — Knowledgebase — Sitewright`;
  setText("#kb-job-id", job.job_id);
  setText("#kb-filename", payload.filename || job.knowledgebase_filename || "knowledgebase.md");

  const homepage = $("#kb-url");
  if (homepage) {
    homepage.href = job.homepage_url;
    homepage.textContent = truncateMiddle(job.homepage_url, 72);
  }
  const status = $("#kb-status-slot");
  if (status) status.innerHTML = statusBadge(job.status);

  setEnabledLink(
    "#download-button",
    `/api/crawl/${encodeURIComponent(jobId)}/download`,
    true,
  );
  setEnabledLink(
    "#progress-button",
    `progress.html?job=${encodeURIComponent(jobId)}`,
    true,
  );
  setEnabledLink(
    "#kb-verdict-link",
    `progress.html?job=${encodeURIComponent(jobId)}`,
    true,
  );

  const stats = documentStats(markdownText);
  setText("#meta-words", formatNumber(stats.words));
  setText("#meta-minutes", `${stats.minutes} min`);
  setText("#meta-coverage", formatNumber(extractUrls(markdownText).length));
  setText(
    "#meta-accuracy",
    formatNumber(document.querySelectorAll("#article h2, #article h3").length),
  );
  const verdictText = $("#kb-verdict-text");
  const verdictCard = $("#kb-verdict");
  if (verdictText) {
    if (job.status === "completed") {
      verdictText.textContent = "Extraction and deterministic synthesis are complete. Source links are listed below; review them before relying on this document.";
      verdictCard?.classList.add("border-moss", "bg-moss/10");
    } else if (job.status === "needs_review") {
      verdictText.textContent = "This older job finished before the current pipeline. Review the source links before relying on it.";
      verdictCard?.classList.add("border-rust", "bg-rust/10");
    } else {
      verdictText.textContent = "This document is available, but the job did not complete normally.";
    }
  }
}

function showEmpty(message, detail = "") {
  $("#kb-loading")?.classList.add("hidden");
  $("#kb-content")?.classList.add("hidden");
  const container = $("#kb-empty");
  if (!container) return;
  container.innerHTML = `<div class="empty-state">
    <p class="font-mono text-[10px] uppercase tracking-widest2 text-ink/50">Knowledgebase unavailable</p>
    <h2 class="font-display text-2xl tracking-tight">${escapeHtml(message)}</h2>
    <p class="max-w-xl text-sm leading-relaxed text-ink/60">${escapeHtml(detail)}</p>
    <div class="mt-2 flex flex-wrap gap-2">
      <a class="btn-primary btn-sm" href="history.html">Browse job history</a>
      <a class="btn-ghost btn-sm" href="progress.html?job=${encodeURIComponent(jobId)}">Open crawl timeline</a>
    </div>
  </div>`;
  container.classList.remove("hidden");
}

async function loadKnowledgebase() {
  try {
    const [job, payload] = await Promise.all([
      api(`/crawl/${encodeURIComponent(jobId)}/status`),
      api(`/crawl/${encodeURIComponent(jobId)}/knowledgebase`),
    ]);
    markdownText = payload.markdown || "";
    if (!markdownText.trim()) {
      showEmpty("The saved Markdown file is empty.", "The job record exists, but there is no readable document.");
      return;
    }

    const article = $("#article");
    const toc = $("#toc");
    const headings = hydrateArticle(article, markdownText);
    buildToc(headings, toc);
    if (destroyScrollSpy) destroyScrollSpy();
    destroyScrollSpy = initScrollSpy(headings, toc);

    const urls = extractUrls(markdownText);
    renderSources(urls);
    renderJob(job, payload);

    $("#kb-loading")?.classList.add("hidden");
    $("#kb-empty")?.classList.add("hidden");
    $("#kb-content")?.classList.remove("hidden");
  } catch (error) {
    if (error.status === 404) {
      window.location.replace("history.html");
      return;
    }
    showEmpty(
      error.status === 409 ? "This job has not saved a knowledgebase yet." : "Could not load the knowledgebase.",
      error.message || "The API may be offline, or the job may still be running.",
    );
    toast(error.message || "Could not load the knowledgebase", "error");
  }
}

initChrome();
loadKnowledgebase();

$("#copy-button")?.addEventListener("click", () => {
  if (markdownText) copyText(markdownText, "Markdown copied");
});

$("#print-button")?.addEventListener("click", () => window.print());

$("#back-to-top")?.addEventListener("click", () => {
  window.scrollTo({ top: 0, behavior: "smooth" });
});

const backToTop = $("#back-to-top");
if (backToTop) {
  window.addEventListener(
    "scroll",
    () => backToTop.classList.toggle("hidden", window.scrollY < 600),
    { passive: true },
  );
}
