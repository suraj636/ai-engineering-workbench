from backend.services.knowledgebase_service import finalize_markdown


def test_finalize_guarantees_one_h1_and_source_listing() -> None:
    result = finalize_markdown(
        "# First\n\n# Another title\n\n## Facts\n\nSome source detail.",
        homepage="https://www.example.test/",
        pages=[
            {
                "url": "https://www.example.test/",
                "final_url": "https://www.example.test/",
                "title": "Example",
            }
        ],
    )
    assert len([line for line in result.splitlines() if line.startswith("# ")]) == 1
    assert result.startswith("# First")
    assert "## Another title" in result
    assert "## Sources" in result
    assert "- [Example](https://www.example.test/)" in result


def test_finalize_adds_title_and_deduplicates_sources() -> None:
    pages = [
        {"url": "https://example.test/a", "final_url": "https://example.test/a", "title": "A"},
        {"url": "https://example.test/a", "final_url": "https://example.test/a", "title": "A again"},
        {"url": "https://example.test/b", "final_url": "https://example.test/b", "title": "B"},
        {"url": "https://example.test/f", "error": "failed"},
    ]
    result = finalize_markdown(
        "## A\n\nContent from A.\n\n## B\n\nContent from B.",
        homepage="https://example.test/",
        pages=pages,
    )
    assert result.startswith("# Knowledgebase: example.test")
    assert result.count("https://example.test/a") == 1
    assert "https://example.test/b" in result
    assert "https://example.test/f" not in result
