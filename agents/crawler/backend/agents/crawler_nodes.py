"""LangGraph nodes for crawl -> extract -> synthesize -> save.

URL identity, crawl limits, retries, and routing are deterministic Python;
content synthesis is deterministic NLP filtering — no model calls anywhere in
the workflow.
"""

from __future__ import annotations

import asyncio
import logging
from typing import TYPE_CHECKING, Any, TypedDict

from backend.models.crawler_models import (
    CrawlOptions,
    CrawledPage,
    JobStatus,
    PageFailure,
    Stage,
    StageEvent,
    utc_now,
)
from backend.services import knowledgebase_service as kb
from backend.services import content_synthesis
from backend.services.content_processor import aggregate_pages, estimate_tokens
from backend.services.nav_service import (
    label_for_url,
    order_for_url,
    section_for_url,
)
from backend.services.url_registry import (
    UrlPolicy,
    dedupe_key,
    next_pending,
    pending_keys,
    register_link,
    register_links,
    summarize_registry,
)

if TYPE_CHECKING:
    from backend.runtime import AppRuntime

log = logging.getLogger(__name__)


class CrawlGraphState(TypedDict, total=False):
    job_id: str
    homepage_url: str
    options: dict[str, Any]
    registry: dict[str, dict[str, Any]]
    pages: list[dict[str, Any]]
    failures: list[dict[str, Any]]
    error: str | None
    source_document: str
    estimated_tokens: int
    route: str
    final_document: str
    knowledgebase_filename: str | None


class JobContext:
    def __init__(self, job: Any, storage: Any) -> None:
        self.job = job
        self.storage = storage

    def enter(self, stage: Stage, message: str, **progress: Any) -> None:
        self.job.stage = stage.value
        self.job.message = message
        for key, value in progress.items():
            if hasattr(self.job.progress, key):
                setattr(self.job.progress, key, value)
        self.job.updated_at = utc_now()
        self.job.stage_history.append(StageEvent(stage=stage.value, message=message))
        if len(self.job.stage_history) > 160:
            self.job.stage_history = self.job.stage_history[-160:]
        self.storage.save_job(self.job)
        log.info(
            message,
            extra={
                "event": "job_progress",
                "job_id": self.job.job_id,
                "stage": stage.value,
                **progress,
            },
        )

    def note(self, message: str) -> None:
        if message and message not in self.job.revision_notes:
            self.job.revision_notes.append(message)
            if len(self.job.revision_notes) > 60:
                self.job.revision_notes = self.job.revision_notes[-60:]
        self.job.updated_at = utc_now()
        self.storage.save_job(self.job)
        log.info(
            message,
            extra={
                "event": "job_note",
                "job_id": self.job.job_id,
                "stage": self.job.stage,
            },
        )

    def sync_pages(
        self,
        pages: list[dict[str, Any]],
        failures: list[dict[str, Any]],
        registry: dict[str, dict[str, Any]] | None = None,
    ) -> None:
        try:
            for page in pages:
                page["characters"] = int(page.get("characters") or 0) or len(
                    page.get("text") or page.get("markdown") or ""
                )
            self.job.pages = [CrawledPage.model_validate(page) for page in pages]
            self.job.failures = [PageFailure.model_validate(failure) for failure in failures]
        except Exception:
            log.exception("job_page_sync_failed job_id=%s", self.job.job_id)
        if registry is not None:
            self.sync_graph(registry, pages)

    def sync_graph(
        self,
        registry: dict[str, dict[str, Any]],
        pages: list[dict[str, Any]],
        *,
        limit: int = 2000,
    ) -> None:
        """Compact live tree snapshot grouped by the homepage's menu sections."""
        page_map = {(page.get("url") or ""): page for page in pages}
        nav_sections: list[dict[str, Any]] = []
        for page in pages:
            if int(page.get("depth", 0) or 0) == 0 and page.get("nav_sections"):
                nav_sections = page["nav_sections"]
                break

        home_key = next(
            (key for key, entry in registry.items() if int(entry.get("depth", 0)) == 0),
            "",
        )
        home_entry = registry.get(home_key, {})
        home_url = home_entry.get("url") or ""

        assignments: dict[str, int | None] = {}
        if nav_sections and home_key:
            for key, entry in registry.items():
                if int(entry.get("depth", 0) or 0) == 0:
                    continue
                assignments[key] = section_for_url(entry.get("url") or "", nav_sections)
        grouped = bool(nav_sections and home_key)
        other_id = "nav:other"

        nodes: list[dict[str, Any]] = []
        if home_key:
            home_page = page_map.get(home_url) or {}
            home_text = home_page.get("text") or home_page.get("markdown") or ""
            nodes.append(
                {
                    "id": home_key,
                    "url": home_url,
                    "title": home_page.get("title") or home_url,
                    "depth": 0,
                    "parent": "",
                    "status": home_entry.get("status", "pending"),
                    "kind": "home",
                    "order": 0,
                    "characters": len(home_text),
                    "estimated_tokens": estimate_tokens(home_text) if home_text else 0,
                }
            )

        section_ids: dict[int, str] = {}
        if grouped:
            for index, section in enumerate(nav_sections):
                keys = [
                    key for key, assigned in assignments.items() if assigned == index
                ]
                crawled = sum(
                    1
                    for key in keys
                    if registry.get(key, {}).get("status") == "crawled"
                )
                nav_total = len(
                    {
                        dedupe_key(link.get("url") or "") or link.get("url")
                        for link in section.get("links") or []
                        if link.get("url")
                    }
                )
                section_id = f"nav:{index:02d}:{section.get('key') or 'section'}"
                section_ids[index] = section_id
                nodes.append(
                    {
                        "id": section_id,
                        "url": section.get("url") or "",
                        "title": section.get("label") or "Section",
                        "label": section.get("label") or "Section",
                        "depth": 1,
                        "parent": home_key,
                        "status": "section",
                        "kind": "section",
                        "order": index,
                        "pages_total": max(nav_total, len(keys)),
                        "pages_crawled": crawled,
                        "characters": 0,
                        "estimated_tokens": 0,
                    }
                )
            if any(assigned is None for assigned in assignments.values()):
                other_keys = [
                    key for key, assigned in assignments.items() if assigned is None
                ]
                nodes.append(
                    {
                        "id": other_id,
                        "url": "",
                        "title": "Other pages",
                        "label": "Other pages",
                        "depth": 1,
                        "parent": home_key,
                        "status": "section",
                        "kind": "section",
                        "order": len(nav_sections),
                        "pages_total": len(other_keys),
                        "pages_crawled": sum(
                            1
                            for key in other_keys
                            if registry.get(key, {}).get("status") == "crawled"
                        ),
                        "characters": 0,
                        "estimated_tokens": 0,
                    }
                )

        entries = list(registry.items())
        if grouped:
            entries.sort(
                key=lambda item: (
                    item[1].get("status") != "crawled",
                    assignments.get(item[0])
                    if assignments.get(item[0]) is not None
                    else len(nav_sections),
                    order_for_url(item[1].get("url") or "", nav_sections),
                )
            )

        page_count = 0
        for key, entry in entries:
            if int(entry.get("depth", 0) or 0) == 0:
                continue
            if page_count >= limit:
                break
            page_count += 1
            url = entry.get("url") or ""
            page = page_map.get(url) or {}
            text = page.get("text") or page.get("markdown") or ""
            source = str(entry.get("source") or "")
            if grouped:
                assigned = assignments.get(key)
                parent = section_ids.get(assigned, other_id)
                depth = 2
                order = (
                    order_for_url(url, nav_sections)
                    if assigned is not None
                    else 10_000
                )
            else:
                depth = int(entry.get("depth", 0) or 0)
                parent = "" if depth == 0 or source in {"", "sitemap"} else dedupe_key(source)
                order = page_count
            nodes.append(
                {
                    "id": key,
                    "url": url,
                    "title": page.get("title")
                    or (label_for_url(url, nav_sections) if grouped else ""),
                    "depth": depth,
                    "parent": parent,
                    "status": entry.get("status", "pending"),
                    "kind": "page",
                    "order": order,
                    "characters": len(text),
                    "estimated_tokens": estimate_tokens(text) if text else 0,
                }
            )
        self.job.graph = nodes


def _with_dynamic_sections(page: CrawledPage) -> CrawledPage:
    if page.dynamic_sections:
        blocks = ["### Interactive tab content", ""]
        for index, section in enumerate(page.dynamic_sections, start=1):
            blocks.append(f"#### Tab {index}")
            blocks.append("")
            blocks.append(section.strip())
            blocks.append("")
        page.markdown = f"{page.markdown}\n\n" + "\n".join(blocks).strip()
        page.text = page.markdown
        page.characters = len(page.text)
    return page


def _page_failure(page: CrawledPage) -> dict[str, Any]:
    return PageFailure(
        url=page.url,
        depth=page.depth,
        error=page.error or "Unknown crawl failure",
        status_code=page.status_code,
    ).model_dump(mode="json")


def _processed(state: CrawlGraphState) -> int:
    return len(state.get("pages", [])) + len(state.get("failures", []))


def _prioritize_nav_sections(
    registry: dict[str, dict[str, Any]],
    nav_sections: list[dict[str, Any]],
) -> dict[str, dict[str, Any]]:
    """Put one pending page from each menu section at the front of the queue.

    A page cap of 20 should not spend all 20 slots inside the first mega-menu
    column. Round-robin seeding makes the first batch representative of the
    site's real structure; the remaining pages follow in discovery order.
    """
    if not nav_sections:
        return registry
    ordered: list[str] = []
    chosen: set[str] = set()
    # One representative per section first, so a small cap still touches every
    # top-level menu item.
    for index in range(len(nav_sections)):
        for key, entry in registry.items():
            if key in chosen or int(entry.get("depth", 0) or 0) == 0:
                continue
            if section_for_url(entry.get("url") or "", nav_sections) == index:
                ordered.append(key)
                chosen.add(key)
                break
    # Then every remaining menu link, before unrelated links found on the page.
    for key, entry in registry.items():
        if key in chosen or int(entry.get("depth", 0) or 0) == 0:
            continue
        if section_for_url(entry.get("url") or "", nav_sections) is not None:
            ordered.append(key)
            chosen.add(key)
    ordered.extend(key for key in registry if key not in chosen)
    return {key: registry[key] for key in ordered}


async def fetch_homepage(
    state: CrawlGraphState, app_runtime: "AppRuntime", ctx: JobContext
) -> dict[str, Any]:
    options = CrawlOptions.model_validate(state["options"])
    homepage = state["homepage_url"]
    ctx.enter(Stage.FETCH_HOMEPAGE, "Fetching the homepage")
    service = app_runtime.new_crawl_service(homepage, options)
    page = _with_dynamic_sections(await service.crawl(homepage, 0))
    page_dict = page.model_dump(mode="json")
    key = dedupe_key(page.final_url or homepage) or dedupe_key(homepage) or homepage

    if not page.success:
        failure = _page_failure(page)
        ctx.sync_pages([], [failure])
        ctx.enter(
            Stage.FETCH_HOMEPAGE,
            f"Homepage could not be fetched: {page.error}",
            discovered=1,
            failed=1,
        )
        return {
            "pages": [],
            "failures": [failure],
            "registry": {
                key: {
                    "key": key,
                    "url": homepage,
                    "depth": 0,
                    "status": "failed",
                    "source": homepage,
                }
            },
            "error": f"Homepage fetch failed: {page.error}",
        }
    registry = {
        key: {
            "key": key,
            "url": homepage,
            "final_url": page.final_url,
            "depth": 0,
            "status": "crawled",
            "source": homepage,
        }
    }
    ctx.sync_pages([page_dict], [], registry)
    ctx.enter(
        Stage.FETCH_HOMEPAGE,
        f"Homepage fetched: {page.title or page.final_url}",
        discovered=1,
        crawled=1,
        failed=0,
        pending=0,
        extracted_characters=len(page.text),
    )
    return {
        "pages": [page_dict],
        "failures": [],
        "registry": registry,
        "error": None,
    }


async def discover_urls(
    state: CrawlGraphState, app_runtime: "AppRuntime", ctx: JobContext
) -> dict[str, Any]:
    options = CrawlOptions.model_validate(state["options"])
    homepage = state["homepage_url"]
    registry = state.get("registry", {})
    pages = state.get("pages", [])
    ctx.enter(Stage.DISCOVER_URLS, "Looking for internal links and sitemaps")

    service = app_runtime.new_crawl_service(homepage, options)
    await service.prepare()
    policy = UrlPolicy(homepage)

    sitemap_urls: list[str] = []
    if getattr(options, "discover_sitemaps", False):
        try:
            sitemap_urls = await app_runtime.sitemap.discover(
                homepage, service.robots.sitemaps
            )
        except Exception as exc:
            ctx.note(f"Sitemap discovery failed: {type(exc).__name__}: {exc}")

    for url in sitemap_urls:
        if not service.robots.allowed(url):
            continue
        register_link(
            registry,
            url,
            base_url=homepage,
            parent_depth=0,
            max_depth=options.max_depth,
            policy=policy,
            source_url="sitemap",
        )

    if pages:
        page = pages[0]
        base = page.get("final_url") or homepage
        register_links(
            registry,
            page.get("links", []),
            base_url=base,
            parent_depth=int(page.get("depth", 0)),
            max_depth=options.max_depth,
            policy=policy,
            source_url=base,
        )
        nav_sections = page.get("nav_sections") or []
        if nav_sections:
            nav_links = [
                link.get("url")
                for section in nav_sections
                for link in section.get("links") or []
                if link.get("url")
            ]
            register_links(
                registry,
                nav_links,
                base_url=base,
                parent_depth=0,
                max_depth=options.max_depth,
                policy=policy,
                source_url=base,
            )
            registry = _prioritize_nav_sections(registry, nav_sections)

    counts = summarize_registry(registry)
    processed = _processed(state)
    crawl_slots = max(0, options.max_pages - processed)
    queued_within_limit = min(counts["pending"], crawl_slots)
    beyond_limit = counts["pending"] - queued_within_limit
    ctx.job.discovered_urls = [entry["url"] for entry in registry.values()]
    ctx.sync_graph(registry, pages)
    ctx.enter(
        Stage.DISCOVER_URLS,
        (
            f"Discovered {len(registry)} internal URLs; "
            f"{queued_within_limit} fit within the {options.max_pages}-page limit"
            + (
                f"; {beyond_limit} additional URLs were found but will not be fetched"
                if beyond_limit
                else ""
            )
        ),
        discovered=len(registry),
        pending=queued_within_limit,
        crawled=counts["crawled"],
        failed=counts["failed"],
    )
    return {"registry": registry}


async def crawl_pages(
    state: CrawlGraphState, app_runtime: "AppRuntime", ctx: JobContext
) -> dict[str, Any]:
    options = CrawlOptions.model_validate(state["options"])
    homepage = state["homepage_url"]
    registry = state.get("registry", {})
    pages = list(state.get("pages", []))
    failures = list(state.get("failures", []))

    remaining = options.max_pages - _processed(state)
    if remaining <= 0:
        return {}
    batch = max(options.concurrency, options.batch_size)
    keys = next_pending(registry, min(batch, remaining))
    if not keys:
        return {}

    ctx.enter(
        Stage.CRAWL_PAGES,
        (
            f"Crawling {len(keys)} pages with {options.concurrency} parallel tabs "
            f"({options.batch_size}-page batch)"
        ),
        pending=min(len(keys), remaining),
    )
    service = app_runtime.new_crawl_service(homepage, options)
    await service.prepare()
    semaphore = asyncio.Semaphore(options.concurrency)

    async def crawl_entry(key: str) -> tuple[str, CrawledPage]:
        entry = registry[key]
        async with semaphore:
            try:
                page = await service.crawl(entry["url"], int(entry.get("depth", 0)))
            except Exception as exc:
                page = CrawledPage(
                    url=entry["url"],
                    final_url=entry["url"],
                    depth=int(entry.get("depth", 0)),
                    error=f"{type(exc).__name__}: {exc}",
                )
        return key, _with_dynamic_sections(page)

    results = await asyncio.gather(*(crawl_entry(key) for key in keys))
    policy = UrlPolicy(homepage)

    for key, page in results:
        entry = registry[key]
        entry["final_url"] = page.final_url
        if page.success:
            entry["status"] = "crawled"
            pages.append(page.model_dump(mode="json"))
            base = page.final_url or entry["url"]
            register_links(
                registry,
                page.links,
                base_url=base,
                parent_depth=page.depth,
                max_depth=options.max_depth,
                policy=policy,
                source_url=base,
            )
        else:
            entry["status"] = "failed"
            failures.append(_page_failure(page))

    counts = summarize_registry(registry)
    processed = len(pages) + len(failures)
    crawl_slots = max(0, options.max_pages - processed)
    queued_within_limit = min(counts["pending"], crawl_slots)
    beyond_limit = counts["pending"] - queued_within_limit
    extracted = sum(len(page.get("text") or page.get("markdown") or "") for page in pages)
    ctx.sync_pages(pages, failures, registry)
    ctx.job.discovered_urls = [item["url"] for item in registry.values()]
    ctx.enter(
        Stage.CRAWL_PAGES,
        (
            f"Crawled {len(pages)} successful pages; {processed}/{options.max_pages} "
            f"page slots used, {queued_within_limit} more fit within the limit, "
            f"{len(failures)} failed"
            + (
                f"; {beyond_limit} discovered URLs not fetched because of the page limit"
                if beyond_limit
                else ""
            )
        ),
        discovered=len(registry),
        crawled=len(pages),
        failed=len(failures),
        pending=queued_within_limit,
        extracted_characters=extracted,
    )
    return {"registry": registry, "pages": pages, "failures": failures}


async def aggregate_content(
    state: CrawlGraphState, app_runtime: "AppRuntime", ctx: JobContext
) -> dict[str, Any]:
    del app_runtime
    options = CrawlOptions.model_validate(state["options"])
    pages = state.get("pages", [])
    ctx.enter(Stage.AGGREGATE_CONTENT, "Aggregating extracted content")
    if not pages:
        return {"error": "No pages were crawled successfully."}

    source = aggregate_pages(pages, char_cap=options.page_content_cap_chars)
    if not source.strip():
        return {"error": "The crawled pages produced no usable text."}

    capped = options.page_content_cap_chars > 0
    extracted = sum(len(page.get("text") or page.get("markdown") or "") for page in pages)
    ctx.enter(
        Stage.AGGREGATE_CONTENT,
        (
            f"Aggregated {len(pages)} pages into {len(source):,} characters of "
            f"synthesis input"
            + (f" (per-page cap {options.page_content_cap_chars:,} chars)" if capped else "")
        ),
        extracted_characters=extracted,
    )
    return {"source_document": source, "error": None}


async def calculate_tokens(
    state: CrawlGraphState, app_runtime: "AppRuntime", ctx: JobContext
) -> dict[str, Any]:
    del app_runtime
    source = state.get("source_document", "")
    tokens = estimate_tokens(source)
    ctx.job.route = "nlp"
    ctx.enter(
        Stage.CALCULATE_TOKENS,
        (
            f"Estimated {tokens:,} tokens of source content; "
            "synthesizing deterministically (no model calls)"
        ),
        estimated_tokens=tokens,
        route="nlp",
    )
    return {"estimated_tokens": tokens, "route": "nlp"}


async def synthesize_content(
    state: CrawlGraphState, app_runtime: "AppRuntime", ctx: JobContext
) -> dict[str, Any]:
    del app_runtime
    options = CrawlOptions.model_validate(state["options"])
    pages = state.get("pages", [])
    ctx.enter(Stage.SYNTHESIZE_CONTENT, "Synthesizing page content")
    try:
        body, stats = content_synthesis.synthesize_knowledgebase(
            pages, char_cap=options.page_content_cap_chars
        )
        document = kb.finalize_markdown(
            body,
            homepage=state["homepage_url"],
            pages=pages,
        )
    except Exception as exc:
        log.warning("synthesis_failed job_id=%s error=%s", state["job_id"], exc)
        return {"error": f"Content synthesis failed: {type(exc).__name__}: {exc}"}

    if not document.strip():
        return {"error": "Content synthesis produced no usable text."}

    ctx.enter(
        Stage.SYNTHESIZE_CONTENT,
        (
            f"Assembled {stats['pages_used']} page sections into "
            f"{len(document):,} characters; filtered "
            f"{stats['filtered_blocks']} junk blocks, merged "
            f"{stats['duplicate_sentences']} duplicate sentences"
        ),
    )
    return {
        "final_document": document,
        "route": "nlp",
        "error": None,
    }


async def save_knowledgebase(
    state: CrawlGraphState, app_runtime: "AppRuntime", ctx: JobContext
) -> dict[str, Any]:
    pages = state.get("pages", [])
    document = kb.finalize_markdown(
        state.get("final_document", ""),
        homepage=state["homepage_url"],
        pages=pages,
    )
    if not document.strip():
        return await fail_job({**state, "error": "No knowledgebase was generated."}, app_runtime, ctx)

    filename = app_runtime.storage.save_knowledgebase(ctx.job, document)
    ctx.job.status = JobStatus.COMPLETED
    ctx.job.stage = Stage.COMPLETED.value
    ctx.job.message = "Knowledgebase synthesized and saved"
    ctx.job.knowledgebase_filename = filename
    ctx.job.finished_at = utc_now()
    ctx.job.updated_at = utc_now()
    ctx.job.stage_history.append(
        StageEvent(stage=ctx.job.stage, message=ctx.job.message)
    )
    app_runtime.storage.save_job(ctx.job)
    log.info(
        "Knowledgebase artifact saved",
        extra={
            "event": "knowledgebase_saved",
            "job_id": ctx.job.job_id,
            "status": ctx.job.status.value,
            "artifact_filename": filename,
        },
    )
    return {"knowledgebase_filename": filename, "error": None}


async def fail_job(
    state: CrawlGraphState, app_runtime: "AppRuntime", ctx: JobContext
) -> dict[str, Any]:
    error = state.get("error") or "The crawl failed for an unknown reason."
    ctx.job.status = JobStatus.FAILED
    ctx.job.stage = Stage.FAILED.value
    ctx.job.message = "Crawl failed"
    ctx.job.error = error
    ctx.job.finished_at = utc_now()
    ctx.job.updated_at = utc_now()
    ctx.job.stage_history.append(StageEvent(stage=Stage.FAILED.value, message=error))
    app_runtime.storage.save_job(ctx.job)
    log.error(
        error,
        extra={
            "event": "job_failed",
            "job_id": ctx.job.job_id,
            "stage": Stage.FAILED.value,
        },
    )
    return {"error": error}


# Conditional edges ------------------------------------------------------
def after_fetch(state: CrawlGraphState) -> str:
    return "fail" if state.get("error") else "discover"


def should_continue_crawl(state: CrawlGraphState) -> str:
    options = state.get("options", {})
    max_pages = int(options.get("max_pages", 400))
    if _processed(state) >= max_pages:
        return "done"
    return "crawl" if pending_keys(state.get("registry", {})) else "done"


def after_aggregate(state: CrawlGraphState) -> str:
    return "fail" if state.get("error") else "tokens"


def after_tokens(state: CrawlGraphState) -> str:
    return "fail" if state.get("error") else "synthesize"


def after_synthesis(state: CrawlGraphState) -> str:
    return "fail" if state.get("error") else "save"
