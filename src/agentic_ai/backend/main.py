"""FastAPI backend: a single MCP-tool-using agent that streams over /chat."""

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

from agentic_ai.backend.agent import run_stream
from agentic_ai.backend.mcp_client import MCPManager

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s [%(name)s] %(message)s",
)
logger = logging.getLogger("backend")


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Connect MCP servers on startup and tear them down on shutdown."""
    mcp = MCPManager()
    await mcp.connect()
    app.state.mcp = mcp
    logger.info("startup complete; MCP servers: %s", mcp.connected_servers or "none")
    try:
        yield
    finally:
        await mcp.aclose()
        logger.info("shutdown complete")


app = FastAPI(title="Agentic AI Backend — Iteration 2", lifespan=lifespan)


class ChatRequest(BaseModel):
    """Request body for the /chat endpoint."""

    thread_id: str
    message: str


@app.get("/health")
async def health(request: Request) -> dict[str, object]:
    """Return liveness plus the set of connected MCP servers."""
    mcp: MCPManager = request.app.state.mcp
    return {"status": "ok", "mcp_servers": mcp.connected_servers}


@app.post("/chat")
async def chat(req: ChatRequest, request: Request) -> StreamingResponse:
    """Stream the agent's response to the user message token-by-token."""
    logger.info("chat request thread_id=%s message=%r", req.thread_id, req.message)
    mcp: MCPManager = request.app.state.mcp
    return StreamingResponse(
        run_stream(req.message, mcp),
        media_type="text/plain",
    )
