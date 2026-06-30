"""MCP connection layer: connect to Jira/GitHub MCP servers over HTTP.

The MCP servers run as independent containers (microservices). ``MCPManager``
discovers each configured server's tools at startup (skipping any whose URL is
unset), exposes their union in OpenAI function-tool schema, and dispatches tool
calls back to the owning server.

Streamable-HTTP MCP sessions are short-lived and expire when idle, so we do
**not** hold a session open between calls. Each ``call_tool`` opens a fresh
session (connect -> initialize -> call -> close) within a single ``async with``.
This also keeps every ``anyio`` cancel scope entered and exited in the same task,
sidestepping the "exit cancel scope in a different task" pitfall.
"""

import asyncio
import logging
from collections.abc import AsyncIterator
from contextlib import AsyncExitStack, asynccontextmanager
from typing import Any

from mcp import ClientSession
from mcp.client.streamable_http import streamablehttp_client

from agentic_ai.backend.config import settings

logger = logging.getLogger("backend.mcp")

# Separates the server name from the tool name in the namespaced tool id we
# hand to the LLM (e.g. "github__get_issue"). Double underscore keeps it valid
# as an OpenAI function name while staying unlikely to clash with real names
# (which themselves use single underscores, e.g. "get_issue").
NAME_SEP = "__"


class _Server:
    """Connection parameters for one MCP server (no live session held)."""

    def __init__(self, name: str, url: str, headers: dict[str, str] | None) -> None:
        self.name = name
        self.url = url
        self.headers = headers


class MCPManager:
    """Discovers MCP tools at startup and routes tool calls per request."""

    def __init__(self) -> None:
        """Initialize an empty manager; call :meth:`connect` to discover tools."""
        self._servers: dict[str, _Server] = {}
        # OpenAI-schema tool list, plus a map from namespaced name -> (server, tool).
        self._openai_tools: list[dict[str, Any]] = []
        self._routes: dict[str, tuple[str, str]] = {}

    @property
    def connected_servers(self) -> list[str]:
        """Names of servers whose tools were discovered successfully."""
        return list(self._servers)

    @property
    def openai_tools(self) -> list[dict[str, Any]]:
        """All available tools as OpenAI function-tool definitions."""
        return self._openai_tools

    async def connect(self) -> None:
        """Discover tools from every configured server. Failures are skipped."""
        # (env var name, URL, auth headers) per server; URL None => not configured.
        candidates = {
            "github": ("GITHUB_MCP_URL", settings.github_mcp_url, _github_headers()),
            "jira": ("JIRA_MCP_URL", settings.jira_mcp_url, None),
        }
        for name, (env_var, url, headers) in candidates.items():
            if not url:
                logger.warning("%s MCP server skipped: %s not set", name, env_var)
                continue
            try:
                await self._discover(_Server(name, url, headers))
            except Exception:  # noqa: BLE001 - one bad server must not kill startup
                logger.exception("failed to connect MCP server %s; skipping", name)

    async def _discover(self, server: _Server) -> None:
        """List a server's tools (with boot-time retry) and register them."""
        last_exc: Exception | None = None
        for attempt in range(1, settings.mcp_connect_retries + 1):
            try:
                async with self._session(server) as session:
                    tools = (await session.list_tools()).tools
                self._servers[server.name] = server
                self._register_tools(server, tools)
                return
            except Exception as exc:  # noqa: BLE001 - retry transient boot failures
                last_exc = exc
                logger.info(
                    "%s MCP not ready (attempt %d/%d): %s",
                    server.name,
                    attempt,
                    settings.mcp_connect_retries,
                    type(exc).__name__,
                )
                await asyncio.sleep(settings.mcp_connect_retry_delay_seconds)
        assert last_exc is not None
        raise last_exc

    @staticmethod
    @asynccontextmanager
    async def _session(server: _Server) -> AsyncIterator[ClientSession]:
        """Yield a fresh, initialized MCP session for one ``async with`` block.

        Enter and exit happen in the same task, so the underlying anyio cancel
        scopes are balanced. The ``AsyncExitStack`` unwinds the session and the
        HTTP transport in the correct (reverse) order on exit.
        """
        async with AsyncExitStack() as stack:
            read, write, _ = await stack.enter_async_context(
                streamablehttp_client(server.url, headers=server.headers)
            )
            session = await stack.enter_async_context(ClientSession(read, write))
            await session.initialize()
            yield session

    def _register_tools(self, server: _Server, tools: list[Any]) -> None:
        """Add a server's tools to the OpenAI tool list and routing table."""
        for tool in tools:
            namespaced = f"{server.name}{NAME_SEP}{tool.name}"
            self._routes[namespaced] = (server.name, tool.name)
            self._openai_tools.append(
                {
                    "type": "function",
                    "function": {
                        "name": namespaced,
                        "description": tool.description or "",
                        "parameters": tool.inputSchema
                        or {"type": "object", "properties": {}},
                    },
                }
            )
        logger.info(
            "connected MCP server %s (%s) with %d tools",
            server.name,
            server.url,
            len(tools),
        )

    async def call_tool(self, namespaced_name: str, arguments: dict[str, Any]) -> str:
        """Invoke a namespaced tool in a fresh session and return result text."""
        route = self._routes.get(namespaced_name)
        if route is None:
            return f"Error: unknown tool {namespaced_name!r}"
        server_name, tool_name = route
        server = self._servers[server_name]
        logger.info("calling tool %s args=%s", namespaced_name, arguments)
        try:
            async with self._session(server) as session:
                result = await session.call_tool(tool_name, arguments)
            return _result_to_text(result)
        except Exception as exc:  # noqa: BLE001 - surface tool errors to the model
            logger.exception("tool %s failed", namespaced_name)
            return f"Error calling {namespaced_name}: {type(exc).__name__}: {exc}"

    async def aclose(self) -> None:
        """No persistent sessions are held, so there is nothing to tear down."""
        self._servers.clear()


def _github_headers() -> dict[str, str] | None:
    """Bearer-auth header for the OAuth-protected GitHub MCP server, if a PAT is set."""
    token = settings.github_personal_access_token
    return {"Authorization": f"Bearer {token}"} if token else None


def _result_to_text(result: Any) -> str:
    """Flatten an MCP CallToolResult's content blocks into a single string."""
    parts: list[str] = []
    for block in getattr(result, "content", []) or []:
        text = getattr(block, "text", None)
        parts.append(text if text is not None else str(block))
    return "\n".join(parts) if parts else "(no content)"
