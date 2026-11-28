"""Generate one local credential set without overwriting any existing configuration."""

import json
import os
import secrets
from pathlib import Path

from continuum.domain.identity import DemoAccount


def write_private(path: Path, contents: str) -> None:
    # Exclusive creation and mode 0600 keep generated secrets local.
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
        stream.write(contents)


def main() -> int:
    config = Path(".env.local")
    credentials = Path("data/raw/demo-credentials.json")
    if config.exists() or credentials.exists():
        print("Demo configuration already exists; existing files were preserved.")
        return 1
    credentials.parent.mkdir(parents=True, exist_ok=True)
    plain = {}
    hashed = {}
    for username, role in (("staff", "Staff"), ("manager", "Manager"), ("external", "External")):
        password = secrets.token_urlsafe(24)
        account = DemoAccount.create(username, role, password)
        plain[username] = {"role": role, "password": password}
        hashed[username] = {
            "role": role,
            "salt": account.salt.hex(),
            "digest": account.digest.hex(),
        }
    configuration = (
        "CONTINUUM_REQUIRE_AUTH=1\n"
        f"CONTINUUM_SESSION_SECRET={secrets.token_hex(32)}\n"
        f"CONTINUUM_DEMO_ACCOUNTS='{json.dumps(hashed, separators=(',', ':'))}'\n"
        "CONTINUUM_ALLOWED_ORIGINS=http://127.0.0.1:5173,http://localhost:5173,"
        "http://127.0.0.1:8000,http://localhost:8000\n"
        "CONTINUUM_SECURE_COOKIE=0\n"
        "CONTINUUM_SESSION_TTL=3600\n"
    )
    write_private(credentials, json.dumps(plain, indent=2) + "\n")
    try:
        write_private(config, configuration)
    except OSError:
        credentials.unlink()
        raise
    print(f"Local auth configured in {config}; login credentials stored in {credentials}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
