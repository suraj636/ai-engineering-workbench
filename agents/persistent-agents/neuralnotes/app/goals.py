from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, Field

from .config import Settings
from .db import Store


class GoalMetricConfig(BaseModel):
    id: str
    label: str
    target: str


class GoalConfig(BaseModel):
    statement: str
    metrics: list[GoalMetricConfig] = Field(default_factory=list)


DEFAULT_GOAL = GoalConfig(
    statement="Keep the reader precisely informed about meaningful AI events with the fewest possible interruptions.",
    metrics=[
        GoalMetricConfig(id="digest_completion", label="Every unseen article analysed", target="0 failed"),
        GoalMetricConfig(id="feedback_capture", label="Dispatches reviewed", target="at least 1 feedback slip"),
        GoalMetricConfig(id="useful_ratio", label="Useful signal share", target=">= 50% useful"),
        GoalMetricConfig(id="eval_health", label="Production evals", target="all checks pass"),
        GoalMetricConfig(id="run_reliability", label="Recent job reliability", target=">= 90% non-error"),
    ],
)


def load_goal(settings: Settings) -> GoalConfig:
    path = Path(settings.goal_file)
    if not path.exists():
        return DEFAULT_GOAL
    with path.open("r", encoding="utf-8") as handle:
        data = yaml.safe_load(handle) or {}
    return GoalConfig.model_validate(data)


def _latest_evals(store: Store) -> list[dict[str, Any]]:
    rows = store.list_evals(limit=100)
    latest: dict[str, dict[str, Any]] = {}
    for row in rows:
        latest.setdefault(row["name"], row)
    return list(latest.values())


def build_goal_snapshot(store: Store, config: GoalConfig) -> dict[str, Any]:
    article_counts = store.article_status_counts("digests")
    included = article_counts.get("included", 0)
    pending = article_counts.get("pending", 0) + article_counts.get("analyzed", 0)
    failed = article_counts.get("failed", 0)

    total_emails = store.count_emails()
    emails_with_feedback = store.count_emails_with_feedback()
    feedback_counts = store.feedback_counts()
    useful = feedback_counts.get("useful", 0)
    adjustments = sum(
        count
        for tag, count in feedback_counts.items()
        if tag not in {"useful"} and tag in {"too_long", "too_basic", "too_technical", "too_hypey", "off_topic"}
    )

    evals = _latest_evals(store)
    eval_passed = sum(1 for item in evals if item["passed"])
    eval_total = len(evals)

    runs = store.list_runs(limit=20)
    run_total = len(runs)
    run_ok = sum(1 for run in runs if run["status"] in {"ok", "skipped"})
    run_partial = sum(1 for run in runs if run["status"] == "partial")
    reliability = (run_ok + run_partial) / run_total if run_total else None

    computed: dict[str, dict[str, Any]] = {
        "digest_completion": {
            "value": f"{included} analysed · {pending} queued · {failed} failed",
            "passed": failed == 0,
            "pending": included == 0 and pending == 0 and failed == 0,
        },
        "feedback_capture": {
            "value": f"{emails_with_feedback} slips / {total_emails} dispatches",
            "passed": emails_with_feedback > 0 if total_emails else False,
            "pending": total_emails == 0,
        },
        "useful_ratio": {
            "value": f"{useful} useful · {adjustments} adjustment signals"
            if (useful or adjustments)
            else "No tagged feedback yet",
            "passed": useful >= adjustments if (useful or adjustments) else False,
            "pending": not (useful or adjustments),
        },
        "eval_health": {
            "value": f"{eval_passed}/{eval_total} checks passing" if eval_total else "No eval runs yet",
            "passed": eval_total > 0 and eval_passed == eval_total,
            "pending": eval_total == 0,
        },
        "run_reliability": {
            "value": f"{round(reliability * 100)}% over {run_total} runs" if reliability is not None else "No runs yet",
            "passed": reliability is not None and reliability >= 0.9,
            "pending": run_total == 0,
        },
    }

    results = []
    for metric in config.metrics:
        result = computed.get(metric.id, {"value": "Not measured", "passed": False, "pending": True})
        results.append(
            {
                "id": metric.id,
                "label": metric.label,
                "target": metric.target,
                "value": result["value"],
                "passed": bool(result["passed"]),
                "pending": bool(result["pending"]),
                "state": "pending" if result["pending"] else ("ok" if result["passed"] else "attention"),
            }
        )
    return {"statement": config.statement, "metrics": results}
