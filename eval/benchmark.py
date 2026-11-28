"""Reproducible local benchmark report, without participant text or private credentials."""

import argparse
import asyncio
import hashlib
import json
import platform
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from continuum.adapters.persistence.snapshot import inspect_snapshot
from eval import verify_api, verify_history, verify_practice, verify_temporal_api, verify_variants

EXPECTED_TOTALS = {
    "practice": 14,
    "history": 144,
    "authenticated_api": 320,
    "variants": 80,
    "temporal_api": 120,
}


def git(*args: str) -> str:
    return subprocess.check_output(["git", *args], text=True).strip()


def file_sha256(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def code_fingerprint() -> str:
    """Fingerprint tracked and newly authored code/config, excluding local inputs."""
    paths = (
        subprocess.check_output(
            [
                "git",
                "ls-files",
                "-z",
                "--cached",
                "--others",
                "--exclude-standard",
                "--",
                "apps/api",
                "apps/web/src",
                "db",
                "eval",
                "tests",
                "tools",
                "Makefile",
                "pyproject.toml",
                "requirements.lock",
                "package.json",
                "package-lock.json",
            ]
        )
        .decode()
        .split("\0")
    )
    digest = hashlib.sha256()
    for name in sorted(set(paths) - {""}):
        path = Path(name)
        digest.update(name.encode() + b"\0")
        digest.update((file_sha256(path) if path.is_file() else "MISSING").encode() + b"\0")
    return digest.hexdigest()


def complete(suites: dict[str, Any]) -> bool:
    return set(suites) == set(EXPECTED_TOTALS) and all(
        suite["ok"]
        and suite["total"] == EXPECTED_TOTALS[name]
        and suite["passed"] == suite["total"]
        for name, suite in suites.items()
    )


def render_markdown(report: dict[str, Any]) -> str:
    lines = [
        "# Continuum — Workbook benchmark",
        "",
        f"- Run: {report['generated_at']}",
        f"- Git baseline: `{report['git_commit']}` (dirty: {report['git_dirty']})",
        f"- Workbook SHA-256 (snapshot manifest): `{report['snapshot_sha256']}`",
        f"- SQLite file SHA-256: `{report['sqlite_sha256']}`",
        f"- Code/config fingerprint: `{report['code_sha256']}`",
        f"- Environment: {report['environment']}",
        f"- Gate: **{'PASS' if report['ok'] else 'FAIL'}**",
        "",
        "| Suite | Passed | Total | Expected |",
        "|---|---:|---:|---:|",
    ]
    for name, suite in report["suites"].items():
        lines.append(f"| {name} | {suite['passed']} | {suite['total']} | {EXPECTED_TOTALS[name]} |")
    lines.extend(
        [
            "",
            "## Coverage dimensions",
            "",
            "| Suite | Dimension | Passed | Total |",
            "|---|---|---:|---:|",
        ]
    )
    for name, suite in report["suites"].items():
        for dimension, row in suite["dimensions"].items():
            lines.append(f"| {name} | {dimension} | {row['passed']} | {row['total']} |")
    lines.extend(
        [
            "",
            "## Authenticated query latency (in-process ASGI, milliseconds)",
            "",
            "| Cohort | Samples | Median | p95 | Maximum |",
            "|---|---:|---:|---:|---:|",
        ]
    )
    for operation, row in report["suites"]["authenticated_api"]["latency_ms"].items():
        lines.append(
            f"| {operation} | {row['samples']} | {row['median']} | {row['p95']} | {row['max']} |"
        )
    lines.extend(["", "## Failed checks", ""])
    failures = [
        f"- {name}: {check['label']}"
        for name, suite in report["suites"].items()
        for check in suite["checks"]
        if not check["passed"]
    ]
    lines.extend(failures or ["None."])
    lines.extend(
        [
            "",
            "## Scope and limitations",
            "",
            "- Counts overlap across suites; they are not unique queries or a jury score.",
            "- The practice oracle is derived from the released participant workbook, "
            "not an unseen jury test.",
            "- Latency measures sequential authenticated ASGI requests, excluding login, "
            "network, browser and container overhead. No separate warm-up; nearest-rank p95.",
            "- Unit/integration tests, browser tests, production build and contract checks "
            "are separate release checks.",
            "- Report contains identifiers and outcomes only; no credentials or raw workbook text.",
            "",
        ]
    )
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("workbook", type=Path)
    parser.add_argument("--snapshot", type=Path, default=Path("data/snapshots/continuum.sqlite"))
    parser.add_argument("--credentials", type=Path, default=Path("data/raw/demo-credentials.json"))
    parser.add_argument("--env-file", type=Path, default=Path(".env.local"))
    parser.add_argument("--output", type=Path, default=Path("eval/results"))
    args = parser.parse_args()
    snapshot = inspect_snapshot(args.snapshot)
    revision, dirty = git("rev-parse", "HEAD"), bool(git("status", "--porcelain"))
    sqlite_hash, code_hash = file_sha256(args.snapshot), code_fingerprint()
    suites = {
        "practice": verify_practice.evaluate(args.workbook, args.snapshot).summary(),
        "history": verify_history.evaluate(args.workbook, args.snapshot).summary(),
        "authenticated_api": asyncio.run(
            verify_api.evaluate(args.workbook, args.credentials, args.env_file, args.snapshot)
        ).summary(),
        "variants": verify_variants.evaluate(args.workbook, args.snapshot).summary(),
        "temporal_api": asyncio.run(
            verify_temporal_api.evaluate(
                args.workbook, args.snapshot, args.credentials, args.env_file
            )
        ).summary(),
    }
    if file_sha256(args.snapshot) != sqlite_hash or code_fingerprint() != code_hash:
        raise RuntimeError(
            "Snapshot or benchmark code changed during evaluation; rerun the benchmark"
        )
    ok = complete(suites)
    report = {
        "schema_version": 1,
        "generated_at": datetime.now(UTC).isoformat(),
        "git_commit": revision,
        "git_dirty": dirty,
        "snapshot_sha256": snapshot.sha256,
        "sqlite_sha256": sqlite_hash,
        "code_sha256": code_hash,
        "snapshot_counts": snapshot.counts,
        "environment": (
            f"Python {platform.python_version()}, {platform.system()} {platform.machine()}"
        ),
        "suites": suites,
        "ok": ok,
    }
    args.output.mkdir(parents=True, exist_ok=True)
    # Exclusive filenames prevent overwriting previously collected evidence.
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%S%fZ")
    base = args.output / f"benchmark-{stamp}"
    with base.with_suffix(".json").open("x", encoding="utf-8") as output:
        json.dump(report, output, indent=2, allow_nan=False)
        output.write("\n")
    with base.with_suffix(".md").open("x", encoding="utf-8") as output:
        output.write(render_markdown(report))
    print(f"Benchmark {'PASS' if ok else 'FAIL'}: {base.with_suffix('.md')}")
    return int(not ok)


if __name__ == "__main__":
    sys.exit(main())
