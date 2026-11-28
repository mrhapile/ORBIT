"""Create private local demo credentials outside the immutable release payload."""

import argparse
import json
import os
import secrets
from pathlib import Path

from continuum.domain.identity import DemoAccount
from continuum.serve import release_port


def write_private(path: Path, contents: str) -> None:
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
        stream.write(contents)


def provision(directory: Path, port: int) -> None:
    config, credentials = directory / ".env.local", directory / "demo-credentials.json"
    directory.mkdir(parents=True, exist_ok=True, mode=0o700)
    if config.exists() or credentials.exists():
        raise FileExistsError("Local account files already exist; no credentials were overwritten")
    plain, hashed = {}, {}
    for username, role in (("staff", "Staff"), ("manager", "Manager"), ("external", "External")):
        password = secrets.token_urlsafe(24)
        account = DemoAccount.create(username, role, password)
        plain[username] = {"role": role, "password": password}
        hashed[username] = {
            "role": role,
            "salt": account.salt.hex(),
            "digest": account.digest.hex(),
        }
    environment = (
        "CONTINUUM_REQUIRE_AUTH=1\n"
        f"CONTINUUM_SESSION_SECRET={secrets.token_hex(32)}\n"
        f"CONTINUUM_DEMO_ACCOUNTS='{json.dumps(hashed, separators=(',', ':'))}'\n"
        f"CONTINUUM_ALLOWED_ORIGINS=http://127.0.0.1:{port},http://localhost:{port}\n"
        "CONTINUUM_SECURE_COOKIE=0\nCONTINUUM_SESSION_TTL=3600\n"
        f"PORT={port}\n"
    )
    write_private(credentials, json.dumps(plain, indent=2) + "\n")
    try:
        write_private(config, environment)
    except OSError:
        credentials.unlink()
        raise
    print("Local credentials provisioned in the selected private directory.")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--port", default="8000")
    args = parser.parse_args()
    provision(args.directory, release_port(args.port))


if __name__ == "__main__":
    main()
