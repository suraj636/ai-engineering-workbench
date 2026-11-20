import {
  api,
  emptyState,
  escapeHtml,
  formatDate,
  formatNumber,
  hostOf,
  initChrome,
  routeLabel,
  statusBadge,
  timeAgo,
  truncateMiddle,
} from "./api.js";

const $ = (selector) => document.querySelector(selector);
const PAGE_SIZE = 12;
let allJobs = [];
let page = 0;

function targetFor(job) {
  const query = `?job=${encodeURIComponent(job.job_id)}`;
  if (job.knowledgebase_filename) return `knowledgebase.html${query}`;
  return `progress.html${query}`;
}

function filteredJobs() {
  const query = ($("#history-search")?.value || "").trim().toLowerCase();
  const status = $("#history-status")?.value || "";
  return allJobs.filter((job) => {
    if (status && job.status !== status) return false;
    if (!query) return true;
    return `${job.homepage_url} ${job.job_id}`.toLowerCase().includes(query);
  });
}

function actionLinks(job) {
  const query = `?job=${encodeURIComponent(job.job_id)}`;
  const actions = [
    `<a class="underline decoration-acid decoration-2 underline-offset-4 hover:bg-acid/40" href="progress.html${query}">Progress</a>`,
  ];
  if (job.knowledgebase_filename) {
    actions.push(`<a class="font-semibold underline decoration-acid decoration-2 underline-offset-4 hover:bg-acid/40" href="knowledgebase.html${query}">Knowledgebase</a>`);
    actions.push(`<a class="underline decoration-ink/20 underline-offset-4 hover:text-ink" href="/api/crawl/${encodeURIComponent(job.job_id)}/download">Download</a>`);
  }
  return actions.join(`<span class="mx-2 text-ink/20">/</span>`);
}

function render() {
  const container = $("#history-table");
  if (!container) return;
  const filtered = filteredJobs();
  const pageCount = Math.max(1, Math.ceil(filtered.length / PAGE_SIZE));
  page = Math.min(page, pageCount - 1);
  const start = page * PAGE_SIZE;
  const visible = filtered.slice(start, start + PAGE_SIZE);

  const count = $("#history-count");
  if (count) {
    count.textContent = `${formatNumber(filtered.length)} shown / ${formatNumber(allJobs.length)} total`;
  }
  const pageLabel = $("#page-label");
  if (pageLabel) {
    pageLabel.textContent = filtered.length
      ? `Showing ${formatNumber(start + 1)}–${formatNumber(Math.min(start + PAGE_SIZE, filtered.length))} of ${formatNumber(filtered.length)}`
      : "No matching jobs";
  }
  const previous = $("#previous-page");
  const next = $("#next-page");
  if (previous) previous.disabled = page <= 0;
  if (next) next.disabled = page >= pageCount - 1;

  if (!visible.length) {
    const noJobs = allJobs.length === 0;
    container.innerHTML = `<div class="p-5">${emptyState(
      noJobs ? "No crawls yet" : "No jobs match these filters",
      noJobs
        ? "Start with a homepage URL. The history keeps crawl progress and one final knowledgebase for each job."
        : "Try a different URL or status filter.",
      noJobs
        ? `<a class="btn-primary btn-sm mt-2" href="new-crawl.html">Start a crawl</a>`
        : `<button id="clear-filters" class="btn-ghost btn-sm mt-2" type="button">Clear filters</button>`,
    )}</div>`;
    $("#clear-filters")?.addEventListener("click", () => {
      $("#history-search").value = "";
      $("#history-status").value = "";
      page = 0;
      render();
    });
    return;
  }

  container.innerHTML = `<div class="overflow-x-auto">
    <table class="table-base min-w-[760px]">
      <thead>
        <tr>
          <th>Homepage</th>
          <th>Status</th>
          <th>Route</th>
          <th>Pages</th>
          <th>Created</th>
          <th class="text-right">Open</th>
        </tr>
      </thead>
      <tbody>
        ${visible
          .map((job) => {
            return `<tr>
              <td class="max-w-[17rem]">
                <a class="block truncate font-mono text-[11px] font-semibold text-ink hover:underline" href="${targetFor(job)}">${escapeHtml(hostOf(job.homepage_url))}</a>
                <span class="mt-1 block truncate font-mono text-[8px] text-ink/35" title="${escapeHtml(job.homepage_url)}">${escapeHtml(truncateMiddle(job.homepage_url, 54))}</span>
                <span class="mt-1 block font-mono text-[8px] text-ink/25" title="${escapeHtml(job.job_id)}">${escapeHtml(job.job_id.slice(0, 12))}</span>
              </td>
              <td>${statusBadge(job.status)}</td>
              <td class="font-mono text-[9px] uppercase tracking-wider text-ink/50">${escapeHtml(routeLabel(job.route))}</td>
              <td class="font-mono text-[10px] text-ink/55">${formatNumber(job.progress?.crawled || 0)} / ${formatNumber(job.progress?.discovered || 0)}</td>
              <td class="whitespace-nowrap font-mono text-[9px] text-ink/50" title="${escapeHtml(formatDate(job.created_at))}">${escapeHtml(timeAgo(job.created_at))}</td>
              <td class="text-right whitespace-nowrap font-mono text-[9px] text-ink/55">${actionLinks(job)}</td>
            </tr>`;
          })
          .join("")}
      </tbody>
    </table>
  </div>`;
}

async function loadHistory() {
  const container = $("#history-table");
  if (container) {
    container.innerHTML = `<div class="space-y-3 p-5" aria-hidden="true"><div class="skeleton h-12 w-full"></div><div class="skeleton h-12 w-full"></div><div class="skeleton h-12 w-full"></div></div>`;
  }
  try {
    const result = await api("/crawl/history?limit=500");
    allJobs = result.jobs || [];
    page = 0;
    render();
  } catch (error) {
    if (container) {
      container.innerHTML = `<div class="p-5">${emptyState(
        "History could not be loaded",
        error.message || "Check that the server is running, then try again.",
        `<button id="retry-history" class="btn-ghost btn-sm mt-2" type="button">Retry</button>`,
      )}</div>`;
      $("#retry-history")?.addEventListener("click", loadHistory);
    }
    const count = $("#history-count");
    if (count) count.textContent = "API unavailable";
  }
}

initChrome();
loadHistory();

$("#history-search")?.addEventListener("input", () => {
  page = 0;
  render();
});
$("#history-status")?.addEventListener("change", () => {
  page = 0;
  render();
});
$("#refresh-history")?.addEventListener("click", loadHistory);
$("#previous-page")?.addEventListener("click", () => {
  page = Math.max(0, page - 1);
  render();
});
$("#next-page")?.addEventListener("click", () => {
  page += 1;
  render();
});
