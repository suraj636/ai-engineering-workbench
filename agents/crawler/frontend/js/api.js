const API_ROOT = "/api";

export class ApiError extends Error {
  constructor(message, status, payload) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.payload = payload;
  }
}

function detailMessage(detail) {
  if (!detail) return "";
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail)) {
    return detail
      .map((item) => {
        const where = Array.isArray(item.loc) ? item.loc.slice(1).join(".") : "";
        return where ? `${where}: ${item.msg}` : item.msg || String(item);
      })
      .join("; ");
  }
  return JSON.stringify(detail);
}

export async function api(path, { method = "GET", body, timeout = 45000 } = {}) {
  const url = path.startsWith("/api")
    ? path
    : `${API_ROOT}/${String(path).replace(/^\/+/, "")}`;
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeout);
  try {
    const response = await fetch(url, {
      method,
      headers: body === undefined ? undefined : { "Content-Type": "application/json" },
      body: body === undefined ? undefined : JSON.stringify(body),
      signal: controller.signal,
    });
    const text = await response.text();
    let payload = null;
    if (text) {
      try {
        payload = JSON.parse(text);
      } catch {
        payload = text;
      }
    }
    if (!response.ok) {
      const message =
        detailMessage(payload?.detail) ||
        `Request failed with status ${response.status}`;
      throw new ApiError(message, response.status, payload);
    }
    return payload;
  } catch (error) {
    if (error.name === "AbortError") {
      throw new ApiError("The request timed out. Is the server responsive?", 0, null);
    }
    throw error;
  } finally {
    clearTimeout(timer);
  }
}

export const TERMINAL_STATUSES = new Set(["completed", "needs_review", "failed"]);

export function qs(name) {
  return new URLSearchParams(window.location.search).get(name);
}

export function requireJobId() {
  const jobId = qs("job");
  if (!jobId) {
    window.location.replace("history.html");
    throw new Error("Missing job id");
  }
  return jobId;
}

export function escapeHtml(value) {
  return String(value ?? "").replace(/[&<>"']/g, (char) => {
    return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[char];
  });
}

export function formatNumber(value) {
  const number = Number(value);
  if (!Number.isFinite(number)) return "0";
  return new Intl.NumberFormat().format(number);
}

export function formatDate(value) {
  if (!value) return "—";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "—";
  return date.toLocaleString(undefined, {
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
}

export function timeAgo(value) {
  if (!value) return "—";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "—";
  const seconds = Math.max(0, (Date.now() - date.getTime()) / 1000);
  if (seconds < 45) return "just now";
  if (seconds < 3600) return `${Math.floor(seconds / 60)}m ago`;
  if (seconds < 86400) return `${Math.floor(seconds / 3600)}h ago`;
  return `${Math.floor(seconds / 86400)}d ago`;
}

export function formatDuration(start, end) {
  if (!start) return "—";
  const from = new Date(start).getTime();
  const to = end ? new Date(end).getTime() : Date.now();
  if (Number.isNaN(from) || Number.isNaN(to)) return "—";
  const seconds = Math.max(0, Math.round((to - from) / 1000));
  if (seconds < 60) return `${seconds}s`;
  const minutes = Math.floor(seconds / 60);
  const rest = seconds % 60;
  return `${minutes}m ${String(rest).padStart(2, "0")}s`;
}

export function hostOf(url) {
  try {
    return new URL(url).host.replace(/^www\./, "");
  } catch {
    return url;
  }
}

export function truncateMiddle(value, max = 62) {
  const text = String(value || "");
  if (text.length <= max) return text;
  const head = Math.ceil((max - 1) / 2);
  const tail = Math.floor((max - 1) / 2);
  return `${text.slice(0, head)}…${text.slice(-tail)}`;
}

const STATUS_LABELS = {
  queued: "Queued",
  running: "Running",
  completed: "Completed",
  needs_review: "Needs review",
  failed: "Failed",
};

const STATUS_CLASSES = {
  queued: "badge-queued",
  running: "badge-running",
  completed: "badge-completed",
  needs_review: "badge-needs-review",
  failed: "badge-failed",
};

export function statusLabel(status) {
  return STATUS_LABELS[status] || status || "Unknown";
}

export function statusBadge(status) {
  return `<span class="badge ${STATUS_CLASSES[status] || "badge-muted"}">${escapeHtml(statusLabel(status))}</span>`;
}

const STAGE_LABELS = {
  queued: "Queued",
  fetch_homepage: "Fetch homepage",
  discover_urls: "Discover URLs",
  crawl_pages: "Recursive crawl",
  aggregate_content: "Aggregate content",
  calculate_tokens: "Content volume",
  synthesize_content: "Content synthesis",
  save_knowledgebase: "Save knowledgebase",
  completed: "Completed",
  needs_review: "Needs review",
  failed: "Failed",
};

export function stageLabel(stage) {
  return STAGE_LABELS[stage] || stage || "Unknown";
}

export function routeLabel(route) {
  if (route === "nlp") return "Direct NLP";
  if (route === "single_pass") return "Single pass";
  if (route === "chunked") return "Chunked";
  return "Pending";
}

export function initNav() {
  const file = window.location.pathname.split("/").pop() || "index.html";
  const active =
    {
      "index.html": "dashboard",
      "new-crawl.html": "new-crawl",
      "progress.html": "new-crawl",
      "knowledgebase.html": "history",
      "history.html": "history",
      "settings.html": "settings",
    }[file] || "dashboard";
  document.querySelectorAll("[data-nav]").forEach((link) => {
    if (link.dataset.nav === active) {
      link.setAttribute("aria-current", "page");
    } else {
      link.removeAttribute("aria-current");
    }
  });
  document.querySelectorAll("[data-year]").forEach((node) => {
    node.textContent = String(new Date().getFullYear());
  });
}

export function updateReadiness(report, error = null) {
  const pills = document.querySelectorAll("[data-readiness-pill]");
  const ready = Boolean(report?.ready);
  const text = error ? "Backend offline" : ready ? "System ready" : "Not ready";
  const detail = error
    ? error.message
    : (report?.components || [])
        .map((component) => `${component.name}: ${component.ready ? "ready" : "failed"} — ${component.detail}`)
        .join("\n");
  pills.forEach((pill) => {
    pill.classList.toggle("is-ready", ready);
    pill.setAttribute("title", detail || text);
    const dot = pill.querySelector("[data-readiness-dot]");
    if (dot) dot.classList.toggle("is-ready", ready);
    const label = pill.querySelector("[data-readiness-text]");
    if (label) label.textContent = text;
  });
}

export async function refreshReadiness() {
  try {
    const report = await api("/health/ready");
    updateReadiness(report);
    return report;
  } catch (error) {
    updateReadiness(null, error);
    return null;
  }
}

export async function initChrome() {
  initNav();
  ensureToastHost();
  refreshReadiness();
}

export function ensureToastHost() {
  let host = document.querySelector(".toast-host");
  if (!host) {
    host = document.createElement("div");
    host.className = "toast-host";
    host.setAttribute("aria-live", "polite");
    document.body.appendChild(host);
  }
  return host;
}

export function toast(message, kind = "info", timeout = 4200) {
  const host = ensureToastHost();
  const node = document.createElement("div");
  node.className = `toast${kind === "error" ? " is-error" : kind === "success" ? " is-success" : ""}`;
  node.setAttribute("role", kind === "error" ? "alert" : "status");
  node.textContent = message;
  host.appendChild(node);
  window.setTimeout(() => node.remove(), timeout);
}

export function setButtonBusy(button, busy, label = "Working…") {
  if (!button) return;
  if (busy) {
    if (!button.dataset.idleLabel) button.dataset.idleLabel = button.innerHTML;
    button.disabled = true;
    button.innerHTML = `<span class="spinner" aria-hidden="true"></span><span>${escapeHtml(label)}</span>`;
  } else {
    button.disabled = false;
    if (button.dataset.idleLabel) button.innerHTML = button.dataset.idleLabel;
  }
}

export function pollJob(jobId, onUpdate, { interval = 2500 } = {}) {
  let stopped = false;
  let timer = null;
  let failures = 0;

  async function tick() {
    if (stopped) return;
    try {
      const job = await api(`/crawl/${encodeURIComponent(jobId)}/status`);
      failures = 0;
      onUpdate(job, null);
      if (TERMINAL_STATUSES.has(job.status)) {
        stop();
        return;
      }
    } catch (error) {
      failures += 1;
      onUpdate(null, error);
      if (failures >= 4 || error.status === 404) {
        stop();
        return;
      }
    }
    if (!stopped) timer = window.setTimeout(tick, interval);
  }

  function stop() {
    stopped = true;
    if (timer) window.clearTimeout(timer);
  }

  tick();
  return stop;
}

export async function copyText(text, successMessage = "Copied to clipboard") {
  try {
    await navigator.clipboard.writeText(text);
    toast(successMessage, "success");
  } catch {
    const area = document.createElement("textarea");
    area.value = text;
    area.style.position = "fixed";
    area.style.opacity = "0";
    document.body.appendChild(area);
    area.select();
    document.execCommand("copy");
    area.remove();
    toast(successMessage, "success");
  }
}

export function issueList(items, emptyText) {
  if (!items || !items.length) {
    return `<p class="text-sm text-ink/45">${escapeHtml(emptyText)}</p>`;
  }
  return `<ul class="space-y-2">${items
    .map(
      (item) => `<li class="flex gap-2 text-sm leading-relaxed text-ink/75">
        <span class="mt-2 h-1.5 w-1.5 shrink-0 bg-rust"></span>
        <span>${escapeHtml(item)}</span>
      </li>`,
    )
    .join("")}</ul>`;
}

export function emptyState(title, body, actionHtml = "") {
  return `<div class="empty-state">
    <p class="font-mono text-[10px] uppercase tracking-widest2 text-ink/50">Nothing here yet</p>
    <h3 class="font-display text-2xl tracking-tight">${escapeHtml(title)}</h3>
    <p class="max-w-xl text-sm leading-relaxed text-ink/60">${escapeHtml(body)}</p>
    ${actionHtml}
  </div>`;
}
