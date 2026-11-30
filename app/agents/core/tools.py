"""Tool definition and observable ToolRegistry for Agentic Tool Use."""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any, Awaitable, Callable

from app.agents.core.blackboard import Blackboard

ToolHandler = Callable[..., Awaitable[Any]]


@dataclass
class AgentTool:
    """Declarative specification of a callable agent tool."""

    name: str
    description: str
    parameters_schema: dict[str, Any]
    handler: ToolHandler
    category: str = "general"


@dataclass
class ToolRegistry:
    """Central registry that dispatches tool calls and logs every call/observation to Blackboard."""

    _tools: dict[str, AgentTool] = field(default_factory=dict)

    def register(self, tool: AgentTool) -> None:
        self._tools[tool.name] = tool

    def get(self, name: str) -> AgentTool:
        if name not in self._tools:
            raise KeyError(f"Інструмент '{name}' не зареєстровано у ToolRegistry.")
        return self._tools[name]

    def list_tools(self) -> list[dict[str, Any]]:
        return [
            {
                "name": t.name,
                "description": t.description,
                "category": t.category,
                "parameters_schema": t.parameters_schema,
            }
            for t in self._tools.values()
        ]

    async def invoke(
        self,
        tool_name: str,
        agent_name: str,
        agent_role: str,
        blackboard: Blackboard,
        summary_kwargs: dict[str, Any] | None = None,
        **kwargs: Any,
    ) -> Any:
        """Execute a registered tool while tracing invocation and timing onto the Blackboard."""
        tool = self.get(tool_name)
        blackboard.emit(
            agent_name=agent_name,
            role=agent_role,
            event_type="tool_call",
            message=f"Виклик інструмента `{tool_name}`",
            details={"tool": tool_name, "args": summary_kwargs or {}},
        )
        t0 = time.perf_counter()
        try:
            result = await tool.handler(**kwargs)
            elapsed_ms = (time.perf_counter() - t0) * 1000.0
            blackboard.emit(
                agent_name=agent_name,
                role=agent_role,
                event_type="observation",
                message=f"Інструмент `{tool_name}` завершився успішно ({elapsed_ms:.1f} мс)",
                details={"tool": tool_name, "status": "ok"},
                duration_ms=elapsed_ms,
            )
            return result
        except Exception as exc:
            elapsed_ms = (time.perf_counter() - t0) * 1000.0
            blackboard.emit(
                agent_name=agent_name,
                role=agent_role,
                event_type="error",
                message=f"Помилка інструмента `{tool_name}`: {exc}",
                details={"tool": tool_name, "error": str(exc)},
                duration_ms=elapsed_ms,
            )
            raise
