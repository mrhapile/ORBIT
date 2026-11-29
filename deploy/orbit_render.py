"""Start ORBIT on its mounted Render disk, or provision its synthetic demo."""

import os
import pwd
import sys
from pathlib import Path

VOLUME = Path("/var/data/orbit")
DATABASE = VOLUME / "orbit.sqlite"
ORIGIN_ENV = "ORBIT_ALLOWED_ORIGINS"


def main() -> None:
    args = sys.argv[1:]
    if args not in ([], ["init"], ["seed"]):
        raise SystemExit("Use orbit_render.py [init|seed]")

    mounts = Path("/proc/self/mountinfo").read_text().splitlines()
    if not any(line.split()[4] == str(VOLUME) for line in mounts):
        raise SystemExit("Attach the ORBIT persistent disk at /var/data/orbit")
    if os.environ.get("ORBIT_OPERATIONS_DB") != str(DATABASE):
        raise SystemExit("Set ORBIT_OPERATIONS_DB to /var/data/orbit/orbit.sqlite")
    if os.environ.get("ORBIT_SECURE_COOKIE") != "1":
        raise SystemExit("Set ORBIT_SECURE_COOKIE=1 for the hosted demo")

    origin = os.environ.get("RENDER_EXTERNAL_URL", "").rstrip("/")
    if not os.environ.get(ORIGIN_ENV) and origin:
        os.environ[ORIGIN_ENV] = origin

    from continuum.config import Settings

    settings = Settings.from_env()
    if settings.auth or settings.gmail or settings.slack or settings.jira:
        raise SystemExit("The synthetic ORBIT service requires its own configuration")

    account = pwd.getpwnam("appuser")
    if os.geteuid() == 0:
        os.chown(VOLUME, account.pw_uid, account.pw_gid)
        VOLUME.chmod(0o700)
        os.setgroups([])
        os.setgid(account.pw_gid)
        os.setuid(account.pw_uid)
    if os.geteuid() != account.pw_uid:
        raise SystemExit("Run ORBIT as its dedicated application user")
    os.chdir("/app")
    if args:
        command = [sys.executable, "-m", "tools.orbit", args[0], "--username", "demo"]
        if args[0] == "seed":
            command.extend(["--showcase", "--communications"])
    else:
        os.environ.pop("ORBIT_INITIAL_PASSWORD", None)
        command = [
            sys.executable,
            "-m",
            "uvicorn",
            "continuum.bootstrap:app",
            "--host",
            "0.0.0.0",
            "--port",
            os.environ["PORT"],
            "--workers",
            "1",
            "--no-access-log",
            "--log-config",
            "/app/deploy/logging.json",
        ]
    os.execv(sys.executable, command)


if __name__ == "__main__":
    main()
