"""Local command-line harness for G2. Authenticated HTTP integration is G3."""

import argparse
import json
import sqlite3
from dataclasses import asdict
from pathlib import Path

from continuum.adapters.persistence.resolution import SQLiteResolutionRepository
from continuum.application.resolution import ContextResolver, DecisionQuery
from continuum.domain.query import QueryInputError
from continuum.domain.records import VIEWER_ROLES


def main() -> int:
    parser = argparse.ArgumentParser(description="Resolve an organizational decision locally")
    parser.add_argument("question")
    parser.add_argument("--project")
    parser.add_argument("--topic")
    parser.add_argument("--as-of", required=True)
    parser.add_argument("--viewer-role", required=True, choices=sorted(VIEWER_ROLES))
    parser.add_argument("--snapshot", type=Path, default=Path("data/snapshots/continuum.sqlite"))
    args = parser.parse_args()
    try:
        resolver = ContextResolver(SQLiteResolutionRepository(args.snapshot))
        answer = resolver.resolve(
            DecisionQuery(args.question, args.as_of, args.project, args.topic), args.viewer_role
        )
    except QueryInputError as exc:
        parser.exit(1, f"Resolution failed: {exc}\n")
    except (sqlite3.Error, OSError, ValueError):
        parser.exit(1, "Resolution failed: snapshot is unavailable\n")
    print(json.dumps(asdict(answer), indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
