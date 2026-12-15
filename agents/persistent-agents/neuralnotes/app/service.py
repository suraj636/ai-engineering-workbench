from __future__ import annotations

import json
import secrets
import threading
import time
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterator

from .config import Settings, SourceConfig, SourcesConfig, load_sources
from .db import Store
from .emailer import Emailer
from .evals import run_evals as evaluate_store
from .fetchers import Fetcher, PolicyViolationError
from .goals import build_goal_snapshot, load_goal
from .llm import LLMClient, create_llm, parse_json_object
from .memory import Memory
from .policy import Policy, load_policy
from .prompts import (
    build_alert_prompt,
    build_analysis_prompt,
    build_digest_prompt,
    load_note_style,
)
from .render import render_alert, render_detailed_markdown, render_digest
from .schemas import Entry, RunResult
from .utils import parse_iso, utc_now, utc_now_iso


class PolicyBlockedError(RuntimeError):
    pass


class NeuralNotesService:
    def __init__(
        self,
        settings: Settings,
        *,
        store: Store | None = None,
        sources: SourcesConfig | None = None,
        fetcher: Fetcher | None = None,
        llm: LLMClient | None = None,
        emailer: Emailer | None = None,
        memory: Memory | None = None,
        policy: Policy | None = None,
    ):
        self.settings = settings
        self.settings.data_dir.mkdir(parents=True, exist_ok=True)
        self.store = store or Store(settings.db_path)
        self.policy = policy or load_policy(settings)
        self.goal = load_goal(settings)
        self.sources = sources or load_sources(settings.sources_file)
        self.fetcher = fetcher or Fetcher(settings, policy=self.policy)
        self._owns_fetcher = fetcher is None
        self.llm = llm or create_llm(settings)
        self.emailer = emailer or Emailer(settings)
        self.memory = memory or Memory(self.store, memory_dir=settings.memory_dir)
        self.note_style = load_note_style(settings.note_style_file)
        self.seed_memory = Path(settings.seed_memory_file).read_text(encoding="utf-8").strip()
        self._job_lock = threading.Lock()
        self._sync_source_rows()
        interrupted = self.store.mark_interrupted_runs()
        self.store.add_audit_event(
            actor="service",
            surface="runtime",
            action="agent_started",
            outcome="ok",
            target="neuralnotes",
            detail=f"recovered {interrupted} interrupted run(s)" if interrupted else "clean start",
        )

    def close(self) -> None:
        if self._owns_fetcher:
            self.fetcher.close()

    # --------------------------------------------------------------- governance
    def is_paused(self) -> bool:
        return self.store.get_state("paused") == "1"

    def pause(self, *, actor: str = "operator", surface: str = "cli") -> None:
        self.store.set_state("paused", "1")
        self._audit(actor, surface, "kill_switch", "engaged", target="agent", detail="subsequent jobs are skipped")

    def resume(self, *, actor: str = "operator", surface: str = "cli") -> None:
        self.store.set_state("paused", "0")
        self._audit(actor, surface, "kill_switch", "released", target="agent", detail="jobs may run again")

    def effective_schedule(self) -> dict[str, Any]:
        alerts_poll = int(self.store.get_state("schedule.alerts_poll_minutes", str(self.settings.alerts_poll_minutes)))
        heartbeat = int(self.store.get_state("schedule.heartbeat_minutes", str(self.settings.heartbeat_minutes)))
        digest_time = self.store.get_state("schedule.digest_time", self.settings.digest_time) or self.settings.digest_time
        dream_time = self.store.get_state("schedule.dream_time", self.settings.dream_time) or self.settings.dream_time
        return {
            "alerts_poll_minutes": alerts_poll,
            "heartbeat_minutes": heartbeat,
            "digest_time": digest_time,
            "dream_time": dream_time,
        }

    def update_schedule(
        self,
        *,
        alerts_poll_minutes: int | None = None,
        heartbeat_minutes: int | None = None,
        digest_time: str | None = None,
        dream_time: str | None = None,
        actor: str = "operator",
        surface: str = "cli",
        reason: str | None = None,
    ) -> dict[str, Any]:
        changes: dict[str, Any] = {}
        if alerts_poll_minutes is not None:
            if not 1 <= alerts_poll_minutes <= 1440:
                raise ValueError("alerts_poll_minutes must be between 1 and 1440")
            changes["alerts_poll_minutes"] = alerts_poll_minutes
        if heartbeat_minutes is not None:
            if not 5 <= heartbeat_minutes <= 1440:
                raise ValueError("heartbeat_minutes must be between 5 and 1440")
            changes["heartbeat_minutes"] = heartbeat_minutes
        for key, value in (("digest_time", digest_time), ("dream_time", dream_time)):
            if value is not None:
                try:
                    datetime.strptime(value, "%H:%M")
                except ValueError as exc:
                    raise ValueError(f"{key} must be HH:MM") from exc
                changes[key] = value
        for key, value in changes.items():
            self.store.set_state(f"schedule.{key}", str(value))
        if changes:
            self._audit(
                actor,
                surface,
                "schedule_update",
                "ok",
                target="scheduler",
                detail=json.dumps({"changes": changes, "reason": reason}),
            )
        return self.effective_schedule()

    def _audit(
        self,
        actor: str,
        surface: str,
        action: str,
        outcome: str,
        *,
        target: str | None = None,
        detail: str | None = None,
    ) -> None:
        self.store.add_audit_event(
            actor=actor,
            surface=surface,
            action=action,
            outcome=outcome,
            target=target,
            detail=detail,
        )

    @contextmanager
    def _trace(
        self,
        kind: str,
        name: str,
        *,
        actor: str = "agent",
        surface: str = "runtime",
        run_id: int | None = None,
        input_summary: str = "",
        metadata: dict[str, Any] | None = None,
    ) -> Iterator[dict[str, Any]]:
        started_at = time.perf_counter()
        record = {"status": "ok", "output_summary": "", "metadata": dict(metadata or {})}
        trace_id = self.store.add_trace(
            run_id=run_id,
            kind=kind,
            name=name,
            actor=actor,
            surface=surface,
            status="running",
            input_summary=input_summary,
            metadata=record["metadata"],
        )
        try:
            yield record
        except Exception as exc:  # noqa: BLE001 - trace records the failure
            record["status"] = "error"
            record["output_summary"] = str(exc)[:500]
            raise
        finally:
            self.store.finish_trace(
                trace_id,
                status=record["status"],
                output_summary=record["output_summary"],
                duration_ms=int((time.perf_counter() - started_at) * 1000),
                metadata=record["metadata"],
            )

    def _sync_source_rows(self) -> None:
        for group_name, sources in (("alerts", self.sources.alerts), ("digests", self.sources.digests)):
            for source in sources:
                self.store.upsert_source(source.id, group_name, source.name, source.url, source.feed_url)

    @property
    def source_names(self) -> dict[str, str]:
        return {source.id: source.name for source in [*self.sources.alerts, *self.sources.digests]}

    def _local_date_label(self, moment: datetime | None = None) -> str:
        return (moment or utc_now()).astimezone(self.settings.tz).strftime("%d %b %Y")

    @staticmethod
    def _select_diverse(candidates: list[Entry], limit: int) -> list[Entry]:
        """Round-robin across sources so one high-volume source cannot fill the digest."""
        if limit <= 0 or not candidates:
            return []
        by_source: dict[str, list[Entry]] = {}
        seen: set[str] = set()
        for entry in candidates:
            if entry.canonical_url in seen:
                continue
            seen.add(entry.canonical_url)
            by_source.setdefault(entry.source_id, []).append(entry)
        counts: dict[str, int] = {}
        selected: list[Entry] = []
        while len(selected) < limit:
            added = False
            for source_id, items in by_source.items():
                index = counts.get(source_id, 0)
                if index < len(items):
                    selected.append(items[index])
                    counts[source_id] = index + 1
                    added = True
                    if len(selected) >= limit:
                        break
            if not added:
                break
        return selected

    def memory_context(self) -> str:
        return (
            f"Standing goal: {self.goal.statement}\n\n"
            f"Seed memory:\n{self.seed_memory}\n\n"
            f"{self.memory.context()}"
        )

    # ------------------------------------------------------------ model/email IO
    def _generate(
        self,
        *,
        task_name: str,
        system: str,
        user: str,
        model: str,
        task_key: str,
        run_id: int | None,
        surface: str,
        metadata: dict[str, Any] | None = None,
    ) -> str:
        since = (utc_now() - timedelta(hours=1)).isoformat()
        recent_calls = self.store.count_traces(kind="llm_call", since_iso=since)
        if recent_calls >= self.policy.config.max_llm_calls_per_hour:
            self._audit(
                "agent",
                surface,
                "llm_budget",
                "blocked",
                target=task_key,
                detail=f"{recent_calls} calls in the last hour; cap {self.policy.config.max_llm_calls_per_hour}",
            )
            raise PolicyBlockedError("hourly LLM call budget exceeded")
        with self._trace(
            "llm_call",
            task_name,
            surface=surface,
            run_id=run_id,
            input_summary=f"{len(system) + len(user)} chars · {task_key}",
            metadata={"model": model, "task_key": task_key, **(metadata or {})},
        ) as trace:
            raw = self.llm.generate(system=system, user=user, model=model, task_key=task_key)
            trace["output_summary"] = raw[:300]
            return raw

    def _send_email(
        self,
        *,
        subject: str,
        html: str,
        text: str,
        token: str,
        kind: str,
        surface: str,
        run_id: int | None,
    ):
        since = (utc_now() - timedelta(hours=1)).isoformat()
        recent_emails = self.store.count_emails_since(since)
        if recent_emails >= self.policy.config.max_emails_per_hour:
            self._audit(
                "agent",
                surface,
                "email_budget",
                "blocked",
                target=kind,
                detail=f"{recent_emails} emails in the last hour; cap {self.policy.config.max_emails_per_hour}",
            )
            raise PolicyBlockedError("hourly email budget exceeded")
        with self._trace(
            "email",
            f"send_{kind}",
            surface=surface,
            run_id=run_id,
            input_summary=subject[:200],
            metadata={"kind": kind, "token": token},
        ) as trace:
            delivery = self.emailer.send(subject=subject, html=html, text=text, token=token)
            trace["status"] = "ok" if delivery.status in {"sent", "dry_run"} else delivery.status
            trace["output_summary"] = f"{delivery.status} -> {delivery.recipient}; artifact={delivery.artifact_path or 'none'}"
            self._audit(
                "agent",
                surface,
                "email_sent",
                delivery.status,
                target=kind,
                detail=f"recipient={delivery.recipient}; artifact={delivery.artifact_path or 'none'}",
            )
            return delivery

    # ------------------------------------------------------------------ alerts
    def poll_alerts(self, *, surface: str = "scheduler") -> RunResult:
        if self.is_paused():
            self._audit("service", surface, "job_blocked", "skipped", target="poll_alerts", detail="kill switch engaged")
            return RunResult("alerts", "skipped", {"reason": "kill_switch"})
        with self._job_lock:
            return self._poll_alerts(surface=surface)

    def _poll_alerts(self, *, surface: str) -> RunResult:
        started = utc_now()
        local_date = started.astimezone(self.settings.tz).strftime("%Y-%m-%d")
        run_id = self.store.start_run("alerts", local_date)
        stats: dict[str, Any] = {
            "sources": len(self.sources.alerts),
            "new": 0,
            "baselined": 0,
            "emails": 0,
            "errors": [],
        }
        try:
            with self._trace(
                "job",
                "poll_alerts",
                actor="scheduler" if surface == "scheduler" else "agent",
                surface=surface,
                run_id=run_id,
                input_summary=f"{len(self.sources.alerts)} alert source(s)",
            ) as job_trace:
                for source in self.sources.alerts:
                    self._poll_alert_source(source, stats, run_id=run_id, surface=surface)
                pending = self.store.list_pending_articles(
                    "alerts",
                    limit=self.settings.alert_max_new_per_poll,
                    max_attempts=self.policy.config.max_retries_per_article,
                )
                for article in pending:
                    self._process_alert_article(article, stats, run_id=run_id, surface=surface)
                stats["pending_remaining"] = len(
                    self.store.list_pending_articles(
                        "alerts", max_attempts=self.policy.config.max_retries_per_article
                    )
                )
                errors = stats["errors"]
                status = "ok" if not errors else ("partial" if stats["emails"] or stats["new"] or stats["baselined"] else "error")
                job_trace["status"] = status if status != "partial" else "ok"
                job_trace["output_summary"] = json.dumps({k: v for k, v in stats.items() if k != "errors"})[:500]
                self.store.finish_run(run_id, status, stats, "; ".join(errors) or None)
                self._execute_evals(surface=surface, run_id=run_id)
                return RunResult("alerts", status, stats, "; ".join(errors) if errors else None)
        except Exception as exc:  # noqa: BLE001 - always leave a run record
            stats["errors"].append(str(exc))
            self.store.finish_run(run_id, "error", stats, str(exc))
            return RunResult("alerts", "error", stats, str(exc))

    def _poll_alert_source(
        self, source: SourceConfig, stats: dict[str, Any], *, run_id: int, surface: str
    ) -> None:
        now_iso = utc_now_iso()
        row = self.store.get_source(source.id, "alerts")
        try:
            with self._trace(
                "tool_call",
                f"discover:{source.id}",
                surface=surface,
                run_id=run_id,
                input_summary=source.feed_url or source.url or source.id,
            ) as trace:
                entries = self.fetcher.discover(source)
                trace["output_summary"] = f"{len(entries)} item(s)"
            baseline = bool(row and not row["baseline_done"] and self.settings.baseline_on_first_poll)
            if baseline:
                inserted = self.store.insert_group_articles(entries, "alerts", status="baseline")
                stats["baselined"] += len(inserted)
            else:
                inserted = self.store.insert_group_articles(entries, "alerts", status="pending")
                stats["new"] += len(inserted)
            self.store.update_source(
                source.id,
                "alerts",
                baseline_done=1,
                last_polled_at=now_iso,
                last_error=None,
            )
        except PolicyViolationError as exc:
            self._audit("agent", surface, "policy_block", "blocked", target=source.id, detail=str(exc)[:400])
            stats["errors"].append(f"{source.id}: {exc}")
            self.store.update_source(
                source.id,
                "alerts",
                baseline_done=row["baseline_done"] if row else 0,
                last_polled_at=now_iso,
                last_error=str(exc)[:500],
            )
        except Exception as exc:  # noqa: BLE001 - keep other sources running
            stats["errors"].append(f"{source.id}: {exc}")
            self.store.update_source(
                source.id,
                "alerts",
                baseline_done=row["baseline_done"] if row else 0,
                last_polled_at=now_iso,
                last_error=str(exc)[:500],
            )

    def _entry_from_article(self, article: dict[str, Any]) -> Entry:
        return Entry(
            source_id=article["source_id"],
            source_name=self.source_names.get(article["source_id"], article["source_id"]),
            title=article.get("title") or "Untitled",
            url=article["url"],
            canonical_url=article["canonical_url"],
            published_at=parse_iso(article.get("published_at")),
            author=article.get("author"),
        )

    def _fetch_entry(self, entry: Entry, *, run_id: int | None, surface: str):
        with self._trace(
            "tool_call",
            "fetch_article",
            surface=surface,
            run_id=run_id,
            input_summary=entry.url,
            metadata={"source_id": entry.source_id},
        ) as trace:
            content = self.fetcher.fetch_article(entry)
            trace["output_summary"] = f"{len(content.text)} chars"
            return content

    def _process_alert_article(
        self, article: dict[str, Any], stats: dict[str, Any], *, run_id: int, surface: str
    ) -> None:
        entry = self._entry_from_article(article)
        try:
            content = self._fetch_entry(entry, run_id=run_id, surface=surface)
            system, user = build_alert_prompt(entry, content.text, self.memory_context(), self.note_style)
            raw = self._generate(
                task_name="alert_summary",
                system=system,
                user=user,
                model=self.settings.alert_model,
                task_key=f"alert:{article['canonical_url']}",
                run_id=run_id,
                surface=surface,
                metadata={"source_id": entry.source_id, "url": entry.url, "category": "alert"},
            )
            summary = parse_json_object(raw)
            token = secrets.token_urlsafe(18)
            feedback_url = f"{self.settings.feedback_base_url.rstrip('/')}/feedback/{token}"
            date_label = self._local_date_label(entry.published_at)
            article_meta = {
                "url": article["url"],
                "title": str(summary.get("title") or article["title"] or "Untitled"),
                "source": entry.source_name,
                "source_name": entry.source_name,
                "author": entry.author,
                "canonical_url": article["canonical_url"],
            }
            subject, html, text = render_alert(
                summary, article_meta, date_label, feedback_url, reader_name=self.settings.reader_name
            )
            delivery = self._send_email(
                subject=subject,
                html=html,
                text=text,
                token=token,
                kind="alert",
                surface=surface,
                run_id=run_id,
            )
            self.store.create_email(
                token=token,
                kind="alert",
                subject=subject,
                recipient=delivery.recipient,
                html_body=html,
                text_body=text,
                article_urls=[article["url"]],
                article_meta=[article_meta],
                artifact_path=delivery.artifact_path,
                status=delivery.status,
            )
            self.store.update_article(
                article["id"],
                summary=json.dumps(summary, ensure_ascii=False),
                status="sent",
                processed_at=utc_now_iso(),
                last_error=None,
            )
            stats["emails"] += 1
        except PolicyViolationError as exc:
            self._audit("agent", surface, "policy_block", "blocked", target=article["url"], detail=str(exc)[:400])
            attempts = int(article.get("attempts") or 0) + 1
            self.store.increment_attempt(article["id"], str(exc)[:500])
            self.store.update_article(
                article["id"],
                status="failed" if attempts >= self.policy.config.max_retries_per_article else "pending",
                last_error=str(exc)[:500],
            )
            stats["errors"].append(f"alert {article['url']}: {exc}")
        except Exception as exc:  # noqa: BLE001 - record failure and continue
            attempts = int(article.get("attempts") or 0) + 1
            self.store.increment_attempt(article["id"], str(exc)[:500])
            self.store.update_article(
                article["id"],
                status="failed" if attempts >= self.policy.config.max_retries_per_article else "pending",
                last_error=str(exc)[:500],
            )
            stats["errors"].append(f"alert {article['url']}: {exc}")

    # ------------------------------------------------------------------ digest
    def run_digest(self, *, force: bool = False, surface: str = "scheduler") -> RunResult:
        if self.is_paused():
            self._audit("service", surface, "job_blocked", "skipped", target="digest", detail="kill switch engaged")
            return RunResult("digest", "skipped", {"reason": "kill_switch"})
        with self._job_lock:
            return self._run_digest(force=force, surface=surface)

    def _run_digest(self, *, force: bool, surface: str) -> RunResult:
        local_now = utc_now().astimezone(self.settings.tz)
        local_date = local_now.strftime("%Y-%m-%d")
        run_id = self.store.start_run("digest", local_date)
        stats: dict[str, Any] = {
            "new": 0,
            "articles": 0,
            "emails": 0,
            "errors": [],
            "truncated": 0,
        }
        try:
            with self._trace(
                "job",
                "daily_digest",
                actor="scheduler" if surface == "scheduler" else "agent",
                surface=surface,
                run_id=run_id,
                input_summary=local_date,
            ) as job_trace:
                if not self.sources.digests:
                    stats["errors"].append("no digest sources configured")
                    self.store.finish_run(run_id, "skipped", stats)
                    self.store.set_state("last_digest_date", local_date)
                    job_trace["status"] = "skipped"
                    return RunResult("digest", "skipped", stats)

                now = utc_now()
                last_success = self.store.last_successful_run("digest")
                window_start = (
                    parse_iso(last_success.get("finished_at"))
                    if last_success and last_success.get("finished_at") and not force
                    else now - timedelta(hours=self.settings.digest_lookback_hours)
                )
                if window_start is None:
                    window_start = now - timedelta(hours=self.settings.digest_lookback_hours)

                digest_sources = list(self.sources.digests)
                if self.settings.digest_include_alerts:
                    digest_sources = [*self.sources.alerts, *digest_sources]

                discovered: list[Entry] = []
                for source in digest_sources:
                    try:
                        with self._trace(
                            "tool_call",
                            f"discover:{source.id}",
                            surface=surface,
                            run_id=run_id,
                            input_summary=source.feed_url or source.url or source.id,
                        ) as trace:
                            entries = self.fetcher.discover(source)
                            trace["output_summary"] = f"{len(entries)} item(s)"
                    except PolicyViolationError as exc:
                        self._audit("agent", surface, "policy_block", "blocked", target=source.id, detail=str(exc)[:400])
                        stats["errors"].append(f"{source.id}: {exc}")
                        continue
                    except Exception as exc:  # noqa: BLE001
                        stats["errors"].append(f"{source.id}: {exc}")
                        continue
                    discovered.extend(entries)

                fresh_raw: list[Entry] = []
                older_raw: list[Entry] = []
                for entry in discovered:
                    if entry.published_at is None or entry.published_at >= window_start:
                        fresh_raw.append(entry)
                    else:
                        older_raw.append(entry)

                def unseen(entries: list[Entry]) -> list[Entry]:
                    output: list[Entry] = []
                    seen_urls: set[str] = set()
                    for entry in entries:
                        if entry.canonical_url in seen_urls:
                            continue
                        seen_urls.add(entry.canonical_url)
                        if self.store.get_article_by_canonical("digests", entry.canonical_url):
                            continue
                        output.append(entry)
                    return output

                fresh_sorted = sorted(
                    fresh_raw,
                    key=lambda item: item.published_at.timestamp() if item.published_at else 0.0,
                    reverse=True,
                )
                older_sorted = sorted(
                    older_raw,
                    key=lambda item: item.published_at.timestamp() if item.published_at else 0.0,
                    reverse=True,
                )
                fresh = unseen(fresh_sorted)
                older = unseen(older_sorted)
                limit = self.settings.digest_max_articles
                minimum = self.settings.digest_min_articles
                selected = self._select_diverse(fresh, limit)
                stats["truncated"] = max(0, len(fresh) - len(selected))
                if len(selected) < minimum and older:
                    selected.extend(self._select_diverse(older, minimum - len(selected)))
                stats["selected"] = len(selected)
                inserted = self.store.insert_group_articles(selected, "digests", status="pending")
                stats["new"] = len(inserted)

                pending = self.store.list_pending_articles(
                    "digests", limit=limit, max_attempts=self.policy.config.max_retries_per_article
                )
                for article in pending:
                    self._analyse_digest_article(article, stats, run_id=run_id, surface=surface)

                # Rebuild from persisted "analyzed" rows so a crash between
                # analysis and email synthesis does not lose completed work.
                analyses: list[dict[str, Any]] = []
                for article in self.store.list_articles_by_status("digests", ["analyzed"], limit=limit):
                    try:
                        analysis = json.loads(article.get("analysis") or "{}")
                    except json.JSONDecodeError:
                        continue
                    if not isinstance(analysis, dict) or not analysis:
                        continue
                    source_name = self.source_names.get(article["source_id"], article["source_id"])
                    analyses.append(
                        {
                            "article_id": article["id"],
                            "source": source_name,
                            "title": str(analysis.get("title") or article.get("title") or "Untitled"),
                            "url": article["url"],
                            "canonical_url": article["canonical_url"],
                            "published_at": article.get("published_at"),
                            "analysis": analysis,
                        }
                    )

                stats["sources_used"] = sorted({item["source"] for item in analyses})

                if not analyses:
                    status = "skipped" if not stats["errors"] else "error"
                    job_trace["status"] = status
                    job_trace["output_summary"] = f"analysed 0; errors={len(stats['errors'])}"
                    self.store.finish_run(run_id, status, stats, "; ".join(stats["errors"]) or None)
                    self.store.set_state("last_digest_date", local_date)
                    self._execute_evals(surface=surface, run_id=run_id)
                    return RunResult("digest", status, stats, "; ".join(stats["errors"]) or None)

                date_label = local_now.strftime("%d %b %Y")
                self.settings.digests_dir.mkdir(parents=True, exist_ok=True)
                detailed_path = self.settings.digests_dir / f"{local_date}-detailed-analysis.md"
                detailed_path.write_text(render_detailed_markdown(analyses, date_label), encoding="utf-8")

                system, user = build_digest_prompt(
                    analyses, date_label, self.memory_context(), self.note_style
                )
                raw = self._generate(
                    task_name="digest_synthesis",
                    system=system,
                    user=user,
                    model=self.settings.digest_model,
                    task_key=f"digest:{local_date}",
                    run_id=run_id,
                    surface=surface,
                    metadata={"category": "digest", "article_count": len(analyses)},
                )
                digest = parse_json_object(raw)
                token = secrets.token_urlsafe(18)
                feedback_url = f"{self.settings.feedback_base_url.rstrip('/')}/feedback/{token}"
                article_meta = [
                    {
                        "url": item["url"],
                        "title": item.get("title") or "Untitled",
                        "source": item.get("source") or "Source",
                        "canonical_url": item.get("canonical_url") or "",
                    }
                    for item in analyses
                ]
                subject, html, text = render_digest(
                    digest,
                    article_meta,
                    date_label,
                    feedback_url,
                    len(analyses),
                    reader_name=self.settings.reader_name,
                )
                preview_path = self.settings.digests_dir / f"{local_date}-briefing.html"
                preview_path.write_text(html, encoding="utf-8")
                delivery = self._send_email(
                    subject=subject,
                    html=html,
                    text=text,
                    token=token,
                    kind="digest",
                    surface=surface,
                    run_id=run_id,
                )
                self.store.create_email(
                    token=token,
                    kind="digest",
                    subject=subject,
                    recipient=delivery.recipient,
                    html_body=html,
                    text_body=text,
                    article_urls=[item["url"] for item in article_meta],
                    article_meta=article_meta,
                    artifact_path=delivery.artifact_path,
                    status=delivery.status,
                )
                for item in analyses:
                    if item.get("article_id"):
                        self.store.update_article(
                            item["article_id"],
                            status="included",
                            processed_at=utc_now_iso(),
                            last_error=None,
                        )
                stats["articles"] = len(analyses)
                stats["emails"] = 1
                stats["detailed_analysis_path"] = str(detailed_path)
                stats["preview_path"] = str(preview_path)
                status = "ok" if not stats["errors"] else "partial"
                job_trace["status"] = status if status != "partial" else "ok"
                job_trace["output_summary"] = f"analysed {len(analyses)} article(s); emails=1"
                self.store.finish_run(run_id, status, stats, "; ".join(stats["errors"]) or None)
                self.store.set_state("last_digest_date", local_date)
                self.store.set_state("last_detailed_analysis", str(detailed_path))
                self.store.set_state("last_preview_path", str(preview_path))
                self._execute_evals(surface=surface, run_id=run_id)
                return RunResult("digest", status, stats, "; ".join(stats["errors"]) or None)
        except Exception as exc:  # noqa: BLE001 - always leave a run record
            stats["errors"].append(str(exc))
            self.store.finish_run(run_id, "error", stats, str(exc))
            self.store.set_state("last_digest_date", local_date)
            return RunResult("digest", "error", stats, str(exc))

    def _analyse_digest_article(
        self, article: dict[str, Any], stats: dict[str, Any], *, run_id: int, surface: str
    ) -> dict[str, Any] | None:
        entry = self._entry_from_article(article)
        try:
            content = self._fetch_entry(entry, run_id=run_id, surface=surface)
            system, user = build_analysis_prompt(
                entry, content.text, self.memory_context(), self.note_style
            )
            raw = self._generate(
                task_name="article_analysis",
                system=system,
                user=user,
                model=self.settings.digest_model,
                task_key=f"analysis:{article['canonical_url']}",
                run_id=run_id,
                surface=surface,
                metadata={"source_id": entry.source_id, "url": entry.url, "category": "digest"},
            )
            analysis = parse_json_object(raw)
            self.store.update_article(
                article["id"],
                analysis=json.dumps(analysis, ensure_ascii=False),
                status="analyzed",
                last_error=None,
            )
            return {
                "article_id": article["id"],
                "source": entry.source_name,
                "title": str(analysis.get("title") or article.get("title") or entry.title),
                "url": article["url"],
                "canonical_url": article["canonical_url"],
                "published_at": article.get("published_at"),
                "analysis": analysis,
            }
        except PolicyViolationError as exc:
            self._audit("agent", surface, "policy_block", "blocked", target=article["url"], detail=str(exc)[:400])
            attempts = int(article.get("attempts") or 0) + 1
            self.store.increment_attempt(article["id"], str(exc)[:500])
            self.store.update_article(
                article["id"],
                status="failed" if attempts >= self.policy.config.max_retries_per_article else "pending",
                last_error=str(exc)[:500],
            )
            stats["errors"].append(f"digest {article['url']}: {exc}")
            return None
        except Exception as exc:  # noqa: BLE001 - keep going through the day's articles
            attempts = int(article.get("attempts") or 0) + 1
            self.store.increment_attempt(article["id"], str(exc)[:500])
            self.store.update_article(
                article["id"],
                status="failed" if attempts >= self.policy.config.max_retries_per_article else "pending",
                last_error=str(exc)[:500],
            )
            stats["errors"].append(f"digest {article['url']}: {exc}")
            return None

    # --------------------------------------------------------------- feedback
    def record_feedback(
        self,
        *,
        email_id: int,
        token: str,
        tags: list[str],
        note: str,
        items: list[tuple[str, str, str]],
        surface: str = "web",
    ) -> int:
        with self._trace(
            "feedback",
            "reader_feedback",
            actor="reader",
            surface=surface,
            input_summary=json.dumps({"tags": tags, "items": len(items)}),
            metadata={"token": token},
        ) as trace:
            feedback_id = self.store.add_feedback(
                email_id=email_id,
                token=token,
                tags=tags,
                note=note,
                items=items,
            )
            self.memory.refresh()
            trace["output_summary"] = f"tags={','.join(tags) or 'none'}; items={len(items)}; note_chars={len(note)}"
            self._audit(
                "reader",
                surface,
                "feedback_submitted",
                "ok",
                target=token,
                detail=json.dumps({"tags": tags, "items": len(items), "has_note": bool(note.strip())}),
            )
            return feedback_id

    # ------------------------------------------------------ proactive/heartbeat
    def run_heartbeat(self, *, surface: str = "scheduler") -> RunResult:
        if self.is_paused():
            return RunResult("heartbeat", "skipped", {"reason": "kill_switch"})
        with self._trace("heartbeat", "proactive_check", actor="agent", surface=surface) as trace:
            article_counts = self.store.count_articles()
            failed_articles = article_counts.get("failed", 0)
            pending_articles = article_counts.get("pending", 0) + article_counts.get("analyzed", 0)
            source_errors = [row for row in self.store.list_sources() if row.get("last_error")]
            recent_runs = self.store.list_runs(limit=10)
            recent_run_errors = [run for run in recent_runs if run["status"] == "error"]
            attention: list[str] = []
            if failed_articles:
                attention.append(f"{failed_articles} article(s) failed after retries")
            if source_errors:
                attention.append(f"{len(source_errors)} source(s) have fetch errors")
            if recent_run_errors:
                attention.append(f"{len(recent_run_errors)} recent run(s) ended in error")
            lines = [
                "# Heartbeat checklist",
                "",
                f"Last heartbeat: {utc_now_iso()}",
                f"Paused: {'yes' if self.is_paused() else 'no'}",
                "",
                "## Checks",
                f"- [x] Pending articles: {pending_articles}",
                f"- [x] Failed articles: {failed_articles}",
                f"- [x] Sources with errors: {len(source_errors)}",
                f"- [x] Recent run errors: {len(recent_run_errors)}",
                f"- [x] Emails recorded: {self.store.count_emails()}",
                "",
                "## Attention",
            ]
            lines.extend(f"- {item}" for item in attention) if attention else lines.append("- Quiet: nothing needs attention.")
            self.memory.write_heartbeat_checklist("\n".join(lines))
            self.store.set_state("last_heartbeat_at", utc_now_iso())
            trace["status"] = "attention" if attention else "ok"
            trace["output_summary"] = "; ".join(attention) if attention else "quiet"
            if attention:
                self._audit("agent", surface, "heartbeat_attention", "attention", target="agent", detail="; ".join(attention))
            return RunResult("heartbeat", "ok", {"attention": attention, "pending": pending_articles, "failed": failed_articles})

    def run_dreaming(self, *, surface: str = "scheduler") -> RunResult:
        if self.is_paused():
            self._audit("service", surface, "job_blocked", "skipped", target="dream", detail="kill switch engaged")
            return RunResult("dream", "skipped", {"reason": "kill_switch"})
        with self._job_lock:
            return self._run_dreaming(surface=surface)

    def _run_dreaming(self, *, surface: str) -> RunResult:
        local_now = utc_now().astimezone(self.settings.tz)
        local_date = local_now.strftime("%Y-%m-%d")
        run_id = self.store.start_run("dream", local_date)
        stats: dict[str, Any] = {}
        try:
            with self._trace("dream", "memory_compaction", actor="agent", surface=surface, run_id=run_id) as trace:
                snapshot = self.memory.refresh()
                article_counts = self.store.count_articles()
                source_errors = [row for row in self.store.list_sources() if row.get("last_error")]
                feedback_count = self.store.count_feedback()
                tags = self.store.feedback_counts()
                failed_articles = article_counts.get("failed", 0)
                observations: list[str] = []
                observations.append(
                    f"{local_now.strftime('%Y-%m-%d %H:%M')}: reviewed {self.store.count_traces()} trace(s), "
                    f"{self.store.count_emails()} dispatch(es), {feedback_count} feedback slip(s)."
                )
                if tags:
                    observations.append("Feedback signals: " + ", ".join(f"{tag}={count}" for tag, count in sorted(tags.items())))
                if failed_articles:
                    observations.append(f"{failed_articles} article(s) are in failed state and may need attention.")
                if source_errors:
                    observations.append(
                        "Sources currently reporting errors: "
                        + ", ".join(f"{row['source_id']} ({row['last_error'][:80]})" for row in source_errors[:5])
                    )
                if not observations:
                    observations.append("No new reader signals or operational issues discovered.")
                self.memory.set_discoveries(observations)
                log_lines = [
                    f"## {local_now.strftime('%Y-%m-%d %H:%M %Z')}",
                    "",
                    f"- Profile rules: {len(snapshot.get('directives', []))}",
                    f"- Recent notes: {len(snapshot.get('recent_notes', []))}",
                    f"- Liked articles: {len(snapshot.get('liked_articles', []))}",
                    f"- Disliked articles: {len(snapshot.get('disliked_articles', []))}",
                    f"- Observations: {'; '.join(observations)}",
                ]
                self.memory.append_dream_log("\n".join(log_lines))
                stats = {
                    "directives": len(snapshot.get("directives", [])),
                    "notes": len(snapshot.get("recent_notes", [])),
                    "liked": len(snapshot.get("liked_articles", [])),
                    "disliked": len(snapshot.get("disliked_articles", [])),
                    "observations": observations,
                }
                trace["output_summary"] = f"compacted memory: {stats['directives']} rules, {stats['notes']} notes"
                self.store.finish_run(run_id, "ok", stats)
                self.store.set_state("last_dream_date", local_date)
                self.store.set_state("last_dream_at", utc_now_iso())
                self._audit("agent", surface, "dream", "ok", target="memory", detail=f"{stats['directives']} rules compacted")
                self._execute_evals(surface=surface, run_id=run_id)
                return RunResult("dream", "ok", stats)
        except Exception as exc:  # noqa: BLE001
            self.store.finish_run(run_id, "error", stats, str(exc))
            return RunResult("dream", "error", stats, str(exc))

    # -------------------------------------------------------------------- evals
    def run_evals(self, *, surface: str = "cli", actor: str = "operator") -> list[dict[str, Any]]:
        return self._execute_evals(surface=surface, actor=actor)

    def _execute_evals(self, *, surface: str, run_id: int | None = None, actor: str = "agent") -> list[dict[str, Any]]:
        try:
            with self._trace("eval", "online_evals", actor=actor, surface=surface, run_id=run_id) as trace:
                results = evaluate_store(self.store)
                trace["output_summary"] = f"{sum(1 for item in results if item['passed'])}/{len(results)} checks passing"
                self.store.set_state("last_eval_at", utc_now_iso())
                return results
        except Exception:  # noqa: BLE001 - evaluations must never break a job
            return []

    # ---------------------------------------------------------------- dashboard
    def status_snapshot(self, scheduler_status: dict[str, Any] | None = None) -> dict[str, Any]:
        sources = {
            "alerts": [source.model_dump() for source in self.sources.alerts],
            "digests": [source.model_dump() for source in self.sources.digests],
        }
        evals_latest: dict[str, dict[str, Any]] = {}
        for row in self.store.list_evals(limit=100):
            evals_latest.setdefault(row["name"], row)
        schedule = self.effective_schedule()
        return {
            "app": "NeuralNotes",
            "llm_provider": getattr(self.llm, "provider_name", type(self.llm).__name__),
            "model": self.settings.active_model,
            "email_mode": self.emailer.mode,
            "timezone": self.settings.timezone,
            "paused": self.is_paused(),
            "schedule": schedule,
            "alerts_poll_minutes": schedule["alerts_poll_minutes"],
            "digest_time": schedule["digest_time"],
            "heartbeat_minutes": schedule["heartbeat_minutes"],
            "dream_time": schedule["dream_time"],
            "digest_min_articles": self.settings.digest_min_articles,
            "digest_max_articles": self.settings.digest_max_articles,
            "digest_include_alerts": self.settings.digest_include_alerts,
            "sources": sources,
            "source_rows": self.store.list_sources(),
            "scheduler": scheduler_status or {},
            "runs": self.store.list_runs(limit=12),
            "emails": self.store.list_emails(limit=12),
            "memory": self.memory.snapshot(),
            "feedback": self.store.list_feedback(limit=12),
            "feedback_items": self.store.list_feedback_items(limit=20),
            "counts": {
                "emails": self.store.count_emails(),
                "articles": self.store.count_articles(),
                "feedback": self.store.count_feedback(),
                "traces": self.store.count_traces(),
            },
            "goal": build_goal_snapshot(self.store, self.goal),
            "evals": list(evals_latest.values()),
            "traces": self.store.list_traces(limit=12),
            "audit": self.store.list_audit_events(limit=12),
            "last_digest_date": self.store.get_state("last_digest_date"),
            "last_detailed_analysis": self.store.get_state("last_detailed_analysis"),
            "last_preview_path": self.store.get_state("last_preview_path"),
            "last_heartbeat_at": self.store.get_state("last_heartbeat_at"),
            "last_dream_at": self.store.get_state("last_dream_at"),
            "last_eval_at": self.store.get_state("last_eval_at"),
        }
