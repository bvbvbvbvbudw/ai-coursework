"""Application configuration loaded from environment variables and .env."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")


def _parse_bool(value: str | None, default: bool = False) -> bool:
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def _parse_int(value: str | None, default: int) -> int:
    if value is None or not value.strip():
        return default
    try:
        return int(value.strip())
    except ValueError:
        return default


def _parse_float(value: str | None, default: float) -> float:
    if value is None or not value.strip():
        return default
    try:
        return float(value.strip())
    except ValueError:
        return default


@dataclass
class Settings:
    """Central runtime configuration for the FastAPI app and agent pipeline."""

    host: str = os.getenv("APP_HOST", "127.0.0.1")
    port: int = _parse_int(os.getenv("PORT") or os.getenv("APP_PORT"), 8000)
    db_path: str = os.getenv("DB_PATH", str(BASE_DIR / "data" / "audits.db"))
    request_timeout: float = _parse_float(os.getenv("REQUEST_TIMEOUT"), 12.0)
    external_api_timeout: float = _parse_float(os.getenv("EXTERNAL_API_TIMEOUT"), 5.0)
    default_max_pages: int = _parse_int(os.getenv("DEFAULT_MAX_PAGES"), 5)
    max_allowed_pages: int = _parse_int(os.getenv("MAX_CRAWL_PAGES"), 20)
    allow_local_targets: bool = _parse_bool(os.getenv("ALLOW_LOCAL_TARGETS"), False)
    llm_provider: str = os.getenv("LLM_PROVIDER", "auto")
    gemini_api_key: str | None = os.getenv("GEMINI_API_KEY") or None
    openai_api_key: str | None = os.getenv("OPENAI_API_KEY") or None
    openpagerank_api_key: str | None = os.getenv("OPENPAGERANK_API_KEY") or None
    gemini_model: str = os.getenv("GEMINI_MODEL", "gemini-2.5-flash")
    openai_model: str = os.getenv("OPENAI_MODEL", "gpt-4o-mini")
    ollama_base_url: str = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434")
    ollama_model: str = os.getenv("OLLAMA_MODEL", "qwen2.5:7b")
    ollama_verifier_model: str = os.getenv("OLLAMA_VERIFIER_MODEL", "qwen2.5:3b")
    enable_ollama: bool = _parse_bool(os.getenv("ENABLE_OLLAMA"), False)
    user_agent: str = os.getenv(
        "CRAWLER_USER_AGENT",
        "Mozilla/5.0 (compatible; SEOMarketingAgent/1.0; +https://example.org/coursework-bot)",
    )


settings = Settings()
