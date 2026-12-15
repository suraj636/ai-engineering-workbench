from __future__ import annotations

import pytest

from app.config import PROJECT_ROOT, Settings, load_sources
from app.llm import LLMError, create_llm


def test_default_digest_range_is_six_to_ten() -> None:
    settings = Settings(_env_file=None)
    assert settings.digest_min_articles == 6
    assert settings.digest_max_articles == 10
    assert settings.digest_include_alerts is True


def test_provider_models_resolve_per_provider_and_task() -> None:
    openai_settings = Settings(_env_file=None, llm_provider="openai")
    assert openai_settings.alert_model == "gpt-4.1-mini"
    assert openai_settings.digest_model == "gpt-4.1-mini"
    overridden = Settings(
        _env_file=None,
        llm_provider="openai",
        openai_alert_model="gpt-alert",
        openai_digest_model="gpt-digest",
    )
    assert overridden.alert_model == "gpt-alert"
    assert overridden.digest_model == "gpt-digest"

    claude = Settings(_env_file=None, llm_provider="claude")
    assert claude.llm_provider == "anthropic"
    assert claude.alert_model == "claude-sonnet-4-5"
    assert claude.active_provider == "anthropic"

    auto_openai = Settings(
        _env_file=None,
        llm_provider="auto",
        opencode_api_key="",
        openai_api_key="sk-test",
        anthropic_api_key="",
    )
    assert auto_openai.resolved_provider() == "openai"
    auto_anthropic = Settings(
        _env_file=None,
        llm_provider="auto",
        opencode_api_key="",
        openai_api_key="",
        anthropic_api_key="sk-ant-test",
    )
    assert auto_anthropic.resolved_provider() == "anthropic"
    assert auto_anthropic.digest_model == "claude-sonnet-4-5"


def test_create_llm_supports_all_providers() -> None:
    assert create_llm(Settings(_env_file=None, llm_provider="mock")).provider_name == "mock"
    assert (
        create_llm(Settings(_env_file=None, llm_provider="opencode_go", opencode_api_key="test")).provider_name
        == "opencode_go"
    )
    assert (
        create_llm(Settings(_env_file=None, llm_provider="openai", openai_api_key="test")).provider_name
        == "openai"
    )
    assert (
        create_llm(Settings(_env_file=None, llm_provider="claude", anthropic_api_key="test")).provider_name
        == "anthropic"
    )
    with pytest.raises(LLMError):
        create_llm(Settings(_env_file=None, llm_provider="openai", openai_api_key=""))
    with pytest.raises(LLMError):
        create_llm(Settings(_env_file=None, llm_provider="anthropic", anthropic_api_key=""))


def test_default_sources_match_the_requested_groups() -> None:
    sources = load_sources(PROJECT_ROOT / "config" / "sources.yaml")
    assert [source.id for source in sources.alerts] == [
        "anthropic",
        "openai",
        "livekit",
        "pipecat",
        "gemini",
        "deepmind",
        "meta",
        "muse",
    ]
    assert [source.id for source in sources.digests] == ["alphasignal", "dailydoseofds"]
    assert all(source.feed_url or source.url for source in [*sources.alerts, *sources.digests])
    by_id = {source.id: source for source in sources.alerts}
    assert "https://openai.com/research/index/" in by_id["openai"].pages
    assert by_id["openai"].title_selector == "div > div"
    assert "https://deepmind.google/research/" in by_id["deepmind"].pages
    assert "https://www.anthropic.com/research" in by_id["anthropic"].pages
