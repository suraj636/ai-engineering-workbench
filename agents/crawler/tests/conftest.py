from __future__ import annotations

import pytest

from backend.config import Settings
from backend.models.crawler_models import CrawledPage
from backend.runtime import AppRuntime


class FakeCrawler:
    name = "fake"

    def __init__(self) -> None:
        self.pages = {
            "https://example.test/": {
                "title": "Example home",
                "text": (
                    "# Example home\n\n"
                    "Example Works offers a field notebook for $24. The product "
                    "launched in 2025 and weighs 300 g. Our support team answers "
                    "within 2 days. This introductory page contains enough "
                    "specific source information to verify the generated guide. "
                    "Learn about our materials and shipping policies."
                ),
                "links": ["/materials", "/shipping", "/materials?utm_source=home"],
            },
            "https://example.test/materials": {
                "title": "Materials",
                "text": (
                    "# Materials\n\n"
                    "The notebook uses recycled paper with 120 pages and a "
                    "water-resistant cover. Each page is 148 mm by 210 mm. "
                    "The paper is sourced from certified mills and the cover "
                    "contains no animal-derived material. These details are "
                    "provided by the maker as part of its product specification."
                ),
                "links": ["/shipping", "https://outside.test/"],
            },
            "https://example.test/shipping": {
                "title": "Shipping",
                "text": (
                    "# Shipping\n\n"
                    "Orders ship in 3 business days. Standard domestic shipping "
                    "costs $5, while orders over $50 ship free. Returns are "
                    "accepted within 30 days of delivery when items are unused. "
                    "International delivery is estimated at 8 days and excludes "
                    "customs fees."
                ),
                "links": ["/"],
            },
        }

    async def start(self) -> None:
        return None

    async def close(self) -> None:
        return None

    async def health(self) -> tuple[bool, str]:
        return True, "fake crawler ready"

    async def crawl(self, url: str, options) -> CrawledPage:
        del options
        source = self.pages.get(url)
        if source is None:
            return CrawledPage(url=url, final_url=url, error="not found")
        return CrawledPage(
            url=url,
            final_url=url,
            title=source["title"],
            markdown=source["text"],
            text=source["text"],
            links=source["links"],
        )


class EmptySitemap:
    async def discover(self, homepage: str, robots_sitemaps=None) -> list[str]:
        del homepage, robots_sitemaps
        return []


@pytest.fixture
def settings(tmp_path) -> Settings:
    return Settings(
        data_dir=tmp_path / "data",
        frontend_dir=Settings().frontend_dir,
        respect_robots=False,
        discover_sitemaps=False,
        page_retries=0,
        crawl_delay_seconds=0,
        inline_jobs=True,
        default_max_depth=2,
        default_max_pages=10,
    )


@pytest.fixture
def runtime(settings) -> AppRuntime:
    return AppRuntime(
        settings,
        crawler=FakeCrawler(),
        sitemap=EmptySitemap(),
    )
