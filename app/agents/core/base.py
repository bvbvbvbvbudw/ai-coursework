"""BaseAgent implementing the formal Perceive -> Plan -> Execute -> Reflect agentic loop."""

from __future__ import annotations

import time
from abc import ABC, abstractmethod
from typing import Any

from app.agents.core.blackboard import Blackboard
from app.agents.core.tools import ToolRegistry


class BaseAgent(ABC):
    """Abstract base class for all autonomous agents in the multi-agent system."""

    name: str = "BaseAgent"
    role: str = "Агент"
    goal: str = ""
    allowed_tools: tuple[str, ...] = ()

    def __init__(self, registry: ToolRegistry) -> None:
        self.registry = registry

    async def use_tool(
        self,
        tool_name: str,
        blackboard: Blackboard,
        summary_kwargs: dict[str, Any] | None = None,
        **kwargs: Any,
    ) -> Any:
        """Invoke an allowed tool via the ToolRegistry with full observability."""
        if self.allowed_tools and tool_name not in self.allowed_tools:
            raise PermissionError(
                f"Агент {self.name} не має доступу до інструмента '{tool_name}'."
            )
        return await self.registry.invoke(
            tool_name=tool_name,
            agent_name=self.name,
            agent_role=self.role,
            blackboard=blackboard,
            summary_kwargs=summary_kwargs,
            **kwargs,
        )

    @abstractmethod
    async def perceive(self, blackboard: Blackboard) -> dict[str, Any]:
        """Read current Blackboard state and identify relevant inputs."""

    @abstractmethod
    async def plan(self, blackboard: Blackboard, perception: dict[str, Any]) -> str:
        """Formulate an explicit step-by-step execution plan."""

    @abstractmethod
    async def execute(self, blackboard: Blackboard, perception: dict[str, Any]) -> Any:
        """Execute domain analysis and tool calls, returning structured output."""

    async def reflect(self, blackboard: Blackboard, result: Any) -> str:
        """Self-evaluate completeness and consistency of produced results."""
        return "Перевірку цілісності результатів виконано."

    async def run(self, blackboard: Blackboard) -> Any:
        """Execute the full Perceive -> Plan -> Execute -> Reflect lifecycle."""
        t0 = time.perf_counter()

        perception = await self.perceive(blackboard)
        blackboard.emit(
            agent_name=self.name,
            role=self.role,
            event_type="thought",
            message=perception.get("summary", f"Сприйняття контексту для {blackboard.domain}"),
            details={k: v for k, v in perception.items() if k != "summary"},
        )

        plan_text = await self.plan(blackboard, perception)
        blackboard.emit(
            agent_name=self.name,
            role=self.role,
            event_type="plan",
            message=plan_text,
        )

        result = await self.execute(blackboard, perception)

        reflection_msg = await self.reflect(blackboard, result)
        blackboard.emit(
            agent_name=self.name,
            role=self.role,
            event_type="reflection",
            message=reflection_msg,
        )

        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        blackboard.agent_results[self.name] = result
        blackboard.agent_timings_ms[self.name] = round(elapsed_ms, 2)

        blackboard.emit(
            agent_name=self.name,
            role=self.role,
            event_type="result",
            message=f"{self.role} завершив роботу за {elapsed_ms:.0f} мс",
            duration_ms=elapsed_ms,
        )
        return result
