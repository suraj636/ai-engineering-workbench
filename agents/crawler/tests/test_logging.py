import json
import logging

from main import JsonLogFormatter, TextLogFormatter


def test_json_log_formatter_preserves_structured_request_fields() -> None:
    record = logging.LogRecord(
        name="backend.http",
        level=logging.INFO,
        pathname=__file__,
        lineno=12,
        msg="API request completed",
        args=(),
        exc_info=None,
    )
    record.event = "api_request"
    record.method = "POST"
    record.path = "/api/crawl/start"
    record.status_code = 202
    record.duration_ms = 12.5

    payload = json.loads(JsonLogFormatter().format(record))

    assert payload["event"] == "api_request"
    assert payload["method"] == "POST"
    assert payload["path"] == "/api/crawl/start"
    assert payload["status_code"] == 202
    assert payload["duration_ms"] == 12.5


def test_text_log_formatter_is_readable_without_colour() -> None:
    record = logging.LogRecord(
        name="backend.agents.crawler_nodes",
        level=logging.INFO,
        pathname=__file__,
        lineno=21,
        msg="Crawled 13 successful pages; 13/20 page slots used",
        args=(),
        exc_info=None,
    )
    record.event = "job_progress"
    record.stage = "crawl_pages"
    record.extracted_characters = 768194

    line = TextLogFormatter(color=False).format(record)

    assert "CRAWL" in line
    assert "Crawled 13 successful pages" in line
    assert "768,194 chars" in line
    assert "\x1b[" not in line


def test_text_log_formatter_separates_jobs() -> None:
    def record(event: str, message: str) -> logging.LogRecord:
        item = logging.LogRecord(
            name="backend.services.job_manager",
            level=logging.INFO,
            pathname=__file__,
            lineno=30,
            msg=message,
            args=(),
            exc_info=None,
        )
        item.event = event
        return item

    formatter = TextLogFormatter(color=False)
    start = formatter.format(record("job_started", "Crawl job execution started"))
    finish = formatter.format(record("job_finished", "Crawl job execution finished"))
    assert start.startswith("\n")
    assert "─" in start
    assert "─" in finish
