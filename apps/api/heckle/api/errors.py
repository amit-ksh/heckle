"""The shared API error contract."""

from typing import Any, Literal

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, JsonValue, PositiveInt
from redis.exceptions import RedisError
from starlette.exceptions import HTTPException


class ErrorBody(BaseModel):
    code: str
    message: str
    details: dict[str, JsonValue]


class ErrorResponse(BaseModel):
    error: ErrorBody


class RateLimitDetails(BaseModel):
    retry_after_seconds: PositiveInt


class RateLimitErrorBody(BaseModel):
    code: Literal["rate_limited"]
    message: str
    details: RateLimitDetails


class RateLimitResponse(BaseModel):
    error: RateLimitErrorBody


RATE_LIMIT_RESPONSE = {
    "model": RateLimitResponse,
    "description": "Rate limit exceeded",
    "headers": {
        "Retry-After": {
            "description": "Seconds until the rate limit resets.",
            "schema": {"type": "integer", "minimum": 1},
        }
    },
}


class ApiError(HTTPException):
    def __init__(self, status_code: int, code: str, message: str, **details: JsonValue) -> None:
        self.body = ErrorBody(code=code, message=message, details=details)
        super().__init__(
            status_code,
            message,
            {"WWW-Authenticate": "Bearer"} if code == "unauthenticated" else None,
        )


class RateLimited(ApiError):
    def __init__(self, message: str, retry_after_seconds: int) -> None:
        super().__init__(429, "rate_limited", message, retry_after_seconds=retry_after_seconds)
        self.headers = {"Retry-After": str(retry_after_seconds)}


def missing(entity: str) -> ApiError:
    return ApiError(404, "not_found", f"{entity} not found")


def errors(*statuses: int) -> dict[int | str, dict[str, Any]]:
    return {status: {"model": ErrorResponse} for status in statuses}


def install_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(RedisError)
    async def redis_error(request: Request, exc: RedisError) -> JSONResponse:
        return JSONResponse(
            ErrorResponse(
                error=ErrorBody(
                    code="service_unavailable",
                    message="Service temporarily unavailable",
                    details={},
                )
            ).model_dump(mode="json"),
            status_code=503,
        )

    @app.exception_handler(Exception)
    async def internal_error(request: Request, exc: Exception) -> JSONResponse:
        return JSONResponse(
            ErrorResponse(
                error=ErrorBody(
                    code="internal_error",
                    message="Unexpected server error",
                    details={},
                )
            ).model_dump(mode="json"),
            status_code=500,
        )

    @app.exception_handler(HTTPException)
    async def http_error(request: Request, exc: HTTPException) -> JSONResponse:
        body = (
            exc.body
            if isinstance(exc, ApiError)
            else ErrorBody(
                code={404: "not_found", 405: "method_not_allowed", 503: "service_unavailable"}.get(
                    exc.status_code, "http_error"
                ),
                message=str(exc.detail),
                details={},
            )
        )
        return JSONResponse(
            ErrorResponse(error=body).model_dump(mode="json"),
            status_code=exc.status_code,
            headers=exc.headers,
        )

    @app.exception_handler(RequestValidationError)
    async def validation_error(request: Request, exc: RequestValidationError) -> JSONResponse:
        issues = [
            {"location": list(issue["loc"]), "message": issue["msg"], "type": issue["type"]}
            for issue in exc.errors()
        ]
        return JSONResponse(
            {
                "error": {
                    "code": "validation_error",
                    "message": "Invalid request",
                    "details": {"issues": issues},
                }
            },
            status_code=422,
        )
