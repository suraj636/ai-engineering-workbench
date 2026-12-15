from __future__ import annotations

from typing import Any

from .db import Store


def run_evals(store: Store) -> list[dict[str, Any]]:
    """Run small deterministic online evals over persisted agent state."""
    results: list[dict[str, Any]] = []

    integrity = store.email_integrity_stats()
    if integrity["total"] == 0:
        results.append(
            _record(store, "email_integrity", "all emails have subject + feedback link", "0 emails", True, "No emails yet.")
        )
    else:
        passed = integrity["missing_subject"] == 0 and integrity["missing_feedback_link"] == 0
        results.append(
            _record(
                store,
                "email_integrity",
                "all emails have subject + feedback link",
                f"{integrity['total']} emails · {integrity['missing_subject']} missing subject · {integrity['missing_feedback_link']} missing link",
                passed,
                None,
            )
        )

    counts = store.article_status_counts("digests")
    failed_articles = counts.get("failed", 0)
    results.append(
        _record(
            store,
            "digest_article_failures",
            "no failed group B articles",
            f"{failed_articles} failed · {counts.get('included', 0)} included",
            failed_articles == 0,
            None,
        )
    )

    runs = store.list_runs(limit=20)
    if not runs:
        results.append(_record(store, "recent_run_reliability", ">= 90% non-error runs", "No runs yet", True, None))
    else:
        ok = sum(1 for run in runs if run["status"] in {"ok", "partial", "skipped"})
        rate = ok / len(runs)
        results.append(
            _record(
                store,
                "recent_run_reliability",
                ">= 90% non-error runs",
                f"{round(rate * 100)}% of last {len(runs)} runs",
                rate >= 0.9,
                None,
            )
        )

    feedback_count = store.count_feedback()
    if feedback_count == 0:
        results.append(
            _record(store, "feedback_memory_applied", "feedback becomes memory", "No feedback yet", True, None)
        )
    else:
        snapshot = {
            "directives": store.get_preference("style_directives", []),
            "recent_notes": store.get_preference("recent_notes", []),
            "liked_articles": store.get_preference("liked_articles", []),
            "disliked_articles": store.get_preference("disliked_articles", []),
        }
        has_memory = any(snapshot.values())
        results.append(
            _record(
                store,
                "feedback_memory_applied",
                "feedback becomes memory",
                "memory populated" if has_memory else "feedback stored but memory empty",
                has_memory,
                None,
            )
        )

    source_errors = [row for row in store.list_sources() if row.get("last_error")]
    results.append(
        _record(
            store,
            "source_health",
            "no source fetch errors",
            f"{len(source_errors)} source(s) with errors" if source_errors else "all sources healthy",
            not source_errors,
            "; ".join(f"{row['source_id']}: {row['last_error']}" for row in source_errors)[:400] or None,
        )
    )
    return results


def _record(
    store: Store,
    name: str,
    target: str,
    actual: str,
    passed: bool,
    details: str | None,
) -> dict[str, Any]:
    store.add_eval(name=name, target=target, actual=actual, passed=passed, details=details)
    return {"name": name, "target": target, "actual": actual, "passed": passed, "details": details}
