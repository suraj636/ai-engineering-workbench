from __future__ import annotations

import argparse
import json
import sys

import uvicorn

from .config import Settings
from .service import NeuralNotesService


def _print_result(result) -> None:
    print(
        json.dumps(
            {
                "kind": result.kind,
                "status": result.status,
                "stats": result.stats,
                "error": result.error,
            },
            indent=2,
            ensure_ascii=False,
            default=str,
        )
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="neuralnotes",
        description="Always-on, feedback-learning AI news desk.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    serve = sub.add_parser("serve", help="Start the always-on scheduler and web desk.")
    serve.add_argument("--host", default=None, help="Override HOST.")
    serve.add_argument("--port", type=int, default=None, help="Override PORT.")
    serve.add_argument("--no-scheduler", action="store_true", help="Serve web UI without background jobs.")

    poll = sub.add_parser("poll-alerts", help="Run one group A alert poll now.")
    poll.add_argument("--no-baseline", action="store_true", help="Mail existing items instead of baselining.")

    digest = sub.add_parser("digest", help="Run the group B daily briefing now.")
    digest.add_argument("--force", action="store_true", help="Recheck the configured lookback window.")

    sub.add_parser("heartbeat", help="Run one proactive heartbeat check now.")
    sub.add_parser("dream", help="Compact feedback and traces into memory files now.")
    sub.add_parser("eval", help="Run deterministic online evals now.")
    sub.add_parser("pause", help="Engage the kill switch: scheduled jobs are skipped.")
    sub.add_parser("resume", help="Release the kill switch.")
    sub.add_parser("status", help="Print a JSON status snapshot.")

    schedule = sub.add_parser("schedule", help="Update persistent schedules (self-scheduling hook).")
    schedule.add_argument("--alerts-poll", type=int, default=None, help="Alert poll cadence in minutes.")
    schedule.add_argument("--heartbeat-minutes", type=int, default=None, help="Heartbeat cadence in minutes.")
    schedule.add_argument("--digest-time", default=None, help="Daily digest time, HH:MM local.")
    schedule.add_argument("--dream-time", default=None, help="Daily memory compaction time, HH:MM local.")
    schedule.add_argument("--reason", default=None, help="Why the schedule changed.")

    traces = sub.add_parser("traces", help="Print recent traces as JSON.")
    traces.add_argument("--limit", type=int, default=30)
    traces.add_argument("--kind", default=None)

    evals = sub.add_parser("evals", help="Print recent eval results as JSON.")
    evals.add_argument("--limit", type=int, default=30)

    audit = sub.add_parser("audit", help="Print recent audit events as JSON.")
    audit.add_argument("--limit", type=int, default=30)

    args = parser.parse_args(argv)
    settings = Settings()

    if args.command == "serve":
        if args.no_scheduler:
            settings.scheduler_enabled = False
        host = args.host or settings.host
        port = args.port or settings.port
        uvicorn.run("app.web:app", host=host, port=port, reload=False)
        return 0

    service = NeuralNotesService(settings)
    try:
        if args.command == "poll-alerts":
            if args.no_baseline:
                settings.baseline_on_first_poll = False
                service.settings.baseline_on_first_poll = False
            result = service.poll_alerts(surface="cli")
            _print_result(result)
            return 1 if result.status == "error" else 0
        if args.command == "digest":
            result = service.run_digest(force=args.force, surface="cli")
            _print_result(result)
            return 1 if result.status == "error" else 0
        if args.command == "heartbeat":
            result = service.run_heartbeat(surface="cli")
            _print_result(result)
            return 1 if result.status == "error" else 0
        if args.command == "dream":
            result = service.run_dreaming(surface="cli")
            _print_result(result)
            return 1 if result.status == "error" else 0
        if args.command == "eval":
            results = service.run_evals(surface="cli")
            print(json.dumps(results, indent=2, ensure_ascii=False, default=str))
            return 0 if all(item["passed"] for item in results) else 1
        if args.command == "pause":
            service.pause(actor="operator", surface="cli")
            print(json.dumps({"paused": True}))
            return 0
        if args.command == "resume":
            service.resume(actor="operator", surface="cli")
            print(json.dumps({"paused": False}))
            return 0
        if args.command == "schedule":
            updated = service.update_schedule(
                alerts_poll_minutes=args.alerts_poll,
                heartbeat_minutes=args.heartbeat_minutes,
                digest_time=args.digest_time,
                dream_time=args.dream_time,
                actor="operator",
                surface="cli",
                reason=args.reason,
            )
            print(json.dumps(updated, indent=2))
            return 0
        if args.command == "traces":
            print(json.dumps(service.store.list_traces(limit=args.limit, kind=args.kind), indent=2, ensure_ascii=False, default=str))
            return 0
        if args.command == "evals":
            print(json.dumps(service.store.list_evals(limit=args.limit), indent=2, ensure_ascii=False, default=str))
            return 0
        if args.command == "audit":
            print(json.dumps(service.store.list_audit_events(limit=args.limit), indent=2, ensure_ascii=False, default=str))
            return 0
        if args.command == "status":
            print(json.dumps(service.status_snapshot(), indent=2, ensure_ascii=False, default=str))
            return 0
    finally:
        service.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
