from __future__ import annotations

import httpx
import pytest

from app.config import SourceConfig
from app.fetchers import Fetcher, PolicyViolationError
from app.utils import canonicalize_url

from .conftest import make_settings

RSS = b"""<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0"><channel><title>Beta Notes</title><link>https://beta.example/</link>
<item>
  <title>First post</title>
  <link>https://beta.example/p/first-post/?utm_source=rss&amp;utm_medium=feed</link>
  <pubDate>Tue, 15 Dec 2026 10:00:00 GMT</pubDate>
  <description><![CDATA[<p>A short description with <strong>details</strong>.</p>]]></description>
</item>
<item>
  <title>Second post</title>
  <link>https://beta.example/p/second-post</link>
  <pubDate>Mon, 14 Dec 2026 10:00:00 GMT</pubDate>
  <description>Another summary.</description>
</item>
</channel></rss>"""

HTML_INDEX = """<!doctype html><html><body>
  <a href="/blog/first-post"><h3>First post</h3></a>
  <a href="/blog/second-post"><h3>Second post</h3></a>
  <a href="/blog?page=2">Older posts</a>
  <a href="/about">About</a>
  <a href="https://other.example/blog/outside">Outside</a>
</body></html>"""

HTML_ARTICLE = """<!doctype html><html><body>
  <nav>Navigation noise should be removed from the article.</nav>
  <article>
    <h1>First post</h1>
    <p>This is the first substantive paragraph of the article with concrete numbers and benchmark details.</p>
    <p>This second paragraph explains the system architecture and the trade-offs in a production deployment.</p>
    <ul><li>A useful bullet point with implementation detail and enough text to be kept.</li></ul>
  </article>
  <footer>Footer noise.</footer>
</body></html>"""


def test_canonicalize_url_strips_tracking_and_fragment() -> None:
    assert (
        canonicalize_url("https://WWW.Example.com/Post/?utm_source=x&b=2&a=1#section")
        == "https://example.com/Post?a=1&b=2"
    )


def test_feed_discovery_and_article_extraction(tmp_path) -> None:
    requests: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(str(request.url))
        if str(request.url) == "https://beta.example/feed.xml":
            return httpx.Response(200, content=RSS, headers={"content-type": "application/xml"})
        if str(request.url).startswith("https://beta.example/p/first-post"):
            return httpx.Response(200, text=HTML_ARTICLE)
        return httpx.Response(404)

    settings = make_settings(tmp_path)
    client = httpx.Client(transport=httpx.MockTransport(handler), follow_redirects=True)
    fetcher = Fetcher(settings, client=client)
    source = SourceConfig(
        id="beta",
        name="Beta Notes",
        url="https://beta.example/",
        feed_url="https://beta.example/feed.xml",
    )
    entries = fetcher.discover(source)
    assert [entry.title for entry in entries] == ["First post", "Second post"]
    assert entries[0].canonical_url == "https://beta.example/p/first-post"
    assert entries[0].summary == "A short description with details."
    assert entries[0].published_at is not None
    assert entries[0].published_at.year == 2026

    article = fetcher.fetch_article(entries[0])
    assert "first substantive paragraph" in article.text
    assert "trade-offs" in article.text
    assert "Navigation noise" not in article.text
    assert "Footer noise" not in article.text
    fetcher.close()


def test_html_discovery_filters_links_and_uses_headings(tmp_path) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, text=HTML_INDEX)

    settings = make_settings(tmp_path, max_article_chars=1000)
    client = httpx.Client(transport=httpx.MockTransport(handler))
    fetcher = Fetcher(settings, client=client)
    source = SourceConfig(
        id="alpha",
        name="Alpha Blog",
        url="https://alpha.example/blog",
        include_regex=r"^/blog/[^/?#]+$",
    )
    entries = fetcher.discover(source)
    assert [entry.title for entry in entries] == ["First post", "Second post"]
    assert [entry.canonical_url for entry in entries] == [
        "https://alpha.example/blog/first-post",
        "https://alpha.example/blog/second-post",
    ]
    fetcher.close()


def test_html_discovery_reads_extra_pages_with_title_selector(tmp_path) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if str(request.url) == "https://alpha.example/news":
            return httpx.Response(200, text='<a href="/news/post-1"><h3>News post</h3></a>')
        if str(request.url) == "https://alpha.example/research/index/":
            return httpx.Response(
                200,
                text=(
                    '<a href="/index/paper-1" aria-label="Paper 1 - Research - Dec 1, 2026">'
                    "<div><div>Paper One Title</div><p>A long description that is not the title.</p></div></a>"
                ),
            )
        return httpx.Response(404)

    settings = make_settings(tmp_path)
    client = httpx.Client(transport=httpx.MockTransport(handler))
    fetcher = Fetcher(settings, client=client)
    source = SourceConfig(
        id="alpha",
        name="Alpha News & Research",
        url="https://alpha.example/news",
        pages=["https://alpha.example/research/index/"],
        title_selector="div > div",
        include_regex=r"^/(news|index)/[^/?#]+$",
    )
    entries = fetcher.discover(source)
    assert [entry.title for entry in entries] == ["News post", "Paper One Title"]
    assert entries[1].url == "https://alpha.example/index/paper-1"
    fetcher.close()


def test_html_discovery_uses_deepmind_event_title_and_skips_unsafe_links(tmp_path) -> None:
    html = (
        '<article><a class="card__overlay-link" aria-hidden="true" '
        'data-event-content-name="Genie 4: A new generation of world simulation - Learn more" '
        'href="/blog/genie-4-a-new-generation-of-world-simulation/" aria-label="Learn more Genie 4"></a></article>'
        '<a href="http://127.0.0.1/private">Private</a>'
    )

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, text=html)

    settings = make_settings(tmp_path)
    client = httpx.Client(transport=httpx.MockTransport(handler))
    fetcher = Fetcher(settings, client=client)
    source = SourceConfig(
        id="deepmind",
        name="DeepMind",
        url="https://deepmind.google/research/",
        include_regex=r"^/(blog|research)/[^/?#]+/?$",
    )
    entries = fetcher.discover(source)
    assert [entry.title for entry in entries] == ["Genie 4: A new generation of world simulation"]
    fetcher.close()


def test_fetcher_blocks_private_source_urls(tmp_path) -> None:
    settings = make_settings(tmp_path)
    fetcher = Fetcher(settings, client=httpx.Client(transport=httpx.MockTransport(lambda request: httpx.Response(200))))
    source = SourceConfig(id="local", name="Local", url="http://127.0.0.1:8010/private")
    with pytest.raises(PolicyViolationError):
        fetcher.discover(source)
    fetcher.close()
