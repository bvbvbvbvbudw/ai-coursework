"""Blackboard architectural pattern: shared working memory and live event bus for agents."""

from __future__ import annotations

import asyncio
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, AsyncGenerator, Literal, Optional

from app.models.schemas import (
    AgentTraceEvent,
    AuditReport,
    LLMCallMetric,
    SecurityAlert,
)


@dataclass
class RawPageData:
    """Raw HTTP response + parsed DOM features for a single crawled URL."""

    url: str
    final_url: str
    status_code: int
    ttfb_ms: float
    total_load_ms: float
    size_bytes: int
    http_version: str
    headers: dict[str, str]
    redirect_count: int
    html: str
    error: Optional[str] = None
    parsed: dict[str, Any] = field(default_factory=dict)


@dataclass
class SiteFilesData:
    """Standard crawler/AI discovery files fetched from the target domain."""

    robots_txt_present: bool = False
    robots_txt_content: str = ""
    robots_rules: dict[str, dict[str, list[str]]] = field(default_factory=dict)
    sitemap_urls_declared: list[str] = field(default_factory=list)
    sitemap_xml_present: bool = False
    sitemap_urls: list[str] = field(default_factory=list)
    llms_txt_present: bool = False
    llms_txt_url: Optional[str] = None
    llms_txt_content: str = ""


class Blackboard:
    """Shared working memory (Blackboard) accessed by all agents during an audit."""

    def __init__(
        self,
        audit_id: str,
        raw_input_domain: str,
        max_pages: int = 5,
        llm_provider: str = "auto",
        api_key: Optional[str] = None,
    ) -> None:
        self.audit_id = audit_id
        self.raw_input_domain = raw_input_domain
        self.max_pages = max_pages
        self.llm_provider = llm_provider
        self.api_key = api_key

        self.target_url: str = ""
        self.domain: str = ""
        self.created_at: str = datetime.now(timezone.utc).isoformat()
        self.started_monotonic: float = 0.0

        self.raw_pages: list[RawPageData] = []
        self.site_files: SiteFilesData = SiteFilesData()
        self.external_presence: dict[str, Any] = {}
        self.stylesheets_css: list[str] = []

        self.agent_results: dict[str, Any] = {}
        self.agent_timings_ms: dict[str, float] = {}
        self.llm_calls: list[LLMCallMetric] = []
        self.security_alerts: list[SecurityAlert] = []
        self.loop_stop_reason: str = "done"
        self.reasoning_mode: Literal[
            "local_heuristic",
            "hybrid_ollama",
            "hybrid_gemini",
            "hybrid_openai",
        ] = "local_heuristic"

        self.trace: list[AgentTraceEvent] = []
        self.final_report: Optional[AuditReport] = None
        self.status: Literal["running", "completed", "failed"] = "running"
        self.error: Optional[str] = None

        self._subscribers: list[asyncio.Queue[Optional[dict[str, Any]]]] = []
        self._closed: bool = False

    def emit(
        self,
        agent_name: str,
        role: str,
        event_type: Literal[
            "thought",
            "plan",
            "tool_call",
            "observation",
            "reflection",
            "handoff",
            "result",
            "security",
            "error",
        ],
        message: str,
        details: Optional[dict[str, Any]] = None,
        duration_ms: Optional[float] = None,
    ) -> AgentTraceEvent:
        """Append a structured trace event and push it to all live SSE subscribers."""
        event = AgentTraceEvent(
            id=uuid.uuid4().hex[:10],
            timestamp=datetime.now(timezone.utc).isoformat(),
            agent_name=agent_name,
            role=role,
            event_type=event_type,
            message=message,
            details=details or {},
            duration_ms=round(duration_ms, 2) if duration_ms is not None else None,
        )
        self.trace.append(event)
        payload = {"type": "trace", "event": event.model_dump()}
        for queue in list(self._subscribers):
            queue.put_nowait(payload)
        return event

    def finish(self, status: Literal["completed", "failed"], error: Optional[str] = None) -> None:
        """Mark the audit terminal state and notify all SSE subscribers."""
        self.status = status
        self.error = error
        self._closed = True
        terminal = {
            "type": status,
            "audit_id": self.audit_id,
            "error": error,
        }
        for queue in list(self._subscribers):
            queue.put_nowait(terminal)
            queue.put_nowait(None)

    async def subscribe(self) -> AsyncGenerator[dict[str, Any], None]:
        """Replay existing trace events first (race-free), then stream live updates."""
        queue: asyncio.Queue[Optional[dict[str, Any]]] = asyncio.Queue()
        snapshot = list(self.trace)
        already_closed = self._closed
        if not already_closed:
            self._subscribers.append(queue)

        try:
            for ev in snapshot:
                yield {"type": "trace", "event": ev.model_dump()}

            if already_closed:
                yield {
                    "type": self.status,
                    "audit_id": self.audit_id,
                    "error": self.error,
                }
                return

            while True:
                item = await queue.get()
                if item is None:
                    break
                yield item
        finally:
            if queue in self._subscribers:
                self._subscribers.remove(queue)
