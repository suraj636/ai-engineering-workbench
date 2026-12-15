from __future__ import annotations

from app.policy import Policy, PolicyConfig


def test_policy_allows_public_web_urls() -> None:
    policy = Policy()
    assert policy.validate_url("https://openai.com/research/index/") == (True, "ok")
    assert policy.validate_url("http://example.com/blog/post") == (True, "ok")


def test_policy_blocks_private_and_unsupported_urls() -> None:
    policy = Policy()
    blocked = [
        "http://localhost:8010/feedback/x",
        "http://127.0.0.1:8010/",
        "http://10.0.0.5/admin",
        "http://192.168.1.10/secret",
        "http://169.254.169.254/latest/meta-data/",
        "http://metadata.google.internal/",
        "https://[::1]/",
        "ftp://example.com/file",
        "file:///C:/Windows/win.ini",
        "https://user:password@example.com/",
        "https://printer.local/status",
    ]
    for url in blocked:
        allowed, reason = policy.validate_url(url)
        assert allowed is False, url
        assert reason != "ok", url


def test_policy_budget_defaults_are_enforceable() -> None:
    policy = Policy(PolicyConfig(max_llm_calls_per_hour=2, max_emails_per_hour=3, max_retries_per_article=2))
    assert policy.config.max_llm_calls_per_hour == 2
    assert policy.config.max_emails_per_hour == 3
    assert policy.config.max_retries_per_article == 2
