"""Crawl4AI adapter, robots-aware service, retries, and dynamic-tab capture."""

from __future__ import annotations

import asyncio
import logging
from typing import Protocol

from backend.config import Settings
from backend.models.crawler_models import CrawlOptions, CrawledPage

from .discovery_service import DomainRateLimiter, RobotsGate
from .nav_service import extract_nav_sections

log = logging.getLogger(__name__)

# Conservative: only tab-like controls, never ordinary buttons or links. The
# captured text is appended to the end of the DOM so the Markdown extractor
# sees content that would otherwise stay behind a hidden tab.
TAB_CAPTURE_JS = r"""
(async () => {
  const tabSelectors = [
    '[role="tablist"] [role="tab"]',
    '[data-tabs] [data-tab]',
    '.tabs [data-tab]',
    '.tab-list [role="tab"]'
  ];
  const tabs = Array.from(document.querySelectorAll(tabSelectors.join(',')))
    .filter((el) => !el.closest('a[href]') && !el.disabled)
    .slice(0, 8);
  if (!tabs.length) return;
  const capture = document.createElement('section');
  capture.id = 'sitewright-tab-capture';
  capture.setAttribute('data-sitewright', 'dynamic-tabs');
  for (const tab of tabs) {
    try {
      tab.click();
      await new Promise((resolve) => setTimeout(resolve, 220));
      const panelId = tab.getAttribute('aria-controls');
      const panel = panelId ? document.getElementById(panelId) : null;
      const text = ((panel || tab).innerText || '').trim();
      if (text.length < 20) continue;
      const block = document.createElement('div');
      const heading = document.createElement('h3');
      heading.textContent = (tab.innerText || tab.getAttribute('aria-label') || 'Tab').trim().slice(0, 120);
      const body = document.createElement('p');
      body.textContent = text.slice(0, 6000);
      block.appendChild(heading);
      block.appendChild(body);
      capture.appendChild(block);
    } catch (error) {
      // A single tab failure must not lose the rest of the page.
    }
  }
  if (capture.childElementCount) {
    capture.style.cssText = 'position:absolute;left:0;top:0;width:1px;height:1px;overflow:hidden;opacity:0.01;pointer-events:none;';
    document.body.appendChild(capture);
  }
})();
"""


class CrawlerBackend(Protocol):
    name: str

    async def start(self) -> None: ...

    async def close(self) -> None: ...

    async def health(self) -> tuple[bool, str]: ...

    async def crawl(self, url: str, options: CrawlOptions) -> CrawledPage: ...


def _markdown_text(result: object) -> str:
    markdown = getattr(result, "markdown", None)
    if markdown is None:
        return ""
    if isinstance(markdown, str):
        return markdown
    fit = getattr(markdown, "fit_markdown", None)
    raw = getattr(markdown, "raw_markdown", None)
    if fit and len(fit.strip()) >= 200:
        return fit
    return raw or ""


def _dynamic_sections(html: str) -> list[str]:
    if not html or "sitewright-tab-capture" not in html:
        return []
    try:
        from bs4 import BeautifulSoup

        soup = BeautifulSoup(html, "html.parser")
        capture = soup.find(id="sitewright-tab-capture")
        if not capture:
            return []
        sections = []
        for block in capture.find_all("div", recursive=False):
            text = block.get_text("\n", strip=True)
            if text:
                sections.append(text[:6000])
        return sections
    except Exception:
        return []


class Crawl4AIBackend:
    """One browser instance shared by all jobs; pages remain independent."""

    name = "crawl4ai"

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self._crawler: object | None = None
        self._ready = False
        self._detail = "not initialized"

    async def start(self) -> None:
        try:
            from crawl4ai import AsyncWebCrawler, BrowserConfig

            browser_config = BrowserConfig(
                headless=True,
                java_script_enabled=True,
                user_agent=self.settings.crawler_user_agent,
                text_mode=self.settings.text_mode,
                verbose=False,
            )
            crawler = AsyncWebCrawler(config=browser_config)
            await crawler.start()
            self._crawler = crawler
            self._ready = True
            self._detail = "browser started"
        except Exception as exc:
            self._ready = False
            self._detail = f"{type(exc).__name__}: {exc}"
            log.warning("crawl4ai_start_failed detail=%s", self._detail)

    async def close(self) -> None:
        if self._crawler is None:
            return
        try:
            await self._crawler.close()
        except Exception:
            log.exception("crawl4ai_close_failed")
        finally:
            self._crawler = None
            self._ready = False
            self._detail = "closed"

    async def health(self) -> tuple[bool, str]:
        return self._ready, self._detail

    async def crawl(self, url: str, options: CrawlOptions) -> CrawledPage:
        if self._crawler is None:
            return CrawledPage(
                url=url,
                final_url=url,
                error="Crawl4AI browser is not running",
            )

        try:
            from crawl4ai import CacheMode, CrawlerRunConfig
        except Exception as exc:
            return CrawledPage(url=url, final_url=url, error=f"Crawl4AI import failed: {exc}")

        run_kwargs: dict[str, object] = {
            # Reuse cached pages across runs and batches. Set BYPASS_CACHE=true for a guaranteed fresh fetch.
            "cache_mode": CacheMode.BYPASS if self.settings.bypass_cache else CacheMode.ENABLED,
            "page_timeout": int(self.settings.request_timeout_seconds * 1000),
            "delay_before_return_html": self.settings.render_settle_seconds,
            "scan_full_page": getattr(options, "scan_full_page", False),
            "exclude_external_links": True,
            "exclude_social_media_links": True,
            "word_count_threshold": 8,
            "verbose": False,
        }
        if options.dynamic_content:
            run_kwargs["js_code"] = [TAB_CAPTURE_JS]
        try:
            config = CrawlerRunConfig(**run_kwargs)
            result = await self._crawler.arun(url=url, config=config)
        except Exception as exc:
            log.info("crawl_failed url=%s error=%s", url, exc)
            return CrawledPage(url=url, final_url=url, error=f"{type(exc).__name__}: {exc}")

        if not getattr(result, "success", False):
            return CrawledPage(
                url=url,
                final_url=getattr(result, "url", url) or url,
                status_code=getattr(result, "status_code", None),
                error=getattr(result, "error_message", None) or "Crawl failed",
            )

        markdown = _markdown_text(result)
        metadata = getattr(result, "metadata", None) or {}
        title = str(metadata.get("title") or "").strip()
        html = getattr(result, "html", "") or ""
        if not markdown:
            try:
                from bs4 import BeautifulSoup

                soup = BeautifulSoup(getattr(result, "cleaned_html", "") or html, "html.parser")
                if not title and soup.title:
                    title = soup.title.get_text(strip=True)
                markdown = soup.get_text("\n", strip=True)
            except Exception:
                markdown = ""

        links = []
        for link in (getattr(result, "links", None) or {}).get("internal", []):
            href = link.get("href") if isinstance(link, dict) else None
            if href:
                links.append(href)

        return CrawledPage(
            url=url,
            final_url=getattr(result, "url", url) or url,
            title=title[:300],
            status_code=getattr(result, "status_code", None),
            markdown=markdown,
            text=markdown,
            characters=len(markdown),
            html=html,
            links=links,
            dynamic_sections=_dynamic_sections(html),
        )


class CrawlService:
    """Robots policy, pacing, retries, and page-level failure isolation."""

    def __init__(
        self,
        backend: CrawlerBackend,
        settings: Settings,
        homepage: str,
        options: CrawlOptions,
    ) -> None:
        self.backend = backend
        self.settings = settings
        self.homepage = homepage
        self.options = options
        self.robots = RobotsGate(
            homepage,
            user_agent=settings.crawler_user_agent,
            enabled=settings.respect_robots,
        )
        self.limiter = DomainRateLimiter(settings.crawl_delay_seconds)
        self._robots_loaded = False

    async def prepare(self) -> None:
        if not self._robots_loaded:
            await self.robots.load()
            self._robots_loaded = True

    async def crawl(self, url: str, depth: int) -> CrawledPage:
        await self.prepare()
        if not self.robots.allowed(url):
            return CrawledPage(
                url=url,
                final_url=url,
                depth=depth,
                error="Blocked by robots.txt",
            )

        await self.limiter.wait(url, self.robots.crawl_delay())
        attempts = max(1, self.settings.page_retries + 1)
        last: CrawledPage | None = None
        for attempt in range(1, attempts + 1):
            page = await self.backend.crawl(url, self.options)
            page.url = url
            page.depth = depth
            page.dynamic_sections = page.dynamic_sections or []
            if page.success:
                if depth == 0 and page.html:
                    page.nav_sections = extract_nav_sections(
                        page.html, page.final_url or url
                    )
                return page
            last = page
            if attempt < attempts:
                await asyncio.sleep(0.5 * attempt)

        assert last is not None
        return last
