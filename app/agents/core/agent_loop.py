"""Iterative Tool-Calling Agent Loop with step/token/time budgets and Circuit Breaker."""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any, Awaitable, Callable, Literal, Optional

from pydantic import BaseModel, Field

from app.agents.core.blackboard import Blackboard
from app.agents.core.llm import HybridReasoningEngine, LLMCallResult
from app.agents.core.models import ModelRole
from app.models.schemas import KnowledgeCitation, LLMCallMetric


@dataclass
class LoopBudget:
    """Explicit upper bounds stopping runaway agent loops."""

    max_steps: int = 6
    max_tokens: int = 12_000
    max_seconds: float = 45.0


@dataclass
class CircuitBreaker:
    """Trip-switch preventing repeated failing LLM/tool calls from cascading."""

    failure_threshold: int = 3
    reset_timeout_s: float = 30.0
    state: Literal["CLOSED", "OPEN", "HALF_OPEN"] = "CLOSED"
    consecutive_failures: int = 0
    opened_at: Optional[float] = None
    last_reason: Optional[str] = None

    def allow_call(self) -> bool:
        if self.state == "CLOSED":
            return True
        if self.state == "OPEN" and self.opened_at is not None:
            if (time.monotonic() - self.opened_at) >= self.reset_timeout_s:
                self.state = "HALF_OPEN"
                return True
            return False
        return self.state == "HALF_OPEN"

    def record_success(self) -> None:
        self.consecutive_failures = 0
        self.state = "CLOSED"
        self.opened_at = None
        self.last_reason = None

    def record_failure(self, reason: str) -> None:
        self.consecutive_failures += 1
        self.last_reason = reason
        if self.consecutive_failures >= self.failure_threshold:
            self.state = "OPEN"
            self.opened_at = time.monotonic()


class AdvisorSynthesisSchema(BaseModel):
    """Validated structured output expected from the Advisor LLM synthesis step."""

    executive_summary: str = Field(..., min_length=20, max_length=1200)
    bonus_tip_title: Optional[str] = Field(default=None, max_length=160)
    bonus_tip_description: Optional[str] = Field(default=None, max_length=600)


@dataclass
class AgentLoopResult:
    """Observable outcome of running ToolCallingAgentLoop."""

    synthesis: Optional[AdvisorSynthesisSchema]
    citations_by_topic: dict[str, list[KnowledgeCitation]] = field(default_factory=dict)
    llm_call: Optional[LLMCallResult] = None
    steps_executed: int = 0
    tool_calls_count: int = 0
    total_tokens: int = 0
    elapsed_ms: float = 0.0
    stop_reason: Literal[
        "done",
        "max_steps",
        "token_budget",
        "timeout",
        "circuit_breaker_open",
    ] = "done"


ToolInvoker = Callable[[str, dict[str, Any]], Awaitable[Any]]


class ToolCallingAgentLoop:
    """Executes bounded iterative tool-calling steps followed by optional structured LLM synthesis."""

    def __init__(
        self,
        llm_engine: HybridReasoningEngine,
        budget: LoopBudget | None = None,
        breaker: CircuitBreaker | None = None,
    ) -> None:
        self.llm_engine = llm_engine
        self.budget = budget or LoopBudget()
        self.breaker = breaker or CircuitBreaker()

    async def run(
        self,
        tool_invoker: ToolInvoker,
        tool_queries: list[tuple[str, str]],
        system_prompt: str,
        synthesis_payload: dict[str, Any],
        blackboard: Blackboard,
        role: ModelRole = "primary",
        mock_step_tokens: int = 0,
    ) -> AgentLoopResult:
        """Iterate tool queries under step/token/time/breaker limits, then call LLM if enabled."""
        t0 = time.perf_counter()
        steps_executed = 0
        tool_calls_count = 0
        total_tokens = 0
        citations_by_topic: dict[str, list[KnowledgeCitation]] = {}

        # Step 1..N: retrieve grounded knowledge base chunks for weak / active topics
        for topic, query in tool_queries:
            elapsed_s = time.perf_counter() - t0
            if elapsed_s >= self.budget.max_seconds:
                return AgentLoopResult(
                    synthesis=None,
                    citations_by_topic=citations_by_topic,
                    steps_executed=steps_executed,
                    tool_calls_count=tool_calls_count,
                    total_tokens=total_tokens,
                    elapsed_ms=round(elapsed_s * 1000.0, 2),
                    stop_reason="timeout",
                )
            if total_tokens >= self.budget.max_tokens:
                return AgentLoopResult(
                    synthesis=None,
                    citations_by_topic=citations_by_topic,
                    steps_executed=steps_executed,
                    tool_calls_count=tool_calls_count,
                    total_tokens=total_tokens,
                    elapsed_ms=round(elapsed_s * 1000.0, 2),
                    stop_reason="token_budget",
                )
            if steps_executed >= self.budget.max_steps:
                return AgentLoopResult(
                    synthesis=None,
                    citations_by_topic=citations_by_topic,
                    steps_executed=steps_executed,
                    tool_calls_count=tool_calls_count,
                    total_tokens=total_tokens,
                    elapsed_ms=round(elapsed_s * 1000.0, 2),
                    stop_reason="max_steps",
                )
            if not self.breaker.allow_call():
                return AgentLoopResult(
                    synthesis=None,
                    citations_by_topic=citations_by_topic,
                    steps_executed=steps_executed,
                    tool_calls_count=tool_calls_count,
                    total_tokens=total_tokens,
                    elapsed_ms=round(elapsed_s * 1000.0, 2),
                    stop_reason="circuit_breaker_open",
                )

            steps_executed += 1
            total_tokens += mock_step_tokens
            try:
                raw_hits = await tool_invoker(
                    "search_seo_knowledge",
                    {"query": query, "top_k": 2},
                )
                tool_calls_count += 1
                self.breaker.record_success()
                parsed_cites: list[KnowledgeCitation] = []
                for h in raw_hits[:2]:
                    parsed_cites.append(
                        KnowledgeCitation(
                            doc_id=h["doc_id"],
                            chunk_id=h["chunk_id"],
                            title=h["title"],
                            excerpt=h["excerpt"][:240],
                            rrf_score=float(h["rrf_score"]),
                        )
                    )
                citations_by_topic[topic] = parsed_cites
            except Exception as exc:
                self.breaker.record_failure(str(exc))
                if not self.breaker.allow_call():
                    return AgentLoopResult(
                        synthesis=None,
                        citations_by_topic=citations_by_topic,
                        steps_executed=steps_executed,
                        tool_calls_count=tool_calls_count,
                        total_tokens=total_tokens,
                        elapsed_ms=round((time.perf_counter() - t0) * 1000.0, 2),
                        stop_reason="circuit_breaker_open",
                    )

        # Final bounded synthesis step via HybridReasoningEngine (no-op if local_heuristic)
        elapsed_s = time.perf_counter() - t0
        if steps_executed >= self.budget.max_steps:
            return AgentLoopResult(
                synthesis=None,
                citations_by_topic=citations_by_topic,
                steps_executed=steps_executed,
                tool_calls_count=tool_calls_count,
                total_tokens=total_tokens,
                elapsed_ms=round(elapsed_s * 1000.0, 2),
                stop_reason="max_steps",
            )
        if total_tokens >= self.budget.max_tokens:
            return AgentLoopResult(
                synthesis=None,
                citations_by_topic=citations_by_topic,
                steps_executed=steps_executed,
                tool_calls_count=tool_calls_count,
                total_tokens=total_tokens,
                elapsed_ms=round(elapsed_s * 1000.0, 2),
                stop_reason="token_budget",
            )
        if not self.breaker.allow_call():
            return AgentLoopResult(
                synthesis=None,
                citations_by_topic=citations_by_topic,
                steps_executed=steps_executed,
                tool_calls_count=tool_calls_count,
                total_tokens=total_tokens,
                elapsed_ms=round(elapsed_s * 1000.0, 2),
                stop_reason="circuit_breaker_open",
            )

        payload_with_evidence = dict(synthesis_payload)
        payload_with_evidence["grounded_citations"] = {
            topic: [
                {"chunk_id": c.chunk_id, "title": c.title}
                for c in cites
            ]
            for topic, cites in citations_by_topic.items()
        }

        synthesis_obj, llm_res = await self.llm_engine.generate_structured(
            system_prompt=system_prompt,
            user_payload=payload_with_evidence,
            schema_cls=AdvisorSynthesisSchema,
            role=role,
            requested_provider=blackboard.llm_provider,
            request_api_key=blackboard.api_key,
            max_retries=2,
        )
        if llm_res.provider != "local":
            steps_executed += 1
            total_tokens += llm_res.total_tokens
            if llm_res.error and synthesis_obj is None:
                self.breaker.record_failure(llm_res.error)
            else:
                self.breaker.record_success()
            blackboard.llm_calls.append(
                LLMCallMetric(
                    agent_name="AdvisorAgent",
                    role=role,
                    provider=llm_res.provider,
                    model_id=llm_res.model_id,
                    prompt_tokens=llm_res.prompt_tokens,
                    completion_tokens=llm_res.completion_tokens,
                    total_tokens=llm_res.total_tokens,
                    estimated_cost_usd=llm_res.estimated_cost_usd,
                    latency_ms=llm_res.latency_ms,
                    retries=llm_res.retries,
                    error=llm_res.error,
                )
            )

        return AgentLoopResult(
            synthesis=synthesis_obj,
            citations_by_topic=citations_by_topic,
            llm_call=llm_res,
            steps_executed=steps_executed,
            tool_calls_count=tool_calls_count,
            total_tokens=total_tokens,
            elapsed_ms=round((time.perf_counter() - t0) * 1000.0, 2),
            stop_reason="done",
        )
