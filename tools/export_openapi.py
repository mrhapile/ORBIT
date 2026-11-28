"""Emit a credential-free API contract for frontend code generation."""

import json
from pathlib import Path

from continuum.bootstrap import create_app
from continuum.config import Settings


def main() -> None:
    app = create_app(Settings(Path("unused.sqlite"), Path("unused-web")))
    print(json.dumps(app.openapi(), sort_keys=True))


if __name__ == "__main__":
    main()
