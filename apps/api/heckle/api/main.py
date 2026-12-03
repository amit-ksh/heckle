"""FastAPI application factory."""

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from importlib.metadata import version
from typing import Literal

import structlog
from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from redis.asyncio import Redis
from redis.exceptions import RedisError
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import create_async_engine
from starlette.middleware.base import RequestResponseEndpoint

from heckle.core.config import Settings
from heckle.core.ids import new_id
from heckle.core.logging import configure_logging

log = structlog.get_logger(__name__)


class HealthResponse(BaseModel):
    status: Literal["ok"] = "ok"
    version: str


def create_app(settings: Settings | None = None) -> FastAPI:
    config = settings if settings is not None else Settings()
    app_version = version("heckle-api")

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        configure_logging()
        engine = create_async_engine(config.database_url, pool_pre_ping=True)
        try:
            async with Redis.from_url(config.redis_url) as redis:
                app.state.db_engine = engine
                app.state.redis = redis
                yield
        finally:
            await engine.dispose()

    app = FastAPI(title="Heckle API", version=app_version, lifespan=lifespan)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=config.cors_origins,
        allow_methods=["*"],
        allow_headers=["*"],
        expose_headers=["X-Request-ID"],
    )

    @app.middleware("http")
    async def log_request(request: Request, call_next: RequestResponseEndpoint) -> Response:
        request_id = new_id("req")
        with structlog.contextvars.bound_contextvars(request_id=request_id):
            response = await call_next(request)
            response.headers["X-Request-ID"] = request_id
            log.info(
                "http_request",
                method=request.method,
                path=request.url.path,
                status_code=response.status_code,
            )
            return response

    @app.get("/health", tags=["health"])
    async def health() -> HealthResponse:
        return HealthResponse(version=app_version)

    @app.get("/health/ready", tags=["health"], responses={503: {"description": "Not ready"}})
    async def ready(request: Request) -> HealthResponse:
        try:
            async with asyncio.timeout(2):
                async with request.app.state.db_engine.connect() as connection:
                    await connection.execute(text("SELECT 1"))
                if not await request.app.state.redis.ping():
                    raise RedisError("Redis ping failed")
        except (OSError, TimeoutError, SQLAlchemyError, RedisError) as exc:
            log.warning("readiness_check_failed", error_type=type(exc).__name__)
            raise HTTPException(status_code=503, detail="Service not ready") from None
        return HealthResponse(version=app_version)

    return app
