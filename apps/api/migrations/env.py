"""Run Alembic using the application's async PostgreSQL configuration."""

import asyncio
import re
from logging.config import fileConfig

from alembic import context
from sqlalchemy import Connection

from heckle.core.config import Settings
from heckle.core.database import database_engine
from heckle.domain.models import Base

config = context.config
if config.config_file_name is not None:
    fileConfig(config.config_file_name, disable_existing_loggers=False)


def include_name(name: str | None, type_: str, parent_names: dict[str, str]) -> bool:
    # The model maps the partitioned parent. Alembic must leave its child tables alone.
    return not (
        type_ == "table" and name and re.fullmatch(r"call_events_(?:[0-9]{6}|default)", name)
    )


def run_migrations(connection: Connection) -> None:
    context.configure(
        connection=connection, target_metadata=Base.metadata, include_name=include_name
    )
    with context.begin_transaction():
        context.run_migrations()


async def run_async_migrations() -> None:
    settings = Settings()
    engine = database_engine(
        settings.migration_database_url or settings.database_url, migrations=True
    )
    try:
        async with engine.connect() as connection:
            await connection.run_sync(run_migrations)
    finally:
        await engine.dispose()


if context.is_offline_mode():
    settings = Settings()
    context.configure(
        url=settings.migration_database_url or settings.database_url,
        target_metadata=Base.metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )
    with context.begin_transaction():
        context.run_migrations()
elif (connection := config.attributes.get("connection")) is not None:
    run_migrations(connection)
else:
    asyncio.run(run_async_migrations())
