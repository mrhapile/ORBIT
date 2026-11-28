"""Prepare private Render deployment inputs locally; never uploads anything."""

import argparse
import base64
import hashlib
import json
import secrets
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import urlsplit

from continuum.adapters.persistence.snapshot import inspect_snapshot
from continuum.domain.identity import AuthSettings, DemoAccount
from continuum.hosted_snapshot import MAX_SECRET_BYTES
from continuum.local_accounts import write_private


def https_origin(value: str) -> str:
    parsed = urlsplit(value)
    if (
        parsed.scheme != "https"
        or not parsed.hostname
        or parsed.username
        or parsed.password
        or parsed.path
        or parsed.query
        or parsed.fragment
        or parsed.port not in {None, 443}
    ):
        raise ValueError("Supply an exact HTTPS service origin without a trailing slash")
    if not parsed.hostname.endswith(".onrender.com"):
        raise ValueError("Expected the Render-assigned onrender.com service origin")
    return value


def prepare_snapshot(workbook: Path, snapshot: Path, output: Path) -> int:
    workbook_hash = hashlib.sha256(workbook.read_bytes()).hexdigest()
    if inspect_snapshot(snapshot).sha256 != workbook_hash:
        raise ValueError("Snapshot and workbook do not match")
    with snapshot.open("rb") as stream:
        data = stream.read(MAX_SECRET_BYTES + 1)
    encoded = base64.b64encode(data).decode("ascii")
    if len(encoded) > MAX_SECRET_BYTES:
        raise ValueError("Snapshot exceeds the hosted secret-file size budget")
    if (
        inspect_snapshot(snapshot).sha256 != workbook_hash
        or hashlib.sha256(snapshot.read_bytes()).digest() != hashlib.sha256(data).digest()
    ):
        raise ValueError("Snapshot changed during preparation")
    output.mkdir(parents=True, mode=0o700, exist_ok=False)
    write_private(output / "continuum-snapshot.b64", encoded)
    write_private(
        output / "snapshot.env",
        f"CONTINUUM_SNAPSHOT_SHA256={hashlib.sha256(data).hexdigest()}\nCONTINUUM_WORKBOOK_SHA256={workbook_hash}\n",
    )
    return len(encoded)


def prepare_accounts(origin: str, output: Path) -> None:
    origin = https_origin(origin)
    plain, hashed = {}, {}
    accounts = []
    secret = secrets.token_hex(32)
    for username, role in (("staff", "Staff"), ("manager", "Manager"), ("external", "External")):
        password = secrets.token_urlsafe(24)
        account = DemoAccount.create(username, role, password)
        accounts.append(account)
        plain[username] = {"role": role, "password": password}
        hashed[username] = {
            "role": role,
            "salt": account.salt.hex(),
            "digest": account.digest.hex(),
        }
    AuthSettings(bytes.fromhex(secret), tuple(accounts), frozenset({origin}), secure_cookie=True)
    config = (
        "CONTINUUM_HOSTED=1\nCONTINUUM_REQUIRE_AUTH=1\nCONTINUUM_SECURE_COOKIE=1\n"
        f"CONTINUUM_SESSION_SECRET={secret}\n"
        f"CONTINUUM_DEMO_ACCOUNTS='{json.dumps(hashed, separators=(',', ':'))}'\n"
        f"CONTINUUM_ALLOWED_ORIGINS={origin}\nCONTINUUM_SESSION_TTL=3600\n"
    )
    output.mkdir(parents=True, mode=0o700, exist_ok=False)
    write_private(output / ".env.hosted", config)
    write_private(output / "hosted-credentials.json", json.dumps(plain, indent=2) + "\n")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("snapshot", "accounts"))
    parser.add_argument("input", help="Workbook path for snapshot, exact HTTPS origin for accounts")
    parser.add_argument("--snapshot", type=Path, default=Path("data/snapshots/continuum.sqlite"))
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    output = (
        args.output
        or Path("deploy-private")
        / f"{args.action}-{datetime.now(UTC).strftime('%Y%m%dT%H%M%S%fZ')}"
    )
    if args.action == "snapshot":
        size = prepare_snapshot(Path(args.input), args.snapshot, output)
        print(f"Private snapshot inputs prepared locally: {output} ({size} encoded bytes).")
    else:
        prepare_accounts(args.input, output)
        print(
            f"Separate hosted credentials prepared locally: {output} "
            "(do not share the credential file)."
        )


if __name__ == "__main__":
    main()
