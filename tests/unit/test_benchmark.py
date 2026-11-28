"""Benchmark bookkeeping must fail closed rather than silently skip checks."""

import math

import pytest
from eval.benchmark import EXPECTED_TOTALS, complete
from eval.results import Results, latency_summary


def test_results_preserve_failures_and_dimensions() -> None:
    results = Results()
    assert not results.ok
    results.check(True, "P001 boundary", "temporal")
    results.check(False, "P002 denial", "authorization")
    results.observe("query", 5.0)
    summary = results.summary()
    assert summary["passed"] == 1 and summary["total"] == 2
    assert not summary["ok"]
    assert summary["dimensions"]["authorization"] == {"passed": 0, "total": 1}
    assert summary["checks"][1]["label"] == "P002 denial"
    assert summary["latency_ms"]["query"] == {"samples": 1, "median": 5, "p95": 5, "max": 5}


def test_latency_quantiles_are_nearest_rank_and_order_independent() -> None:
    assert latency_summary(list(range(20, 0, -1))) == {
        "samples": 20,
        "median": 10.5,
        "p95": 19,
        "max": 20,
    }


@pytest.mark.parametrize("samples", [[], [-1.0], [math.inf], [math.nan]])
def test_invalid_latency_samples_are_rejected(samples: list[float]) -> None:
    with pytest.raises(ValueError):
        latency_summary(samples)


def test_gate_rejects_partial_empty_missing_or_failed_suites() -> None:
    suites = {
        name: {"ok": True, "passed": count, "total": count}
        for name, count in EXPECTED_TOTALS.items()
    }
    assert complete(suites)
    assert not complete({})
    assert not complete({name: row for name, row in suites.items() if name != "practice"})
    assert not complete({**suites, "practice": {"ok": True, "passed": 13, "total": 13}})
    assert not complete({**suites, "practice": {"ok": False, "passed": 13, "total": 14}})
