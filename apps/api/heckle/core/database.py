"""Async PostgreSQL engines for the API, workers, and migrations."""

import ssl
from typing import Any

from sqlalchemy.engine import URL, make_url
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine
from sqlalchemy.pool import NullPool


def is_neon(url: URL) -> bool:
    return (url.host or "").lower().rstrip(".").endswith(".neon.tech")


def database_engine(database_url: str, *, migrations: bool = False) -> AsyncEngine:
    url = make_url(database_url)
    connect_args: dict[str, Any] = {}
    options: dict[str, Any] = {"poolclass": NullPool} if migrations else {"pool_pre_ping": True}
    mode = url.query.get("sslmode")
    if mode:
        url = url.difference_update_query(["sslmode"])
        if is_neon(url):
            # asyncpg cannot use libpq channel binding. Verify Neon's TLS peer and hostname.
            connect_args["ssl"] = ssl.create_default_context()
            url = url.difference_update_query(["channel_binding"])
        else:
            connect_args["ssl"] = mode
    if is_neon(url) and (url.host or "").lower().split(".", 1)[0].endswith("-pooler"):
        # Neon PgBouncer manages protocol-level prepared statements across transactions.
        url = url.difference_update_query(["prepared_statement_cache_size", "statement_cache_size"])
        connect_args.update(prepared_statement_cache_size=0, statement_cache_size=0)
        if not migrations:
            options.update(pool_size=3, max_overflow=2)
    return create_async_engine(url, connect_args=connect_args, **options)
