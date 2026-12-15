from __future__ import annotations

from pathlib import Path
from typing import Any

from jinja2 import Environment, FileSystemLoader, select_autoescape

TEMPLATE_DIR = Path(__file__).resolve().parent / "templates"
_env = Environment(
    loader=FileSystemLoader(TEMPLATE_DIR),
    autoescape=select_autoescape(["html", "xml"]),
)
_env.filters["as_list"] = lambda value: value if isinstance(value, list) else ([] if value is None else [value])
_env.filters["clean_list"] = lambda value: [str(item).strip() for item in (value if isinstance(value, list) else []) if str(item).strip()]


def _normalize_alert(summary: dict[str, Any], article: dict[str, Any]) -> dict[str, Any]:
    overview = _list(summary.get("overview")) or _list(summary.get("key_points"))
    one_line = str(summary.get("one_line") or "").strip()
    fallback = one_line or (" ".join(overview[:2]) if overview else "")
    return {
        "title": str(summary.get("title") or article.get("title") or "Untitled update"),
        "summary": str(summary.get("summary") or fallback).strip(),
        "one_line": one_line,
        "overview": overview[:3],
        "why_it_matters": str(summary.get("why_it_matters") or ""),
        "tags": _list(summary.get("tags")),
    }


def _normalize_digest(digest: dict[str, Any], article_meta: list[dict[str, Any]]) -> dict[str, Any]:
    fallback = {item["url"]: item for item in article_meta if item.get("url")}
    articles = []
    seen_urls: set[str] = set()
    for item in digest.get("articles") or []:
        if not isinstance(item, dict):
            continue
        url = str(item.get("url") or "")
        meta = fallback.get(url, {})
        if not url and meta:
            url = str(meta.get("url") or "")
        if url:
            seen_urls.add(url)
        articles.append(
            {
                "title": str(item.get("title") or meta.get("title") or "Untitled article"),
                "source": str(item.get("source") or meta.get("source") or "Source"),
                "url": url,
                "one_line": str(item.get("one_line") or ""),
                "key_points": _list(item.get("key_points")),
                "why_it_matters": str(item.get("why_it_matters") or ""),
            }
        )
    for url, meta in fallback.items():
        if url in seen_urls:
            continue
        articles.append(
            {
                "title": str(meta.get("title") or "Untitled article"),
                "source": str(meta.get("source") or "Source"),
                "url": url,
                "one_line": "Covered in the detailed analysis saved with this briefing.",
                "key_points": [],
                "why_it_matters": "",
            }
        )
    top_news = []
    for item in digest.get("top_news") or []:
        if not isinstance(item, dict):
            continue
        url = str(item.get("url") or "")
        meta = fallback.get(url, {})
        top_news.append(
            {
                "headline": str(item.get("headline") or item.get("title") or meta.get("title") or "Untitled story"),
                "summary": str(item.get("summary") or item.get("one_line") or ""),
                "url": url or str(meta.get("url") or ""),
                "source": str(item.get("source") or meta.get("source") or "Source"),
            }
        )
    if not top_news:
        top_news = [
            {
                "headline": article["title"],
                "summary": article["one_line"],
                "url": article["url"],
                "source": article["source"],
            }
            for article in articles[:6]
        ]
    themes = []
    for theme in digest.get("themes") or []:
        if isinstance(theme, dict):
            themes.append(
                {
                    "heading": str(theme.get("heading") or "Theme"),
                    "points": _list(theme.get("points")),
                    "article_urls": _list(theme.get("article_urls")),
                }
            )
    overview = _list(digest.get("overview"))
    summary = str(digest.get("summary") or "").strip()
    if not summary:
        summary = " ".join(overview) if overview else (
            f"Today's briefing distils {len(articles)} new article(s) into short notes, key takeaways, and links to the full deep dives."
        )
    return {
        "title": str(digest.get("title") or "NeuralNotes Daily Briefing"),
        "summary": summary,
        "overview": overview,
        "top_news": top_news,
        "themes": themes,
        "articles": articles,
        "key_takeaways": _list(digest.get("key_takeaways")),
        "tradeoffs": _list(digest.get("tradeoffs")),
        "interview_questions": _list(digest.get("interview_questions")),
    }


def _list(value: Any) -> list[str]:
    if value is None:
        return []
    if isinstance(value, list):
        return [str(item).strip() for item in value if str(item).strip()]
    text = str(value).strip()
    return [text] if text else []


def _reading_time(digest: dict[str, Any], article_count: int) -> str:
    chunks = [digest.get("summary", ""), *digest.get("overview", [])]
    for item in digest.get("articles", []):
        chunks.extend([item.get("one_line", ""), *item.get("key_points", []), item.get("why_it_matters", "")])
    words = len(" ".join(str(chunk) for chunk in chunks).split())
    minutes = max(2, round(words / 190))
    return f"{minutes} min read"


def render_alert(
    summary: dict[str, Any],
    article: dict[str, Any],
    date_label: str,
    feedback_url: str,
    *,
    reader_name: str = "there",
    reading_time: str = "1 min read",
) -> tuple[str, str, str]:
    data = _normalize_alert(summary, article)
    article_view = {
        **article,
        "source_name": article.get("source_name") or article.get("source") or "Source",
        "author": article.get("author") or "",
    }
    context = {
        "data": data,
        "article": article_view,
        "date_label": date_label,
        "feedback_url": feedback_url,
        "reader_name": reader_name,
        "reading_time": reading_time,
    }
    subject = f"NeuralNotes Alert — {data['title']}"
    html = _env.get_template("email_alert.html").render(**context)
    text = _render_alert_text(data, article_view, date_label, feedback_url, reader_name)
    return subject, html, text


def _render_alert_text(
    data: dict[str, Any], article: dict[str, Any], date_label: str, feedback_url: str, reader_name: str
) -> str:
    lines = [
        "NEURALNOTES / NEW POST ALERT",
        date_label,
        "",
        data["title"],
        "",
        data["summary"],
    ]
    if data["overview"]:
        lines.extend(["", "Overview"])
        lines.extend(f"- {item}" for item in data["overview"])
    if data["why_it_matters"]:
        lines.extend(["", "Why it matters", data["why_it_matters"]])
    lines.extend(
        [
            "",
            f"Read the full article: {article.get('url', '')}",
            "",
            "--",
            "Feedback slip: tell the editor what worked and what to avoid next time.",
            feedback_url,
        ]
    )
    return "\n".join(lines)


def render_digest(
    digest: dict[str, Any],
    article_meta: list[dict[str, Any]],
    date_label: str,
    feedback_url: str,
    article_count: int,
    *,
    reader_name: str = "there",
) -> tuple[str, str, str]:
    data = _normalize_digest(digest, article_meta)
    reading_time = _reading_time(data, article_count)
    context = {
        "data": data,
        "date_label": date_label,
        "feedback_url": feedback_url,
        "article_count": article_count,
        "reader_name": reader_name,
        "reading_time": reading_time,
    }
    subject = f"NeuralNotes Briefing — {date_label}"
    html = _env.get_template("email_digest.html").render(**context)
    text = _render_digest_text(data, date_label, feedback_url, article_count, reader_name, reading_time)
    return subject, html, text


def render_detailed_markdown(analyses: list[dict[str, Any]], date_label: str) -> str:
    lines = [
        f"# AI Engineering Detailed Analysis — {date_label}",
        "",
        f"{len(analyses)} article(s) analysed by NeuralNotes.",
        "",
    ]
    for index, item in enumerate(analyses, start=1):
        analysis = item.get("analysis") if isinstance(item.get("analysis"), dict) else {}
        title = analysis.get("title") or item.get("title") or "Untitled article"
        lines.extend(
            [
                f"## {index}. {title}",
                "",
                f"- Source: {item.get('source') or 'Source'}",
                f"- URL: {item.get('url') or ''}",
                f"- Published: {item.get('published_at') or 'unknown'}",
                "",
            ]
        )
        if analysis.get("thesis"):
            lines.extend([f"**Thesis:** {analysis['thesis']}", ""])
        if analysis.get("summary"):
            lines.extend([str(analysis["summary"]), ""])
        concepts = analysis.get("key_concepts") or []
        if concepts:
            lines.append("### Key concepts")
            for concept in concepts:
                if isinstance(concept, dict):
                    lines.append(f"- **{concept.get('name', 'Concept')}** — {concept.get('explanation', '')}")
            lines.append("")
        deep = analysis.get("deep_dive") or []
        if deep:
            lines.append("### Deep dive")
            for block in deep:
                if isinstance(block, dict):
                    lines.append(f"#### {block.get('heading', 'Details')}")
                    for detail in block.get("details") or []:
                        lines.append(f"- {detail}")
                    lines.append("")
        examples = analysis.get("examples_or_code") or []
        if examples:
            lines.append("### Examples / code")
            for example in examples:
                lines.append(f"- `{example}`")
            lines.append("")
        takeaways = analysis.get("practical_takeaways") or []
        if takeaways:
            lines.append("### Practical takeaways")
            lines.extend(f"- [ ] {entry}" for entry in takeaways)
            lines.append("")
        limitations = analysis.get("limitations") or []
        if limitations:
            lines.append("### Limitations / trade-offs")
            lines.extend(f"- {entry}" for entry in limitations)
            lines.append("")
        questions = analysis.get("interview_questions") or []
        if questions:
            lines.append("### Interview questions")
            lines.extend(f"- {entry}" for entry in questions)
            lines.append("")
        lines.extend(["---", ""])
    return "\n".join(lines).strip() + "\n"


def _render_digest_text(
    data: dict[str, Any],
    date_label: str,
    feedback_url: str,
    article_count: int,
    reader_name: str,
    reading_time: str,
) -> str:
    lines = [
        "NEURALNOTES / DAILY BRIEFING",
        date_label,
        "",
        data["title"],
        f"{article_count} article(s) · {reading_time}",
        "",
        f"Hey {reader_name},",
        "",
        data["summary"],
        "",
        f"Detailed analyses: {article_count} article(s)",
    ]
    if data["overview"]:
        lines.extend(["", "Overall Summary"])
        lines.extend(f"- {item}" for item in data["overview"])
    if data["top_news"]:
        lines.extend(["", "Top News"])
        for item in data["top_news"]:
            lines.append(f"- {item['headline']} ({item['source']}): {item['summary']}")
            lines.append(f"  {item['url']}")
    if data["themes"]:
        lines.extend(["", "1. Today's map"])
        for theme in data["themes"]:
            lines.append(theme["heading"])
            lines.extend(f"- {point}" for point in theme["points"])
    if data["articles"]:
        lines.extend(["", "2. Summarized news & deep dives"])
        for index, article in enumerate(data["articles"], start=1):
            lines.append(f"{index}. {article['title']} ({article['source']})")
            if article["one_line"]:
                lines.append(f"   {article['one_line']}")
            lines.extend(f"   - {point}" for point in article["key_points"])
            if article["why_it_matters"]:
                lines.append(f"   Why it matters: {article['why_it_matters']}")
            lines.append(f"   Read the full deep dive: {article['url']}")
    if data["key_takeaways"]:
        lines.extend(["", "3. Key takeaways"])
        lines.extend(f"[ ] {item}" for item in data["key_takeaways"])
    if data["tradeoffs"]:
        lines.extend(["", "4. Trade-offs & open questions"])
        lines.extend(f"- {item}" for item in data["tradeoffs"])
    if data["interview_questions"]:
        lines.extend(["", "5. Interview questions"])
        lines.extend(f"- {item}" for item in data["interview_questions"])
    lines.extend(
        [
            "",
            "--",
            "Feedback slip: tell the editor what worked and what to avoid next time.",
            feedback_url,
        ]
    )
    return "\n".join(lines)
