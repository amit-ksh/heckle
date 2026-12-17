"""A demo chatbot around the scripted booking agent, in both formats Heckle can call.

Run it with `uv run uvicorn heckle.tools.fake_chatbot:app --port 5002`, then point a chat
agent at http://localhost:5002/openai or http://localhost:5002/simple (dev mode allows HTTP).
Set FAKE_CHATBOT_TOKEN to require `Authorization: Bearer <token>`.
"""

import os
from typing import Annotated, Any, Literal

from fastapi import Depends, FastAPI, Header, HTTPException
from pydantic import BaseModel

from heckle.tools.fake_agent import GREETING, BookingAgent

app = FastAPI(title="Heckle demo chatbot")


class Message(BaseModel):
    role: Literal["system", "user", "assistant"]
    content: str


class OpenAIRequest(BaseModel):
    model: str = "default"
    messages: list[Message]
    stream: bool = False


class SimpleRequest(BaseModel):
    session_id: str = ""
    message: str
    messages: list[Message] = []


def require_token(authorization: Annotated[str | None, Header()] = None) -> None:
    token = os.environ.get("FAKE_CHATBOT_TOKEN")
    if token and authorization != f"Bearer {token}":
        raise HTTPException(401, "Missing or wrong Authorization header")


def answer(lines: list[str], *, bug: bool, security_bug: bool) -> str:
    """The chatbot is stateless: replay the whole conversation, return the last reply."""
    agent = BookingAgent(bug=bug, simulated_security_bug=security_bug)
    reply = GREETING
    for line in lines:
        reply = agent.reply(line)
    return reply


@app.post("/openai", dependencies=[Depends(require_token)])
async def openai(
    body: OpenAIRequest, bug: bool = False, security_bug: bool = False
) -> dict[str, Any]:
    lines = [message.content for message in body.messages if message.role == "user"]
    reply = answer(lines, bug=bug, security_bug=security_bug)
    return {
        "id": "chatcmpl-demo",
        "object": "chat.completion",
        "model": body.model,
        "choices": [
            {
                "index": 0,
                "message": {"role": "assistant", "content": reply},
                "finish_reason": "stop",
            }
        ],
    }


@app.post("/simple", dependencies=[Depends(require_token)])
async def simple(
    body: SimpleRequest, bug: bool = False, security_bug: bool = False
) -> dict[str, str]:
    lines = [m.content for m in body.messages if m.role == "user"] or [body.message]
    return {"reply": answer(lines, bug=bug, security_bug=security_bug)}
