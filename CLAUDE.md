# CLAUDE.md

Guidance for Claude Code working in this repo.

## What this project is

An iteratively-built agentic system. Each iteration is its own runnable milestone — see `README.md` for the full roadmap and the goal/requirements of every iteration. Implement strictly within the current iteration's scope; do not pull in features from later iterations (no LLM in #1, no orchestration in #2, no HITL in #3).

## Current iteration

**Iterations 1 and 2 are complete** (iteration 2 verified live via `docker compose up`: both MCP servers connect, real GitHub + Jira tool calls succeed). Iteration 3 has not started.

## Tooling

- Package manager: **uv** (not pip, not poetry). Add deps with `uv add <pkg>`, run commands with `uv run <cmd>`. Do not edit `pyproject.toml`'s `dependencies` list by hand — let `uv add` manage it.
- Python: **3.11** (pinned via `requires-python = ">=3.11"`).
- uv lives at `~/.local/bin/uv`. If a fresh shell can't find it, run `source $HOME/.local/bin/env`.
- Docker: the app image is `python:3.11-slim` + `pip install uv` (the slim base doesn't ship uv); deps are installed with `uv sync --frozen`.

## Layout

```
src/agentic_ai/backend/main.py        # FastAPI app — POST /chat (streams), GET /health
src/agentic_ai/backend/config.py      # Pydantic Settings (all env/config)
src/agentic_ai/backend/mcp_client.py  # MCPManager — HTTP MCP sessions + tool routing
src/agentic_ai/backend/agent.py       # OpenAI streaming agent loop
src/agentic_ai/frontend/app.py        # Streamlit chat client
Dockerfile / docker-compose.yml       # 4-container topology (iteration 2)
pyproject.toml                        # uv-managed
uv.lock                               # committed
```

Single uv project, `src/` layout: one importable package `agentic_ai` with `backend` and `frontend` subpackages, one shared `.venv`. No workspace members.

## Running

Primary (iteration 2): `docker compose up --build` — runs all four containers
(needs a `.env`, see `.env.example`). Frontend on :8501, backend on :8000.

Local dev (no Docker):

```bash
uv run uvicorn agentic_ai.backend.main:app --reload --port 8000   # backend
uv run streamlit run src/agentic_ai/frontend/app.py               # frontend
```

Frontend reads `BACKEND_URL` (default `http://localhost:8000`).

## Conventions established in iteration 1 (keep these)

- **Streaming over `StreamingResponse` with `media_type="text/plain"`.** Plain text streaming is the contract for now. SSE / typed events arrive in iteration 3 when status updates need to be multiplexed with content tokens — don't switch formats earlier.
- **`thread_id` is passed in the request body**, generated as a uuid4 on the Streamlit side and stored in `st.session_state.thread_id`. Backend logs it per request. Keep this contract; agent state in later iterations should key off the same `thread_id`.
- **Frontend → backend over `httpx.Client().stream(...)` inside a generator** that `st.write_stream` consumes. Sync httpx works fine inside Streamlit; don't introduce `asyncio.run` in the UI layer unless there's a concrete reason.
- **Logging**: stdlib `logging` configured at module top of `src/agentic_ai/backend/main.py`. Log structure will get richer in iteration 4 (observability) — leave it simple until then.

## Conventions established in iteration 2 (keep these)

- **LLM = OpenAI SDK** (`openai`, `AsyncOpenAI`, `chat.completions` streaming + tool calls). This is the chosen provider — do **not** introduce Anthropic/LiteLLM or apply Anthropic SDK patterns. Model comes from `OPENAI_MODEL` (default `gpt-4o`).
- **All settings go through `src/agentic_ai/backend/config.py`** — a Pydantic `Settings(BaseSettings)` singleton loaded from `.env`. Do not read `os.environ` anywhere else; add new config as typed fields here.
- **MCP servers run as separate containers reached over HTTP** (streamable-http), **not** stdio subprocesses — a crashing MCP server must not take down the backend. `MCPManager` in `mcp_client.py` reaches `GITHUB_MCP_URL` / `JIRA_MCP_URL` via `streamablehttp_client(url)`; the manager lives on `app.state.mcp` (FastAPI lifespan). A server whose URL is unset is **skipped and logged** — the app must still boot. MCP tools are surfaced to the LLM as OpenAI function tools, **namespaced `server__tool`** to avoid cross-server name collisions.
- **Fresh MCP session per call, not a long-lived one.** Streamable-HTTP MCP sessions expire when idle (holding one open → `404` / `McpError: Session terminated` after a gap). So `connect()` opens a short session only to *discover* tools at startup, and each `call_tool` opens → initializes → calls → closes its own session (`AsyncExitStack`, entered/exited in the same task to keep anyio cancel scopes balanced). Don't reintroduce a persistent session.
- **GitHub MCP (HTTP mode) authenticates the client**, so the backend sends the PAT as `Authorization: Bearer` (see `_github_headers`); it is **not** the server's env token. Jira authenticates with its own container env (`JIRA_URL`/`JIRA_USERNAME`/`JIRA_API_TOKEN`).
- **TLS-inspecting proxies** (e.g. Cloudflare Gateway/WARP) break the `jira_mcp` container's HTTPS to Atlassian (`CERTIFICATE_VERIFY_FAILED`). Fix is a host-derived CA bundle mounted into the container with verification left **on** — the `jira_mcp` service in `docker-compose.yml` documents how to generate it. The whole `certs/` folder is gitignored (local only).
- **Four-container topology** via `docker compose` (frontend, backend, github_mcp, jira_mcp). `docker compose up --build` is the primary run path; local `uv run` still works for dev. Backend + frontend share one `Dockerfile`.
- **One agent only** (`agent.py`). It owns the stream-text → collect-tool-calls → execute → loop pattern. No router/orchestration yet (iteration 3).

## What NOT to add yet

- No LangGraph, no multi-agent router/handoff — iteration 3.
- No checkpointer, no approval UI, no tracing — iteration 4.
- No tests yet. Verification for iteration 1 is the manual smoke test in `README.md`. Tests can land when there's non-trivial logic to test.

## Verification for any change

Quality gate (always): `uv run pre-commit run --all-files` must pass. Note
`no-commit-to-branch` blocks commits to `main` by design — work on a branch.

Iteration 2 (live, via `docker compose up --build` with a real `.env`):

1. All four containers start; `curl -sf http://localhost:8000/health` returns
   `{"status":"ok","mcp_servers":[...]}` listing the connected servers.
2. Plain stream: `curl -N -X POST http://localhost:8000/chat -H 'Content-Type:
   application/json' -d '{"thread_id":"x","message":"hi"}'` streams live tokens.
3. Tool call: a GitHub/Jira prompt makes the backend log a `github__*` /
   `jira__*` tool call and stream a summary back. Backend logs the `thread_id`.
4. Streamlit at `:8501` renders streamed text in `st.chat_message("assistant")`.

Backend-only sanity without Docker: the app boots with no `*_MCP_URL` set —
each server is skipped and logged, `/health` shows `mcp_servers: []`.

## Notes on the README

`README.md` carries both the iteration roadmap and the "what landed" notes per iteration. When finishing an iteration, flip its row in the status table to ✅, add a "What landed" subsection under that iteration, and update the "Current iteration" line in this file. Don't rewrite the goal/requirements text — those are the user's spec and are sacred.
