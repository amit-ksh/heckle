"""FastAPI application factory."""

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from importlib.metadata import version
from typing import Any, Literal

import httpx
import structlog
from arq.connections import ArqRedis
from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from redis.exceptions import RedisError
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import async_sessionmaker
from starlette.middleware.base import RequestResponseEndpoint

from heckle.api import (
    agents,
    alerts,
    api_keys,
    ci,
    evidence,
    gauntlets,
    imports,
    integrations,
    invites,
    public,
    runs,
    workspace,
)
from heckle.api.auth import AmplifyAuthVerifier
from heckle.api.errors import errors, install_error_handlers
from heckle.core.config import Settings
from heckle.core.database import database_engine
from heckle.core.ids import new_id
from heckle.core.logging import configure_logging
from heckle.gateway import relay
from heckle.workers.queue import QUEUE

log = structlog.get_logger(__name__)


class HealthResponse(BaseModel):
    status: Literal["ok"] = "ok"
    version: str
    llm_provider: Literal["bedrock", "openai", "fake"] | None = None
    queue_depth: int | None = None


def create_app(settings: Settings | None = None) -> FastAPI:
    config = settings if settings is not None else Settings()
    app_version = version("heckle-api")

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        configure_logging(config.sentry_dsn)
        engine = database_engine(config.database_url)
        try:
            async with (
                ArqRedis.from_url(config.redis_url) as redis,
                httpx.AsyncClient(timeout=5) as http,
            ):
                app.state.db_engine = engine
                app.state.sessions = async_sessionmaker(engine, expire_on_commit=False)
                app.state.redis = redis
                app.state.queue_name = config.redis_key_prefix + QUEUE
                app.state.auth = AmplifyAuthVerifier(config, http)
                yield
        finally:
            await engine.dispose()

    app = FastAPI(title="Heckle API", version=app_version, lifespan=lifespan, responses=errors(500))
    app.state.settings = config
    install_error_handlers(app)
    for router in (
        agents.router,
        runs.test_calls,
        gauntlets.hecklers,
        gauntlets.gauntlets,
        runs.router,
        evidence.calls,
        imports.router,
        evidence.findings,
        evidence.verification,
        evidence.reports,
        evidence.workspace_stats,
        workspace.router,
        invites.router,
        api_keys.router,
        ci.router,
        alerts.router,
        integrations.twilio,
        public.router,
        relay.router,
    ):
        app.include_router(router)

    default_openapi = app.openapi

    def openapi() -> dict[str, Any]:
        schema = default_openapi()
        schema["paths"]["/relay/{call_token}"] = {"x-websocket": relay.RELAY_OPERATION}
        schema["components"]["schemas"].update(runs.EVENT_SCHEMA["$defs"])
        return schema

    app.openapi = openapi  # type: ignore[method-assign]
    app.add_middleware(
        CORSMiddleware,
        allow_origins=config.cors_origins,
        allow_methods=["*"],
        allow_headers=["*"],
        expose_headers=["X-Request-ID", "Retry-After"],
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
                path=getattr(request.scope.get("route"), "path", None),
                status_code=response.status_code,
            )
            return response

    @app.get("/health", tags=["health"], operation_id="getHealth", response_model_exclude_none=True)
    async def health() -> HealthResponse:
        return HealthResponse(version=app_version)

    @app.get("/health/ready", tags=["health"], operation_id="getReadiness", responses=errors(503))
    async def ready(request: Request) -> HealthResponse:
        try:
            async with asyncio.timeout(2):
                async with request.app.state.db_engine.connect() as connection:
                    await connection.execute(text("SELECT 1"))
                if not await request.app.state.redis.ping():
                    raise RedisError("Redis ping failed")
                queue = request.app.state.queue_name
                async with request.app.state.redis.pipeline() as pipe:
                    dial, analysis = await pipe.zcard(queue).zcard(f"{queue}:analysis").execute()
        except (OSError, TimeoutError, SQLAlchemyError, RedisError) as exc:
            log.warning("readiness_check_failed", error_type=type(exc).__name__)
            raise HTTPException(status_code=503, detail="Service not ready") from None
        return HealthResponse(
            version=app_version, llm_provider=config.llm_provider, queue_depth=dial + analysis
        )

    return app
