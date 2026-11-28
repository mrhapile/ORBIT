"""Restore a verified read-only snapshot from a protected runtime secret file."""

import base64
import binascii
import hashlib
import hmac
import re
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory

from continuum.adapters.persistence.snapshot import inspect_snapshot

# Leave room under Render's combined 1 MB secret-file limit.
MAX_SECRET_BYTES = 900_000
SHA256 = re.compile(r"[0-9a-f]{64}")


@contextmanager
def restore_snapshot(
    secret_file: Path, expected_bytes: str, expected_workbook: str
) -> Iterator[Path]:
    if not SHA256.fullmatch(expected_bytes) or not SHA256.fullmatch(expected_workbook):
        raise ValueError("Hosted snapshot fingerprints are missing or invalid")
    with secret_file.open("rb") as stream:
        encoded = stream.read(MAX_SECRET_BYTES + 1)
    if not encoded or len(encoded) > MAX_SECRET_BYTES:
        raise ValueError("Hosted snapshot secret file is empty or too large")
    try:
        decoded = base64.b64decode(encoded.rstrip(b"\r\n"), validate=True)
    except (ValueError, binascii.Error):
        raise ValueError("Hosted snapshot secret file is invalid") from None
    if not hmac.compare_digest(hashlib.sha256(decoded).hexdigest(), expected_bytes):
        raise ValueError("Hosted snapshot fingerprint mismatch")
    with TemporaryDirectory(prefix="continuum-hosted-") as directory:
        snapshot = Path(directory) / "continuum.sqlite"
        with snapshot.open("xb") as stream:
            stream.write(decoded)
        snapshot.chmod(0o400)
        if inspect_snapshot(snapshot).sha256 != expected_workbook:
            raise ValueError("Hosted snapshot does not match the expected workbook")
        yield snapshot
