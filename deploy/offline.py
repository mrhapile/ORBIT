"""Standalone offline bundle launcher. Uses the system Python standard library only."""

import argparse
import hashlib
import json
import os
import platform
import subprocess
import sys
import venv
from pathlib import Path
from typing import Any


def sha256(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def payload(base: Path) -> dict[str, str]:
    result = {}
    for folder in ("wheelhouse", "web", "data", "deploy"):
        directory = base / folder
        if directory.is_symlink() or not directory.is_dir():
            raise ValueError(f"Missing release directory: {folder}")
        for path in sorted(directory.rglob("*")):
            if path.is_symlink():
                raise ValueError("Release payload cannot contain symlinks")
            if path.is_file():
                result[path.relative_to(base).as_posix()] = sha256(path)
    for filename in ("requirements.runtime.lock", "launch.py"):
        path = base / filename
        if path.is_symlink() or not path.is_file():
            raise ValueError(f"Missing release file: {filename}")
        result[filename] = sha256(path)
    return result


def verify(base: Path) -> dict[str, Any]:
    manifest = json.loads((base / "manifest.json").read_text(encoding="utf-8"))
    if (
        not isinstance(manifest, dict)
        or manifest.get("schema_version") != 1
        or manifest.get("files") != payload(base)
    ):
        raise ValueError("Release manifest verification failed")
    expected_platform = [
        platform.system(),
        platform.machine(),
        f"{sys.version_info.major}.{sys.version_info.minor}",
    ]
    if manifest.get("platform") != expected_platform:
        raise ValueError(
            "Release requires the matching operating system, architecture and Python minor version"
        )
    return manifest


def interpreter(base: Path) -> Path:
    return base / ".venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


def install(base: Path) -> None:
    if (base / ".venv").exists():
        raise ValueError(
            "Release environment already exists; use a fresh extracted bundle to reinstall"
        )
    venv.EnvBuilder(with_pip=True).create(base / ".venv")
    wheels = sorted((base / "wheelhouse").glob("continuum_api-*.whl"))
    if len(wheels) != 1:
        raise ValueError("Expected exactly one Continuum application wheel")
    env = {**os.environ, "PIP_NO_INDEX": "1", "PIP_DISABLE_PIP_VERSION_CHECK": "1"}
    subprocess.run(
        [
            str(interpreter(base)),
            "-m",
            "pip",
            "--isolated",
            "install",
            "--no-index",
            "--only-binary=:all:",
            "--find-links",
            str(base / "wheelhouse"),
            "-r",
            str(base / "requirements.runtime.lock"),
            str(wheels[0]),
        ],
        check=True,
        env=env,
    )
    subprocess.run([str(interpreter(base)), "-m", "pip", "check"], check=True, env=env)
    (base / "data/continuum.sqlite").chmod(0o444)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("verify", "install", "provision", "run"))
    parser.add_argument("--env-file", type=Path)
    parser.add_argument("--auth-dir", type=Path)
    parser.add_argument("--port", default="8000")
    args = parser.parse_args()
    base = Path(__file__).resolve().parent
    verify(base)
    if args.action == "verify":
        print("Release manifest and platform verified.")
    elif args.action == "install":
        install(base)
    elif args.action == "provision":
        python = interpreter(base)
        if not python.is_file() or args.auth_dir is None:
            parser.error("Install first and specify --auth-dir outside the extracted release")
        target = args.auth_dir.resolve()
        if target == base or base in target.parents:
            parser.error("Local account files must be outside the release directory")
        subprocess.run(
            [str(python), "-I", "-m", "continuum.local_accounts", str(target), "--port", args.port],
            check=True,
        )
    else:
        python = interpreter(base)
        if not python.is_file():
            parser.error("Install the offline environment first")
        env = {
            **os.environ,
            "CONTINUUM_SNAPSHOT": str(base / "data/continuum.sqlite"),
            "CONTINUUM_WEB_DIST": str(base / "web"),
            "CONTINUUM_LOG_CONFIG": str(base / "deploy/logging.json"),
            "CONTINUUM_HOST": "127.0.0.1",
            "CONTINUUM_REQUIRE_AUTH": "1",
            "PYTHONDONTWRITEBYTECODE": "1",
        }
        env.pop("PYTHONPATH", None)
        env.pop("PYTHONHOME", None)
        command = [str(python), "-I", "-m", "continuum.serve"]
        if args.env_file:
            command += ["--env-file", str(args.env_file.resolve())]
        os.execve(str(python), command, env)


if __name__ == "__main__":
    main()
