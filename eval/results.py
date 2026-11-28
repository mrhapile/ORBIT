"""Structured benchmark outcomes; no question text, response bodies or credentials."""

from dataclasses import asdict, dataclass
from math import ceil, isfinite
from statistics import median
from typing import Any


@dataclass(frozen=True)
class Check:
    label: str
    passed: bool
    dimension: str


class Results:
    def __init__(self) -> None:
        self.checks: list[Check] = []
        self.latencies: dict[str, list[float]] = {}

    def check(self, condition: bool, label: str, dimension: str = "functional") -> None:
        self.checks.append(Check(label, bool(condition), dimension))
        if not condition:
            print(f"FAIL: {label}")

    def observe(self, operation: str, elapsed_ms: float) -> None:
        if not isfinite(elapsed_ms) or elapsed_ms < 0:
            raise ValueError("Invalid latency measurement")
        self.latencies.setdefault(operation, []).append(elapsed_ms)

    @property
    def passed(self) -> int:
        return sum(check.passed for check in self.checks)

    @property
    def total(self) -> int:
        return len(self.checks)

    @property
    def ok(self) -> bool:
        return self.total > 0 and self.passed == self.total

    def summary(self) -> dict[str, Any]:
        dimensions = sorted({check.dimension for check in self.checks})
        return {
            "passed": self.passed,
            "total": self.total,
            "ok": self.ok,
            "dimensions": {
                dimension: {
                    "passed": sum(c.passed for c in self.checks if c.dimension == dimension),
                    "total": sum(c.dimension == dimension for c in self.checks),
                }
                for dimension in dimensions
            },
            "checks": [asdict(check) for check in self.checks],
            "latency_ms": {
                operation: latency_summary(samples)
                for operation, samples in sorted(self.latencies.items())
            },
        }


def latency_summary(samples: list[float]) -> dict[str, int | float]:
    if not samples or any(not isfinite(sample) or sample < 0 for sample in samples):
        raise ValueError("Latency samples must be finite, nonnegative and nonempty")
    ordered = sorted(samples)
    return {
        "samples": len(ordered),
        "median": round(median(ordered), 3),
        "p95": round(ordered[ceil(0.95 * len(ordered)) - 1], 3),
        "max": round(ordered[-1], 3),
    }
