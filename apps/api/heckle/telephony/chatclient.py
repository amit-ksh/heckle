"""Send one conversation to a customer's chatbot endpoint and read its reply."""

import asyncio
import json
from dataclasses import dataclass, field
from time import perf_counter
from typing import Any, Literal

import httpx

from heckle.core.config import Settings
from heckle.core.outbound import ResponseTooLarge, UnsafeTarget, pinned_post, resolve_target
from heckle.core.secrets import decrypt_secret
from heckle.domain import models as m

CHAT_TIMEOUT_SECONDS = 20
MAX_RESPONSE_BYTES = 256 * 1024
MAX_REPLY_CHARS = 8192
_SIMPLE_KEYS = ("reply", "message", "response", "text", "output")
_SUBJECT = "chatbot endpoint"


@dataclass(frozen=True)
class ChatEndpoint:
    url: str
    format: str
    model: str | None = None
    auth_header: str | None = field(default=None, repr=False)


@dataclass(frozen=True)
class ChatReply:
    text: str
    latency_ms: int


class ChatError(Exception):
    """A chatbot failure. The message is plain language and never holds the body or the key."""

    def __init__(
        self,
        kind: Literal["connect", "timeout", "http", "unreadable", "unsafe"],
        message: str,
        status: int | None = None,
    ) -> None:
        super().__init__(message)
        self.kind = kind
        self.message = message
        self.status = status

    @property
    def retryable(self) -> bool:
        return self.kind == "connect" or (self.status is not None and self.status >= 500)


def chat_endpoint(settings: Settings, agent: m.Agent) -> ChatEndpoint:
    """The chatbot target with its saved key decrypted. Never log or return the result."""
    assert agent.chat_url is not None and agent.chat_format is not None
    auth = (
        decrypt_secret(settings, agent.chat_auth_encrypted) if agent.chat_auth_encrypted else None
    )
    return ChatEndpoint(agent.chat_url, agent.chat_format, agent.chat_model, auth)


def request_body(
    endpoint: ChatEndpoint, messages: list[dict[str, str]], session_id: str
) -> dict[str, Any]:
    if endpoint.format == "openai":
        return {"model": endpoint.model or "default", "messages": messages, "stream": False}
    latest = next((m["content"] for m in reversed(messages) if m["role"] == "user"), "")
    return {"session_id": session_id, "message": latest, "messages": messages}


def read_reply(endpoint: ChatEndpoint, data: bytes) -> str:
    try:
        payload = json.loads(data.decode())
        if endpoint.format == "openai":
            text = payload["choices"][0]["message"]["content"]
        else:
            text = next(value for key in _SIMPLE_KEYS if isinstance(value := payload.get(key), str))
    except (ValueError, KeyError, IndexError, TypeError, AttributeError, StopIteration) as exc:
        raise ChatError("unreadable", "The chatbot's reply wasn't in the expected format") from exc
    if not isinstance(text, str) or not text.strip():
        raise ChatError("unreadable", "The chatbot's reply wasn't in the expected format")
    return text[:MAX_REPLY_CHARS]


async def send_chat(
    settings: Settings,
    endpoint: ChatEndpoint,
    messages: list[dict[str, str]],
    session_id: str,
) -> ChatReply:
    body = json.dumps(request_body(endpoint, messages, session_id)).encode()
    headers = {
        "Content-Type": "application/json",
        "Accept": "application/json",
        # A compressed reply could expand past the size limit in one chunk.
        "Accept-Encoding": "identity",
    }
    if endpoint.auth_header:
        headers["Authorization"] = endpoint.auth_header
    started = perf_counter()
    try:
        async with asyncio.timeout(CHAT_TIMEOUT_SECONDS):
            url, addresses = await resolve_target(
                endpoint.url, settings, subject=_SUBJECT, https_only=True
            )
            status, data = await pinned_post(
                url,
                addresses,
                body,
                headers,
                timeout=CHAT_TIMEOUT_SECONDS,
                max_bytes=MAX_RESPONSE_BYTES,
            )
    except UnsafeTarget as exc:
        raise ChatError("unsafe", str(exc)) from None
    except (TimeoutError, httpx.TimeoutException):
        raise ChatError(
            "timeout", f"The chatbot didn't reply within {CHAT_TIMEOUT_SECONDS} seconds"
        ) from None
    except ResponseTooLarge:
        raise ChatError("unreadable", "The chatbot's reply was too large to read") from None
    except httpx.HTTPError:
        raise ChatError("connect", "Heckle couldn't connect to the chatbot") from None
    if not 200 <= status < 300:
        raise ChatError("http", f"The chatbot returned HTTP {status}", status)
    text = read_reply(endpoint, data)
    return ChatReply(text, round((perf_counter() - started) * 1000))
