/* Inference Lab frontend.
 * Vanilla JS on purpose: no build step, no framework, easy to read.
 */

const $ = (selector, root = document) => root.querySelector(selector);
const $$ = (selector, root = document) => Array.from(root.querySelectorAll(selector));

const state = {
  messages: [],
  currentAssistant: null,
  settings: {
    useCache: true,
    speculative: false,
    draftTokens: 3,
    maxNewTokens: 64,
    temperature: 0.7,
    topP: 0.9,
  },
  model: null,
  status: "loading",
  streaming: false,
  abortController: null,
  lastMetrics: null,
  liveSpec: null,
  draftHistory: [],
  tokenCount: 0,
  activeTab: "timeline",
  turnStats: [],
  turnSeq: 0,
  liveTimer: null,
};

let els = {};
let statusTimer = null;
let toastTimer = null;

document.addEventListener("DOMContentLoaded", init);

function init() {
  cacheElements();
  bindControls();
  bindTabs();
  bindComposer();
  bindBench();
  initCacheBlocks();
  syncControls();
  pollStatus();
}

function cacheElements() {
  els = {
    modelName: $("#model-name"),
    deviceLabel: $("#device-label"),
    threadsLabel: $("#threads-label"),
    modelStatus: $("#model-status"),
    statusText: $("#status-text"),
    cacheToggle: $("#cache-toggle"),
    specToggle: $("#spec-toggle"),
    draftRange: $("#draft-range"),
    draftValue: $("#draft-value"),
    maxRange: $("#max-range"),
    maxValue: $("#max-value"),
    tempRange: $("#temp-range"),
    tempValue: $("#temp-value"),
    topPRange: $("#top-p-range"),
    topPValue: $("#top-p-value"),
    promptInput: $("#prompt-input"),
    composer: $("#composer"),
    sendBtn: $("#send-btn"),
    stopBtn: $("#stop-btn"),
    messageList: $("#message-list"),
    welcome: $("#welcome"),
    chatStatus: $("#chat-status"),
    tokenCount: $("#token-count"),
    avgTurns: $("#avg-turns"),
    avgTtft: $("#avg-ttft"),
    avgPrefill: $("#avg-prefill"),
    avgDecode: $("#avg-decode"),
    avgCache: $("#avg-cache"),
    avgTotalTokens: $("#avg-total-tokens"),
    sessionNote: $("#session-note"),
    timelineSvg: $("#timeline-svg"),
    timelineMode: $("#timeline-mode"),
    cacheMode: $("#cache-mode"),
    cacheMib: $("#cache-mib"),
    cacheTokens: $("#cache-tokens"),
    cacheRing: $("#cache-ring"),
    cachePercent: $("#cache-percent"),
    cacheGaugeFill: $("#cache-gauge-fill"),
    cacheBlocks: $("#cache-blocks"),
    cacheLayers: $("#cache-layers"),
    cacheHeads: $("#cache-heads"),
    cacheHeadDim: $("#cache-head-dim"),
    cachePerToken: $("#cache-per-token"),
    cacheFormulaNote: $("#cache-formula-note"),
    specEmpty: $("#spec-empty"),
    specContent: $("#spec-content"),
    specMode: $("#spec-mode"),
    acceptRing: $("#accept-ring"),
    acceptValue: $("#accept-value"),
    specDraft: $("#spec-draft"),
    specAccepted: $("#spec-accepted"),
    specRejected: $("#spec-rejected"),
    specSteps: $("#spec-steps"),
    draftHistory: $("#draft-history"),
    eventLog: $("#event-log"),
    benchCache: $("#bench-cache"),
    benchSpec: $("#bench-spec"),
    benchResults: $("#bench-results"),
    toast: $("#toast"),
  };
}

function bindControls() {
  els.cacheToggle.addEventListener("change", () => {
    state.settings.useCache = els.cacheToggle.checked;
    updateCacheModeLabel();
    refreshChatStatus();
  });

  els.specToggle.addEventListener("change", () => {
    state.settings.speculative = els.specToggle.checked;
    if (state.settings.speculative) {
      state.settings.useCache = true;
      els.cacheToggle.checked = true;
      els.cacheToggle.disabled = true;
    } else {
      els.cacheToggle.disabled = false;
    }
    updateSpecModeLabel();
    refreshChatStatus();
    renderSpec(state.lastMetrics);
  });

  els.draftRange.addEventListener("input", () => {
    state.settings.draftTokens = Number(els.draftRange.value);
    els.draftValue.textContent = String(state.settings.draftTokens);
  });

  els.maxRange.addEventListener("input", () => {
    state.settings.maxNewTokens = Number(els.maxRange.value);
    els.maxValue.textContent = String(state.settings.maxNewTokens);
  });

  els.tempRange.addEventListener("input", () => {
    state.settings.temperature = Number(els.tempRange.value);
    els.tempValue.textContent = state.settings.temperature.toFixed(2);
  });

  els.topPRange.addEventListener("input", () => {
    state.settings.topP = Number(els.topPRange.value);
    els.topPValue.textContent = state.settings.topP.toFixed(2);
  });

  $$(".preset").forEach((button) => {
    button.addEventListener("click", () => {
      els.promptInput.value = button.dataset.prompt || "";
      els.promptInput.focus();
    });
  });

  els.stopBtn.addEventListener("click", () => {
    if (state.abortController) {
      state.abortController.abort();
    }
  });
}

function bindTabs() {
  $$(".tab").forEach((tab) => {
    tab.addEventListener("click", () => {
      state.activeTab = tab.dataset.tab;
      $$(".tab").forEach((item) => {
        const active = item === tab;
        item.classList.toggle("active", active);
        item.setAttribute("aria-selected", String(active));
      });
      $$(".panel").forEach((panel) => {
        panel.classList.toggle("active", panel.id === `panel-${state.activeTab}`);
      });
    });
  });
}

function bindComposer() {
  els.composer.addEventListener("submit", (event) => {
    event.preventDefault();
    sendMessage();
  });

  els.promptInput.addEventListener("keydown", (event) => {
    if (event.key === "Enter" && !event.shiftKey) {
      event.preventDefault();
      sendMessage();
    }
  });
}

function bindBench() {
  els.benchCache.addEventListener("click", () => runBench("cache"));
  els.benchSpec.addEventListener("click", () => runBench("speculative"));
}

function syncControls() {
  els.cacheToggle.checked = state.settings.useCache;
  els.specToggle.checked = state.settings.speculative;
  els.draftRange.value = String(state.settings.draftTokens);
  els.draftValue.textContent = String(state.settings.draftTokens);
  els.maxRange.value = String(state.settings.maxNewTokens);
  els.maxValue.textContent = String(state.settings.maxNewTokens);
  els.tempRange.value = String(state.settings.temperature);
  els.tempValue.textContent = state.settings.temperature.toFixed(2);
  els.topPRange.value = String(state.settings.topP);
  els.topPValue.textContent = state.settings.topP.toFixed(2);
  updateCacheModeLabel();
  updateSpecModeLabel();
}

function updateCacheModeLabel() {
  if (els.cacheMode) {
    els.cacheMode.textContent = state.settings.useCache ? "on" : "off";
  }
}

function updateSpecModeLabel() {
  if (els.specMode) {
    els.specMode.textContent = state.settings.speculative ? "on" : "off";
  }
}

function modeLabel() {
  if (state.settings.speculative) {
    return "speculative";
  }
  return state.settings.useCache ? "cache" : "no cache";
}

function refreshChatStatus() {
  if (state.streaming) {
    els.chatStatus.textContent = "streaming";
  } else if (state.status === "ready") {
    els.chatStatus.textContent = `ready · ${modeLabel()}`;
  }
}

async function pollStatus() {
  clearTimeout(statusTimer);
  try {
    const response = await fetch("/api/status", { cache: "no-store" });
    const data = await response.json();
    applyStatus(data);
    if (data.status === "loading") {
      statusTimer = setTimeout(pollStatus, 1200);
    } else if (data.status === "error") {
      statusTimer = setTimeout(pollStatus, 5000);
    }
  } catch (error) {
    setStatusPill("error", "offline");
    statusTimer = setTimeout(pollStatus, 2500);
  }
}

function applyStatus(data) {
  state.status = data.status;
  state.model = data;

  const shortName = (data.model || "SmolLM").split("/").pop();
  els.modelName.textContent = shortName;
  els.deviceLabel.textContent = String(data.device || "cpu").toUpperCase();
  els.threadsLabel.textContent = `${data.threads || "?"} threads`;

  if (data.status === "ready") {
    setStatusPill("ready", "ready");
    if (!state.streaming) {
      els.chatStatus.textContent = `ready · ${modeLabel()}`;
    }
    els.promptInput.disabled = false;
    els.sendBtn.disabled = state.streaming;
  } else if (data.status === "error") {
    setStatusPill("error", "load failed");
    els.chatStatus.textContent = data.message || "model failed to load";
    els.promptInput.disabled = true;
    els.sendBtn.disabled = true;
  } else {
    setStatusPill("loading", "warming up");
    els.chatStatus.textContent = data.message || "loading model";
    els.promptInput.disabled = true;
    els.sendBtn.disabled = true;
  }

  els.cacheLayers.textContent = data.layers ? String(data.layers) : "—";
  els.cacheHeads.textContent = data.num_kv_heads ? String(data.num_kv_heads) : "—";
  els.cacheHeadDim.textContent = data.head_dim ? String(data.head_dim) : "—";
  if (data.kv_bytes_per_token) {
    els.cachePerToken.textContent = formatBytes(data.kv_bytes_per_token);
    els.cacheFormulaNote.textContent =
      `2 × ${data.layers} × ${data.num_kv_heads} × ${data.head_dim} × 4 B ` +
      `= ${formatBytes(data.kv_bytes_per_token)} per token`;
  }
}

function setStatusPill(statusState, label) {
  els.modelStatus.dataset.state = statusState;
  els.statusText.textContent = label;
}

function sendMessage() {
  if (state.streaming || state.status !== "ready") {
    return;
  }
  const content = els.promptInput.value.trim();
  if (!content) {
    return;
  }

  if (els.welcome) {
    els.welcome.remove();
    els.welcome = null;
  }

  state.messages.push({ role: "user", content });
  const assistant = {
    role: "assistant",
    content: "",
    streaming: true,
    turn: {
      id: (state.turnSeq += 1),
      mode: modeLabel(),
      startedAt: performance.now(),
      firstTokenAt: null,
      tokens: 0,
      final: null,
      stopped: false,
    },
  };
  state.messages.push(assistant);
  state.currentAssistant = assistant;
  state.tokenCount = 0;
  state.draftHistory = [];
  state.liveSpec = { draft: 0, accepted: 0, rejected: 0, steps: 0 };
  state.lastMetrics = null;
  els.promptInput.value = "";
  renderMessages();
  resetTurnTelemetry();
  setStreamingUI(true);
  startLiveTicker();
  streamChat(assistant);
}

function setStreamingUI(streaming) {
  state.streaming = streaming;
  els.sendBtn.disabled = streaming || state.status !== "ready";
  els.stopBtn.hidden = !streaming;
  els.promptInput.disabled = state.status !== "ready";
  els.specToggle.disabled = streaming;
  els.cacheToggle.disabled = streaming || state.settings.speculative;
  const label = els.sendBtn.querySelector("span");
  if (label) {
    label.textContent = streaming ? "Generating" : "Send";
  }
  if (streaming) {
    els.chatStatus.textContent = "streaming";
  } else if (state.status === "ready") {
    els.chatStatus.textContent = `ready · ${modeLabel()}`;
  }
}

function resetTurnTelemetry() {
  els.tokenCount.textContent = "0 tokens";
  els.timelineMode.textContent = state.settings.speculative
    ? "speculative"
    : state.settings.useCache
      ? "cache"
      : "no cache";
  renderTimeline(null);
  renderCache(null);
  renderSpec(null);
  resetEventLog();
}

async function streamChat(assistant) {
  const controller = new AbortController();
  state.abortController = controller;

  const history = state.messages.filter(
    (message) =>
      message.role === "user" ||
      (message.role === "assistant" && !message.streaming && message.content),
  );

  const payload = {
    messages: history.map((message) => ({
      role: message.role,
      content: message.content,
    })),
    max_new_tokens: state.settings.maxNewTokens,
    temperature: state.settings.temperature,
    top_p: state.settings.topP,
    use_cache: state.settings.useCache,
    speculative: state.settings.speculative,
    draft_tokens: state.settings.draftTokens,
  };

  try {
    const response = await fetch("/api/chat", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
      signal: controller.signal,
    });

    if (!response.ok) {
      let message = `Request failed (${response.status})`;
      try {
        const data = await response.json();
        message = data.detail?.message || data.detail || message;
      } catch (_) {
        /* keep default */
      }
      throw new Error(message);
    }

    await readSse(response.body, handleEvent);
  } catch (error) {
    if (error.name !== "AbortError") {
      showToast(error.message || "Generation failed");
      if (!assistant.content) {
        assistant.content = "Generation failed. Check the server console for details.";
      }
    }
  } finally {
    assistant.streaming = false;
    if (assistant.turn && !assistant.turn.final) {
      assistant.turn.stopped = true;
    }
    stopLiveTicker();
    state.currentAssistant = null;
    state.abortController = null;
    renderMessages();
    setStreamingUI(false);
    updateSessionStrip();
  }
}

async function readSse(stream, onEvent) {
  const reader = stream.getReader();
  const decoder = new TextDecoder();
  let buffer = "";

  while (true) {
    const { value, done } = await reader.read();
    if (done) {
      break;
    }
    buffer += decoder.decode(value, { stream: true });
    let boundary = buffer.indexOf("\n\n");
    while (boundary !== -1) {
      const chunk = buffer.slice(0, boundary);
      buffer = buffer.slice(boundary + 2);
      const dataLine = chunk
        .split("\n")
        .find((line) => line.startsWith("data:"));
      if (dataLine) {
        try {
          onEvent(JSON.parse(dataLine.slice(5).trim()));
        } catch (error) {
          console.error("Bad SSE event", error);
        }
      }
      boundary = buffer.indexOf("\n\n");
    }
  }
}

function handleEvent(event) {
  if (!event || !event.type) {
    return;
  }

  if (event.type === "token") {
    appendToken(event);
    return;
  }

  if (event.type === "draft") {
    if (state.liveSpec) {
      state.liveSpec.draft += event.proposed.length;
      state.liveSpec.accepted += event.accepted;
      state.liveSpec.rejected += event.rejected;
      state.liveSpec.steps += 1;
    }
    state.draftHistory.push(event);
    if (state.draftHistory.length > 8) {
      state.draftHistory.shift();
    }
    renderDraftHistory();
    renderSpec(state.lastMetrics);
    addEventLog(
      `draft ${event.accepted}/${event.proposed.length} accepted · ` +
        `${event.draft_ms.toFixed(0)} ms draft · ${event.verify_ms.toFixed(0)} ms verify`,
    );
    return;
  }

  if (event.type === "metrics" || event.type === "final") {
    state.lastMetrics = event.metrics;
    updateTelemetry(event.metrics);
    renderTimeline(event.metrics);
    renderCache(event.metrics);
    renderSpec(event.metrics);
    if (event.type === "final") {
      addEventLog(
        `final · ${event.metrics.generated_tokens} tokens · ` +
          `${event.metrics.decode_tokens_per_sec.toFixed(1)} tok/s decode`,
      );
    }
    return;
  }

  if (event.type === "error") {
    showToast(event.message || "Generation failed");
  }
}

function appendToken(event) {
  const assistant = state.currentAssistant;
  if (!assistant) {
    return;
  }
  assistant.content += event.text || "";
  state.tokenCount += 1;
  if (assistant.turn) {
    if (assistant.turn.firstTokenAt === null) {
      assistant.turn.firstTokenAt = performance.now();
    }
    assistant.turn.tokens = state.tokenCount;
  }
  els.tokenCount.textContent = `${state.tokenCount} token${state.tokenCount === 1 ? "" : "s"}`;
  updateStreamingBubble();
  updateTurnStrip(assistant);
  updateSessionStrip();

  if (event.source === "prefill") {
    addEventLog(`prefill · ${Number(event.latency_ms || 0).toFixed(0)} ms`);
  } else if (state.tokenCount % 8 === 0) {
    addEventLog(`decode · token ${state.tokenCount} · ${Number(event.latency_ms || 0).toFixed(0)} ms`);
  }
}

function renderMessages() {
  els.messageList.innerHTML = "";

  state.messages.forEach((message) => {
    const wrapper = document.createElement("div");
    wrapper.className = `message ${message.role}`;
    if (message.streaming) {
      wrapper.dataset.streaming = "true";
    }
    if (message.turn) {
      wrapper.dataset.turnId = String(message.turn.id);
    }

    const main = document.createElement("div");
    main.className = "message-main";

    const avatar = document.createElement("div");
    avatar.className = "avatar";
    avatar.textContent = message.role === "user" ? "YOU" : "S";

    const bubble = document.createElement("div");
    bubble.className = "bubble";

    const text = document.createElement("p");
    text.className = "message-text";
    if (message.streaming && !message.content) {
      const typing = document.createElement("span");
      typing.className = "typing";
      typing.innerHTML = "<i></i><i></i><i></i>";
      text.appendChild(typing);
    } else {
      text.textContent = message.content;
      if (message.streaming) {
        const cursor = document.createElement("span");
        cursor.className = "cursor";
        text.appendChild(cursor);
      }
    }

    const meta = document.createElement("div");
    meta.className = "message-meta";
    meta.textContent =
      message.role === "user"
        ? "you"
        : `SmolLM · ${message.streaming ? "streaming" : "complete"}`;

    bubble.append(text, meta);
    main.append(avatar, bubble);
    wrapper.appendChild(main);

    if (message.role === "assistant" && message.turn) {
      wrapper.appendChild(buildTurnMetrics(message.turn));
    }

    els.messageList.appendChild(wrapper);
  });

  scrollToBottom();
}

function buildTurnMetrics(turn) {
  const box = document.createElement("div");
  box.className = "turn-metrics";
  box.dataset.turnStrip = String(turn.id);
  box.innerHTML = `
    <div class="tm-head">
      <span class="tm-title">Turn ${turn.id} receipt</span>
      <span class="tm-live-tag" data-field="live-tag"></span>
      <span class="tm-mode mode-${turn.mode.replaceAll(" ", "_")}">${turn.mode}</span>
    </div>
    <div class="tm-grid">
      <div class="tm-stat"><span class="tm-label">TTFT</span><span class="tm-value" data-field="ttft">—</span></div>
      <div class="tm-stat"><span class="tm-label">Prefill</span><span class="tm-value" data-field="prefill">—</span></div>
      <div class="tm-stat"><span class="tm-label">Decode</span><span class="tm-value tm-hot" data-field="decode">—</span></div>
      <div class="tm-stat"><span class="tm-label">KV cache</span><span class="tm-value" data-field="cache">—</span></div>
      <div class="tm-stat"><span class="tm-label">Tokens</span><span class="tm-value" data-field="tokens">0</span></div>
    </div>`;
  paintTurnStrip(box, turn);
  return box;
}

function liveTurnValues(turn, now = performance.now()) {
  const elapsed = Math.max(0, now - turn.startedAt);
  const ttft =
    turn.firstTokenAt === null ? elapsed : turn.firstTokenAt - turn.startedAt;
  let decodeRate = null;
  if (turn.firstTokenAt !== null && turn.tokens > 1) {
    const decodeSeconds = (now - turn.firstTokenAt) / 1000;
    if (decodeSeconds > 0) {
      decodeRate = (turn.tokens - 1) / decodeSeconds;
    }
  }
  return { elapsed, ttft, decodeRate, tokens: turn.tokens };
}

function paintTurnStrip(box, turn) {
  const set = (field, html) => {
    const node = box.querySelector(`[data-field="${field}"]`);
    if (node) node.innerHTML = html;
  };
  const liveTag = box.querySelector('[data-field="live-tag"]');

  if (turn.final) {
    const m = turn.final;
    box.classList.remove("is-live");
    if (liveTag) liveTag.textContent = "";
    set("ttft", `${formatMs(m.ttft_ms)}<small>ms</small>`);
    set("prefill", `${m.prefill_tokens_per_sec.toFixed(1)}<small>tok/s</small>`);
    set("decode", `${m.decode_tokens_per_sec.toFixed(1)}<small>tok/s</small>`);
    set(
      "cache",
      m.mode === "no_cache"
        ? `0.0<small>MiB off</small>`
        : `${(m.kv_cache_bytes / (1024 * 1024)).toFixed(1)}<small>MiB</small>`,
    );
    set("tokens", String(m.generated_tokens));
    return;
  }

  box.classList.add("is-live");
  if (liveTag) {
    liveTag.textContent = turn.stopped ? "stopped" : "● live";
  }
  const live = liveTurnValues(turn);
  set(
    "ttft",
    live.tokens > 0
      ? `${formatMs(live.ttft)}<small>ms</small>`
      : `${formatMs(live.elapsed)}<small>ms…</small>`,
  );
  set("prefill", live.tokens > 0 ? "—" : "…");
  set(
    "decode",
    live.decodeRate === null
      ? "—"
      : `${live.decodeRate.toFixed(1)}<small>tok/s</small>`,
  );
  set(
    "cache",
    turn.mode === "no cache"
      ? `0.0<small>MiB off</small>`
      : live.tokens > 0
        ? `${live.tokens}<small>tok…</small>`
        : "—",
  );
  set("tokens", String(live.tokens));
}

function findTurnStrip(turn) {
  return els.messageList.querySelector(
    `[data-turn-strip="${turn.id}"]`,
  );
}

function updateTurnStrip(assistant) {
  if (!assistant || !assistant.turn) return;
  const strip = findTurnStrip(assistant.turn);
  if (strip) paintTurnStrip(strip, assistant.turn);
}

function startLiveTicker() {
  stopLiveTicker();
  state.liveTimer = setInterval(() => {
    if (state.currentAssistant) {
      updateTurnStrip(state.currentAssistant);
      updateSessionStrip();
    }
  }, 150);
}

function stopLiveTicker() {
  if (state.liveTimer !== null) {
    clearInterval(state.liveTimer);
    state.liveTimer = null;
  }
}

function updateSessionStrip() {
  if (!els.avgTurns) return;

  const rows = state.turnStats.map((m) => ({
    ttft: m.ttft_ms,
    prefill: m.prefill_tokens_per_sec,
    decode: m.decode_tokens_per_sec,
    cacheMib: m.kv_cache_bytes / (1024 * 1024),
    tokens: m.generated_tokens,
    complete: true,
  }));

  const current = state.currentAssistant?.turn;
  const currentLive =
    current && !current.final && current.firstTokenAt !== null
      ? liveTurnValues(current)
      : null;
  if (currentLive) {
    rows.push({
      ttft: currentLive.ttft,
      prefill: null,
      decode: currentLive.decodeRate,
      cacheMib: null,
      tokens: currentLive.tokens,
      complete: false,
    });
  }

  const avg = (key) => {
    const values = rows
      .map((row) => row[key])
      .filter((value) => Number.isFinite(value));
    return values.length
      ? values.reduce((sum, value) => sum + value, 0) / values.length
      : null;
  };

  const avgTtft = avg("ttft");
  const avgPrefill = avg("prefill");
  const avgDecode = avg("decode");
  const avgCache = avg("cacheMib");
  const totalTokens = rows.reduce((sum, row) => sum + (row.tokens || 0), 0);

  els.avgTurns.textContent = String(rows.length);
  els.avgTtft.textContent = avgTtft === null ? "—" : formatMs(avgTtft);
  els.avgPrefill.textContent =
    avgPrefill === null ? "—" : avgPrefill.toFixed(1);
  els.avgDecode.textContent =
    avgDecode === null ? "—" : avgDecode.toFixed(1);
  els.avgCache.textContent =
    avgCache === null ? "—" : avgCache.toFixed(1);
  els.avgTotalTokens.textContent = totalTokens.toLocaleString();
  els.sessionNote.textContent = currentLive
    ? "● live — includes current turn"
    : rows.length
      ? "across all turns"
      : "no turns yet";
}

function updateStreamingBubble() {
  const assistant = state.currentAssistant;
  if (!assistant) {
    return;
  }
  const target = els.messageList.querySelector(
    '.message.assistant[data-streaming="true"] .message-text',
  );
  if (!target) {
    return;
  }
  target.textContent = assistant.content;
  if (assistant.content) {
    const cursor = document.createElement("span");
    cursor.className = "cursor";
    target.appendChild(cursor);
  }
  scrollToBottom();
}

function scrollToBottom() {
  els.messageList.scrollTop = els.messageList.scrollHeight;
}

function updateTelemetry(metrics) {
  const assistant = state.currentAssistant;
  if (assistant && assistant.turn) {
    assistant.turn.final = metrics;
    assistant.turn.tokens = metrics.generated_tokens;
  }
  if (!state.turnStats.includes(metrics)) {
    state.turnStats.push(metrics);
  }
  els.tokenCount.textContent = `${metrics.generated_tokens} tokens`;
  updateTurnStrip(assistant);
  updateSessionStrip();
}

function formatMs(value) {
  if (!Number.isFinite(value) || value <= 0) {
    return "—";
  }
  return Math.round(value).toLocaleString();
}

function formatBytes(value) {
  if (!value) {
    return "0 B";
  }
  if (value < 1024) {
    return `${value} B`;
  }
  if (value < 1024 * 1024) {
    return `${(value / 1024).toFixed(1)} KiB`;
  }
  return `${(value / (1024 * 1024)).toFixed(1)} MiB`;
}

function renderTimeline(metrics) {
  const svg = els.timelineSvg;
  if (!metrics || !metrics.total_ms) {
    svg.innerHTML =
      '<text x="500" y="82" text-anchor="middle" fill="#6f675a" font-size="12" font-family="monospace">waiting for a generation</text>';
    return;
  }

  els.timelineMode.textContent = metrics.mode;
  const total =
    metrics.prefill_ms +
    metrics.decode_times_ms.reduce((sum, value) => sum + value, 0);
  const usable = Math.max(1, total);
  const left = 22;
  const right = 978;
  const trackWidth = right - left;
  const prefillWidth = (metrics.prefill_ms / usable) * trackWidth;
  const trackY = 92;

  let body = `
    <line class="timeline-track" x1="${left}" y1="${trackY}" x2="${right}" y2="${trackY}"/>
    <rect class="timeline-prefill" x="${left}" y="${trackY - 26}" width="${Math.max(
      2,
      prefillWidth,
    )}" height="52" rx="8"/>
    <line class="timeline-boundary" x1="${left + prefillWidth}" y1="${trackY - 38}" x2="${
      left + prefillWidth
    }" y2="${trackY + 40}"/>
    <text class="timeline-prefill-label" x="${left + 10}" y="${trackY - 40}">prefill</text>
    <text class="timeline-value" x="${left + 10}" y="${trackY + 56}">${Math.round(
      metrics.prefill_ms,
    )} ms</text>
    <text class="timeline-decode-label" x="${Math.min(
      right - 50,
      left + prefillWidth + 12,
    )}" y="${trackY - 40}">decode</text>
  `;

  let cumulative = 0;
  metrics.decode_times_ms.forEach((latency, index) => {
    cumulative += latency;
    const x = left + prefillWidth + (cumulative / usable) * trackWidth;
    const isSpec = metrics.mode === "speculative";
    body += `<circle class="timeline-token${isSpec ? " spec" : ""}" cx="${Math.min(
      right,
      x,
    )}" cy="${trackY}" r="${isSpec ? 4.5 : 3.5}"><title>step ${index + 1}: ${latency.toFixed(
      1,
    )} ms</title></circle>`;
  });

  body += `<text class="timeline-value" x="${right}" y="${trackY + 56}" text-anchor="end">${Math.round(
    metrics.total_ms,
  )} ms total</text>`;
  svg.innerHTML = body;
}

function initCacheBlocks() {
  els.cacheBlocks.innerHTML = "";
  for (let index = 0; index < 24; index += 1) {
    const block = document.createElement("span");
    block.className = "cache-block";
    els.cacheBlocks.appendChild(block);
  }
}

function renderCache(metrics) {
  const blocks = $$(".cache-block", els.cacheBlocks);
  if (!metrics) {
    els.cacheMib.textContent = "0.0";
    els.cacheTokens.textContent = "0 cached tokens";
    els.cachePercent.textContent = "0%";
    els.cacheRing.style.setProperty("--value", "0");
    els.cacheGaugeFill.style.width = "0%";
    blocks.forEach((block) => block.classList.remove("filled"));
    return;
  }

  const mib = metrics.kv_cache_bytes / (1024 * 1024);
  const maxPosition = state.model?.max_position_embeddings || 2048;
  const perThousand = state.model?.kv_mib_per_1024_tokens || 0;
  const maxMib = Math.max(1, perThousand * (maxPosition / 1024));
  const percent = Math.min(100, (mib / maxMib) * 100);

  els.cacheMib.textContent = mib.toFixed(1);
  els.cacheTokens.textContent = `${metrics.kv_cache_tokens.toLocaleString()} cached tokens`;
  els.cachePercent.textContent = `${Math.round(percent)}%`;
  els.cacheRing.style.setProperty("--value", String(percent));
  els.cacheGaugeFill.style.width = `${percent}%`;
  els.cacheMode.textContent =
    metrics.mode === "no_cache" ? "off" : metrics.kv_cache_tokens > 0 ? "on" : "idle";

  const filled = Math.min(
    blocks.length,
    Math.round((metrics.kv_cache_tokens / Math.max(1, maxPosition)) * blocks.length),
  );
  blocks.forEach((block, index) => {
    block.classList.toggle("filled", index < filled);
  });
}

function renderSpec(metrics) {
  const enabled = state.settings.speculative;
  els.specEmpty.hidden = enabled;
  els.specContent.hidden = !enabled;
  updateSpecModeLabel();

  if (!enabled) {
    return;
  }

  const live =
    metrics && metrics.mode === "speculative"
      ? {
          draft: metrics.draft_tokens,
          accepted: metrics.accepted_tokens,
          rejected: metrics.rejected_tokens,
          steps: metrics.verification_steps,
        }
      : state.liveSpec;

  const draft = live?.draft ?? 0;
  const accepted = live?.accepted ?? 0;
  const percent = draft > 0 ? Math.round((accepted / draft) * 100) : 0;
  els.acceptRing.style.setProperty("--value", String(percent));
  els.acceptValue.textContent = `${percent}%`;
  els.specDraft.textContent = String(draft);
  els.specAccepted.textContent = String(accepted);
  els.specRejected.textContent = String(live?.rejected ?? 0);
  els.specSteps.textContent = String(live?.steps ?? 0);
  renderDraftHistory();
}

function renderDraftHistory() {
  if (!state.draftHistory.length) {
    els.draftHistory.innerHTML =
      '<p class="event-log-empty">No draft rounds yet.</p>';
    return;
  }

  els.draftHistory.innerHTML = "";
  state.draftHistory.slice(-6).forEach((round, index) => {
    const row = document.createElement("div");
    row.className = "draft-row";

    const top = document.createElement("div");
    top.className = "draft-row-top";
    const label = document.createElement("span");
    label.textContent = `round ${index + 1}`;
    const score = document.createElement("strong");
    score.textContent = `${round.accepted}/${round.proposed.length} accepted`;
    top.append(label, score);

    const chips = document.createElement("div");
    chips.className = "spec-chips";
    round.proposed.forEach((token, tokenIndex) => {
      const chip = document.createElement("span");
      chip.className = `spec-chip ${
        tokenIndex < round.accepted ? "accepted" : "rejected"
      }`;
      chip.textContent = token || "·";
      chips.appendChild(chip);
    });
    if (round.correction) {
      const correction = document.createElement("span");
      correction.className = "spec-chip correction";
      correction.textContent = `→ ${round.correction}`;
      chips.appendChild(correction);
    }
    if (round.bonus) {
      const bonus = document.createElement("span");
      bonus.className = "spec-chip accepted";
      bonus.textContent = `+ ${round.bonus}`;
      chips.appendChild(bonus);
    }

    row.append(top, chips);
    els.draftHistory.appendChild(row);
  });
}

function resetEventLog() {
  els.eventLog.innerHTML =
    '<p class="event-log-title">Event stream</p><p class="event-log-empty">Waiting for a generation.</p>';
}

function addEventLog(message) {
  const empty = els.eventLog.querySelector(".event-log-empty");
  if (empty) {
    empty.remove();
  }
  const line = document.createElement("div");
  line.className = "event-line";
  const text = document.createElement("span");
  text.textContent = message;
  const time = document.createElement("strong");
  time.textContent = new Date().toLocaleTimeString([], {
    hour12: false,
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
  });
  line.append(text, time);
  els.eventLog.appendChild(line);
  while (els.eventLog.children.length > 18) {
    els.eventLog.removeChild(els.eventLog.firstElementChild);
  }
  els.eventLog.scrollTop = els.eventLog.scrollHeight;
}

async function runBench(compare) {
  if (state.status !== "ready" || state.streaming) {
    showToast("Wait for the model to be ready.");
    return;
  }

  const prompt =
    els.promptInput.value.trim() ||
    "Explain what a KV cache does in one short paragraph.";
  const buttons = [els.benchCache, els.benchSpec];
  const original = buttons.map((button) => button.textContent);
  buttons.forEach((button) => {
    button.disabled = true;
    button.textContent = "Running...";
  });
  els.benchResults.innerHTML =
    '<p class="event-log-empty">Running two short generations...</p>';

  try {
    const response = await fetch("/api/benchmark", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        prompt,
        max_new_tokens: 16,
        compare,
      }),
    });
    const data = await response.json();
    if (!response.ok) {
      throw new Error(data.detail?.message || data.detail || "Benchmark failed");
    }
    renderBench(data.results || []);
  } catch (error) {
    showToast(error.message || "Benchmark failed");
    els.benchResults.innerHTML =
      '<p class="event-log-empty">Benchmark failed.</p>';
  } finally {
    buttons.forEach((button, index) => {
      button.disabled = false;
      button.textContent = original[index];
    });
  }
}

function renderBench(results) {
  els.benchResults.innerHTML = "";
  if (!results.length) {
    els.benchResults.innerHTML =
      '<p class="event-log-empty">No results returned.</p>';
    return;
  }

  const baseline = results[0].metrics?.decode_tokens_per_sec || 0;
  const maxRate = Math.max(
    ...results.map((result) => result.metrics?.decode_tokens_per_sec || 0),
    0.001,
  );

  const table = document.createElement("table");
  table.className = "bench-table";
  const header = document.createElement("thead");
  header.innerHTML =
    "<tr><th>config</th><th>TTFT</th><th>decode tok/s</th><th>total</th><th>rel</th></tr>";
  const body = document.createElement("tbody");

  results.forEach((result) => {
    const metrics = result.metrics || {};
    const relative = baseline
      ? (metrics.decode_tokens_per_sec || 0) / baseline
      : 1;
    const row = document.createElement("tr");
    row.innerHTML = `
      <td>${escapeHtml(result.name)}</td>
      <td>${Math.round(metrics.ttft_ms || 0)} ms</td>
      <td>${(metrics.decode_tokens_per_sec || 0).toFixed(1)}</td>
      <td>${Math.round(metrics.total_ms || 0)} ms</td>
      <td>${relative.toFixed(2)}x</td>
    `;
    body.appendChild(row);
  });

  table.append(header, body);
  els.benchResults.appendChild(table);

  results.forEach((result) => {
    const metrics = result.metrics || {};
    const wrap = document.createElement("div");
    wrap.className = "bench-note";
    const label = document.createElement("span");
    label.textContent = `${result.name} · ${Math.round(
      metrics.kv_cache_bytes / (1024 * 1024),
    )} MiB cache · ${metrics.acceptance_rate == null ? "no draft" : `${Math.round(
      metrics.acceptance_rate * 100,
    )}% accepted`}`;
    const bar = document.createElement("div");
    bar.className = "bench-bar";
    const fill = document.createElement("span");
    fill.style.width = `${Math.max(
      4,
      ((metrics.decode_tokens_per_sec || 0) / maxRate) * 100,
    )}%`;
    bar.appendChild(fill);
    wrap.append(label, bar);
    els.benchResults.appendChild(wrap);
  });

  const note = document.createElement("p");
  note.className = "bench-note";
  note.textContent =
    "Relative speed is decode throughput compared with the first row. Draft acceptance is not the same as speedup.";
  els.benchResults.appendChild(note);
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
  }, 4200);
}
