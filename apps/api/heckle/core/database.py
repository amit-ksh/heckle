"""Async PostgreSQL engines for the API, workers, and migrations."""

from typing import Any

from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine
from sqlalchemy.pool import NullPool


def database_engine(database_url: str, *, migrations: bool = False) -> AsyncEngine:
    url = make_url(database_url)
    connect_args: dict[str, Any] = {}
    options: dict[str, Any] = {"poolclass": NullPool} if migrations else {"pool_pre_ping": True}
    mode = url.query.get("sslmode")
    if mode:
        url = url.difference_update_query(["sslmode"])
        connect_args["ssl"] = mode
    return create_async_engine(url, connect_args=connect_args, **options)
