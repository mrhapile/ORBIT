"""Offline ingestion entry point; no data is exposed over the HTTP API."""

import argparse
import json
import sqlite3
from pathlib import Path

from continuum.adapters.connectors.registry import get_connector
from continuum.adapters.persistence.snapshot import publish_snapshot
from continuum.application.ingestion import validate_batch
from continuum.domain.records import IngestionError


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate and publish an organizational snapshot")
    parser.add_argument("source", type=Path)
    parser.add_argument("--connector", default="excel")
    parser.add_argument("--output", type=Path, default=Path("data/snapshots/continuum.sqlite"))
    parser.add_argument("--migration", type=Path, default=Path("db/migrations/001_initial.sql"))
    args = parser.parse_args()
    try:
        if args.source.resolve() == args.output.resolve():
            raise IngestionError("Source and output must be different files")
        batch = validate_batch(get_connector(args.connector).read(args.source))
        info = publish_snapshot(batch, args.output, args.migration)
    except (IngestionError, OSError, sqlite3.Error) as exc:
        parser.exit(1, f"Ingestion failed: {exc}\n")
    print(
        json.dumps(
            {
                "source_sha256": info.sha256,
                "counts": info.counts,
                "decision_versions": info.versions,
                "graph_edges": info.edges,
                "output": str(args.output),
            },
            indent=2,
            sort_keys=True,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
