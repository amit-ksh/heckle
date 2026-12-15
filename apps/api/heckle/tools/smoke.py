"""Check a running Heckle API without placing calls."""

import argparse
import asyncio
import sys
from typing import Any

import httpx

from heckle.core.config import Settings


def check_response(path: str, response: httpx.Response, origin: str) -> bool:
    if path == "/workspace" and response.request.method == "OPTIONS":
        return (
            response.headers.get("access-control-allow-origin") == origin
            and "GET" in response.headers.get("access-control-allow-methods", "").split(", ")
            and "authorization"
            in response.headers.get("access-control-allow-headers", "").lower().split(", ")
        )
    match path, response.json():
        case "/health/ready", {"status": "ok"}:
            return True
        case "/openapi.json", {"openapi": str(version), "paths": paths}:
            match paths:
                case {"/workspace": {"get": {"operationId": "getWorkspace"}}}:
                    return version.startswith("3.")
        case "/workspace", {"name": str(), "role": str()}:
            return True
        case "/workspaces", [{"id": str(), "personal": bool()}, *_]:
            return True
        case "/twilio/status", {"error": {"code": "invalid_signature"}}:
            return True
    return False


async def smoke(client: httpx.AsyncClient, origin: str, token: str | None = None) -> int:
    checks: list[tuple[str, str, str, int, dict[str, Any]]] = [
        ("Readiness", "GET", "/health/ready", 200, {}),
        ("OpenAPI", "GET", "/openapi.json", 200, {}),
        (
            "CORS preflight",
            "OPTIONS",
            "/workspace",
            200,
            {
                "headers": {
                    "Origin": origin,
                    "Access-Control-Request-Method": "GET",
                    "Access-Control-Request-Headers": "authorization",
                },
            },
        ),
        (
            "Unsigned Twilio callback",
            "POST",
            "/twilio/status",
            403,
            {
                "params": {"workspace_id": "wsp_" + "0" * 26},
                "data": {"CallSid": "CA" + "0" * 32, "CallStatus": "completed"},
            },
        ),
    ]
    if token is not None:
        checks.append(
            (
                "getWorkspace",
                "GET",
                "/workspace",
                200,
                {"headers": {"Authorization": f"Bearer {token}"}},
            )
        )
    if token is not None and not token.startswith("hk_live_"):
        # Workspace API keys are scoped to one workspace and can't list memberships.
        checks.append(
            (
                "listWorkspaces",
                "GET",
                "/workspaces",
                200,
                {"headers": {"Authorization": f"Bearer {token}"}},
            )
        )

    failed = False
    for name, method, path, status, kwargs in checks:
        try:
            response = await client.request(method, path, **kwargs)
            if response.status_code != status:
                problem = f"expected HTTP {status}, received {response.status_code}"
            elif not check_response(path, response, origin):
                problem = "unexpected response"
            else:
                print(f"{name} passed")
                continue
        except (httpx.HTTPError, ValueError) as exc:
            problem = type(exc).__name__
        print(f"{name} failed ({problem})", file=sys.stderr)
        failed = True
    return int(failed)


async def run(base_url: httpx.URL, origin: str, token: str | None) -> int:
    async with httpx.AsyncClient(base_url=base_url, timeout=10, trust_env=False) as client:
        return await smoke(client, origin, token)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", required=True)
    parser.add_argument("--token", help="Amplify sign-in JWT or hk_live workspace key")
    parser.add_argument("--origin", help="Web origin, defaults to the first CORS_ORIGINS entry")
    args = parser.parse_args()
    try:
        base_url = httpx.URL(args.base_url)
    except httpx.InvalidURL:
        parser.error("--base-url must be an absolute HTTP or HTTPS URL")
    if base_url.scheme not in {"http", "https"} or not base_url.host:
        parser.error("--base-url must be an absolute HTTP or HTTPS URL")
    origin = args.origin
    if origin is None:
        origins = Settings(environment="test").cors_origins
        if not origins:
            parser.error("set --origin or configure CORS_ORIGINS")
        origin = origins[0]
    return asyncio.run(run(base_url, origin, args.token))


if __name__ == "__main__":
    raise SystemExit(main())
