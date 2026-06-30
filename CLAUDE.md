# CLAUDE.md

Guidance for Claude Code working in this repo.

## What this project is

An iteratively-built agentic system. Each iteration is its own runnable milestone — see `README.md` for the full roadmap and the goal/requirements of every iteration. Implement strictly within the current iteration's scope; do not pull in features from later iterations (no LLM in #1, no orchestration in #2, no HITL in #3).

## Current iteration

**Iteration 1 is complete.** Iteration 2 has not started.

## Tooling

- Package manager: **uv** (not pip, not poetry). Add deps with `uv add <pkg>`, run commands with `uv run <cmd>`. Do not edit `pyproject.toml`'s `dependencies` list by hand — let `uv add` manage it.
- Python: **3.11** (pinned via `requires-python = ">=3.11"`).
- uv lives at `~/.local/bin/uv`. If a fresh shell can't find it, run `source $HOME/.local/bin/env`.

## Layout

```
src/agentic_ai/backend/main.py     # FastAPI app — POST /chat (streams), GET /health
src/agentic_ai/frontend/app.py     # Streamlit chat client
pyproject.toml                     # uv-managed
uv.lock                            # committed
```

Single uv project, `src/` layout: one importable package `agentic_ai` with `backend` and `frontend` subpackages, one shared `.venv`. No workspace members.

## Running locally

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

## What NOT to add yet

- No LLM client (Anthropic / OpenAI / LiteLLM) — iteration 2.
- No `mcp` SDK, no Jira/GitHub MCP servers — iteration 2.
- No LangGraph, no agents, no router — iteration 3.
- No checkpointer, no approval UI, no tracing — iteration 4.
- No tests yet. Verification for iteration 1 is the manual smoke test in `README.md`. Tests can land when there's non-trivial logic to test.

## Verification for any change

Before declaring a change done:

1. `curl -sf http://localhost:8000/health` returns `{"status":"ok"}`.
2. `curl -N -X POST http://localhost:8000/chat -H 'Content-Type: application/json' -d '{"thread_id":"x","message":"hi"}'` streams visibly (delay between tokens).
3. Backend log shows the `thread_id` from the request.
4. Streamlit (`uv run streamlit run src/agentic_ai/frontend/app.py`) loads, the sidebar shows a uuid, and sending a message renders streamed text in `st.chat_message("assistant")`.

## Notes on the README

`README.md` carries both the iteration roadmap and the "what landed" notes per iteration. When finishing an iteration, flip its row in the status table to ✅, add a "What landed" subsection under that iteration, and update the "Current iteration" line in this file. Don't rewrite the goal/requirements text — those are the user's spec and are sacred.
