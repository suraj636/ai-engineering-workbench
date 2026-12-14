from inference_lab.metrics import GenerationMetrics, percentile


def test_percentile_linear_interpolation() -> None:
    assert percentile([1.0, 2.0, 3.0, 4.0], 50) == 2.5
    assert percentile([], 95) == 0.0
    assert percentile([7.0], 95) == 7.0


def test_cache_metrics_use_prefill_and_decode_times() -> None:
    metrics = GenerationMetrics(
        mode="cache",
        prompt_tokens=10,
        generated_tokens=5,
        prefill_ms=100.0,
        ttft_ms=120.0,
        total_ms=600.0,
        decode_times_ms=[100.0, 100.0, 100.0, 100.0],
    ).finalize()

    assert metrics.prefill_tokens_per_sec == 100.0
    # Four tokens are generated after the prefill pass.
    assert metrics.decode_tokens_per_sec == 8.0
    assert metrics.total_tokens_per_sec > 8.0
    assert metrics.itl_mean_ms == 100.0
    assert metrics.itl_p95_ms == 100.0


def test_speculative_acceptance_rate() -> None:
    metrics = GenerationMetrics(
        mode="speculative",
        generated_tokens=12,
        draft_tokens=10,
        accepted_tokens=7,
        verification_steps=3,
    ).finalize()

    assert metrics.rejected_tokens == 3
    assert metrics.acceptance_rate == 0.7


def test_empty_metrics_are_safe() -> None:
    metrics = GenerationMetrics().finalize()
    assert metrics.decode_tokens_per_sec == 0.0
    assert metrics.acceptance_rate is None
    assert metrics.itl_p95_ms == 0.0
