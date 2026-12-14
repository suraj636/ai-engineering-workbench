const DANGEROUS_TAGS = new Set([
  "SCRIPT",
  "STYLE",
  "IFRAME",
  "OBJECT",
  "EMBED",
  "FORM",
  "INPUT",
  "BUTTON",
  "TEXTAREA",
  "SELECT",
  "LINK",
  "META",
  "BASE",
]);

const ALLOWED_TAGS = new Set([
  "A", "ABBR", "B", "BLOCKQUOTE", "BR", "CAPTION", "CODE", "COL", "COLGROUP",
  "DD", "DEL", "DETAILS", "DIV", "DL", "DT", "EM", "FIGCAPTION", "FIGURE",
  "H1", "H2", "H3", "H4", "H5", "H6", "HR", "I", "IMG", "INS", "KBD", "LI",
  "MARK", "OL", "P", "PRE", "Q", "S", "SAMP", "SMALL", "SPAN", "STRONG",
  "SUB", "SUMMARY", "SUP", "TABLE", "TBODY", "TD", "TFOOT", "TH", "THEAD",
  "TR", "U", "UL", "VAR",
]);

function safeUrl(value, { image = false } = {}) {
  const raw = String(value || "").trim();
  if (!raw) return "";
  if (raw.startsWith("#")) return raw;
  if (/^(https?:|mailto:)/i.test(raw)) return raw;
  if (image && /^data:image\/(png|jpe?g|gif|webp);base64,/i.test(raw)) return raw;
  if (!/^[a-z][a-z0-9+.-]*:/i.test(raw)) return raw;
  return "";
}

function fallbackSanitize(html) {
  const template = document.createElement("template");
  template.innerHTML = html;
  const walker = document.createTreeWalker(template.content, NodeFilter.SHOW_COMMENT);
  const comments = [];
  while (walker.nextNode()) comments.push(walker.currentNode);
  comments.forEach((node) => node.remove());

  const nodes = Array.from(template.content.querySelectorAll("*"));
  for (const node of nodes) {
    if (DANGEROUS_TAGS.has(node.tagName)) {
      node.remove();
      continue;
    }
    if (!ALLOWED_TAGS.has(node.tagName)) {
      node.replaceWith(...node.childNodes);
      continue;
    }
    for (const attribute of Array.from(node.attributes)) {
      const name = attribute.name.toLowerCase();
      if (!["href", "title", "alt", "align"].includes(name)) {
        node.removeAttribute(attribute.name);
        continue;
      }
      if (name === "href") {
        const url = safeUrl(attribute.value);
        if (url) node.setAttribute("href", url);
        else node.removeAttribute("href");
      }
      if (node.tagName === "IMG" && name === "alt") continue;
    }
    if (node.tagName === "IMG") {
      const src = safeUrl(node.getAttribute("src"), { image: true });
      if (src) node.setAttribute("src", src);
      else node.remove();
    }
  }
  return template.innerHTML;
}

export function renderMarkdown(markdown) {
  if (!window.marked) {
    throw new Error("Markdown renderer failed to load.");
  }
  const raw = window.marked.parse(markdown || "", { gfm: true, breaks: false });
  if (window.DOMPurify) {
    return window.DOMPurify.sanitize(raw, {
      USE_PROFILES: { html: true },
      ADD_ATTR: ["align"],
    });
  }
  return fallbackSanitize(raw);
}

function slugify(value) {
  return String(value || "")
    .toLowerCase()
    .normalize("NFKD")
    .replace(/[\u0300-\u036f]/g, "")
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/^-+|-+$/g, "")
    .slice(0, 80) || "section";
}

export function hydrateArticle(article, markdown) {
  article.innerHTML = renderMarkdown(markdown);
  article.querySelectorAll("table").forEach((table) => {
    if (table.parentElement?.classList.contains("table-wrap")) return;
    const wrapper = document.createElement("div");
    wrapper.className = "table-wrap";
    table.parentNode.insertBefore(wrapper, table);
    wrapper.appendChild(table);
  });
  article.querySelectorAll("a[href]").forEach((link) => {
    const href = link.getAttribute("href") || "";
    if (/^https?:/i.test(href)) {
      link.setAttribute("target", "_blank");
      link.setAttribute("rel", "noopener noreferrer");
    }
  });
  article.querySelectorAll("img").forEach((image) => {
    image.setAttribute("loading", "lazy");
  });

  const used = new Map();
  const headings = [];
  article.querySelectorAll("h1, h2, h3").forEach((heading) => {
    let id = heading.id || slugify(heading.textContent);
    const seen = used.get(id) || 0;
    used.set(id, seen + 1);
    if (seen) id = `${id}-${seen + 1}`;
    heading.id = id;
    headings.push(heading);
  });
  return headings;
}

export function buildToc(headings, container) {
  const entries = headings.filter((heading) => heading.tagName !== "H1");
  if (!entries.length) {
    container.innerHTML = `<p class="text-xs leading-relaxed text-ink/40">This document has no subheadings.</p>`;
    return [];
  }
  container.innerHTML = entries
    .map(
      (heading) => `<a class="toc-link${heading.tagName === "H3" ? " is-sub" : ""}" href="#${heading.id}" data-toc-target="${heading.id}">${escapeText(heading.textContent)}</a>`,
    )
    .join("");
  return entries;
}

function escapeText(value) {
  return String(value || "").replace(/[&<>"']/g, (char) => {
    return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[char];
  });
}

export function initScrollSpy(headings, toc) {
  if (!headings.length) return () => {};
  const links = new Map(
    Array.from(toc.querySelectorAll("[data-toc-target]")).map((link) => [
      link.dataset.tocTarget,
      link,
    ]),
  );
  let activeId = "";
  const setActive = (id) => {
    if (!id || id === activeId) return;
    activeId = id;
    links.forEach((link, key) => link.classList.toggle("is-active", key === id));
  };

  const observer = new IntersectionObserver(
    (entries) => {
      const visible = entries
        .filter((entry) => entry.isIntersecting)
        .sort((a, b) => a.boundingClientRect.top - b.boundingClientRect.top);
      if (visible.length) setActive(visible[0].target.id);
    },
    { rootMargin: "-18% 0px -68% 0px", threshold: [0, 1] },
  );
  headings.forEach((heading) => observer.observe(heading));

  const onClick = (event) => {
    const link = event.target.closest("[data-toc-target]");
    if (!link) return;
    setActive(link.dataset.tocTarget);
  };
  toc.addEventListener("click", onClick);
  return () => {
    observer.disconnect();
    toc.removeEventListener("click", onClick);
  };
}

export function extractUrls(text) {
  const matches = String(text || "").match(/https?:\/\/[^\s<>)\]"']+/g) || [];
  const seen = new Set();
  return matches
    .map((url) => url.replace(/[.,;:]+$/, ""))
    .filter((url) => {
      if (seen.has(url)) return false;
      seen.add(url);
      return true;
    });
}

export function documentStats(markdown) {
  const words = (String(markdown || "").trim().match(/\S+/g) || []).length;
  return {
    words,
    characters: String(markdown || "").length,
    minutes: Math.max(1, Math.round(words / 220)),
  };
}
