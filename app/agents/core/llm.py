"""Hybrid Reasoning Engine: Ollama, Gemini, OpenAI, structured Pydantic retries, and local fallback."""

from __future__ import annotations

import json
import time
from dataclasses import dataclass
from typing import Any, Literal, Optional, Type, TypeVar

import httpx
from pydantic import BaseModel, ValidationError

from app.agents.core.models import ModelRole, estimate_cost_usd, spec_for
from app.config import settings

TModel = TypeVar("TModel", bound=BaseModel)

ProviderMode = Literal[
    "local_heuristic",
    "hybrid_ollama",
    "hybrid_gemini",
    "hybrid_openai",
]


@dataclass
class LLMCallResult:
    """Typed telemetry and payload result of a single structured LLM invocation."""

    data: Optional[dict[str, Any]]
    mode: ProviderMode
    provider: str
    model_id: str
    role: ModelRole
    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0
    estimated_cost_usd: float = 0.0
    latency_ms: float = 0.0
    retries: int = 0
    error: Optional[str] = None


def _strip_json_fences(raw_text: str) -> str:
    """Remove optional ```json ... ``` markdown wrappers returned by models."""
    text = raw_text.strip()
    if text.startswith("```"):
        lines = text.splitlines()
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        text = "\n".join(lines).strip()
    return text


class HybridReasoningEngine:
    """Multi-provider structured LLM engine with schema validation retries and local fallback."""

    def resolve_provider(
        self,
        requested_provider: Optional[str],
        request_api_key: Optional[str],
        role: ModelRole = "primary",
    ) -> tuple[Literal["local", "ollama", "gemini", "openai"], Optional[str], str]:
        """Select provider, API key (if cloud), and concrete model ID."""
        provider = (requested_provider or settings.llm_provider or "auto").lower()

        if provider == "local":
            return "local", None, "local-heuristic"

        if provider == "ollama":
            spec = spec_for("verifier" if role == "verifier" else "primary")
            return "ollama", None, spec.id

        if provider == "gemini":
            key = request_api_key or settings.gemini_api_key
            if key:
                return "gemini", key, settings.gemini_model
            return "local", None, "local-heuristic"

        if provider == "openai":
            key = request_api_key or settings.openai_api_key
            if key:
                return "openai", key, settings.openai_model
            return "local", None, "local-heuristic"

        # Auto mode: explicit key -> configured cloud key -> optional local Ollama -> deterministic local
        if request_api_key:
            if request_api_key.startswith("sk-"):
                return "openai", request_api_key, settings.openai_model
            return "gemini", request_api_key, settings.gemini_model
        if settings.gemini_api_key:
            return "gemini", settings.gemini_api_key, settings.gemini_model
        if settings.openai_api_key:
            return "openai", settings.openai_api_key, settings.openai_model
        if settings.enable_ollama:
            spec = spec_for("verifier" if role == "verifier" else "primary")
            return "ollama", None, spec.id
        return "local", None, "local-heuristic"

    async def generate_json(
        self,
        system_prompt: str,
        user_payload: dict[str, Any],
        requested_provider: Optional[str] = "auto",
        request_api_key: Optional[str] = None,
    ) -> tuple[Optional[dict[str, Any]], ProviderMode, Optional[str]]:
        """Backwards-compatible JSON helper."""
        res = await self.generate_with_telemetry(
            system_prompt=system_prompt,
            user_payload=user_payload,
            requested_provider=requested_provider,
            request_api_key=request_api_key,
        )
        return res.data, res.mode, res.error

    async def generate_structured(
        self,
        system_prompt: str,
        user_payload: dict[str, Any],
        schema_cls: Type[TModel],
        role: ModelRole = "primary",
        requested_provider: Optional[str] = "auto",
        request_api_key: Optional[str] = None,
        max_retries: int = 2,
    ) -> tuple[Optional[TModel], LLMCallResult]:
        """Call the configured LLM and validate response against schema_cls with retries."""
        provider, api_key, model_id = self.resolve_provider(
            requested_provider, request_api_key, role=role
        )
        if provider == "local":
            return None, LLMCallResult(
                data=None,
                mode="local_heuristic",
                provider="local",
                model_id="local-heuristic",
                role=role,
            )

        schema_json = json.dumps(schema_cls.model_json_schema(), ensure_ascii=False)
        enriched_system = (
            f"{system_prompt}\n"
            f"Відповідай СТРОГО валідним JSON без markdown-пояснень за JSON Schema:\n{schema_json}"
        )

        payload_copy = dict(user_payload)
        total_in = 0
        total_out = 0
        t0 = time.perf_counter()
        last_error: Optional[str] = None

        for attempt in range(max_retries + 1):
            try:
                raw_dict, p_tok, c_tok = await self._dispatch_call(
                    provider=provider,
                    model_id=model_id,
                    system_prompt=enriched_system,
                    user_text=json.dumps(payload_copy, ensure_ascii=False),
                    api_key=api_key,
                )
                total_in += p_tok
                total_out += c_tok
                validated = schema_cls.model_validate(raw_dict)
                latency_ms = round((time.perf_counter() - t0) * 1000.0, 2)
                cost_key = self._cost_key(provider, role)
                mode = self._mode_for_provider(provider)
                return validated, LLMCallResult(
                    data=validated.model_dump(),
                    mode=mode,
                    provider=provider,
                    model_id=model_id,
                    role=role,
                    prompt_tokens=total_in,
                    completion_tokens=total_out,
                    total_tokens=total_in + total_out,
                    estimated_cost_usd=estimate_cost_usd(cost_key, total_in, total_out),
                    latency_ms=latency_ms,
                    retries=attempt,
                )
            except (ValidationError, json.JSONDecodeError, ValueError, KeyError) as exc:
                last_error = f"Schema/JSON error (attempt {attempt + 1}): {exc}"
                payload_copy["_validation_feedback"] = (
                    f"Попередня відповідь не пройшла валідацію схеми: {exc}. Виправ структуру JSON."
                )
            except Exception as exc:
                last_error = str(exc)
                break

        latency_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        return None, LLMCallResult(
            data=None,
            mode="local_heuristic",
            provider=provider,
            model_id=model_id,
            role=role,
            prompt_tokens=total_in,
            completion_tokens=total_out,
            total_tokens=total_in + total_out,
            estimated_cost_usd=estimate_cost_usd(self._cost_key(provider, role), total_in, total_out),
            latency_ms=latency_ms,
            retries=max_retries,
            error=last_error,
        )

    async def generate_with_telemetry(
        self,
        system_prompt: str,
        user_payload: dict[str, Any],
        role: ModelRole = "primary",
        requested_provider: Optional[str] = "auto",
        request_api_key: Optional[str] = None,
    ) -> LLMCallResult:
        """Invoke an LLM expecting arbitrary JSON and return full usage telemetry."""
        provider, api_key, model_id = self.resolve_provider(
            requested_provider, request_api_key, role=role
        )
        if provider == "local":
            return LLMCallResult(
                data=None,
                mode="local_heuristic",
                provider="local",
                model_id="local-heuristic",
                role=role,
            )

        t0 = time.perf_counter()
        try:
            raw_dict, p_tok, c_tok = await self._dispatch_call(
                provider=provider,
                model_id=model_id,
                system_prompt=system_prompt,
                user_text=json.dumps(user_payload, ensure_ascii=False),
                api_key=api_key,
            )
            latency_ms = round((time.perf_counter() - t0) * 1000.0, 2)
            return LLMCallResult(
                data=raw_dict,
                mode=self._mode_for_provider(provider),
                provider=provider,
                model_id=model_id,
                role=role,
                prompt_tokens=p_tok,
                completion_tokens=c_tok,
                total_tokens=p_tok + c_tok,
                estimated_cost_usd=estimate_cost_usd(self._cost_key(provider, role), p_tok, c_tok),
                latency_ms=latency_ms,
            )
        except Exception as exc:
            latency_ms = round((time.perf_counter() - t0) * 1000.0, 2)
            return LLMCallResult(
                data=None,
                mode="local_heuristic",
                provider=provider,
                model_id=model_id,
                role=role,
                latency_ms=latency_ms,
                error=str(exc),
            )

    @staticmethod
    def _mode_for_provider(provider: str) -> ProviderMode:
        if provider == "ollama":
            return "hybrid_ollama"
        if provider == "gemini":
            return "hybrid_gemini"
        if provider == "openai":
            return "hybrid_openai"
        return "local_heuristic"

    @staticmethod
    def _cost_key(provider: str, role: ModelRole) -> str:
        if provider == "gemini":
            return "gemini-2.5-flash"
        if provider == "openai":
            return "gpt-4o-mini"
        return role

    async def _dispatch_call(
        self,
        provider: Literal["ollama", "gemini", "openai"],
        model_id: str,
        system_prompt: str,
        user_text: str,
        api_key: Optional[str],
    ) -> tuple[dict[str, Any], int, int]:
        if provider == "ollama":
            return await self._call_ollama(model_id, system_prompt, user_text)
        if provider == "gemini":
            if not api_key:
                raise ValueError("Missing Gemini API key")
            return await self._call_gemini(system_prompt, user_text, api_key)
        if not api_key:
            raise ValueError("Missing OpenAI API key")
        return await self._call_openai(system_prompt, user_text, api_key)

    async def _call_ollama(
        self, model_id: str, system_prompt: str, user_text: str
    ) -> tuple[dict[str, Any], int, int]:
        url = f"{settings.ollama_base_url.rstrip('/')}/api/chat"
        payload = {
            "model": model_id,
            "stream": False,
            "format": "json",
            "options": {"temperature": 0.2},
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_text},
            ],
        }
        async with httpx.AsyncClient(timeout=45.0) as client:
            resp = await client.post(url, json=payload)
            resp.raise_for_status()
            body = resp.json()
        text = _strip_json_fences(body["message"]["content"])
        data = json.loads(text)
        prompt_tokens = int(body.get("prompt_eval_count") or 0)
        completion_tokens = int(body.get("eval_count") or 0)
        return data, prompt_tokens, completion_tokens

    async def _call_gemini(
        self, system_prompt: str, user_text: str, api_key: str
    ) -> tuple[dict[str, Any], int, int]:
        url = (
            f"https://generativelanguage.googleapis.com/v1beta/models/"
            f"{settings.gemini_model}:generateContent"
        )
        payload = {
            "system_instruction": {"parts": [{"text": system_prompt}]},
            "contents": [{"role": "user", "parts": [{"text": user_text}]}],
            "generationConfig": {
                "temperature": 0.3,
                "responseMimeType": "application/json",
            },
        }
        async with httpx.AsyncClient(timeout=20.0) as client:
            resp = await client.post(url, params={"key": api_key}, json=payload)
            resp.raise_for_status()
            body = resp.json()
        text = _strip_json_fences(body["candidates"][0]["content"]["parts"][0]["text"])
        usage = body.get("usageMetadata", {})
        prompt_tokens = int(usage.get("promptTokenCount") or 0)
        completion_tokens = int(usage.get("candidatesTokenCount") or 0)
        return json.loads(text), prompt_tokens, completion_tokens

    async def _call_openai(
        self, system_prompt: str, user_text: str, api_key: str
    ) -> tuple[dict[str, Any], int, int]:
        url = "https://api.openai.com/v1/chat/completions"
        headers = {
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        }
        payload = {
            "model": settings.openai_model,
            "temperature": 0.3,
            "response_format": {"type": "json_object"},
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_text},
            ],
        }
        async with httpx.AsyncClient(timeout=20.0) as client:
            resp = await client.post(url, headers=headers, json=payload)
            resp.raise_for_status()
            body = resp.json()
        text = _strip_json_fences(body["choices"][0]["message"]["content"])
        usage = body.get("usage", {})
        prompt_tokens = int(usage.get("prompt_tokens") or 0)
        completion_tokens = int(usage.get("completion_tokens") or 0)
        return json.loads(text), prompt_tokens, completion_tokens
