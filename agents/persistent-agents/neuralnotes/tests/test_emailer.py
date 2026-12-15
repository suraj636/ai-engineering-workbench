from __future__ import annotations

from app.emailer import EmailDeliveryError, Emailer
from app.render import render_alert, render_digest

from .conftest import make_settings


def test_dry_run_email_writes_eml_with_both_parts(tmp_path) -> None:
    settings = make_settings(tmp_path)
    emailer = Emailer(settings)
    summary = {
        "title": "New model release",
        "summary": "A quick alert about a new model release.",
        "one_line": "A compact release note.",
        "overview": [
            "First overview bullet.",
            "Second overview bullet.",
            "Third overview bullet.",
            "Fourth bullet should be trimmed for a short alert.",
        ],
        "why_it_matters": "It changes the deployment trade-off.",
        "tags": ["models"],
    }
    article = {
        "url": "https://example.com/post",
        "title": "New model release",
        "source_name": "Example Blog",
        "author": "Author",
    }
    subject, html, text = render_alert(summary, article, "15 Dec 2026", "http://testserver/feedback/tok")
    assert subject.startswith("NeuralNotes Alert")
    assert "New post alert" in html
    assert "Feedback slip" in html
    assert "http://testserver/feedback/tok" in html
    assert "Open source article" in html
    assert "Read the full article" in html
    assert "Fourth bullet should be trimmed" not in html
    assert "Overview" in text
    assert "Read the full article" in text

    result = emailer.send(subject=subject, html=html, text=text, token="tok")
    assert result.status == "dry_run"
    assert result.artifact_path
    raw = open(result.artifact_path, "rb").read()
    assert b"Subject: NeuralNotes Alert" in raw
    assert b"text/html" in raw
    assert b"Feedback slip" in raw
    assert b"Read the full article" in raw
    assert b"cid:neuralnotes-logo" in raw
    assert b"Content-ID: <neuralnotes-logo>" in raw
    assert b"image/png" in raw


def test_render_digest_includes_feedback_and_articles() -> None:
    digest = {
        "title": "NeuralNotes Daily Briefing",
        "summary": "An opening overall summary paragraph for the briefing.",
        "overview": ["One overview bullet."],
        "top_news": [
            {
                "headline": "KV cache is a product decision",
                "summary": "Memory scales with context and concurrency.",
                "url": "https://beta.example/p/kv-cache",
                "source": "Beta Notes",
            }
        ],
        "themes": [{"heading": "Serving efficiency", "points": ["KV cache matters."], "article_urls": []}],
        "articles": [
            {
                "title": "KV Cache Engineering",
                "source": "Beta Notes",
                "url": "https://beta.example/p/kv-cache",
                "one_line": "A practical walk through KV cache trade-offs.",
                "key_points": ["Memory grows with context."],
                "why_it_matters": "Serving cost depends on it.",
            }
        ],
        "key_takeaways": ["Measure cache hit rate."],
        "tradeoffs": ["Throughput versus latency."],
        "interview_questions": ["When does prefix caching help?"],
    }
    meta = [{"url": "https://beta.example/p/kv-cache", "title": "KV Cache Engineering", "source": "Beta Notes"}]
    subject, html, text = render_digest(digest, meta, "15 Dec 2026", "http://testserver/feedback/tok", 1)
    assert subject == "NeuralNotes Briefing — 15 Dec 2026"
    assert "An opening overall summary paragraph" in html
    assert "Overall Summary" in html
    assert "Top News" in html
    assert "KV cache is a product decision" in html
    assert "Read the full deep dive" in html
    assert "KV Cache Engineering" in html
    assert "Key takeaways" in html
    assert "Feedback slip" in html
    assert "http://testserver/feedback/tok" in text
    assert "Interview questions" in text
    assert "Read the full deep dive: https://beta.example/p/kv-cache" in text


def test_smtp_mode_requires_destination(tmp_path) -> None:
    settings = make_settings(tmp_path, email_mode="smtp", email_to="", smtp_host="smtp.example.com")
    emailer = Emailer(settings)
    try:
        emailer.send(subject="x", html="<p>x</p>", text="x", token="t")
    except EmailDeliveryError as exc:
        assert "EMAIL_TO" in str(exc)
    else:
        raise AssertionError("expected EmailDeliveryError")
