from backend.models.crawler_models import CrawlOptions, JobRecord
from backend.storage.crawl_storage import CrawlStorage, slugify_url


def test_url_slug_is_safe_and_stable() -> None:
    assert slugify_url("https://www.example.test/docs/start/") == "example-test-docs-start"


def test_job_and_single_markdown_artifact_persist(settings) -> None:
    storage = CrawlStorage(settings)
    job = JobRecord(
        job_id="abcdef1234567890",
        homepage_url="https://example.test/",
        options=CrawlOptions(),
    )
    storage.save_job(job)
    assert storage.load_job(job.job_id).homepage_url == job.homepage_url

    first = storage.save_knowledgebase(job, "# Example\n\n## Content\n")
    second = storage.save_knowledgebase(job, "# Updated\n\n## Content\n")
    assert first == second
    files = list(settings.knowledgebases_dir.glob("*.md"))
    assert len(files) == 1
    assert files[0].read_text(encoding="utf-8").startswith("# Updated")


def test_unsafe_job_id_is_not_resolved(settings) -> None:
    assert CrawlStorage(settings).job_path("../escape") is None
