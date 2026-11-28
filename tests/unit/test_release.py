"""Release integrity, portability and safe account provisioning checks."""

import json
import platform
import stat
import sys
import zipfile
from pathlib import Path

import pytest
from deploy.offline import payload, verify
from tools.verify_release import extract

from continuum.local_accounts import provision
from continuum.serve import release_port


@pytest.mark.parametrize("value", ["0", "65536", "-1", "abc", "80.0", "００８０", " 8000"])
def test_invalid_release_port(value: str) -> None:
    with pytest.raises(ValueError):
        release_port(value)


def test_dynamic_release_port() -> None:
    assert release_port("8081") == 8081


def fixture_bundle(base: Path) -> None:
    for folder in ("web", "wheelhouse", "data", "deploy"):
        (base / folder).mkdir()
        (base / folder / "file").write_text("fixture")
    for filename in ("requirements.runtime.lock", "launch.py"):
        (base / filename).write_text("fixture")
    (base / "manifest.json").write_text(
        json.dumps(
            {
                "schema_version": 1,
                "platform": [
                    platform.system(),
                    platform.machine(),
                    f"{sys.version_info.major}.{sys.version_info.minor}",
                ],
                "files": payload(base),
            }
        )
    )


def test_manifest_detects_tampering_and_extra_files(tmp_path: Path) -> None:
    fixture_bundle(tmp_path)
    verify(tmp_path)
    (tmp_path / "web/file").write_text("modified")
    with pytest.raises(ValueError):
        verify(tmp_path)
    (tmp_path / "web/file").write_text("fixture")
    (tmp_path / "data/extra").write_text("unexpected")
    with pytest.raises(ValueError):
        verify(tmp_path)


def test_manifest_rejects_wrong_platform_and_symlink(tmp_path: Path) -> None:
    fixture_bundle(tmp_path)
    manifest = json.loads((tmp_path / "manifest.json").read_text())
    manifest["platform"] = ["OtherOS", "other-arch", "3.14"]
    (tmp_path / "manifest.json").write_text(json.dumps(manifest))
    with pytest.raises(ValueError, match="matching operating system"):
        verify(tmp_path)
    (tmp_path / "web/link").symlink_to(tmp_path / "web/file")
    with pytest.raises(ValueError, match="symlinks"):
        payload(tmp_path)


def test_archive_rejects_path_traversal(tmp_path: Path) -> None:
    archive = tmp_path / "bad.zip"
    with zipfile.ZipFile(archive, "w") as bundle:
        bundle.writestr("../outside.txt", "not permitted")
    with pytest.raises(ValueError, match="Unsafe release archive"):
        extract(archive, tmp_path / "extract")
    assert not (tmp_path / "outside.txt").exists()


def test_provision_is_private_and_never_overwrites(tmp_path: Path) -> None:
    provision(tmp_path, 8081)
    credentials = tmp_path / "demo-credentials.json"
    config = tmp_path / ".env.local"
    original = credentials.read_bytes(), config.read_bytes()
    assert stat.S_IMODE(credentials.stat().st_mode) == 0o600
    assert stat.S_IMODE(config.stat().st_mode) == 0o600
    assert b"PORT=8081" in original[1]
    with pytest.raises(FileExistsError):
        provision(tmp_path, 8081)
    assert original == (credentials.read_bytes(), config.read_bytes())


def test_runtime_lock_is_a_subset_of_dev_lock() -> None:
    def lines(path: str) -> set[str]:
        return {
            line
            for line in Path(path).read_text().splitlines()
            if line and not line.startswith("#")
        }

    runtime = lines("requirements.runtime.lock")
    assert runtime <= lines("requirements.lock")
    assert not any(line.startswith(("pytest==", "mypy==", "ruff==", "httpx==")) for line in runtime)
