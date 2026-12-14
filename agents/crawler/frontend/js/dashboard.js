import {
  api,
  emptyState,
  escapeHtml,
  formatNumber,
  hostOf,
  initChrome,
  routeLabel,
  statusBadge,
  timeAgo,
  toast,
  truncateMiddle,
} from "./api.js";

const $ = (selector) => document.querySelector(selector);

const COMPONENT_LABELS = {
  configuration: "Configuration",
  storage: "Storage",
  crawl4ai: "Crawl4AI",
  playwright: "Playwright",
  langgraph: "LangGraph",
};

function setMetric(name, value) {
  const node = document.querySelector(`[data-metric="${name}"]`);
  if (node) node.textContent = value;
}

async function loadReadiness() {
  try {
    const report = await api("/health/ready");
    const ready = Boolean(report.ready);
    const headline = $("#hero-readiness");
    const badge = $("#hero-readiness-badge");
    const list = $("#readiness-list");
    if (headline) headline.textContent = ready ? "Ready" : "Attention";
    if (badge) {
      badge.textContent = ready ? "ready" : "degraded";
      badge.className = `badge ${ready ? "border-acid bg-acid text-ink" : "border-rust bg-rust text-ink"}`;
    }
    if (list) {
      list.innerHTML = (report.components || [])
        .map((component) => {
          const label = COMPONENT_LABELS[component.name] || component.name;
          return `<li class="flex items-center justify-between gap-3 font-mono text-[9px] uppercase tracking-wider text-paper/55" title="${escapeHtml(component.detail)}">
            <span class="flex min-w-0 items-center gap-2"><span class="status-dot ${component.ready ? "is-ready" : ""}"></span><span class="truncate">${escapeHtml(label)}</span></span>
            <span class="${component.ready ? "text-acid" : "text-rust"}">${component.ready ? "ready" : "failed"}</span>
          </li>`;
        })
        .join("");
    }
  } catch (error) {
    if ($("#hero-readiness")) $("#hero-readiness").textContent = "Offline";
    if ($("#hero-readiness-badge")) {
      $("#hero-readiness-badge").textContent = "offline";
      $("#hero-readiness-badge").className = "badge border-rust bg-rust text-ink";
    }
    if ($("#readiness-list")) {
      $("#readiness-list").innerHTML = `<li class="font-mono text-[10px] leading-relaxed text-rust">${escapeHtml(error.message || "Could not reach the API.")}</li>`;
    }
  }
}

function jobTarget(job) {
  if (job.knowledgebase_filename) {
    return `knowledgebase.html?job=${encodeURIComponent(job.job_id)}`;
  }
  return `progress.html?job=${encodeURIComponent(job.job_id)}`;
}

function renderJobs(jobs) {
  const container = $("#recent-jobs");
  if (!container) return;
  if (!jobs.length) {
    container.innerHTML = `<div class="p-5">${emptyState(
      "No crawls yet",
      "Start with one homepage URL. The crawl extracts pages and synthesizes them into one Markdown knowledgebase.",
      `<a class="btn-primary btn-sm mt-2" href="new-crawl.html">Start the first crawl</a>`,
    )}</div>`;
    return;
  }

  container.innerHTML = `<div class="overflow-x-auto">
    <table class="table-base">
      <thead>
        <tr>
          <th>Site</th>
          <th>Status</th>
          <th class="hidden sm:table-cell">Route</th>
          <th class="hidden md:table-cell">Pages</th>
          <th class="text-right">Updated</th>
        </tr>
      </thead>
      <tbody>
        ${jobs
          .map((job) => {
            return `<tr class="group">
              <td>
                <a class="block min-w-0" href="${jobTarget(job)}">
                  <span class="block font-mono text-[12px] font-semibold text-ink group-hover:underline">${escapeHtml(hostOf(job.homepage_url))}</span>
                  <span class="mt-0.5 block max-w-[22rem] truncate text-[11px] text-ink/40">${escapeHtml(truncateMiddle(job.homepage_url, 52))}</span>
                </a>
              </td>
              <td>${statusBadge(job.status)}</td>
              <td class="hidden sm:table-cell"><span class="font-mono text-[10px] uppercase tracking-wider text-ink/50">${escapeHtml(routeLabel(job.route))}</span></td>
              <td class="hidden font-mono text-[11px] md:table-cell">${formatNumber(job.progress?.crawled || 0)}</td>
              <td class="text-right font-mono text-[10px] text-ink/45">${escapeHtml(timeAgo(job.updated_at))}</td>
            </tr>`;
          })
          .join("")}
      </tbody>
    </table>
  </div>`;
}

async function loadJobs() {
  try {
    const payload = await api("/crawl/history?limit=100");
    const jobs = payload.jobs || [];
    const completed = jobs.filter((job) => job.status === "completed").length;
    const failed = jobs.filter((job) => job.status === "failed").length;
    const pages = jobs.reduce((sum, job) => sum + (job.progress?.crawled || 0), 0);
    setMetric("total", formatNumber(payload.total ?? jobs.length));
    setMetric("completed", formatNumber(completed));
    setMetric("failed", formatNumber(failed));
    setMetric("pages", formatNumber(pages));
    renderJobs(jobs.slice(0, 6));
  } catch (error) {
    setMetric("total", "—");
    setMetric("completed", "—");
    setMetric("failed", "—");
    setMetric("pages", "—");
    const container = $("#recent-jobs");
    if (container) {
      container.innerHTML = `<div class="p-5">${emptyState(
        "Could not load recent jobs",
        error.message || "The API is not responding.",
        `<button class="btn-ghost btn-sm mt-2" onclick="window.location.reload()">Retry</button>`,
      )}</div>`;
    }
    toast(error.message || "Could not load recent jobs", "error");
  }
}

initChrome();
loadReadiness();
loadJobs();
