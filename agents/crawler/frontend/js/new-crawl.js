import {
  api,
  formatNumber,
  initChrome,
  setButtonBusy,
  toast,
} from "./api.js";

const $ = (selector) => document.querySelector(selector);

const FALLBACK_LEVELS = [
  {
    key: "minimal",
    label: "Complete navigation",
    description: "Every page linked from the site menu, with coverage of every section.",
    pages: 400,
    time_low_seconds: 274,
    time_high_seconds: 451,
    features: ["All top-level menu sections", "Up to 400 pages", "12 pages in parallel · 50-page batches"],
    options: { max_depth: 1, max_pages: 400, concurrency: 12, batch_size: 50 },
  },
  {
    key: "medium",
    label: "Deep crawl",
    description: "Three link levels with sitemap seeding.",
    pages: 900,
    time_low_seconds: 550,
    time_high_seconds: 905,
    features: ["All menu pages plus deeper links", "Up to 900 pages", "16 pages in parallel · 100-page batches"],
    options: { max_depth: 3, max_pages: 900, concurrency: 16, batch_size: 100, discover_sitemaps: true },
  },
  {
    key: "full",
    label: "Everything",
    description: "Everything reachable within the safety limit, full page content.",
    pages: 2000,
    time_low_seconds: 1894,
    time_high_seconds: 3119,
    features: [
      "Up to 5 link levels",
      "2000-page safety cap",
      "20 pages in parallel · 200-page batches",
      "Sitemap seeding",
      "Full-page scrolling",
      "Tab-panel capture",
    ],
    options: { max_depth: 5, max_pages: 2000, concurrency: 20, batch_size: 200, discover_sitemaps: true, scan_full_page: true, dynamic_content: true },
  },
];

let levels = [...FALLBACK_LEVELS];
let selectedLevel = "minimal";
let activeOptions = { ...FALLBACK_LEVELS[0].options };

function formatSeconds(seconds) {
  const value = Math.max(0, Math.round(Number(seconds) || 0));
  if (value < 90) return `${value}s`;
  return `${Math.round(value / 60)}m`;
}

function levelTimeLabel(level) {
  return `≈ ${formatSeconds(level.time_low_seconds)}–${formatSeconds(level.time_high_seconds)}`;
}

function levelById(key) {
  return levels.find((level) => level.key === key) || levels[0];
}

function selectLevel(key, { apply = true } = {}) {
  const level = levelById(key);
  selectedLevel = level.key;
  if (apply) activeOptions = { ...level.options };
  document.querySelectorAll("#level-tiers .est-tier").forEach((card) => {
    card.setAttribute("aria-pressed", String(card.dataset.tier === selectedLevel));
  });
  const summary = $("#selection-summary");
  if (summary) {
    const options = activeOptions;
    summary.textContent = `Selected: ${level.label} · up to ${formatNumber(options.max_pages)} pages · ${options.concurrency} parallel · batch ${formatNumber(options.batch_size)} · depth ${options.max_depth} · sitemaps ${options.discover_sitemaps ? "on" : "off"} · scroll ${options.scan_full_page ? "on" : "off"}`;
  }
}

function renderLevels() {
  const container = $("#level-tiers");
  if (!container) return;
  container.innerHTML = "";
  for (const level of levels) {
    const card = document.createElement("button");
    card.type = "button";
    card.className = "est-tier";
    card.dataset.tier = level.key;
    card.setAttribute("aria-pressed", "false");

    const top = document.createElement("div");
    top.className = "est-tier-top";
    const name = document.createElement("span");
    name.className = "est-tier-name";
    name.textContent = level.label;
    top.appendChild(name);
    if (level.key === "minimal") {
      const badge = document.createElement("span");
      badge.className = "est-tier-badge";
      badge.textContent = "Default";
      top.appendChild(badge);
    }

    const time = document.createElement("div");
    time.className = "est-tier-time";
    time.textContent = levelTimeLabel(level);
    const note = document.createElement("small");
    note.textContent = " upper bound";
    time.appendChild(note);

    const stats = document.createElement("div");
    stats.className = "est-tier-stats";
    stats.textContent = `up to ${formatNumber(level.pages)} pages · depth ${level.options.max_depth} · direct NLP synthesis`;

    const desc = document.createElement("p");
    desc.className = "est-tier-desc";
    desc.textContent = level.description;

    const features = document.createElement("ul");
    features.className = "est-tier-features";
    for (const feature of level.features || []) {
      const item = document.createElement("li");
      item.textContent = feature;
      features.appendChild(item);
    }

    card.append(top, time, stats, desc, features);
    card.addEventListener("click", () => selectLevel(level.key));
    container.appendChild(card);
  }
  selectLevel(selectedLevel, { apply: false });
}

async function loadLevels() {
  try {
    const payload = await api("/crawl/profiles");
    if (Array.isArray(payload?.profiles) && payload.profiles.length) {
      levels = payload.profiles;
    }
    const note = $("#level-note");
    if (note) note.textContent = "No preview needed — the map builds live during the crawl";
    const notes = $("#level-notes");
    if (notes) {
      notes.innerHTML = (payload?.notes || [])
        .map((text) => `<li>${text}</li>`)
        .join("");
    }
  } catch (error) {
    toast(error.message || "Could not load extraction levels", "error");
  }
  renderLevels();
}

function readUrl() {
  const input = document.getElementById("homepage-url");
  const raw = (input?.value || "").trim();
  if (!raw) throw new Error("Enter a homepage URL first.");
  if (/\s/.test(raw)) throw new Error("The URL cannot contain whitespace.");
  let url;
  try {
    url = new URL(raw);
  } catch {
    throw new Error("Enter a valid absolute URL, for example https://example.com.");
  }
  if (!["http:", "https:"].includes(url.protocol)) {
    throw new Error("Only http:// and https:// URLs are supported.");
  }
  return url.toString();
}

function showError(message = "") {
  const box = document.getElementById("form-error");
  if (!box) return;
  box.textContent = message;
  box.classList.toggle("hidden", !message);
}

function submitButtons() {
  return Array.from(document.querySelectorAll('#crawl-form button[type="submit"]'));
}

function setStartGate(enabled, hint) {
  const node = document.getElementById("start-hint");
  if (node) {
    node.textContent = hint;
    node.classList.toggle("text-rust", !enabled);
    node.classList.toggle("text-moss", enabled);
  }
  submitButtons().forEach((button) => {
    if (!enabled) button.setAttribute("disabled", "");
    else button.removeAttribute("disabled");
  });
}

async function loadDefaults() {
  const source = document.getElementById("defaults-source");
  try {
    const settings = await api("/settings");
    if (source) {
      source.textContent = settings.saved
        ? `Saved defaults · direct NLP synthesis`
        : `Server defaults · direct NLP synthesis`;
    }
  } catch {
    if (source) source.textContent = "Fallback defaults · server settings unavailable";
  }
}

function validateOptions(options) {
  const checks = [
    [options.max_depth, 0, 8, "Max depth"],
    [options.max_pages, 1, 5000, "Max pages"],
    [options.concurrency, 1, 24, "Concurrency"],
    [options.batch_size, 1, 200, "Batch size"],
  ];
  for (const [value, min, max, label] of checks) {
    if (!Number.isInteger(value) || value < min || value > max) {
      throw new Error(`${label} must be an integer between ${min} and ${max}.`);
    }
  }
}

document.addEventListener("DOMContentLoaded", () => {
  initChrome();
  loadDefaults();
  loadLevels();

  const urlInput = document.getElementById("homepage-url");
  const refreshGate = () => {
    const hasUrl = Boolean((urlInput?.value || "").trim());
    setStartGate(
      hasUrl,
      hasUrl ? "Ready — the site map and result will appear on the crawl page." : "Paste a URL to begin.",
    );
  };
  urlInput?.addEventListener("input", refreshGate);
  urlInput?.addEventListener("change", refreshGate);
  refreshGate();

  document.getElementById("crawl-form")?.addEventListener("submit", async (event) => {
    event.preventDefault();
    showError("");
    const buttons = submitButtons();
    try {
      const homepage = readUrl();
      validateOptions(activeOptions);
      buttons.forEach((button) => setButtonBusy(button, true, "Starting…"));
      const response = await api("/crawl/start", {
        method: "POST",
        body: { homepage_url: homepage, options: activeOptions },
      });
      toast("Crawl started. Opening the live run.", "success");
      window.location.assign(`progress.html?job=${encodeURIComponent(response.job_id)}`);
    } catch (error) {
      buttons.forEach((button) => setButtonBusy(button, false));
      const message = error.message || "Could not start the crawl.";
      showError(message);
      toast(message, "error");
    }
  });
});
