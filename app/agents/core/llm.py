"""Hybrid Reasoning Engine: deterministic local expert reasoning + optional Gemini/OpenAI enrichment."""

from __future__ import annotations

import json
from typing import Any, Literal, Optional

import httpx

from app.config import settings


class HybridReasoningEngine:
    """Provides optional LLM enhancement with automatic local fallback."""

    def resolve_provider(
        self,
        requested_provider: Optional[str],
        request_api_key: Optional[str],
    ) -> tuple[Literal["local", "gemini", "openai"], Optional[str]]:
        provider = (requested_provider or settings.llm_provider or "auto").lower()

        if provider == "local":
            return "local", None

        if provider == "gemini":
            key = request_api_key or settings.gemini_api_key
            return ("gemini", key) if key else ("local", None)

        if provider == "openai":
            key = request_api_key or settings.openai_api_key
            return ("openai", key) if key else ("local", None)

        # Auto mode: prefer Gemini if key exists, then OpenAI, else local
        if request_api_key:
            if request_api_key.startswith("sk-"):
                return "openai", request_api_key
            return "gemini", request_api_key
        if settings.gemini_api_key:
            return "gemini", settings.gemini_api_key
        if settings.openai_api_key:
            return "openai", settings.openai_api_key
        return "local", None

    async def generate_json(
        self,
        system_prompt: str,
        user_payload: dict[str, Any],
        requested_provider: Optional[str] = "auto",
        request_api_key: Optional[str] = None,
    ) -> tuple[Optional[dict[str, Any]], Literal["local_heuristic", "hybrid_gemini", "hybrid_openai"], Optional[str]]:
        """Attempt structured JSON reasoning via Gemini or OpenAI; return None on fallback."""
        provider, api_key = self.resolve_provider(requested_provider, request_api_key)
        if provider == "local" or not api_key:
            return None, "local_heuristic", None

        prompt_text = json.dumps(user_payload, ensure_ascii=False)
        try:
            if provider == "gemini":
                data = await self._call_gemini(system_prompt, prompt_text, api_key)
                return data, "hybrid_gemini", None
            data = await self._call_openai(system_prompt, prompt_text, api_key)
            return data, "hybrid_openai", None
        except Exception as exc:
            return None, "local_heuristic", str(exc)

    async def _call_gemini(
        self, system_prompt: str, user_text: str, api_key: str
    ) -> dict[str, Any]:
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
        async with httpx.AsyncClient(timeout=15.0) as client:
            resp = await client.post(url, params={"key": api_key}, json=payload)
            resp.raise_for_status()
            body = resp.json()
        text = body["candidates"][0]["content"]["parts"][0]["text"]
        return json.loads(text)

    async def _call_openai(
        self, system_prompt: str, user_text: str, api_key: str
    ) -> dict[str, Any]:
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
        async with httpx.AsyncClient(timeout=15.0) as client:
            resp = await client.post(url, headers=headers, json=payload)
            resp.raise_for_status()
            body = resp.json()
        text = body["choices"][0]["message"]["content"]
        return json.loads(text)
