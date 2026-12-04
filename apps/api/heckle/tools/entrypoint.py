"""Start the requested role from the Heckle container image."""

import argparse
import os
import sys


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "role",
        choices=("api", "worker-dial", "worker-analysis", "migrate"),
        nargs="?",
        default="api",
    )
    role = parser.parse_args(argv).role
    if role == "api":
        args = [
            "uvicorn",
            "heckle.api.main:create_app",
            "--factory",
            "--host",
            "0.0.0.0",
            "--port",
            os.getenv("PORT") or "8000",
            "--proxy-headers",
        ]
    elif role == "migrate":
        args = ["alembic", "upgrade", "head"]
    else:
        args = ["heckle.workers.worker", role.removeprefix("worker-")]
    os.execv(sys.executable, [sys.executable, "-m", *args])


if __name__ == "__main__":
    main()
