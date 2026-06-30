"""Single developer agent: an OpenAI streaming chat loop with MCP tool calls.

``run_stream`` yields plain-text chunks as the model produces them. When the
model requests tools, they are executed via the :class:`MCPManager` and fed
back, looping until the model returns a final text answer (or the iteration cap
is hit).
"""

import json
import logging
from collections.abc import AsyncIterator
from typing import Any

from openai import AsyncOpenAI

from agentic_ai.backend.config import settings
from agentic_ai.backend.mcp_client import MCPManager

logger = logging.getLogger("backend.agent")

SYSTEM_PROMPT = (
    "You are a developer assistant with access to Jira and GitHub tools. "
    "When the user's request involves Jira tickets or GitHub repositories, "
    "issues, or pull requests, call the appropriate tool, read the result, and "
    "summarize it clearly for the user. If no tool is needed, just answer "
    "directly. Be concise."
)


class _ToolCallAccumulator:
    """Reassembles streamed tool_call deltas keyed by their index."""

    def __init__(self) -> None:
        self._calls: dict[int, dict[str, Any]] = {}

    def add(self, delta_tool_calls: Any) -> None:
        """Merge a chunk's ``delta.tool_calls`` into the in-progress calls."""
        for tc in delta_tool_calls:
            slot = self._calls.setdefault(
                tc.index, {"id": "", "name": "", "arguments": ""}
            )
            if tc.id:
                slot["id"] = tc.id
            if tc.function and tc.function.name:
                slot["name"] = tc.function.name
            if tc.function and tc.function.arguments:
                slot["arguments"] += tc.function.arguments

    def finalize(self) -> list[dict[str, Any]]:
        """Return the completed tool calls in index order."""
        return [self._calls[i] for i in sorted(self._calls)]


async def run_stream(message: str, mcp: MCPManager) -> AsyncIterator[str]:
    """Run the agent for one user message, yielding response text chunks."""
    client = AsyncOpenAI(
        api_key=settings.openai_api_key,
        base_url=settings.openai_base_url,
    )
    tools = mcp.openai_tools or None
    messages: list[dict[str, Any]] = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": message},
    ]

    for _ in range(settings.agent_max_tool_iterations):
        accumulator = _ToolCallAccumulator()
        assistant_text = ""

        stream = await client.chat.completions.create(
            model=settings.openai_model,
            messages=messages,
            tools=tools,
            stream=True,
        )
        async for chunk in stream:
            if not chunk.choices:
                continue
            delta = chunk.choices[0].delta
            if delta.content:
                assistant_text += delta.content
                yield delta.content
            if delta.tool_calls:
                accumulator.add(delta.tool_calls)

        tool_calls = accumulator.finalize()
        if not tool_calls:
            return  # final answer already streamed

        # Record the assistant turn (text + tool_calls), then run the tools.
        messages.append(
            {
                "role": "assistant",
                "content": assistant_text or None,
                "tool_calls": [
                    {
                        "id": c["id"],
                        "type": "function",
                        "function": {"name": c["name"], "arguments": c["arguments"]},
                    }
                    for c in tool_calls
                ],
            }
        )
        for call in tool_calls:
            args = _parse_args(call["arguments"])
            result = await mcp.call_tool(call["name"], args)
            messages.append(
                {
                    "role": "tool",
                    "tool_call_id": call["id"],
                    "content": result,
                }
            )

    logger.warning("agent hit max tool iterations without a final answer")
    yield "\n\n[Reached the tool-call limit before finishing.]"


def _parse_args(raw: str) -> dict[str, Any]:
    """Parse tool-call argument JSON, tolerating empty/malformed payloads."""
    if not raw:
        return {}
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        logger.warning("could not parse tool arguments: %r", raw)
        return {}
