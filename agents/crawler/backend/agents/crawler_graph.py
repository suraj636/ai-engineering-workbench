"""LangGraph assembly for crawl -> extract -> synthesize -> save."""

from __future__ import annotations

import logging
from functools import partial
from typing import TYPE_CHECKING

from langgraph.graph import END, START, StateGraph

from backend.agents import crawler_nodes
from backend.agents.crawler_nodes import CrawlGraphState, JobContext

if TYPE_CHECKING:
    from backend.models.crawler_models import JobRecord
    from backend.runtime import AppRuntime

log = logging.getLogger(__name__)

try:  # LangGraph 1.x keeps MemorySaver as an alias; older releases only had it.
    from langgraph.checkpoint.memory import MemorySaver
except ImportError:  # pragma: no cover - depends on the installed LangGraph
    from langgraph.checkpoint.memory import InMemorySaver as MemorySaver  # type: ignore


NODE_NAMES = [
    "fetch_homepage",
    "discover_urls",
    "crawl_pages",
    "aggregate_content",
    "calculate_tokens",
    "synthesize_content",
    "save_knowledgebase",
    "fail_job",
]


def build_crawler_graph(runtime: "AppRuntime", job: "JobRecord") -> object:
    """One graph per job, with a per-job in-memory checkpointer.

    The checkpoint is intentionally process-local: it makes stage transitions
    inspectable and prevents duplicate branch execution, but a server restart
    cannot resume a crawl. ``CrawlStorage.recover_incomplete_jobs`` marks such
    jobs failed rather than pretending they are still running.
    """
    context = JobContext(job, runtime.storage)
    workflow = StateGraph(CrawlGraphState)

    nodes = {
        "fetch_homepage": crawler_nodes.fetch_homepage,
        "discover_urls": crawler_nodes.discover_urls,
        "crawl_pages": crawler_nodes.crawl_pages,
        "aggregate_content": crawler_nodes.aggregate_content,
        "calculate_tokens": crawler_nodes.calculate_tokens,
        "synthesize_content": crawler_nodes.synthesize_content,
        "save_knowledgebase": crawler_nodes.save_knowledgebase,
        "fail_job": crawler_nodes.fail_job,
    }
    for name, node in nodes.items():
        workflow.add_node(name, partial(node, app_runtime=runtime, ctx=context))

    workflow.add_edge(START, "fetch_homepage")
    workflow.add_conditional_edges(
        "fetch_homepage",
        crawler_nodes.after_fetch,
        {"discover": "discover_urls", "fail": "fail_job"},
    )
    workflow.add_edge("discover_urls", "crawl_pages")
    workflow.add_conditional_edges(
        "crawl_pages",
        crawler_nodes.should_continue_crawl,
        {"crawl": "crawl_pages", "done": "aggregate_content"},
    )
    workflow.add_conditional_edges(
        "aggregate_content",
        crawler_nodes.after_aggregate,
        {"tokens": "calculate_tokens", "fail": "fail_job"},
    )
    workflow.add_conditional_edges(
        "calculate_tokens",
        crawler_nodes.after_tokens,
        {"synthesize": "synthesize_content", "fail": "fail_job"},
    )
    workflow.add_conditional_edges(
        "synthesize_content",
        crawler_nodes.after_synthesis,
        {"save": "save_knowledgebase", "fail": "fail_job"},
    )
    workflow.add_edge("save_knowledgebase", END)
    workflow.add_edge("fail_job", END)

    return workflow.compile(checkpointer=MemorySaver())
