from backend.services import content_synthesis
from backend.services.knowledgebase_service import finalize_markdown


def _page(url, title, text):
    return {"url": url, "final_url": url, "title": title, "text": text, "markdown": text}


def test_synthesis_filters_junk_dedupes_and_normalizes_headings() -> None:
    pages = [
        _page(
            "https://example.test/",
            "Example home",
            "# Example home\n\nWelcome to Example Works.\n\n"
            "Cookie preferences\n\n[Home](/)\n[Products](/p)\n[About](/a)\n\n"
            "The starter kit costs $24 and ships in 3 days.\n\nSign in",
        ),
        _page(
            "https://example.test/shipping",
            "Shipping",
            "## Shipping\n\nOrders ship in 3 business days.\n\n"
            "We use cookies to improve your experience.\n\n"
            "The starter kit costs $24 and ships in 3 days.",
        ),
    ]
    body, stats = content_synthesis.synthesize_knowledgebase(pages)
    document = finalize_markdown(
        body, homepage="https://example.test/", pages=pages
    )

    # junk and menu blocks removed
    assert "Cookie preferences" not in document
    assert "Sign in" not in document
    assert "We use cookies" not in document
    assert "[Products](/p)" not in document
    # cross-page duplicate sentence collapsed
    assert document.count("costs $24") == 1
    # page sections with sources
    assert "## Example home" in document and "Source: https://example.test/" in document
    assert "## Shipping" in document and "Source: https://example.test/shipping" in document
    # page H1 demoted under its section heading
    assert "\n# " not in document.replace(document.split("\n", 1)[0], "", 1)
    # single top-level H1 from finalize
    assert len([line for line in document.splitlines() if line.startswith("# ")]) == 1
    assert stats["pages_used"] == 2
    assert stats["filtered_blocks"] + stats["filtered_lines"] >= 2


def test_synthesis_respects_char_cap_and_keeps_facts() -> None:
    body_text = (
        "# Deep page\n\n" + "Filler without specifics. " * 120
        + "\n\nThe enterprise plan costs $1,999 per month.\n\n" + "More filler. " * 120
    )
    pages = [_page("https://example.test/deep", "Deep page", body_text)]
    body, _ = content_synthesis.synthesize_knowledgebase(pages, char_cap=400)
    assert "$1,999" in body
    assert "## Deep page" in body
    assert "Source: https://example.test/deep" in body
    # the section body stays within the cap
    section_body = body.split("Source: https://example.test/deep\n\n", 1)[1]
    assert len(section_body) <= 400


def test_synthesis_groups_pages_by_homepage_navigation() -> None:
    nav = [
        {
            "key": "services",
            "label": "Services",
            "url": "https://example.test/services",
            "links": [
                {"label": "Services", "url": "https://example.test/services"},
                {"label": "AI services", "url": "https://example.test/services/ai"},
            ],
        },
        {
            "key": "solutions",
            "label": "Solutions",
            "url": "https://example.test/solutions",
            "links": [
                {"label": "Solutions", "url": "https://example.test/solutions"},
                {"label": "Retail", "url": "https://example.test/solutions/retail"},
            ],
        },
    ]
    home = _page(
        "https://example.test/",
        "Example home",
        "# Example home\n\nExample Works builds field tools for distributed teams.\n",
    )
    home["depth"] = 0
    home["nav_sections"] = nav
    services = _page(
        "https://example.test/services/ai",
        "AI services",
        "# AI services\n\nOur AI services help teams automate repetitive review work.\n",
    )
    services["depth"] = 1
    retail = _page(
        "https://example.test/solutions/retail",
        "Retail",
        "# Retail\n\nRetail teams use the platform to coordinate store operations.\n",
    )
    retail["depth"] = 1

    body, stats = content_synthesis.synthesize_knowledgebase([home, services, retail])
    document = finalize_markdown(
        body, homepage="https://example.test/", pages=[home, services, retail]
    )

    assert stats["pages_used"] == 3
    assert "## Site map" in document
    assert "  - [AI services](https://example.test/services/ai)" in document
    assert "## Home" in document and "### Example home" in document
    assert "## Services" in document and "### AI services" in document
    assert "## Solutions" in document and "### Retail" in document
    assert document.index("## Services") < document.index("### AI services")
    assert document.index("## Solutions") < document.index("### Retail")
    assert len([line for line in document.splitlines() if line.startswith("# ")]) == 1


def test_sentence_split_falls_back_without_nltk() -> None:
    sentences = content_synthesis.sentence_split("Costs $24. Ships in 3 days.")
    assert len(sentences) >= 2


def test_synthesis_drops_promo_teasers_and_banner_links() -> None:
    page = {
        "url": "https://example.test/",
        "title": "Example",
        "text": (
            "# Example\n\n"
            "[Great Place to Work](https://example.test/award)\n\n"
            "OUR LOGO HAS EVOLVED.\nSame Vision.\nSharper Expression.\nLearn more\n\n"
            "Grazitti Named a Leader\nin NelsonHall NEAT 2026\n"
            "Recognized for Salesforce Marketing\nCloud Services Excellence\nLearn more\n\n"
            "We build practical tools for field teams since 2019.\n"
            "The starter plan costs $24 per month and includes 10 seats.\n"
        ),
    }
    body, _ = content_synthesis.synthesize_knowledgebase([page])
    assert "Great Place to Work" not in body
    assert "LOGO HAS EVOLVED" not in body
    assert "Cloud Services Excellence" not in body
    assert "practical tools" in body
    # short lines that carry facts are kept
    assert "$24" in body
