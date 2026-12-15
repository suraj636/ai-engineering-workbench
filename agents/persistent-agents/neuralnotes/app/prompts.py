from __future__ import annotations

import json
from pathlib import Path

from .schemas import Entry

ALERT_SCHEMA = """
{
  "title": "string",
  "summary": "1-2 sentence opening summary",
  "one_line": "string",
  "overview": ["2-3 short, precise bullets with only the essential facts"],
  "why_it_matters": "1-2 sentences",
  "tags": ["3-5 lowercase topic tags"]
}
"""

ANALYSIS_SCHEMA = """
{
  "title": "string",
  "thesis": "one-sentence central claim",
  "summary": "2-4 sentence overview",
  "key_concepts": [{"name": "string", "explanation": "string"}],
  "deep_dive": [{"heading": "string", "details": ["bullets with technical specifics"]}],
  "examples_or_code": ["short concrete examples, commands, formulas or code snippets; can be empty"],
  "practical_takeaways": ["bullets"],
  "limitations": ["gaps, caveats, or trade-offs"],
  "interview_questions": ["2-4 questions that test the concepts"],
  "tags": ["3-6 lowercase topic tags"]
}
"""

DIGEST_SCHEMA = """
{
  "title": "string",
  "summary": "2-3 sentence overall summary paragraph that opens the email and gives the big picture",
  "overview": ["3-4 short overall summary bullets"],
  "top_news": [
    {
      "headline": "short news headline",
      "summary": "one-sentence point-form summary",
      "url": "exact source url",
      "source": "source name"
    }
  ],
  "themes": [
    {"heading": "theme heading", "points": ["bullets"], "article_urls": ["exact source url"]}
  ],
  "articles": [
    {
      "title": "exact article title",
      "source": "source name",
      "url": "exact source url",
      "one_line": "one-sentence orientation",
      "key_points": ["2-4 short bullets"],
      "why_it_matters": "1 sentence"
    }
  ],
  "key_takeaways": ["checkbox-style takeaways"],
  "tradeoffs": ["open questions, trade-offs, or limitations"],
  "interview_questions": ["2-4 questions that test the day's concepts"]
}
"""


def load_note_style(path: Path) -> str:
    return Path(path).read_text(encoding="utf-8").strip()


def _common_system(style: str, task: str, schema: str) -> str:
    return (
        f"You are NeuralNotes, an always-on research analyst. {task}\n\n"
        f"Follow this reader's study-note style guide:\n\n{style}\n\n"
        "Ground every claim in the supplied source text. Do not invent facts, numbers, "
        "quotes, or dates. Return ONLY a valid JSON object matching this schema:\n"
        f"{schema}"
    )


def build_alert_prompt(entry: Entry, content: str, memory_context: str, style: str) -> tuple[str, str]:
    system = _common_system(
        style,
        "Write a short, precise alert note for one newly published article. "
        "Keep the summary to 1-2 sentences, the overview to at most 3 bullets, "
        "and avoid filler or background that does not change the headline.",
        ALERT_SCHEMA,
    )
    memory = memory_context.strip() or "No reader feedback yet."
    user = (
        "TASK: ALERT_SUMMARY\n\n"
        f"Source: {entry.source_name}\n"
        f"Title: {entry.title}\n"
        f"URL: {entry.url}\n"
        f"Published: {entry.published_at.isoformat() if entry.published_at else 'unknown'}\n"
        f"Author: {entry.author or 'unknown'}\n\n"
        f"Reader preference memory:\n{memory}\n\n"
        f"Article text:\n{content}\n"
    )
    return system, user


def build_analysis_prompt(entry: Entry, content: str, memory_context: str, style: str) -> tuple[str, str]:
    system = _common_system(
        style,
        "Write a detailed but tight study-note analysis of one article. "
        "Preserve technical specifics and explain the mechanism, not just the headline.",
        ANALYSIS_SCHEMA,
    )
    memory = memory_context.strip() or "No reader feedback yet."
    user = (
        "TASK: ARTICLE_ANALYSIS\n\n"
        f"Source: {entry.source_name}\n"
        f"Title: {entry.title}\n"
        f"URL: {entry.url}\n"
        f"Published: {entry.published_at.isoformat() if entry.published_at else 'unknown'}\n"
        f"Author: {entry.author or 'unknown'}\n\n"
        f"Reader preference memory:\n{memory}\n\n"
        f"Article text:\n{content}\n"
    )
    return system, user


def build_digest_prompt(
    analyses: list[dict],
    date_label: str,
    memory_context: str,
    style: str,
) -> tuple[str, str]:
    system = _common_system(
        style,
        "Synthesize the day's article analyses into one study-note style daily briefing. "
        "Start with an overall summary paragraph and compact overview bullets, then a point-wise "
        "Top News list, then a summarized news card per article with a link for the full deep dive. "
        "Connect related items into themes, keep notes compact but specific, and preserve every source URL.",
        DIGEST_SCHEMA,
    )
    memory = memory_context.strip() or "No reader feedback yet."
    compact = []
    for item in analyses:
        compact.append(
            {
                "source": item.get("source"),
                "title": item.get("title"),
                "url": item.get("url"),
                "published_at": item.get("published_at"),
                "analysis": item.get("analysis"),
            }
        )
    user = (
        "TASK: DAILY_DIGEST\n\n"
        f"Briefing date: {date_label}\n\n"
        f"Reader preference memory:\n{memory}\n\n"
        "Detailed analyses:\n"
        f"{json.dumps(compact, ensure_ascii=False, indent=2)}\n"
    )
    return system, user
