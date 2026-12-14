#!/usr/bin/env python3
"""Crawl one URL end to end and report real timing, tree graph, and artifacts.

Usage:
    .venv/bin/python crawl_url.py https://example.com
    .venv/bin/python crawl_url.py https://example.com --level medium
    .venv/bin/python crawl_url.py https://example.com --out /tmp/kb

Outputs:
    <kb directory>/<slug>_<job>_knowledgebase.md   — the final Markdown
    <same path>.graph.json                         — the crawled tree graph
    A timing + tree summary on stdout.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
import time
from pathlib import Path

from backend.config import Settings
from backend.models.crawler_models import CrawlOptions, CrawlStartRequest
from backend.runtime import AppRuntime
from backend.services.estimate_service import PROFILE_SPECS


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("url", help="Homepage URL to crawl")
    parser.add_argument(
        "--level",
        choices=[spec["key"] for spec in PROFILE_SPECS],
        default="minimal",
        help="Extraction level (default: minimal)",
    )
    parser.add_argument(
        "--out",
        type=Path,
        default=None,
        help="Copy the Markdown and graph here (default: project data/knowledgebases)",
    )
    parser.add_argument(
        "--max-pages", type=int, default=None, help="Override the level's page cap"
    )
    parser.add_argument(
        "--data-dir", type=Path, default=None, help="Runtime job directory"
    )
    return parser.parse_args(argv)


def build_options(level: str, max_pages: int | None) -> CrawlOptions:
    spec = next(item for item in PROFILE_SPECS if item["key"] == level)
    options = CrawlOptions().model_copy(update=spec["overrides"])
    if max_pages is not None:
        options = options.model_copy(update={"max_pages": max_pages})
    return options


def tree_lines(graph: list[dict], limit: int = 40) -> list[str]:
    if not graph:
        return ["(no pages discovered)"]
    children: dict[str, list[dict]] = {}
    roots: list[dict] = []
    known = {node["id"] for node in graph}
    for node in graph:
        parent = node.get("parent") or ""
        if parent and parent in known and parent != node["id"]:
            children.setdefault(parent, []).append(node)
        else:
            roots.append(node)
    lines: list[str] = []
    count = 0

    def walk(node: dict, prefix: str, last: bool) -> None:
        nonlocal count
        if count >= limit:
            return
        count += 1
        connector = "" if not prefix else ("└─ " if last else "├─ ")
        label = node.get("title") or node.get("url") or node["id"]
        depth = node.get("depth", 0)
        status = node.get("status", "")
        chars = node.get("characters") or 0
        if node.get("kind") == "section":
            suffix = (
                f"  [section, {node.get('pages_crawled', 0)}/"
                f"{node.get('pages_total', 0)} crawled]"
            )
        else:
            suffix = f"  [{status}, {chars:,} chars]" if chars else f"  [{status}]"
        lines.append(f"{prefix}{connector}{label}{suffix}  (level {depth})")
        kids = children.get(node["id"], [])
        for index, child in enumerate(kids):
            walk(child, prefix + ("   " if last else "│  "), index == len(kids) - 1)

    for index, root in enumerate(roots):
        walk(root, "", index == len(roots) - 1)
    if len(graph) > count:
        lines.append(f"… {len(graph) - count} more nodes (see graph.json)")
    return lines


def stage_timings(job) -> list[tuple[str, float]]:
    events = job.stage_history
    timings: list[tuple[str, float]] = []
    for index, event in enumerate(events):
        end = events[index + 1].at if index + 1 < len(events) else job.finished_at
        if end is None:
            continue
        seconds = (end - event.at).total_seconds()
        if timings and timings[-1][0] == event.stage:
            timings[-1] = (event.stage, timings[-1][1] + seconds)
        else:
            timings.append((event.stage, seconds))
    return timings


async def run(args: argparse.Namespace) -> int:
    settings = Settings(inline_jobs=True)
    if args.data_dir:
        settings = settings.model_copy(update={"data_dir": args.data_dir})
    runtime = AppRuntime(settings)
    options = build_options(args.level, args.max_pages)

    await runtime.startup()
    try:
        if not runtime.ready_for_jobs:
            degraded = [
                f"{component.name}: {component.detail}"
                for component in runtime.readiness().components
                if not component.ready
            ]
            print("Not ready:\n  " + "\n  ".join(degraded), file=sys.stderr)
            return 2

        started = time.perf_counter()
        job = await runtime.start_job(
            CrawlStartRequest(homepage_url=args.url, options=options)
        )
        elapsed = time.perf_counter() - started

        markdown = runtime.storage.read_knowledgebase(job)
        if job.status.value not in {"completed", "needs_review"} or not markdown:
            print(f"Crawl failed: {job.error or job.message}", file=sys.stderr)
            return 1

        md_path = runtime.storage.knowledgebase_path(job)
        assert md_path is not None
        graph_payload = {
            "homepage_url": job.homepage_url,
            "job_id": job.job_id,
            "level": args.level,
            "pages_crawled": len(job.pages),
            "nodes": job.graph,
        }
        if args.out:
            args.out.mkdir(parents=True, exist_ok=True)
            md_path = args.out / md_path.name
        graph_path = md_path.with_suffix(".graph.json")
        md_path.write_text(markdown.rstrip() + "\n", encoding="utf-8")
        graph_path.write_text(
            json.dumps(graph_payload, indent=2, ensure_ascii=False), encoding="utf-8"
        )

        words = len(markdown.split())
        print(f"\nCrawled {job.homepage_url}  ({args.level})")
        print(f"  status      {job.status.value}")
        print(f"  pages       {len(job.pages)} crawled, {len(job.failures)} failed")
        print(f"  time        {elapsed:.1f}s total")
        for stage, seconds in stage_timings(job):
            print(f"    {stage:<22} {seconds:6.1f}s")
        print(f"  markdown    {md_path}  ({len(markdown):,} chars, {words:,} words)")
        print(f"  graph       {graph_path}  ({len(job.graph)} nodes)")
        print("\nSite tree:")
        for line in tree_lines(job.graph):
            print("  " + line)
        return 0
    finally:
        await runtime.shutdown()


def main() -> int:
    return asyncio.run(run(parse_args()))


if __name__ == "__main__":
    raise SystemExit(main())
