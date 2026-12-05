"""Unit tests for Model Registry, pricing, retirement horizon, provider resolution, and retries."""

from __future__ import annotations

import pytest
from pydantic import BaseModel

from app.agents.core.llm import HybridReasoningEngine
from app.agents.core.models import (
    CATALOG,
    MODELS,
    estimate_cost_usd,
    is_retiring_before,
    spec_for,
)


class _DummyOut(BaseModel):
    summary: str
    score: int


def test_model_roles_and_catalog():
    assert set(MODELS.keys()) == {"cheap", "primary", "verifier", "local"}
    assert "gemini-2.5-flash" in CATALOG
    assert "gpt-4o-mini" in CATALOG
    assert spec_for("primary").provider == "ollama"
    assert spec_for("verifier").id != ""
    # Different roles decouple primary advisor and verifier
    assert spec_for("primary").id != spec_for("verifier").id


def test_estimate_cost_and_retirement():
    assert estimate_cost_usd("local", 100_000, 50_000) == 0.0
    # gpt-4o-mini: 0.15/1M in + 0.60/1M out
    cost = estimate_cost_usd("gpt-4o-mini", 1_000_000, 1_000_000)
    assert cost == pytest.approx(0.75, rel=1e-6)
    assert is_retiring_before("primary", "2027-06-01") is False
    assert is_retiring_before("primary", "2028-06-01") is True


def test_provider_resolution_priority():
    engine = HybridReasoningEngine()
    p, k, m = engine.resolve_provider("local", None)
    assert (p, k, m) == ("local", None, "local-heuristic")

    p2, k2, m2 = engine.resolve_provider("ollama", None, role="verifier")
    assert p2 == "ollama"
    assert k2 is None
    assert m2 == spec_for("verifier").id

    p3, k3, _ = engine.resolve_provider("auto", "sk-test-openai-key")
    assert p3 == "openai" and k3 == "sk-test-openai-key"

    p4, k4, _ = engine.resolve_provider("auto", "AIza-gemini-test-key")
    assert p4 == "gemini" and k4 == "AIza-gemini-test-key"


@pytest.mark.asyncio
async def test_generate_structured_retries_on_schema_error():
    engine = HybridReasoningEngine()
    calls = {"n": 0}

    async def _fake_dispatch(provider, model_id, system_prompt, user_text, api_key):
        calls["n"] += 1
        if calls["n"] == 1:
            return {"summary": 123, "score": "not-an-int"}, 100, 20
        return {"summary": "Valid structured SEO insight", "score": 88}, 110, 25

    engine._dispatch_call = _fake_dispatch  # type: ignore[method-assign]
    parsed, meta = await engine.generate_structured(
        system_prompt="Return JSON",
        user_payload={"domain": "example.com"},
        schema_cls=_DummyOut,
        role="primary",
        requested_provider="ollama",
        max_retries=2,
    )
    assert calls["n"] == 2
    assert parsed is not None
    assert parsed.score == 88
    assert meta.retries == 1
    assert meta.prompt_tokens == 210
    assert meta.completion_tokens == 45
    assert meta.mode == "hybrid_ollama"


@pytest.mark.asyncio
async def test_generate_structured_falls_back_after_exhausting_retries():
    engine = HybridReasoningEngine()

    async def _always_bad(provider, model_id, system_prompt, user_text, api_key):
        return {"bad_field": True}, 50, 10

    engine._dispatch_call = _always_bad  # type: ignore[method-assign]
    parsed, meta = await engine.generate_structured(
        system_prompt="Return JSON",
        user_payload={"domain": "example.com"},
        schema_cls=_DummyOut,
        role="primary",
        requested_provider="ollama",
        max_retries=1,
    )
    assert parsed is None
    assert meta.mode == "local_heuristic"
    assert meta.error is not None


@pytest.mark.parametrize(
    "role,date_str,expected",
    [
        ("cheap", "2027-01-01", False),
        ("cheap", "2028-02-01", True),
        ("primary", "2027-12-31", False),
        ("verifier", "2028-01-01", True),
    ],
)
def test_retirement_horizon_matrix(role, date_str, expected):
    assert is_retiring_before(role, date_str) is expected


@pytest.mark.parametrize(
    "model_key,in_tok,out_tok,expected",
    [
        ("gemini-2.5-flash", 1_000_000, 0, 0.30),
        ("gemini-2.5-flash", 0, 1_000_000, 2.50),
        ("gpt-4o-mini", 2_000_000, 500_000, 0.60),
        ("ollama-primary", 500_000, 500_000, 0.0),
        ("unknown-model", 100_000, 100_000, 0.0),
    ],
)
def test_cost_estimation_matrix(model_key, in_tok, out_tok, expected):
    assert estimate_cost_usd(model_key, in_tok, out_tok) == pytest.approx(expected, rel=1e-6)

