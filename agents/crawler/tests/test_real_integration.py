"""Real-browser integration test: local site -> Crawl4AI -> NLP synthesis.

This is the end-to-end guard for the actual pipeline (no fake crawler, no
model). It is skipped when Chromium is unavailable, and it asserts the things
that matter for a real crawl: traversal, clean Markdown, sources, graph, and a
reasonable wall-clock time.
"""

from __future__ import annotations

import json
import sys
import threading
import time
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import crawl_url
from backend.config import Settings
from backend.runtime import AppRuntime
from main import create_app

PAGES = {
    "index.html": (
        "Harbor Coffee Roasters",
        "<h1>Harbor Coffee Roasters</h1>"
        "<p>Harbor Coffee Roasters is a small-batch roastery founded in 2019 in Pune. "
        "We ship across India within 3 business days. Our flagship Harbor Blend costs "
        "Rs 450 for 250 g. Wholesale orders above 5 kg get a 15 percent discount. "
        "Contact us at hello@harborcoffee.example or call +91 20 5555 0199.</p>"
        "<p><a href='/beans.html'>Our beans</a> <a href='/shipping.html'>Shipping</a> "
        "<a href='/wholesale.html'>Wholesale</a></p>",
    ),
    "beans.html": (
        "Our beans",
        "<h1>Our beans</h1><p>We source arabica from Chikmagalur at 1400 m and robusta "
        "from Coorg. The Harbor Blend is 70 percent arabica and 30 percent robusta, "
        "roasted medium-dark. Single-origin Chikmagalur costs Rs 620 for 250 g. All "
        "bags carry a roast date and a best-before window of 90 days.</p>"
        "<p><a href='/brew.html'>Brewing guide</a></p>",
    ),
    "shipping.html": (
        "Shipping and returns",
        "<h1>Shipping and returns</h1><p>Standard shipping costs Rs 60 and is free for "
        "orders above Rs 999. Delivery takes 3 business days in metro cities and up to "
        "6 days elsewhere. Unopened bags can be returned within 14 days for a full "
        "refund.</p>",
    ),
    "wholesale.html": (
        "Wholesale",
        "<h1>Wholesale</h1><p>Wholesale orders above 5 kg get a 15 percent discount and "
        "ship within 5 business days. Contact wholesale@harborcoffee.example.</p>",
    ),
    "brew.html": (
        "Brewing guide",
        "<h1>Brewing guide</h1><p>Use 15 g of coffee per 250 ml of water at 94 C. Bloom "
        "for 30 seconds, then pour in three stages. Total brew time is about 3 minutes.</p>",
    ),
}

NAV = (
    "<nav><ul>"
    "<li><a href='/'>Home</a></li>"
    "<li><a href='/beans.html'>Coffee</a><ul>"
    "<li><a href='/beans.html'>Our beans</a></li>"
    "<li><a href='/brew.html'>Brewing guide</a></li>"
    "</ul></li>"
    "<li><a href='/shipping.html'>Support</a><ul>"
    "<li><a href='/shipping.html'>Shipping and returns</a></li>"
    "<li><a href='/wholesale.html'>Wholesale</a></li>"
    "</ul></li>"
    "</ul></nav>"
    "<p>We use cookies to improve your experience. Cookie preferences</p>"
)


class _QuietHandler(SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


@pytest.fixture(scope="module")
def local_site():
    import tempfile

    root = Path(tempfile.mkdtemp(prefix="sitewright-real-"))
    for name, (title, body) in PAGES.items():
        (root / name).write_text(
            f"<!doctype html><html><head><title>{title}</title></head>"
            f"<body>{NAV}{body}{NAV}</body></html>",
            encoding="utf-8",
        )
    server = ThreadingHTTPServer(
        ("127.0.0.1", 0), partial(_QuietHandler, directory=str(root))
    )
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        yield f"http://127.0.0.1:{server.server_port}/"
    finally:
        server.shutdown()
        server.server_close()


def test_real_crawl_produces_clean_markdown_and_live_graph(local_site, tmp_path) -> None:
    settings = Settings(
        data_dir=tmp_path / "data",
        inline_jobs=True,
        respect_robots=False,
        discover_sitemaps=False,
        page_retries=0,
        crawl_delay_seconds=0,
        text_mode=True,
    )
    runtime = AppRuntime(settings)
    with TestClient(create_app(runtime)) as client:
        ready = client.get("/api/health/ready").json()
        components = {item["name"]: item for item in ready["components"]}
        if not components.get("crawl4ai", {}).get("ready"):
            pytest.skip("Crawl4AI browser is unavailable in this environment")

        started = time.perf_counter()
        response = client.post(
            "/api/crawl/start",
            json={
                "homepage_url": local_site,
                "options": {
                    "max_depth": 1,
                    "max_pages": 6,
                    "concurrency": 3,
                    "discover_sitemaps": False,
                },
            },
        )
        assert response.status_code == 202
        job_id = response.json()["job_id"]
        status = client.get(f"/api/crawl/{job_id}/status").json()
        elapsed = time.perf_counter() - started

        assert status["status"] == "completed", status
        assert status["route"] == "nlp"
        assert status["progress"]["crawled"] >= 4
        assert elapsed < 120, f"crawl took {elapsed:.1f}s"

        graph = status["graph"]
        assert len(graph) >= 4
        assert any(node["depth"] == 0 for node in graph)
        assert any(node["parent"] for node in graph)
        assert any(node.get("kind") == "section" for node in graph)
        sections = [node["title"] for node in graph if node.get("kind") == "section"]
        assert "Coffee" in sections and "Support" in sections
        edges = {(node["parent"], node["id"]) for node in graph if node["parent"]}
        assert edges

        knowledge = client.get(f"/api/crawl/{job_id}/knowledgebase")
        assert knowledge.status_code == 200
        markdown = knowledge.json()["markdown"]
        assert markdown.count("\n# ") == 0
        assert len([line for line in markdown.splitlines() if line.startswith("# ")]) == 1
        assert "## Site map" in markdown
        assert "## Coffee" in markdown and "## Support" in markdown
        assert "### Our beans" in markdown
        # facts and sources survive
        assert "Rs 450" in markdown and "Rs 620" in markdown and "Rs 60" in markdown
        assert "harborcoffee.example" in markdown
        for page in ("/beans.html", "/shipping.html", "/wholesale.html"):
            assert page in markdown, page
        # chrome filtered
        assert "Cookie preferences" not in markdown
        assert "We use cookies" not in markdown

        files = list((tmp_path / "data" / "knowledgebases").glob("*.md"))
        assert len(files) == 1
        assert len(markdown.split()) > 60


def test_cli_runner_saves_markdown_and_tree_graph(
    local_site, tmp_path, monkeypatch
) -> None:
    """The one-file runner must produce both artifacts from a URL argument."""
    out = tmp_path / "out"
    monkeypatch.setenv("BYPASS_CACHE", "true")
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "crawl_url.py",
            local_site,
            "--level",
            "minimal",
            "--max-pages",
            "6",
            "--out",
            str(out),
            "--data-dir",
            str(tmp_path / "data"),
        ],
    )

    assert crawl_url.main() == 0

    markdown_files = list(out.glob("*.md"))
    graph_files = list(out.glob("*.graph.json"))
    assert len(markdown_files) == 1
    assert len(graph_files) == 1

    payload = json.loads(graph_files[0].read_text(encoding="utf-8"))
    assert payload["homepage_url"] == local_site
    assert payload["pages_crawled"] >= 4
    assert len(payload["nodes"]) >= 4
    assert any(node["depth"] == 0 for node in payload["nodes"])
    assert any(node["parent"] for node in payload["nodes"])

    markdown = markdown_files[0].read_text(encoding="utf-8")
    assert markdown.startswith("# Knowledgebase:")
    assert "Rs 450" in markdown
    assert "## Sources" in markdown
