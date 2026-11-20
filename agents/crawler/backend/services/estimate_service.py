"""Pre-crawl site estimation: sample pages, map links, price three tiers.

The estimate fetches the homepage plus a small bounded sample of its links,
registers the wider link graph without fetching it, and extrapolates content
sizes for unsampled pages. It never calls a model — synthesis is deterministic
NLP — so time ranges cover crawling and extraction only.
"""

from __future__ import annotations

import asyncio
import logging
import time
from typing import TYPE_CHECKING, Any

from backend.models.crawler_models import (
    CrawlOptions,
    EstimateEdge,
    EstimateNode,
    ExtractionProfile,
    SiteEstimateResponse,
)
from backend.services.content_processor import estimate_tokens
from backend.services.url_registry import (
    UrlPolicy,
    dedupe_key,
    next_pending,
    normalize_url,
    register_link,
    register_links,
)

if TYPE_CHECKING:
    from backend.runtime import AppRuntime

log = logging.getLogger(__name__)

# Deepest level any profile crawls; the map is built to this depth.
MAX_PROFILE_DEPTH = 5
MAX_GRAPH_NODES = 120

# Measured on a heavy public site (grazitti.com) with images blocked:
# 50 pages cold in 49.3s of page crawling (~61 pages/min at 6 tabs).
# Pages/min scales sublinearly with browser tabs; synthesis is deterministic
# and sub-second, so estimates cover fetching and extraction only.
BASE_PAGES_PER_MINUTE = 60.0
BASE_CONCURRENCY = 6
CONCURRENCY_EXPONENT = 0.35
CRAWL_OVERHEAD_SECONDS = 8.0
TIME_LOW_FACTOR = 0.85
TIME_HIGH_FACTOR = 1.4

PROFILE_SPECS: list[dict[str, Any]] = [
    {
        "key": "minimal",
        "label": "Complete navigation",
        "description": "Every page linked from the site menu, with coverage of every section.",
        "overrides": {
            "max_depth": 1,
            "max_pages": 400,
            "concurrency": 12,
            "batch_size": 50,
            "discover_sitemaps": False,
            "scan_full_page": False,
            "dynamic_content": False,
        },
        "features": [
            "all top-level menu sections",
            "up to 400 pages",
            "no scrolling or tab clicks",
        ],
    },
    {
        "key": "medium",
        "label": "Deep crawl",
        "description": "Three link levels with sitemap seeding.",
        "overrides": {
            "max_depth": 3,
            "max_pages": 900,
            "concurrency": 16,
            "batch_size": 100,
            "discover_sitemaps": True,
            "scan_full_page": False,
            "dynamic_content": False,
        },
        "features": [
            "all menu pages plus deeper links",
            "up to 900 pages",
            "sitemap seeding",
        ],
    },
    {
        "key": "full",
        "label": "Everything",
        "description": "Everything reachable within the safety limit, full page content.",
        "overrides": {
            "max_depth": 5,
            "max_pages": 2000,
            "concurrency": 20,
            "batch_size": 200,
            "discover_sitemaps": True,
            "scan_full_page": True,
            "dynamic_content": True,
        },
        "features": [
            "up to 5 link levels",
            "2000-page safety cap",
            "sitemap seeding",
            "full-page scrolling",
            "tab-panel capture",
        ],
    },
]


class EstimateError(RuntimeError):
    pass


def static_profiles(runtime: "AppRuntime") -> list[ExtractionProfile]:
    """Tier cards without fetching the site (times are page-cap upper bounds)."""
    base_defaults, _ = runtime.storage.load_defaults()
    profiles: list[ExtractionProfile] = []
    for spec in PROFILE_SPECS:
        options = base_defaults.model_copy(update=spec["overrides"])
        low, high, route = _profile_time(options.max_pages, options)
        profiles.append(
            ExtractionProfile(
                key=spec["key"],
                label=spec["label"],
                description=spec["description"],
                options=options,
                pages=options.max_pages,
                estimated_tokens=0,
                route=route,
                chunks=0,
                time_low_seconds=low,
                time_high_seconds=high,
                features=spec["features"],
            )
        )
    return profiles


def _profile_time(
    pages: int, options: CrawlOptions, cached_pages: int = 0
) -> tuple[int, int, str]:
    rate = BASE_PAGES_PER_MINUTE * (
        max(1, options.concurrency) / BASE_CONCURRENCY
    ) ** CONCURRENCY_EXPONENT
    cached = max(0, min(cached_pages, pages))
    fresh = pages - cached
    # Scrolling every page and clicking tab panels each add render time.
    factor = 1.0
    if options.scan_full_page:
        factor *= 1.35
    if options.dynamic_content:
        factor *= 1.25
    crawl_seconds = (
        CRAWL_OVERHEAD_SECONDS
        + fresh / rate * 60
        # Preview-fetched pages are served from Crawl4AI's cache on start.
        + cached * 0.8
    ) * factor
    low = max(5, round(crawl_seconds * TIME_LOW_FACTOR))
    high = max(low + 3, round(crawl_seconds * TIME_HIGH_FACTOR))
    return low, high, "nlp"



async def estimate_site(runtime: "AppRuntime", homepage: str) -> SiteEstimateResponse:
    started = time.perf_counter()
    settings = runtime.settings
    sample_limit = max(1, settings.estimate_sample_pages)
    options = CrawlOptions(
        max_depth=MAX_PROFILE_DEPTH,
        max_pages=sample_limit + 1,
        concurrency=min(BASE_CONCURRENCY, max(1, settings.default_concurrency)),
        dynamic_content=False,
        scan_full_page=False,
        discover_sitemaps=False,
    )
    service = runtime.new_crawl_service(homepage, options)
    await service.prepare()
    policy = UrlPolicy(homepage)

    home = await service.crawl(homepage, 0)
    if not home.success:
        raise EstimateError(f"Homepage could not be fetched: {home.error}")

    home_key = dedupe_key(home.final_url or homepage) or dedupe_key(homepage) or homepage
    home_tokens = estimate_tokens(home.text)
    registry: dict[str, dict[str, Any]] = {}
    register_links(
        registry,
        home.links,
        base_url=home.final_url or homepage,
        parent_depth=0,
        max_depth=MAX_PROFILE_DEPTH,
        policy=policy,
        source_url=home.final_url or homepage,
    )
    registry.pop(home_key, None)

    # Sample a bounded set of depth-1 pages to measure real content sizes.
    sampled: dict[str, dict[str, Any]] = {}
    failed_samples = 0
    semaphore = asyncio.Semaphore(options.concurrency)

    async def sample(key: str) -> None:
        nonlocal failed_samples
        entry = registry[key]
        async with semaphore:
            try:
                page = await service.crawl(entry["url"], 1)
            except Exception as exc:
                log.info("estimate_sample_failed url=%s error=%s", entry["url"], exc)
                page = None
        if page is None or not page.success:
            failed_samples += 1
            entry["status"] = "failed"
            return
        entry["status"] = "crawled"
        sampled[key] = {
            "title": page.title,
            "characters": len(page.text),
            "tokens": estimate_tokens(page.text),
        }
        register_links(
            registry,
            page.links,
            base_url=page.final_url or entry["url"],
            parent_depth=1,
            max_depth=MAX_PROFILE_DEPTH,
            policy=policy,
            source_url=page.final_url or entry["url"],
        )
        registry.pop(home_key, None)

    await asyncio.gather(*(sample(key) for key in next_pending(registry, sample_limit)))

    # Sitemap URLs are cheap HTTP reads; they feed the medium/full tiers.
    sitemap_urls: list[str] = []
    try:
        discovered = await runtime.sitemap.discover(homepage, service.robots.sitemaps)
        seen = set(registry)
        for url in discovered:
            normalized = normalize_url(url)
            if not normalized or not policy.is_crawlable(normalized):
                continue
            if not service.robots.allowed(normalized):
                continue
            key = dedupe_key(normalized)
            if key and key not in seen and key != home_key:
                seen.add(key)
                sitemap_urls.append(normalized)
    except Exception as exc:
        log.info("estimate_sitemap_failed error=%s", exc)

    measured = [item["tokens"] for item in sampled.values()]
    average_tokens = (
        round(sum(measured) / len(measured))
        if measured
        else max(200, home_tokens)
    )

    def entry_tokens(key: str) -> int:
        if key in sampled:
            return sampled[key]["tokens"]
        return average_tokens

    # Graph nodes: homepage + registry in discovery order, capped for the UI.
    keys = list(registry)[: MAX_GRAPH_NODES - 1]
    retained = set(keys) | {home_key}
    children_count: dict[str, int] = {}
    for entry in registry.values():
        parent = dedupe_key(entry.get("source", ""))
        if parent:
            children_count[parent] = children_count.get(parent, 0) + 1

    nodes = [
        EstimateNode(
            id=home_key,
            url=home.final_url or homepage,
            title=home.title or homepage,
            depth=0,
            sampled=True,
            characters=len(home.text),
            estimated_tokens=home_tokens,
            out_links=children_count.get(home_key, len(home.links)),
        )
    ]
    for key in keys:
        entry = registry[key]
        info = sampled.get(key)
        nodes.append(
            EstimateNode(
                id=key,
                url=entry["url"],
                title=(info or {}).get("title", ""),
                depth=int(entry.get("depth", 1)),
                sampled=info is not None,
                failed=entry.get("status") == "failed",
                characters=(info or {}).get(
                    "characters", round(average_tokens * 3.6)
                ),
                estimated_tokens=entry_tokens(key),
                out_links=children_count.get(key, 0),
            )
        )
    edges = []
    for key in keys:
        parent = dedupe_key(registry[key].get("source", ""))
        if parent and parent in retained:
            edges.append(EstimateEdge(source=parent, target=key))

    # Price each tier against the same map, in actual crawl queue order.
    base_defaults, _ = runtime.storage.load_defaults()
    profiles: list[ExtractionProfile] = []
    for spec in PROFILE_SPECS:
        profile_options = base_defaults.model_copy(update=spec["overrides"])
        selected_tokens = home_tokens
        pages = 1
        if profile_options.discover_sitemaps:
            selected_tokens += len(sitemap_urls) * average_tokens
            pages += min(len(sitemap_urls), profile_options.max_pages - 1)
        for key, entry in registry.items():
            if pages >= profile_options.max_pages:
                break
            if int(entry.get("depth", 1)) > profile_options.max_depth:
                continue
            if entry.get("status") == "failed":
                continue
            selected_tokens += entry_tokens(key) + 25
            pages += 1
        low, high, route = _profile_time(
            pages, profile_options, cached_pages=len(sampled) + 1
        )
        profiles.append(
            ExtractionProfile(
                key=spec["key"],
                label=spec["label"],
                description=spec["description"],
                options=profile_options,
                pages=pages,
                estimated_tokens=selected_tokens,
                route=route,
                chunks=0,
                time_low_seconds=low,
                time_high_seconds=high,
                features=spec["features"],
            )
        )

    notes = [
        f"Measured {len(sampled) + 1} page(s); sizes for other pages are extrapolated from the sample.",
        "Synthesis is deterministic NLP (no model calls); time ranges cover crawling and extraction only.",
        "Estimates assume the crawl starts soon after this preview, so sampled pages come from cache.",
    ]
    if failed_samples:
        notes.append(f"{failed_samples} sampled page(s) failed and were excluded from sizing.")
    if len(registry) > len(keys):
        notes.append(
            f"The map shows the first {len(keys)} discovered links; {len(registry) - len(keys)} more are counted in the totals."
        )

    return SiteEstimateResponse(
        homepage_url=homepage,
        sampled_pages=len(sampled) + 1,
        failed_samples=failed_samples,
        discovered_links=len(registry),
        sitemap_urls=len(sitemap_urls),
        nodes=nodes,
        edges=edges,
        nodes_truncated=max(0, len(registry) - len(keys)),
        profiles=profiles,
        notes=notes,
        duration_seconds=round(time.perf_counter() - started, 2),
    )
