import {
  api,
  escapeHtml,
  initChrome,
  setButtonBusy,
  toast,
} from "./api.js";

const $ = (selector) => document.querySelector(selector);

const FIELDS = [
  ["max-depth", "max_depth"],
  ["max-pages", "max_pages"],
  ["concurrency", "concurrency"],
  ["batch-size", "batch_size"],
  ["page-content-cap", "page_content_cap_chars"],
];

const RANGES = {
  max_depth: [0, 8, "Maximum crawl depth"],
  max_pages: [1, 5000, "Maximum pages"],
  concurrency: [1, 24, "Browser concurrency"],
  batch_size: [1, 200, "Batch size"],
  page_content_cap_chars: [0, 500000, "Per-page content cap"],
};

const BOOLEAN_FIELDS = [
  ["dynamic-content", "dynamic_content"],
  ["discover-sitemaps", "discover_sitemaps"],
  ["scan-full-page", "scan_full_page"],
];

let defaults = null;

function showError(message = "") {
  const node = $("#settings-error");
  if (!node) return;
  node.textContent = message;
  node.classList.toggle("hidden", !message);
}

function populate(options) {
  defaults = { ...options };
  for (const [id, key] of FIELDS) {
    const input = document.getElementById(id);
    if (input) input.value = options[key];
  }
  for (const [id, key] of BOOLEAN_FIELDS) {
    const input = document.getElementById(id);
    if (input) input.checked = Boolean(options[key]);
  }
}

function readOptions() {
  const options = {};
  for (const [id, key] of FIELDS) {
    const input = document.getElementById(id);
    const value = Number(input?.value);
    const [min, max, label] = RANGES[key];
    if (!Number.isInteger(value) || value < min || value > max) {
      throw new Error(`${label} must be an integer from ${min} to ${max}.`);
    }
    options[key] = value;
  }
  for (const [id, key] of BOOLEAN_FIELDS) {
    options[key] = Boolean(document.getElementById(id)?.checked);
  }
  return options;
}

function renderReadiness(report, error = null) {
  const summary = $("#readiness-summary");
  const list = $("#readiness-components");
  if (error) {
    if (summary) {
      summary.textContent = `The readiness endpoint could not be reached: ${error.message || "API unavailable"}`;
    }
    if (list) list.innerHTML = "";
    return;
  }
  const ready = Boolean(report?.ready);
  if (summary) {
    summary.className = `border-b border-ink/15 px-5 py-4 text-sm leading-relaxed ${
      ready ? "bg-acid/20 text-ink/70" : "bg-rust/10 text-ink/70"
    }`;
    summary.textContent = ready
      ? `All critical components are ready${report.checked_at ? ` · checked ${new Date(report.checked_at).toLocaleTimeString()}` : ""}.`
      : "Crawl start is blocked until every critical component is ready.";
  }
  if (list) {
    const components = report?.components || [];
    list.innerHTML = components.length
      ? components
          .map(
            (component) => `<li class="flex items-start justify-between gap-4 p-4">
              <div class="flex min-w-0 gap-3">
                <span class="status-dot mt-1 ${component.ready ? "is-ready" : ""}" aria-hidden="true"></span>
                <div class="min-w-0">
                  <p class="font-mono text-[10px] font-semibold uppercase tracking-wider">${escapeHtml(component.name)}</p>
                  <p class="mt-1 break-words text-[11px] leading-relaxed text-ink/50">${escapeHtml(component.detail)}</p>
                </div>
              </div>
              <span class="shrink-0 font-mono text-[8px] uppercase tracking-widest2 ${component.ready ? "text-moss" : "text-rust"}">${component.ready ? "ready" : "blocked"}</span>
            </li>`,
          )
          .join("")
      : `<li class="p-4 text-sm text-ink/45">No readiness components were returned.</li>`;
  }
}

async function loadSettings() {
  const state = $("#settings-save-state");
  try {
    const result = await api("/settings");
    populate(result.defaults);
    if (state) {
      state.textContent = result.saved
        ? "Saved defaults active"
        : "Using environment defaults";
    }
    $("#robots-policy").textContent = result.respect_robots ? "Enforced" : "Ignored";
    // The public settings contract currently exposes robots but not sitemap config.
    $("#sitemap-policy").textContent = "Configured by environment";
  } catch (error) {
    if (state) state.textContent = "Settings API unavailable";
    showError(error.message || "Could not load settings.");
    toast(error.message || "Could not load settings", "error");
  }
}

async function loadReadiness() {
  try {
    const report = await api("/health/ready");
    renderReadiness(report);
  } catch (error) {
    renderReadiness(null, error);
  }
}

initChrome();
loadSettings();
loadReadiness();

$("#refresh-readiness")?.addEventListener("click", loadReadiness);

$("#settings-form")?.addEventListener("submit", async (event) => {
  event.preventDefault();
  showError("");
  const button = $("#save-settings");
  try {
    const options = readOptions();
    setButtonBusy(button, true, "Saving…");
    const result = await api("/settings", { method: "POST", body: options });
    populate(result.defaults);
    const state = $("#settings-save-state");
    if (state) state.textContent = "Defaults saved";
    toast("Crawl defaults saved", "success");
  } catch (error) {
    showError(error.message || "Could not save settings.");
    toast(error.message || "Could not save settings", "error");
  } finally {
    setButtonBusy(button, false);
  }
});
