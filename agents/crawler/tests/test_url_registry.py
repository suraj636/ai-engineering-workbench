from backend.services.url_registry import (
    UrlPolicy,
    dedupe_key,
    normalize_url,
    next_pending,
    register_link,
)


def test_normalize_url_removes_tracking_fragments_and_index() -> None:
    assert (
        normalize_url("HTTPS://WWW.Example.test/docs/index.html?utm_source=x&lang=en#part")
        == "https://www.example.test/docs?lang=en"
    )


def test_dedupe_key_folds_www_and_scheme() -> None:
    assert dedupe_key("http://www.example.test/a/") == dedupe_key(
        "https://example.test/a"
    )


def test_policy_rejects_external_files_and_account_routes() -> None:
    policy = UrlPolicy("https://www.example.test")
    assert policy.is_crawlable("https://example.test/about")
    assert not policy.is_crawlable("https://outside.test/about")
    assert not policy.is_crawlable("https://example.test/files/guide.pdf")
    assert not policy.is_crawlable("https://example.test/account/profile")


def test_registry_is_deterministic_and_depth_bounded() -> None:
    registry: dict[str, dict] = {}
    policy = UrlPolicy("https://example.test")
    assert register_link(
        registry,
        "/a?utm_medium=mail",
        base_url="https://example.test/",
        parent_depth=0,
        max_depth=1,
        policy=policy,
        source_url="https://example.test/",
    )
    assert (
        register_link(
            registry,
            "https://www.example.test/a",
            base_url="https://example.test/",
            parent_depth=0,
            max_depth=1,
            policy=policy,
            source_url="https://example.test/",
        )
        is None
    )
    assert (
        register_link(
            registry,
            "/too-deep",
            base_url="https://example.test/a",
            parent_depth=1,
            max_depth=1,
            policy=policy,
            source_url="https://example.test/a",
        )
        is None
    )
    assert next_pending(registry, 1) == ["example.test/a"]
