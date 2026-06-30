"""FastAPI backend exposing the iteration-1 mock chat streaming endpoints."""

import asyncio
import logging

from fastapi import FastAPI
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s [%(name)s] %(message)s",
)
logger = logging.getLogger("backend")

app = FastAPI(title="Agentic AI Backend — Iteration 1")


class ChatRequest(BaseModel):
    """Request body for the /chat endpoint."""

    thread_id: str
    message: str


@app.get("/health")
async def health() -> dict[str, str]:
    """Return a simple liveness payload."""
    return {"status": "ok"}


@app.post("/chat")
async def chat(req: ChatRequest) -> StreamingResponse:
    """Stream a mock token-by-token response for the given chat request."""
    logger.info("chat request thread_id=%s message=%r", req.thread_id, req.message)

    response_text = (
        f"Hello from thread {req.thread_id[:8]}. "
        f"You said: {req.message!r}. "
        f"This is a mock streaming response — real LLMs land in iteration 2."
    )

    async def token_stream():
        for token in response_text.split(" "):
            await asyncio.sleep(0.05)
            yield token + " "

    return StreamingResponse(token_stream(), media_type="text/plain")
