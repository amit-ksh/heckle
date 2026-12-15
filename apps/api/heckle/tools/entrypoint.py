"""Start the requested role from the Heckle container image."""

import argparse
import asyncio
import os
import subprocess
import sys
from collections.abc import Callable

from sqlalchemy import text

from heckle.core.config import Settings
from heckle.core.database import database_engine

# Arbitrary constant shared by every task so parallel starts take turns migrating.
MIGRATION_LOCK_KEY = 7_219_220_261_215


def run_alembic() -> None:
    subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"], check=True)


async def migrate_with_lock(
    settings: Settings,
    runner: Callable[[], None] = run_alembic,
    *,
    lock_key: int = MIGRATION_LOCK_KEY,
) -> None:
    """Run migrations while holding a Postgres advisory lock so parallel tasks don't race."""
    engine = database_engine(
        settings.migration_database_url or settings.database_url, migrations=True
    )
    try:
        async with engine.connect() as connection:
            connection = await connection.execution_options(isolation_level="AUTOCOMMIT")
            await connection.execute(text("SELECT pg_advisory_lock(:key)"), {"key": lock_key})
            try:
                await asyncio.to_thread(runner)
            finally:
                await connection.execute(text("SELECT pg_advisory_unlock(:key)"), {"key": lock_key})
    finally:
        await engine.dispose()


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
        settings = Settings()
        if settings.migrate_on_start:
            asyncio.run(migrate_with_lock(settings))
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
