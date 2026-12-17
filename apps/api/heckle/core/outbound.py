"""Safe outbound HTTP: resolve each target, refuse private addresses and pin the connection."""

import asyncio
import socket
from ipaddress import IPv4Address, IPv6Address, ip_address

import httpx

from heckle.core.config import Settings


class UnsafeTarget(ValueError):
    pass


class ResponseTooLarge(Exception):
    pass


def public_address(address: IPv4Address | IPv6Address) -> bool:
    if isinstance(address, IPv6Address):
        if address.ipv4_mapped is not None:
            return public_address(address.ipv4_mapped)
        if address.is_site_local or address.sixtofour is not None or address.teredo is not None:
            return False
    return address.is_global and not address.is_multicast and not address.is_reserved


async def resolve_target(
    target: str,
    settings: Settings,
    *,
    subject: str = "alert target",
    https_only: bool = False,
) -> tuple[httpx.URL, list[str]]:
    try:
        url = httpx.URL(target)
    except httpx.InvalidURL as exc:
        raise UnsafeTarget("Enter a valid HTTP or HTTPS URL") from exc
    if url.scheme not in ("http", "https") or not url.host or url.userinfo or url.fragment:
        raise UnsafeTarget("Enter an HTTP or HTTPS URL without credentials or a fragment")
    if settings.environment == "dev":
        return url, []
    if https_only and url.scheme != "https":
        raise UnsafeTarget("Enter an HTTPS URL")
    must_be_public = f"{subject.capitalize()}s must resolve to public addresses"
    if url.host.lower().rstrip(".") in ("localhost", "localhost.localdomain"):
        raise UnsafeTarget(must_be_public)
    try:
        async with asyncio.timeout(5):
            records = await asyncio.get_running_loop().getaddrinfo(
                url.raw_host.decode("ascii"),
                url.port or (443 if url.scheme == "https" else 80),
                type=socket.SOCK_STREAM,
            )
    except (OSError, TimeoutError, UnicodeError) as exc:
        raise UnsafeTarget(f"The {subject} could not be resolved") from exc
    addresses = list(dict.fromkeys(str(record[4][0]) for record in records))
    if not addresses or any(not public_address(ip_address(address)) for address in addresses):
        raise UnsafeTarget(must_be_public)
    return url, addresses


async def pinned_post(
    url: httpx.URL,
    addresses: list[str],
    body: bytes,
    headers: dict[str, str],
    *,
    timeout: float,
    max_bytes: int = 0,
) -> tuple[int, bytes]:
    """POST once to an address checked by resolve_target; never follow redirects.

    Reads at most ``max_bytes`` of the response (none by default) and raises ResponseTooLarge
    if the body is longer.
    """
    headers = dict(headers)
    extensions = {}
    if addresses:
        # Pin the connection to a checked address while preserving the HTTP and TLS hostname.
        headers["Host"] = url.netloc.decode("ascii")
        extensions["sni_hostname"] = url.raw_host.decode("ascii")
    async with httpx.AsyncClient(
        timeout=timeout, follow_redirects=False, trust_env=False
    ) as client:
        for address in addresses or [url.host]:
            pinned = url.copy_with(host=address) if addresses else url
            try:
                async with client.stream(
                    "POST", pinned, content=body, headers=headers, extensions=extensions
                ) as response:
                    data = b""
                    if max_bytes:
                        async for chunk in response.aiter_bytes():
                            data += chunk
                            if len(data) > max_bytes:
                                raise ResponseTooLarge
                    return response.status_code, data
            except (httpx.ConnectError, httpx.ConnectTimeout):
                if address == (addresses or [url.host])[-1]:
                    raise
    raise AssertionError("No destination")
