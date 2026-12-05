"""Unit tests for ToolCallingAgentLoop budgets, timeouts, and CircuitBreaker."""

from __future__ import annotations

import asyncio
import time

import pytest

from app.agents.core.agent_loop import CircuitBreaker, LoopBudget, ToolCallingAgentLoop
from app.agents.core.blackboard import Blackboard
from app.agents.core.llm import HybridReasoningEngine


def test_circuit_breaker_lifecycle():
    cb = CircuitBreaker(failure_threshold=2, reset_timeout_s=0.05)
    assert cb.allow_call() is True
    cb.record_failure("err1")
    assert cb.state == "CLOSED"
    assert cb.allow_call() is True
    cb.record_failure("err2")
    assert cb.state == "OPEN"
    assert cb.allow_call() is False

    time.sleep(0.06)
    assert cb.allow_call() is True
    assert cb.state == "HALF_OPEN"
    cb.record_success()
    assert cb.state == "CLOSED"
    assert cb.consecutive_failures == 0


@pytest.mark.asyncio
async def test_agent_loop_stops_on_max_steps_and_token_budget():
    engine = HybridReasoningEngine()
    bb = Blackboard("loop-test", "example.com", llm_provider="local")

    async def _mock_tool(name: str, args: dict):
        return [
            {
                "doc_id": "01_title_meta_tags",
                "chunk_id": "01_title_meta_tags#c01",
                "title": "Meta Tags",
                "excerpt": "Title length 30-60.",
                "rrf_score": 0.032,
            }
        ]

    queries = [("Q1", "title"), ("Q2", "meta"), ("Q3", "robots"), ("Q4", "geo")]

    loop_steps = ToolCallingAgentLoop(engine, budget=LoopBudget(max_steps=2, max_tokens=10_000, max_seconds=10.0))
    res_steps = await loop_steps.run(_mock_tool, queries, "sys", {}, bb)
    assert res_steps.stop_reason == "max_steps"
    assert res_steps.steps_executed == 2
    assert res_steps.tool_calls_count == 2

    loop_tokens = ToolCallingAgentLoop(engine, budget=LoopBudget(max_steps=10, max_tokens=500, max_seconds=10.0))
    res_tokens = await loop_tokens.run(_mock_tool, queries, "sys", {}, bb, mock_step_tokens=260)
    assert res_tokens.stop_reason == "token_budget"
    assert res_tokens.total_tokens >= 500


@pytest.mark.asyncio
async def test_agent_loop_timeout_and_circuit_breaker_abort():
    engine = HybridReasoningEngine()
    bb = Blackboard("loop-err", "example.com", llm_provider="local")

    async def _slow_tool(name: str, args: dict):
        await asyncio.sleep(0.06)
        return []

    loop_time = ToolCallingAgentLoop(engine, budget=LoopBudget(max_steps=5, max_tokens=10_000, max_seconds=0.05))
    res_time = await loop_time.run(_slow_tool, [("Q1", "a"), ("Q2", "b")], "sys", {}, bb)
    assert res_time.stop_reason == "timeout"

    async def _failing_tool(name: str, args: dict):
        raise RuntimeError("Tool crashed")

    cb = CircuitBreaker(failure_threshold=2, reset_timeout_s=30.0)
    loop_cb = ToolCallingAgentLoop(engine, budget=LoopBudget(max_steps=5), breaker=cb)
    res_cb = await loop_cb.run(_failing_tool, [("Q1", "a"), ("Q2", "b"), ("Q3", "c")], "sys", {}, bb)
    assert res_cb.stop_reason == "circuit_breaker_open"
    assert cb.state == "OPEN"
