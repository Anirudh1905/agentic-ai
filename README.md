# Agentic AI

An iteratively-built agentic system. The end state is a multi-agent workflow that goes from a Jira ticket to an opened GitHub PR, with human-in-the-loop approval, streamed status updates, and observability. We get there one iteration at a time — each iteration is a self-contained, runnable system.

## Status

| Iteration | Title                                        | Status         |
| --------- | -------------------------------------------- | -------------- |
| 1         | Core Skeleton — Local Hello World           | ✅ Done        |
| 2         | MCP Integration — Single-Agent Specialist   | ✅ Done        |
| 3         | Multi-Agent Swarm & Handoff                  | ⬜ Not started |
| 4         | Production Hardening — HITL & Observability | ⬜ Not started |

## Quick start

### Run the full stack with Docker (recommended for iteration 2)

Prereqs: Docker. Iteration 2 runs four containers — `frontend` (Streamlit),
`backend` (FastAPI), and the `github_mcp` / `jira_mcp` servers as independent
microservices the backend reaches over HTTP.

```bash
cp .env.example .env   # fill in OPENAI_API_KEY + GitHub PAT + Jira creds
docker compose up --build
```

- Frontend: `http://localhost:8501`  ·  Backend: `http://localhost:8000`
- `GET /health` reports which MCP servers connected.
- First boot pulls the MCP server images — it'll be slower once.

The backend reaches the MCP servers via `GITHUB_MCP_URL` / `JIRA_MCP_URL`. A
server whose URL is unset is skipped and logged, so the stack still boots and
streams with one or no tool servers. All backend config is validated by a
Pydantic `Settings` object (`src/agentic_ai/backend/config.py`); the MCP server
credentials are injected into their containers by compose.

### Run locally without Docker

`uv` on `PATH` (install via `curl -LsSf https://astral.sh/uv/install.sh | sh`,
then `source $HOME/.local/bin/env`).

```bash
uv sync
cp .env.example .env   # point GITHUB_MCP_URL/JIRA_MCP_URL at reachable servers, or leave unset

# terminal 1 — backend
uv run uvicorn agentic_ai.backend.main:app --reload --port 8000

# terminal 2 — frontend
uv run streamlit run src/agentic_ai/frontend/app.py
```

To use the tools this way, run the two MCP servers yourself (e.g. via
`docker compose up github_mcp jira_mcp`) and point `*_MCP_URL` at their
`localhost` ports. Each browser session gets its own `thread_id`; the sidebar
shows it and offers a "New thread" reset.

Smoke-test the backend directly:

```bash
curl -sf http://localhost:8000/health
curl -N -X POST http://localhost:8000/chat \
  -H 'Content-Type: application/json' \
  -d '{"thread_id":"abc-123","message":"hello"}'
```

The `/chat` response should stream token-by-token with a visible delay, not arrive as one chunk.

## Layout

```
agentic-ai/
├── pyproject.toml             # uv-managed, Python 3.11
├── uv.lock
├── Dockerfile                 # shared backend + frontend image (uv on python:3.11-slim)
├── docker-compose.yml         # 4 services: frontend, backend, github_mcp, jira_mcp
├── .env.example               # all config; copy to .env
└── src/
    └── agentic_ai/
        ├── backend/
        │   ├── main.py        # FastAPI: POST /chat (streams agent), GET /health
        │   ├── config.py      # Pydantic Settings — all env/config
        │   ├── mcp_client.py  # MCPManager — HTTP MCP sessions + tool routing
        │   └── agent.py       # OpenAI streaming agent loop with MCP tool calls
        └── frontend/
            └── app.py         # Streamlit chat client
```

`BACKEND_URL` env var overrides the backend address the frontend talks to (defaults to `http://localhost:8000`).

---

## Iteration 1: The Core Skeleton (Local Hello World) ✅

### Goal

To build the end-to-end infrastructure pipeline using `uv`, FastAPI, and Streamlit, verifying that async streaming text and simple state management work seamlessly without any complex agent logic.

### Requirements

* **Environment & Setup:** Initialize the project using `uv`. Configure a basic FastAPI backend and a Streamlit frontend within the workspace.
* **The Mock Streaming Endpoint:** Create a `/chat` POST endpoint in FastAPI that uses `StreamingResponse` to stream a hardcoded string token-by-token (using `asyncio.sleep`) to simulate an LLM response.
* **The Streamlit UI Client:** Build a basic chat interface using `st.chat_input` and `st.chat_message`. It must asynchronously call the FastAPI endpoint and display the text as a continuous stream using `st.write_stream`.
* **Basic Thread Tracking:** Pass a simple `thread_id` from Streamlit to FastAPI to verify the backend can separate chat sessions.

### What landed

- uv project pinned to Python 3.11 with `fastapi`, `uvicorn[standard]`, `streamlit`, `httpx`.
- `src/agentic_ai/backend/main.py`: `POST /chat` returns a `StreamingResponse` that emits a hardcoded reply token-by-token with `asyncio.sleep(0.05)` between tokens; logs `thread_id` + `message` per request. `GET /health` for liveness.
- `src/agentic_ai/frontend/app.py`: chat UI with `st.chat_input` / `st.chat_message`; uuid4 `thread_id` lives in `st.session_state`; sidebar shows it and has a "New thread" button. `st.write_stream` consumes an `httpx.Client().stream(...)` generator.
- Backend URL is `BACKEND_URL` env var so later iterations can swap it without code edits.

---

## Iteration 2: The MCP Integration (Single-Agent Specialist)

### Goal

To connect real LLMs to your backend and integrate the Model Context Protocol (MCP) SDK so a single agent can successfully execute tool calls to external services.

### Requirements

* **LLM & Gateway Setup:** Integrate your LLM of choice (via LiteLLM or native Anthropic/OpenAI SDKs) into the FastAPI backend. Switch the mock streaming endpoint to stream live tokens from the LLM.
* **MCP Client Implementation:** Use the official Python `mcp` SDK to spin up an MCP client inside your FastAPI application.
* **Jira & GitHub MCP Connections:** Connect your MCP client to the official open-source Jira and GitHub MCP servers using your local API tokens/credentials.
* **Single-Agent Tool Execution:** Create a single developer agent. Prompt it so that if a user asks *"Fetch Jira ticket JIRA-1234"*, the agent successfully recognizes the intent, triggers the Jira MCP tool, reads the response, and streams the summary back to Streamlit.

### What landed

- **Four-container topology** (`docker-compose.yml`): `frontend`, `backend`, and the `github_mcp` / `jira_mcp` servers as independent microservices. The backend reaches the MCP servers over **streamable-HTTP** (not stdio subprocesses), so a crash in one MCP server can't take down the backend or the other server. Backend and frontend share one image (`Dockerfile`).
- All backend settings live in a Pydantic `Settings(BaseSettings)` (`src/agentic_ai/backend/config.py`) loaded from `.env`; no other module reads the environment directly. The backend needs the MCP server **URLs** (`GITHUB_MCP_URL` / `JIRA_MCP_URL`) plus the GitHub PAT (the GitHub server in HTTP mode authenticates the *client*, so the backend sends it as `Authorization: Bearer`); Jira's own credentials live on its container. See `.env.example`.
- `src/agentic_ai/backend/mcp_client.py`: `MCPManager` talks to each server via the official `mcp` SDK's `streamablehttp_client`. It discovers tools once at startup (with a short boot-time retry), then opens a **fresh session per tool call** (open → initialize → call → close) — streamable-HTTP sessions expire when idle, so holding one open would fail after a gap. A server whose URL is unset is skipped and logged. Tools are exposed as OpenAI function-tool schemas, namespaced `server__tool` (e.g. `github__search` vs `jira__search`) to avoid collisions, with a `call_tool` dispatcher.
- `src/agentic_ai/backend/agent.py`: a single developer agent over the OpenAI SDK (`AsyncOpenAI`, `chat.completions` with `stream=True`). It streams text deltas, accumulates streamed `tool_calls`, executes them through `MCPManager`, feeds results back, and loops until a final answer or `AGENT_MAX_TOOL_ITERATIONS`. Model from `OPENAI_MODEL` (default `gpt-4o`).
- `src/agentic_ai/backend/main.py`: a FastAPI lifespan wires `MCPManager` onto `app.state` (connect on startup, close on shutdown). `/chat` streams `agent.run_stream(...)` over the iteration-1 plain-text `StreamingResponse` contract and still logs `thread_id`. `/health` reports connected MCP servers.
- Frontend transport is unchanged (still `httpx` + `st.write_stream` over `text/plain`) — only copy was updated.

---

## Iteration 3: The Multi-Agent Swarm & Handoff

### Goal

To introduce an orchestration layer (like LangGraph or custom routing) that allows multiple specialized agents to pass context to one another and execute the complete Jira-to-GitHub workflow.

### Requirements

* **Orchestration Layer Setup:** Implement your multi-agent architecture (e.g., LangGraph state graph). Define your agent personas: a **Triage Agent**, a **Jira Agent**, and a **GitHub Agent**.
* **Contextual Agent Handoff:** Ensure the Triage Agent can route the user request to the Jira Agent. Once the Jira Agent pulls the ticket info, it must update the global state/memory and pass execution to the GitHub Agent.
* **GitHub PR Generation:** The GitHub Agent must read the Jira ticket requirements from the shared state, determine what needs to be built, and trigger the GitHub MCP server to create a branch and open a Pull Request.
* **Status Stream Updates:** Modify the FastAPI SSE stream so that before the final text tokens are sent, it streams metadata updates to Streamlit (e.g., `{"status": "Triage Agent routing to Jira..."}`). Streamlit must display these as visual loading indicators.

---

## Iteration 4: Production Hardening (HITL & Observability)

### Goal

To make the system safe, resilient, and observable by introducing human approval gates, error handlings, and tracing tools.

### Requirements

* **Human-in-the-Loop (HITL) Interruption:** Implement a state checkpointer (e.g., LangGraph's memory layer) that automatically pauses the graph right before the GitHub Agent executes the "Create PR" write action.
* **UI Approval Mechanism:** The FastAPI backend must send an event indicating it is waiting for approval. Streamlit must render an interactive "Approve" and "Reject" button. The workflow must remain frozen until the user interacts with the UI.
* **Graceful Degradation:** Add explicit error-handling prompts and try/catch blocks around the MCP clients. If the GitHub API fails, the agent must catch the exception and stream a conversational error response explaining the issue to the user.
* **Basic Observability:** Integrate basic structured logging or lightweight tracing (such as OpenTelemetry or custom FastAPI middleware) to track agent transition latencies, tool execution times, and token counts per request.
