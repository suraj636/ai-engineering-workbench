from backend.services.nav_service import (
    extract_nav_sections,
    label_for_url,
    order_for_url,
    section_for_url,
)

BASE = "https://example.test/"

MENU_HTML = """
<header>
  <div class="site-menu">
    <ul>
      <li><a href="/services">Services</a>
        <ul>
          <li><a href="/services/ai">AI services</a></li>
          <li><a href="/services/data">Data services</a></li>
        </ul>
      </li>
      <li><a href="/solutions">Solutions</a>
        <ul>
          <li><a href="/solutions/retail">Retail</a></li>
        </ul>
      </li>
      <li><a href="/contact">Contact</a></li>
    </ul>
  </div>
</header>
"""


def test_extracts_top_level_sections_and_child_links() -> None:
    sections = extract_nav_sections(MENU_HTML, BASE)

    assert [section["label"] for section in sections] == [
        "Services",
        "Solutions",
        "Contact",
    ]
    services = sections[0]
    assert services["url"] == "https://example.test/services"
    assert [link["label"] for link in services["links"]] == [
        "Services",
        "AI services",
        "Data services",
    ]
    assert sections[1]["links"][1] == {
        "label": "Retail",
        "url": "https://example.test/solutions/retail",
    }


def test_matches_pages_to_sections_by_exact_url_and_prefix() -> None:
    sections = extract_nav_sections(MENU_HTML, BASE)

    assert section_for_url("https://example.test/services/ai", sections) == 0
    assert section_for_url("https://example.test/services/ai/team", sections) == 0
    assert section_for_url("https://example.test/solutions/retail", sections) == 1
    assert section_for_url("https://example.test/contact", sections) == 2
    assert section_for_url("https://example.test/unlisted", sections) is None

    assert order_for_url("https://example.test/services/ai", sections) == 1
    assert label_for_url("https://example.test/services/ai", sections) == "AI services"
    assert label_for_url("https://example.test/unlisted", sections) == ""


def test_flat_navigation_keeps_the_plain_depth_tree() -> None:
    flat = (
        "<nav><ul>"
        "<li><a href='/about'>About</a></li>"
        "<li><a href='/contact'>Contact</a></li>"
        "</ul></nav>"
    )
    assert extract_nav_sections(flat, BASE) == []


def test_ignores_external_and_placeholder_links() -> None:
    html = (
        "<div class='main-menu'><ul>"
        "<li><a href='/services'>Services</a><ul>"
        "<li><a href='#'>Placeholder</a></li>"
        "<li><a href='https://outside.test/page'>Outside</a></li>"
        "<li><a href='/services/ai'>AI</a></li>"
        "</ul></li>"
        "<li><a href='/contact'>Contact</a></li>"
        "</ul></div>"
    )
    sections = extract_nav_sections(html, BASE)
    urls = [link["url"] for link in sections[0]["links"]]
    assert urls == ["https://example.test/services", "https://example.test/services/ai"]
