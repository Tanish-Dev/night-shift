"""Application configuration, loaded from environment / .env."""

from __future__ import annotations

from functools import lru_cache
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_name: str = "SRE Copilot"
    environment: str = "development"
    api_prefix: str = "/api"
    cors_origins: str = "http://localhost:3000"

    # --- Persistence -------------------------------------------------
    database_url: str = "sqlite+pysqlite:///./sre_copilot.db"
    redis_url: str = "redis://localhost:6379/0"

    # --- Observability backends --------------------------------------
    prometheus_url: str = "http://localhost:9090"
    loki_url: str = "http://localhost:3100"
    tempo_url: str = "http://localhost:3200"
    grafana_url: str = "http://localhost:3001"

    # --- Kubernetes ---------------------------------------------------
    kube_context: str | None = None
    kube_in_cluster: bool = False

    # --- Data source strategy ------------------------------------------
    # auto  -> probe live backends, fall back to the simulator per-source
    # live  -> only real backends
    # simulated -> always use the deterministic incident simulator
    data_source_mode: Literal["auto", "live", "simulated"] = "auto"
    simulated_scenario: str = "checkout-oom"

    # --- LLM ------------------------------------------------------------
    llm_provider: Literal["openai", "gemini", "heuristic"] = "heuristic"
    llm_model: str = "gpt-4o-mini"
    openai_api_key: str | None = None
    gemini_api_key: str | None = None
    llm_temperature: float = 0.1
    llm_timeout_seconds: int = 45

    # --- Safety ----------------------------------------------------------
    require_approval: bool = True
    dry_run_actions: bool = True
    max_evidence_items: int = 40

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def llm_enabled(self) -> bool:
        if self.llm_provider == "openai":
            return bool(self.openai_api_key)
        if self.llm_provider == "gemini":
            return bool(self.gemini_api_key)
        return False


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
