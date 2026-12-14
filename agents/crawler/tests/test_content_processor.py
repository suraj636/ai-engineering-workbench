from backend.services.content_processor import (
    aggregate_pages,
    estimate_tokens,
    strip_repeated_boilerplate,
)

def test_aggregate_preserves_page_boundaries_and_sources() -> None:
    pages = [
        {
            "url": "https://example.test/",
            "title": "Home",
            "text": "# Home\n\nThe product costs $24.",
        },
        {
            "url": "https://example.test/about",
            "title": "About",
            "text": "# About\n\nFounded in 2025.",
        },
    ]
    result = aggregate_pages(pages)
    assert "## Home\nSource: https://example.test/" in result
    assert "## About\nSource: https://example.test/about" in result
    assert "$24" in result and "2025" in result


def test_repeated_edge_boilerplate_only_removed_from_multiple_pages() -> None:
    footer = "Contact support at help@example.test for assistance"
    pages = [
        {"url": f"https://example.test/{index}", "text": f"# Page {index}\n\n" + "Useful content. " * 20 + f"\n\n{footer}"}
        for index in range(3)
    ]
    result = strip_repeated_boilerplate(pages)
    assert all(footer not in content for content in result.values())
    assert estimate_tokens("Useful content.") > 0


def test_char_cap_trims_model_input_per_page() -> None:
    pages = [
        {"url": f"https://example.test/{index}", "title": f"Page {index}", "text": "Long detail. " * 400}
        for index in range(2)
    ]
    capped = aggregate_pages(pages, remove_boilerplate=False, char_cap=200)
    for url in ("0", "1"):
        body = capped.split(f"Source: https://example.test/{url}\n\n", 1)[1].split("\n\n")[0]
        assert len(body) <= 200
    assert "Source: https://example.test/0" in capped
    assert "Source: https://example.test/1" in capped


def test_char_cap_keeps_headings_and_facts_before_filler() -> None:
    body = (
        "# Pricing\n\n"
        + "Filler paragraph without any numbers at all here. " * 40
        + "\n\nThe bundle costs $24 per unit and launched in 2025.\n\n"
        + "More filler text with no specifics to offer. " * 40
    )
    pages = [{"url": "https://example.test/p", "title": "P", "text": body}]
    capped = aggregate_pages(pages, remove_boilerplate=False, char_cap=400)
    assert "# Pricing" in capped
    assert "$24" in capped
    assert "2025" in capped
    assert len(capped.split("Source: https://example.test/p\n\n", 1)[1]) <= 400
