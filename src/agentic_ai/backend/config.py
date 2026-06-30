"""Central application settings, sourced from the environment via Pydantic.

This module is the single source of truth for configuration. No other module
reads ``os.environ`` directly — they import the ``settings`` singleton from here.
"""

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """All backend settings, validated and loaded from the environment / .env.

    Field names map to upper-cased env vars (e.g. ``openai_api_key`` reads
    ``OPENAI_API_KEY``). List-valued fields accept JSON in the env, e.g.
    ``GITHUB_MCP_ARGS='["run","-i","--rm",...]'``.
    """

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # --- OpenAI ---------------------------------------------------------
    openai_api_key: str | None = None
    openai_model: str = "gpt-4o"
    # Optional override for proxies / gateways / OpenAI-compatible endpoints.
    openai_base_url: str | None = None

    # --- MCP servers (reached over HTTP / streamable-http) -------------
    # The servers run as separate containers. Unset URL => skipped at startup.
    github_mcp_url: str | None = None
    jira_mcp_url: str | None = None
    # The GitHub MCP server (HTTP mode) is an OAuth-protected resource: the
    # backend must present this token as `Authorization: Bearer <token>` on
    # each request. (Jira's server authenticates with its own container env.)
    github_personal_access_token: str | None = None
    # How long to retry connecting to an MCP server at startup (it may still
    # be booting — FastMCP-based servers come up slower than the backend).
    mcp_connect_retries: int = 10
    mcp_connect_retry_delay_seconds: float = 1.5

    # --- Agent loop -----------------------------------------------------
    agent_max_tool_iterations: int = 6

    @property
    def github_enabled(self) -> bool:
        """Whether the GitHub MCP server is configured (URL present)."""
        return bool(self.github_mcp_url)

    @property
    def jira_enabled(self) -> bool:
        """Whether the Jira MCP server is configured (URL present)."""
        return bool(self.jira_mcp_url)


settings = Settings()
