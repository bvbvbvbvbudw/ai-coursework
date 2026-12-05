"""Model Registry: semantic model roles, pricing catalog, and deprecation horizon checks."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Literal, Optional

from app.config import settings

ModelRole = Literal["cheap", "primary", "verifier", "local"]
ProviderType = Literal["ollama", "google", "openai"]


@dataclass(frozen=True)
class ModelSpec:
    """Metadata and pricing for a registered LLM."""

    id: str
    provider: ProviderType
    input_per_mtok: float
    output_per_mtok: float
    pricing_url: str
    retires_not_before: Optional[str] = None
    base_url: Optional[str] = None


GOOGLE_PRICING_URL = "https://ai.google.dev/gemini-api/docs/pricing"
OPENAI_PRICING_URL = "https://openai.com/api/pricing/"
OLLAMA_LIBRARY_URL = "https://ollama.com/library"

CATALOG: dict[str, ModelSpec] = {
    "gemini-2.5-flash": ModelSpec(
        id=settings.gemini_model,
        provider="google",
        input_per_mtok=0.30,
        output_per_mtok=2.50,
        retires_not_before="2026-12-31",
        pricing_url=GOOGLE_PRICING_URL,
    ),
    "gpt-4o-mini": ModelSpec(
        id=settings.openai_model,
        provider="openai",
        input_per_mtok=0.15,
        output_per_mtok=0.60,
        retires_not_before="2026-12-31",
        pricing_url=OPENAI_PRICING_URL,
    ),
    "ollama-primary": ModelSpec(
        id=settings.ollama_model,
        provider="ollama",
        input_per_mtok=0.0,
        output_per_mtok=0.0,
        retires_not_before="2027-12-31",
        pricing_url=OLLAMA_LIBRARY_URL,
        base_url=settings.ollama_base_url,
    ),
    "ollama-verifier": ModelSpec(
        id=settings.ollama_verifier_model,
        provider="ollama",
        input_per_mtok=0.0,
        output_per_mtok=0.0,
        retires_not_before="2027-12-31",
        pricing_url=OLLAMA_LIBRARY_URL,
        base_url=settings.ollama_base_url,
    ),
}

MODELS: dict[ModelRole, ModelSpec] = {
    "cheap": CATALOG["ollama-verifier"],
    "primary": CATALOG["ollama-primary"],
    "verifier": CATALOG["ollama-verifier"],
    "local": CATALOG["ollama-primary"],
}


def spec_for(role: ModelRole) -> ModelSpec:
    """Return the ModelSpec currently bound to a semantic role."""
    return MODELS[role]


def estimate_cost_usd(
    role_or_key: str,
    input_tokens: int,
    output_tokens: int,
) -> float:
    """Estimate call cost in USD based on catalog token pricing."""
    spec = MODELS.get(role_or_key) or CATALOG.get(role_or_key)  # type: ignore[arg-type]
    if spec is None:
        return 0.0
    cost = (input_tokens / 1_000_000.0) * spec.input_per_mtok + (
        output_tokens / 1_000_000.0
    ) * spec.output_per_mtok
    return round(cost, 8)


def is_retiring_before(role: ModelRole, target_date: str | date) -> bool:
    """Check whether the registered model might be retired before target_date."""
    spec = spec_for(role)
    if not spec.retires_not_before:
        return False
    target_str = target_date.isoformat() if isinstance(target_date, date) else target_date
    return spec.retires_not_before < target_str
