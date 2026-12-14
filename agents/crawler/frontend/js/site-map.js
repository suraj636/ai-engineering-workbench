const SVG_NS = "http://www.w3.org/2000/svg";

const DEPTH_COLORS = [
  { fill: "#181816", stroke: "#d8ff3e", edge: "#181816" },
  { fill: "#5b8def", stroke: "#1e3a6d", edge: "#5b8def" },
  { fill: "#f05a35", stroke: "#7a2c19", edge: "#f05a35" },
  { fill: "#9b6cae", stroke: "#4a3253", edge: "#9b6cae" },
  { fill: "#3f9e6b", stroke: "#1f5038", edge: "#3f9e6b" },
  { fill: "#e0a63a", stroke: "#6e5019", edge: "#e0a63a" },
];

function colorFor(depth) {
  return DEPTH_COLORS[Math.max(0, depth) % DEPTH_COLORS.length];
}

function el(name, attrs = {}) {
  const node = document.createElementNS(SVG_NS, name);
  for (const [key, value] of Object.entries(attrs)) {
    node.setAttribute(key, String(value));
  }
  return node;
}

function shortLabel(node) {
  const truncate = (value, limit) => {
    const text = String(value || "").trim();
    return text.length > limit ? `${text.slice(0, limit - 1)}…` : text;
  };
  if (node.kind === "section") {
    return truncate(node.label || node.title || "Section", 16);
  }
  if (node.title) {
    return truncate(node.title, 22);
  }
  try {
    const url = new URL(node.url);
    const path = url.pathname.replace(/\/+$/, "");
    const last = path.split("/").filter(Boolean).pop();
    const label = node.depth === 0 ? url.host.replace(/^www\./, "") : last || url.host;
    return truncate(label, 22);
  } catch {
    return truncate(node.url, 22);
  }
}

function nodeStats(node) {
  if (node.kind === "section") {
    const total = Number(node.pages_total || 0).toLocaleString();
    const crawled = Number(node.pages_crawled || 0).toLocaleString();
    return `section · ${crawled}/${total} pages crawled`;
  }
  const state = node.sampled ? "measured" : node.failed ? "failed" : "estimated";
  const chars = Number(node.characters || 0).toLocaleString();
  const tokens = Number(node.estimated_tokens || 0).toLocaleString();
  return `${state} · ~${chars} chars · ~${tokens} tokens · ${node.out_links || 0} links`;
}

function layoutGroupedTree(nodes, root, byId, children) {
  const sections = nodes
    .filter((node) => node.kind === "section")
    .sort((a, b) => (a.order ?? 10_000) - (b.order ?? 10_000));
  const positions = new Map();
  const visible = new Set([root.id]);
  const spacing = 190;
  const left = 120;
  const sectionY = 148;
  const pageStartY = 232;
  const pageGap = 44;
  const maxPerSection = 10;

  const centerX =
    sections.length > 0
      ? left + ((sections.length - 1) * spacing) / 2
      : left;
  positions.set(root.id, { x: centerX, y: 52, node: root });

  let maxRows = 0;
  sections.forEach((section, index) => {
    const x = left + index * spacing;
    positions.set(section.id, { x, y: sectionY, node: section });
    visible.add(section.id);
    const kids = (children.get(section.id) || [])
      .map((id) => byId.get(id))
      .filter((node) => node && node.kind !== "section")
      .sort((a, b) => (a.order ?? 10_000) - (b.order ?? 10_000))
      .slice(0, maxPerSection);
    maxRows = Math.max(maxRows, kids.length);
    kids.forEach((node, row) => {
      positions.set(node.id, {
        x,
        y: pageStartY + row * pageGap,
        node,
      });
      visible.add(node.id);
    });
  });

  return {
    root,
    children,
    positions,
    visible,
    maxDepth: 2,
    world: {
      width: Math.max(720, left + (sections.length - 1) * spacing + 240),
      height: Math.max(460, pageStartY + maxRows * pageGap + 48),
    },
  };
}

function layoutTree(nodes, edges) {
  const byId = new Map(nodes.map((node) => [node.id, node]));
  const children = new Map(nodes.map((node) => [node.id, []]));
  const hasParent = new Set();

  for (const edge of edges || []) {
    if (!byId.has(edge.source) || !byId.has(edge.target)) continue;
    if (edge.source === edge.target) continue;
    children.get(edge.source).push(edge.target);
    hasParent.add(edge.target);
  }

  const root = nodes.find((node) => node.depth === 0) || nodes[0];
  for (const node of nodes) {
    if (node.id !== root.id && !hasParent.has(node.id)) {
      children.get(root.id).push(node.id);
      hasParent.add(node.id);
    }
  }

  for (const list of children.values()) {
    list.sort((a, b) => {
      const left = byId.get(a);
      const right = byId.get(b);
      const leftOrder = Number.isFinite(left?.order) ? left.order : 10_000;
      const rightOrder = Number.isFinite(right?.order) ? right.order : 10_000;
      return leftOrder - rightOrder || shortLabel(left).localeCompare(shortLabel(right));
    });
  }

  if (nodes.some((node) => node.kind === "section")) {
    return layoutGroupedTree(nodes, root, byId, children);
  }

  // Keep the drawn tree readable. The stats dashboard carries the full totals.
  const limit = window.innerWidth < 640 ? 28 : 44;
  const visible = new Set([root.id]);
  const queue = [root.id];
  while (queue.length && visible.size < limit) {
    const id = queue.shift();
    for (const child of children.get(id) || []) {
      if (visible.size >= limit) break;
      if (!visible.has(child)) {
        visible.add(child);
        queue.push(child);
      }
    }
  }

  // Top-down: depth sets the row (y), leaf order sets the column (x).
  const columnWidth = 132;
  const rowHeight = 96;
  let nextLeaf = 0;
  const positions = new Map();

  const place = (id) => {
    const node = byId.get(id);
    const kids = (children.get(id) || []).filter((child) => visible.has(child));
    const y = 52 + node.depth * rowHeight;
    if (!kids.length) {
      const x = 148 + nextLeaf * columnWidth;
      nextLeaf += 1;
      positions.set(id, { x, y, node });
      return x;
    }
    const childXs = kids.map(place);
    const x = (Math.min(...childXs) + Math.max(...childXs)) / 2;
    positions.set(id, { x, y, node });
    return x;
  };
  place(root.id);

  const maxDepth = Math.max(...nodes.map((node) => node.depth || 0));
  const world = {
    width: Math.max(620, nextLeaf * columnWidth + 240),
    height: 90 + (maxDepth + 1) * rowHeight,
  };
  return { root, children, positions, visible, world, maxDepth };
}

export function renderSiteMap(container, estimate) {
  container.innerHTML = "";
  const nodes = estimate.nodes || [];
  if (!nodes.length) {
    container.textContent = "No pages were discovered for this URL.";
    return;
  }

  const { root, positions, visible, world } = layoutTree(nodes, estimate.edges);
  const maxDepth = Math.max(...nodes.map((node) => node.depth || 0));
  const hasSections = nodes.some((node) => node.kind === "section");

  const wrap = document.createElement("div");
  wrap.className = "est-graph-wrap";
  const svg = el("svg", {
    role: "group",
    "aria-label": "Zoomable site tree map",
    preserveAspectRatio: "xMinYMin meet",
  });

  const zoom = el("g", { class: "est-zoom" });
  svg.appendChild(zoom);

  for (let depth = 0; depth <= maxDepth; depth += 1) {
    const labelText = (() => {
      if (depth === 0) return "HOME";
      if (hasSections) {
        if (depth === 1) return "SECTIONS";
        if (depth === 2) return "PAGES";
        return `SUB ${depth - 2}`;
      }
      return depth === 1 ? "PAGES" : `SUB ${depth - 1}`;
    })();
    const label = el("text", {
      x: 14,
      y: hasSections
        ? depth === 0
          ? 54
          : depth === 1
            ? 150
            : 212
        : 54 + depth * 96,
      class: "est-col-label",
    });
    label.textContent = labelText;
    zoom.appendChild(label);
  }

  for (const edge of estimate.edges || []) {
    if (!visible.has(edge.source) || !visible.has(edge.target)) continue;
    const from = positions.get(edge.source);
    const to = positions.get(edge.target);
    if (!from || !to) continue;
    const dy = Math.max(20, (to.y - from.y) * 0.55);
    zoom.appendChild(
      el("path", {
        class: "est-edge",
        d: `M ${from.x} ${from.y} C ${from.x} ${from.y + dy}, ${to.x} ${to.y - dy}, ${to.x} ${to.y}`,
        stroke: colorFor(from.node.depth).edge,
      }),
    );
  }

  const tooltip = document.createElement("div");
  tooltip.className = "est-tooltip";
  tooltip.hidden = true;

  const showTip = (node, x, y) => {
    tooltip.innerHTML = "";
    const title = document.createElement("strong");
    title.textContent = node.title || shortLabel(node);
    const url = document.createElement("span");
    url.className = "est-tip-url";
    url.textContent = node.url;
    const stats = document.createElement("span");
    stats.className = "est-tip-stats";
    stats.textContent = nodeStats(node);
    tooltip.append(title, url, stats);
    tooltip.hidden = false;
    const rect = wrap.getBoundingClientRect();
    const tipWidth = 260;
    const left = Math.min(Math.max(8, x - rect.left + 14), Math.max(8, rect.width - tipWidth - 8));
    tooltip.style.left = `${left}px`;
    tooltip.style.top = `${Math.min(Math.max(8, y - rect.top + 12), Math.max(8, rect.height - 110))}px`;
  };
  const hideTip = () => {
    tooltip.hidden = true;
  };

  const CARD_W = 120;
  const CARD_H = 36;
  for (const { x, y, node } of positions.values()) {
    const color = colorFor(node.depth);
    const isSection = node.kind === "section";
    const state = isSection
      ? "is-section"
      : node.failed
        ? "is-failed"
        : node.sampled
          ? "is-sampled"
          : "is-estimated";
    const group = el("g", {
      class: `est-node est-node-card ${state}`,
      tabindex: 0,
      role: "img",
      "aria-label": `${node.title || node.url}. ${nodeStats(node)}`,
    });
    const left = x - CARD_W / 2;
    const top = y - CARD_H / 2;
    group.appendChild(
      el("rect", {
        x: left,
        y: top,
        width: CARD_W,
        height: CARD_H,
        rx: 4,
        fill: isSection ? "#181816" : node.sampled || node.failed ? color.fill : "#fbfaf5",
        "fill-opacity": isSection || node.sampled || node.failed ? 1 : 0.9,
        stroke: isSection ? "#181816" : node.failed ? "#b33720" : color.stroke,
        "stroke-width": node.depth === 0 || isSection ? 2.6 : 1.8,
        "stroke-dasharray": isSection || node.sampled || node.failed ? "" : "3 2.5",
      }),
    );
    const title = el("text", {
      x: left + 10,
      y: isSection ? y - 1 : y + 3,
      class: "est-card-label",
    });
    title.textContent = shortLabel(node);
    group.appendChild(title);
    if (isSection) {
      const sub = el("text", {
        x: left + 10,
        y: y + 12,
        class: "est-card-sub",
      });
      sub.textContent = `${node.pages_crawled || 0} of ${node.pages_total || 0} crawled`;
      group.appendChild(sub);
    }
    const badge = el("circle", {
      cx: left + CARD_W - 9,
      cy: y,
      r: 3.4,
      fill: isSection ? "#d8ff3e" : node.failed ? "#fff" : node.sampled ? "#d8ff3e" : color.stroke,
      stroke: isSection ? "#d8ff3e" : node.failed ? "#b33720" : color.stroke,
      "stroke-width": 1,
    });
    group.appendChild(badge);

    group.addEventListener("mouseenter", (event) => showTip(node, event.clientX, event.clientY));
    group.addEventListener("focus", () => {
      const rect = group.getBoundingClientRect();
      showTip(node, rect.right, rect.bottom);
    });
    group.addEventListener("mouseleave", hideTip);
    group.addEventListener("blur", hideTip);
    group.addEventListener("click", (event) => {
      if (tooltip.hidden) showTip(node, event.clientX, event.clientY);
      else hideTip();
    });
    zoom.appendChild(group);
  }

  if (estimate.nodes_truncated > 0 || nodes.length > visible.size) {
    const hidden = Math.max(estimate.nodes_truncated || 0, nodes.length - visible.size);
    const more = el("text", {
      x: 14,
      y: world.height - 10,
      class: "est-more",
    });
    more.textContent = hasSections
      ? `+${hidden} more pages — see the page table and final Markdown`
      : `+${hidden} more links not drawn — see totals above`;
    zoom.appendChild(more);
  }

  const controls = document.createElement("div");
  controls.className = "est-graph-controls";
  controls.innerHTML =
    '<button type="button" data-zoom="in" aria-label="Zoom in">+</button>' +
    '<button type="button" data-zoom="out" aria-label="Zoom out">−</button>' +
    '<button type="button" data-zoom="reset" aria-label="Fit graph to view">Fit</button>';
  const zoomLabel = document.createElement("span");
  zoomLabel.className = "est-zoom-label";
  controls.appendChild(zoomLabel);

  wrap.appendChild(svg);
  wrap.appendChild(controls);
  wrap.appendChild(tooltip);
  container.appendChild(wrap);

  const view = { k: 1, x: 0, y: 0 };
  const applyView = () => {
    zoom.setAttribute("transform", `translate(${view.x} ${view.y}) scale(${view.k})`);
    zoomLabel.textContent = `${Math.round(view.k * 100)}%`;
  };
  const fit = () => {
    const rect = wrap.getBoundingClientRect();
    const usableWidth = Math.max(240, rect.width - 24);
    const usableHeight = Math.max(240, rect.height - 24);
    const k = Math.min(
      2,
      Math.max(0.28, Math.min(usableWidth / world.width, usableHeight / world.height)),
    );
    view.k = k;
    view.x = (rect.width - world.width * k) / 2;
    view.y = 20;
    applyView();
  };
  const zoomAt = (factor, px, py) => {
    const next = Math.min(4, Math.max(0.18, view.k * factor));
    if (next === view.k) return;
    const ratio = next / view.k;
    view.x = px - (px - view.x) * ratio;
    view.y = py - (py - view.y) * ratio;
    view.k = next;
    applyView();
  };

  const resize = () => {
    const rect = wrap.getBoundingClientRect();
    svg.setAttribute("viewBox", `0 0 ${rect.width} ${rect.height}`);
  };
  resize();
  fit();

  controls.addEventListener("click", (event) => {
    const button = event.target.closest("button[data-zoom]");
    if (!button) return;
    const action = button.dataset.zoom;
    const rect = wrap.getBoundingClientRect();
    if (action === "in") zoomAt(1.25, rect.width / 2, rect.height / 2);
    else if (action === "out") zoomAt(0.8, rect.width / 2, rect.height / 2);
    else fit();
  });

  wrap.addEventListener(
    "wheel",
    (event) => {
      event.preventDefault();
      const rect = wrap.getBoundingClientRect();
      zoomAt(event.deltaY < 0 ? 1.12 : 0.89, event.clientX - rect.left, event.clientY - rect.top);
    },
    { passive: false },
  );

  let dragging = false;
  let startX = 0;
  let startY = 0;
  let originX = 0;
  let originY = 0;
  wrap.addEventListener("pointerdown", (event) => {
    if (event.target.closest("button") || event.target.closest(".est-tooltip")) return;
    dragging = true;
    startX = event.clientX;
    startY = event.clientY;
    originX = view.x;
    originY = view.y;
    wrap.setPointerCapture(event.pointerId);
    wrap.classList.add("is-dragging");
    hideTip();
  });
  wrap.addEventListener("pointermove", (event) => {
    if (!dragging) return;
    view.x = originX + (event.clientX - startX);
    view.y = originY + (event.clientY - startY);
    applyView();
  });
  const endDrag = () => {
    dragging = false;
    wrap.classList.remove("is-dragging");
  };
  wrap.addEventListener("pointerup", endDrag);
  wrap.addEventListener("pointercancel", endDrag);
  wrap.addEventListener("scroll", hideTip, { passive: true });

  if (typeof ResizeObserver !== "undefined") {
    const observer = new ResizeObserver(() => resize());
    observer.observe(wrap);
  }

  const legend = document.createElement("div");
  legend.className = "est-legend est-legend-depth";
  for (let depth = 0; depth <= maxDepth; depth += 1) {
    const color = colorFor(depth);
    const span = document.createElement("span");
    const dot = document.createElement("i");
    dot.className = "est-dot";
    dot.style.background = color.fill;
    dot.style.borderColor = color.stroke;
    const label =
      depth === 0
        ? "Home"
        : hasSections
          ? depth === 1
            ? "Section"
            : depth === 2
              ? "Page"
              : `Subpage ${depth - 2}`
          : `Level ${depth}`;
    span.append(dot, document.createTextNode(label));
    legend.appendChild(span);
  }
  const hint = document.createElement("span");
  hint.textContent = "Solid = measured · Dashed = estimated · Scroll to zoom, drag to move";
  legend.appendChild(hint);
  container.appendChild(legend);
}
