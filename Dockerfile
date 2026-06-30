# Shared image for both the FastAPI backend and the Streamlit frontend.
# The two services run from this same image with different commands (set in
# docker-compose.yml) — the dependency set is identical, so one image is enough.
FROM python:3.11-slim

WORKDIR /app

# Install the uv package manager (the base image doesn't ship it).
RUN pip install --no-cache-dir uv

# Install dependencies first (cached unless the lockfile changes).
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-install-project --no-dev

# Then the source, and install the project itself.
COPY src ./src
RUN uv sync --frozen --no-dev

# Default command runs the backend; compose overrides it for the frontend.
EXPOSE 8000
CMD ["uv", "run", "uvicorn", "agentic_ai.backend.main:app", \
     "--host", "0.0.0.0", "--port", "8000"]
