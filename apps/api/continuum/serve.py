"""Validated single-worker release entry point (no reload, no access logs)."""

import argparse
import os
from pathlib import Path

import uvicorn
from dotenv import load_dotenv

from continuum.adapters.persistence.snapshot import inspect_snapshot
from continuum.config import Settings


def release_port(value: str) -> int:
    if not value.isascii() or not value.isdecimal() or not 1 <= int(value) <= 65535:
        raise ValueError("PORT must be an integer between 1 and 65535")
    return int(value)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--env-file", type=Path)
    args = parser.parse_args()
    if args.env_file is not None and not args.env_file.is_file():
        parser.error("Authentication configuration file is unavailable")
    if args.env_file is not None:
        load_dotenv(args.env_file)
    settings = Settings.from_env()
    if settings.auth is None:
        parser.error("Release startup requires configured authentication")
    host = os.environ.get("CONTINUUM_HOST", "127.0.0.1")
    if not settings.auth.secure_cookie and host not in {"127.0.0.1", "::1", "localhost"}:
        if os.environ.get("CONTINUUM_LOCAL_CONTAINER") != "1":
            parser.error("Insecure cookies require a loopback-only local release")
    port = release_port(os.environ.get("PORT", "8000"))
    inspect_snapshot(settings.snapshot)
    if not (settings.web_dist / "index.html").is_file():
        parser.error("Compiled frontend is unavailable")
    logging = Path(os.environ.get("CONTINUUM_LOG_CONFIG", "deploy/logging.json"))
    if not logging.is_file():
        parser.error("Release logging configuration is unavailable")
    uvicorn.run(
        "continuum.bootstrap:app",
        host=host,
        port=port,
        workers=1,
        reload=False,
        access_log=False,
        log_config=str(logging),
    )


if __name__ == "__main__":
    main()
