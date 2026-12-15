from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
from pathlib import Path
from typing import Protocol

from .config import Settings


class LLMError(RuntimeError):
    pass


class LLMClient(Protocol):
    provider_name: str

    def generate(self, *, system: str, user: str, model: str, task_key: str) -> str: ...


class OpenCodeGoLLM:
    provider_name = "opencode_go"

    def __init__(self, settings: Settings):
        if not settings.opencode_api_key:
            raise LLMError("OPENCODE_API_KEY is required for the OpenCode Go provider")
        from openai import OpenAI

        self.settings = settings
        self.client = OpenAI(
            base_url=settings.opencode_base_url,
            api_key=settings.opencode_api_key,
        )

    def generate(self, *, system: str, user: str, model: str, task_key: str) -> str:
        session = "ses_neuralnotes_" + hashlib.sha256(task_key.encode("utf-8")).hexdigest()[:16]
        try:
            response = self.client.chat.completions.create(
                model=model,
                messages=[{"role": "system", "content": system}, {"role": "user", "content": user}],
                temperature=0.2,
                extra_headers={
                    "x-opencode-session": session,
                    "User-Agent": self.settings_user_agent,
                },
            )
        except Exception as exc:  # noqa: BLE001 - normalize provider errors
            raise LLMError(f"OpenCode Go request failed: {exc}") from exc
        content = response.choices[0].message.content if response.choices else ""
        if not content:
            raise LLMError("OpenCode Go returned an empty response")
        return content

    @property
    def settings_user_agent(self) -> str:
        return "neuralnotes/1.0"


class OpenAILLM:
    provider_name = "openai"

    def __init__(self, settings: Settings):
        if not settings.openai_api_key:
            raise LLMError("OPENAI_API_KEY is required for the OpenAI provider")
        from openai import OpenAI

        self.settings = settings
        self.client = OpenAI(
            base_url=settings.openai_base_url,
            api_key=settings.openai_api_key,
        )

    def generate(self, *, system: str, user: str, model: str, task_key: str) -> str:
        resolved_model = model or self.settings.openai_model
        try:
            response = self.client.chat.completions.create(
                model=resolved_model,
                messages=[{"role": "system", "content": system}, {"role": "user", "content": user}],
                temperature=0.2,
                extra_headers={"User-Agent": "neuralnotes/1.0"},
            )
        except Exception as exc:  # noqa: BLE001 - normalize provider errors
            raise LLMError(f"OpenAI request failed: {exc}") from exc
        content = response.choices[0].message.content if response.choices else ""
        if not content:
            raise LLMError("OpenAI returned an empty response")
        return content


class AnthropicLLM:
    provider_name = "anthropic"

    def __init__(self, settings: Settings):
        if not settings.anthropic_api_key:
            raise LLMError("ANTHROPIC_API_KEY is required for the Claude (Anthropic) provider")
        try:
            import anthropic
        except ImportError as exc:  # pragma: no cover - dependency is in requirements.txt
            raise LLMError(
                "The anthropic package is required for Claude. Run: pip install anthropic"
            ) from exc

        self.settings = settings
        kwargs: dict[str, str] = {"api_key": settings.anthropic_api_key}
        if settings.anthropic_base_url:
            kwargs["base_url"] = settings.anthropic_base_url
        self.client = anthropic.Anthropic(**kwargs)

    def generate(self, *, system: str, user: str, model: str, task_key: str) -> str:
        resolved_model = model or self.settings.anthropic_model
        try:
            response = self.client.messages.create(
                model=resolved_model,
                max_tokens=self.settings.anthropic_max_tokens,
                temperature=0.2,
                system=system,
                messages=[{"role": "user", "content": user}],
            )
        except Exception as exc:  # noqa: BLE001 - normalize provider errors
            raise LLMError(f"Anthropic request failed: {exc}") from exc
        parts = []
        for block in getattr(response, "content", []) or []:
            text = getattr(block, "text", None)
            if text:
                parts.append(str(text))
        content = "\n".join(parts).strip()
        if not content:
            raise LLMError("Anthropic returned an empty response")
        return content


class LocalOpenCodeLLM:
    provider_name = "local_opencode"

    def __init__(self, settings: Settings):
        self.settings = settings
        command = shutil.which(settings.local_opencode_command) or settings.local_opencode_command
        if not shutil.which(settings.local_opencode_command) and not os.path.exists(command):
            raise LLMError("the local `opencode` CLI was not found on PATH")
        if os.name == "nt":
            path = Path(command)
            if path.suffix.lower() in {".cmd", ".bat"}:
                direct = path.parent / "node_modules" / "@opencode" / "cli" / "bin" / "opencode.exe"
                if direct.exists():
                    command = str(direct)
        self.command = command

    def generate(self, *, system: str, user: str, model: str, task_key: str) -> str:
        prompt = f"{system}\n\n{user}"
        body = {"prompt": prompt, "model": {"id": model, "providerID": "opencode-go"}}
        data_arg = json.dumps(body)
        if len(data_arg) > 30000:
            overflow = len(data_arg) - 30000
            trimmed = max(1000, len(prompt) - overflow - 200)
            body["prompt"] = prompt[:trimmed] + "\n\n[Input truncated to fit local command-line limits.]"
            data_arg = json.dumps(body)
        try:
            result = subprocess.run(
                [
                    self.command,
                    "api",
                    "post",
                    "/api/experimental/generate/text",
                    "--data",
                    data_arg,
                ],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=self.settings.llm_timeout_seconds,
                check=False,
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise LLMError(f"local OpenCode request failed: {exc}") from exc
        if result.returncode != 0:
            detail = (result.stdout or result.stderr or "").strip()[:500]
            raise LLMError(f"local OpenCode returned exit {result.returncode}: {detail}")
        try:
            payload = json.loads(result.stdout)
            text = payload["data"]["text"]
        except (ValueError, KeyError, TypeError) as exc:
            raise LLMError(f"unexpected local OpenCode response: {result.stdout[:300]}") from exc
        if not text:
            raise LLMError("local OpenCode returned an empty response")
        return text


class MockLLM:
    """Deterministic offline provider for demos and tests."""

    provider_name = "mock"

    def generate(self, *, system: str, user: str, model: str, task_key: str) -> str:
        title_match = re.search(r"^Title:\s*(.+)$", user, re.MULTILINE)
        title = title_match.group(1).strip() if title_match else "Untitled"
        url_match = re.search(r"^URL:\s*(.+)$", user, re.MULTILINE)
        url = url_match.group(1).strip() if url_match else ""
        source_match = re.search(r"^Source:\s*(.+)$", user, re.MULTILINE)
        source = source_match.group(1).strip() if source_match else "Source"
        if "TASK: ALERT_SUMMARY" in user:
            return json.dumps(
                {
                    "title": title,
                    "summary": f"A compact briefing on {title}, written in the reader's study-note style.",
                    "one_line": f"A concise note on {title}.",
                    "overview": [
                        f"{source} published a new update titled \"{title}\".",
                        "The item is summarized here in a short alert note.",
                        "Read the original post for the full details.",
                    ],
                    "why_it_matters": "It is relevant to teams tracking AI product and research releases.",
                    "tags": ["mock"],
                }
            )
        if "TASK: ARTICLE_ANALYSIS" in user:
            return json.dumps(
                {
                    "title": title,
                    "thesis": f"{title} presents one main engineering idea.",
                    "summary": f"A detailed mock analysis of {title}.",
                    "key_concepts": [{"name": "Core concept", "explanation": "Explained from the source context."}],
                    "deep_dive": [{"heading": "How it works", "details": ["Mechanism captured from the article."]}],
                    "examples_or_code": [],
                    "practical_takeaways": ["Use the idea as a starting point for further reading."],
                    "limitations": ["Mock analysis does not inspect the full source in detail."],
                    "interview_questions": ["What problem does this approach solve?"],
                    "tags": ["mock"],
                }
            )
        if "TASK: DAILY_DIGEST" in user:
            return json.dumps(
                {
                    "title": "NeuralNotes Daily Briefing",
                    "summary": "Today's briefing covers the most useful shifts from your deep-reading sources, distilled into short notes and links to the full analyses.",
                    "overview": ["A compact study-note digest of the day's deep-analysis sources."],
                    "top_news": [
                        {
                            "headline": title,
                            "summary": "A quick orientation to the day's lead article.",
                            "url": url,
                            "source": source,
                        }
                    ],
                    "themes": [
                        {
                            "heading": "Today's through-line",
                            "points": ["Articles connect model releases, tooling, and engineering practice."],
                            "article_urls": [url] if url else [],
                        }
                    ],
                    "articles": [
                        {
                            "title": title,
                            "source": source,
                            "url": url,
                            "one_line": "A quick orientation to the article.",
                            "key_points": ["Key idea captured from the detailed analysis."],
                            "why_it_matters": "Useful context for AI engineering work.",
                        }
                    ],
                    "key_takeaways": ["Keep the detailed analysis nearby for follow-up."],
                    "tradeoffs": ["Mock mode is for layout checks; run a real model for grounded notes."],
                    "interview_questions": ["How would you apply today's ideas in production?"],
                }
            )
        return json.dumps({"text": f"Mock response for {task_key}"})


def parse_json_object(raw: str) -> dict:
    """Parse the first JSON object from a model response."""
    text = (raw or "").strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text, flags=re.IGNORECASE)
        text = re.sub(r"\s*```$", "", text)
    start = text.find("{")
    end = text.rfind("}")
    if start == -1 or end == -1 or end <= start:
        raise LLMError("model response did not contain a JSON object")
    try:
        parsed = json.loads(text[start : end + 1])
    except json.JSONDecodeError as exc:
        raise LLMError(f"model returned invalid JSON: {exc}") from exc
    if not isinstance(parsed, dict):
        raise LLMError("model JSON response must be an object")
    return parsed


def create_llm(settings: Settings) -> LLMClient:
    provider = settings.resolved_provider()
    if provider == "unconfigured":
        raise LLMError(
            "No LLM provider configured. Set OPENCODE_API_KEY for OpenCode Go, "
            "OPENAI_API_KEY for OpenAI, or ANTHROPIC_API_KEY for Claude; "
            "or install the local `opencode` CLI; or set LLM_PROVIDER=mock."
        )
    if provider == "opencode_go":
        return OpenCodeGoLLM(settings)
    if provider == "local_opencode":
        return LocalOpenCodeLLM(settings)
    if provider == "openai":
        return OpenAILLM(settings)
    if provider == "anthropic":
        return AnthropicLLM(settings)
    if provider == "mock":
        return MockLLM()
    raise LLMError(f"unknown LLM_PROVIDER: {provider}")
