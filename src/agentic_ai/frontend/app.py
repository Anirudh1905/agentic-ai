"""Streamlit chat client that streams responses from the FastAPI backend."""

import os
import uuid
from collections.abc import Iterator

import httpx
import streamlit as st

BACKEND_URL = os.environ.get("BACKEND_URL", "http://localhost:8000")

st.set_page_config(page_title="Agentic AI — Iter 2", page_icon="💬")
st.title("Agentic AI — Iteration 2")
st.caption("Live LLM (OpenAI) with Jira + GitHub MCP tools, streamed over FastAPI.")

if "thread_id" not in st.session_state:
    st.session_state.thread_id = str(uuid.uuid4())
if "messages" not in st.session_state:
    st.session_state.messages = []

with st.sidebar:
    st.subheader("Session")
    st.code(st.session_state.thread_id, language="text")
    if st.button("New thread", use_container_width=True):
        st.session_state.thread_id = str(uuid.uuid4())
        st.session_state.messages = []
        st.rerun()


def stream_response(thread_id: str, message: str) -> Iterator[str]:
    """Yield response text chunks streamed from the backend /chat endpoint."""
    payload = {"thread_id": thread_id, "message": message}
    with httpx.Client(timeout=None) as client:
        with client.stream("POST", f"{BACKEND_URL}/chat", json=payload) as response:
            response.raise_for_status()
            for chunk in response.iter_text():
                if chunk:
                    yield chunk


for msg in st.session_state.messages:
    with st.chat_message(msg["role"]):
        st.write(msg["content"])

if prompt := st.chat_input("Ask anything..."):
    st.session_state.messages.append({"role": "user", "content": prompt})
    with st.chat_message("user"):
        st.write(prompt)

    with st.chat_message("assistant"):
        full = st.write_stream(stream_response(st.session_state.thread_id, prompt))
    st.session_state.messages.append({"role": "assistant", "content": full})
