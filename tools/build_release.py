"""Build the verified local wheel bundle or prepare only the Docker snapshot input."""

import argparse
import json
import platform
import shutil
import subprocess
import sys
import tempfile
from datetime import UTC, datetime
from pathlib import Path

from deploy.offline import payload, sha256

from continuum.adapters.persistence.snapshot import inspect_snapshot


def copy_snapshot(source: Path, destination: Path, workbook: Path) -> None:
    expected = sha256(workbook)
    if inspect_snapshot(source).sha256 != expected:
        raise ValueError("Snapshot and supplied workbook do not match")
    destination.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=destination.parent) as temporary:
        staged = Path(temporary) / "continuum.sqlite"
        shutil.copyfile(source, staged)
        if inspect_snapshot(staged).sha256 != expected or sha256(source) != sha256(staged):
            raise ValueError("Snapshot changed during release preparation")
        staged.chmod(0o444)
        staged.replace(destination)


def build(workbook: Path, snapshot: Path, output: Path) -> Path:
    subprocess.run(["npm", "run", "build"], check=True)
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%S%fZ")
    root = output / f"continuum-{platform.system().lower()}-{platform.machine()}-{stamp}"
    root.mkdir(parents=True, mode=0o700)
    wheelhouse = root / "wheelhouse"
    wheelhouse.mkdir()
    copy_snapshot(snapshot, root / "data/continuum.sqlite", workbook)
    shutil.copytree("apps/web/dist", root / "web")
    (root / "deploy").mkdir()
    shutil.copyfile("deploy/logging.json", root / "deploy/logging.json")
    shutil.copyfile("deploy/offline.py", root / "launch.py")
    shutil.copyfile("requirements.runtime.lock", root / "requirements.runtime.lock")
    subprocess.run(
        [
            sys.executable,
            "-m",
            "pip",
            "download",
            "--only-binary=:all:",
            "--no-deps",
            "--requirement",
            "requirements.runtime.lock",
            "--dest",
            str(wheelhouse),
        ],
        check=True,
    )
    with tempfile.TemporaryDirectory() as temporary:
        staging = Path(temporary)
        shutil.copyfile("pyproject.toml", staging / "pyproject.toml")
        shutil.copytree(
            "apps/api/continuum",
            staging / "apps/api/continuum",
            ignore=shutil.ignore_patterns("__pycache__", "*.pyc"),
        )
        subprocess.run(
            [
                sys.executable,
                "-m",
                "pip",
                "wheel",
                "--no-deps",
                "--no-build-isolation",
                "--no-index",
                "--wheel-dir",
                str(wheelhouse),
                str(staging),
            ],
            check=True,
        )
    manifest = {
        "schema_version": 1,
        "created_at": datetime.now(UTC).isoformat(),
        "git_commit": subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip(),
        "git_dirty": bool(
            subprocess.check_output(["git", "status", "--porcelain"], text=True).strip()
        ),
        "workbook_sha256": sha256(workbook),
        "platform": [
            platform.system(),
            platform.machine(),
            f"{sys.version_info.major}.{sys.version_info.minor}",
        ],
        "files": payload(root),
    }
    (root / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    subprocess.run([sys.executable, str(root / "launch.py"), "verify"], check=True)
    archive = Path(shutil.make_archive(str(root), "zip", root_dir=root))
    archive.chmod(0o600)
    print(f"Release archive: {archive} (SHA-256 {sha256(archive)})")
    return archive


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("workbook", type=Path)
    parser.add_argument("--snapshot", type=Path, default=Path("data/snapshots/continuum.sqlite"))
    parser.add_argument("--output", type=Path, default=Path("release"))
    parser.add_argument("--docker-input", action="store_true")
    args = parser.parse_args()
    if args.docker_input:
        copy_snapshot(args.snapshot, Path("release-input/continuum.sqlite"), args.workbook)
        print("Validated Docker snapshot prepared (ignored local release-input/continuum.sqlite).")
    else:
        build(args.workbook, args.snapshot, args.output.resolve())


if __name__ == "__main__":
    main()
