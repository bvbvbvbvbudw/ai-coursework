"""AuditManager: orchestrates background audit tasks, live Blackboard SSE tracking, and site comparison."""

from __future__ import annotations

import asyncio
import uuid
from typing import Optional

from app.agents.core.blackboard import Blackboard
from app.agents.orchestrator import OrchestratorAgent
from app.db.repository import AuditRepository
from app.models.schemas import (
    AuditReport,
    AuditRequest,
    ComparisonDimension,
    ComparisonReport,
)


class AuditManager:
    """Manages active multi-agent audits, persistence, and head-to-head comparisons."""

    def __init__(self, repository: AuditRepository, orchestrator: OrchestratorAgent | None = None) -> None:
        self.repository = repository
        self.orchestrator = orchestrator or OrchestratorAgent()
        self.active_blackboards: dict[str, Blackboard] = {}
        self._tasks: dict[str, asyncio.Task[None]] = {}

    async def start_audit(self, req: AuditRequest) -> str:
        """Create a Blackboard, spawn background multi-agent execution, and return audit_id."""
        audit_id = uuid.uuid4().hex[:12]
        blackboard = Blackboard(
            audit_id=audit_id,
            raw_input_domain=req.domain,
            max_pages=req.max_pages,
            llm_provider=req.llm_provider or "auto",
            api_key=req.api_key,
        )
        self.active_blackboards[audit_id] = blackboard

        async def _runner() -> None:
            try:
                report = await self.orchestrator.run_audit(blackboard)
                await self.repository.save_report(report)
                blackboard.finish("completed")
            except Exception as exc:
                err_msg = str(exc)
                blackboard.emit(
                    agent_name="OrchestratorAgent",
                    role="Координатор мультиагентної системи",
                    event_type="error",
                    message=f"Аудит перервано: {err_msg}",
                )
                failed_report = self.orchestrator.empty_failed_report(blackboard, err_msg)
                blackboard.final_report = failed_report
                blackboard.finish("failed", error=err_msg)
            finally:
                # Keep finished blackboard briefly in memory for late SSE/GET reads, then prune old ones
                asyncio.create_task(self._cleanup_later(audit_id))

        task = asyncio.create_task(_runner())
        self._tasks[audit_id] = task
        return audit_id

    async def _cleanup_later(self, audit_id: str, delay_seconds: float = 300.0) -> None:
        await asyncio.sleep(delay_seconds)
        self.active_blackboards.pop(audit_id, None)
        self._tasks.pop(audit_id, None)

    def get_blackboard(self, audit_id: str) -> Optional[Blackboard]:
        return self.active_blackboards.get(audit_id)

    async def get_report(self, audit_id: str) -> Optional[AuditReport]:
        bb = self.active_blackboards.get(audit_id)
        if bb is not None:
            if bb.final_report is not None:
                return bb.final_report
            # Return partial running state if still in progress
            partial = self.orchestrator.empty_failed_report(bb, "")
            partial.status = "running"
            partial.error = None
            partial.executive_summary = "Аудит триває..."
            return partial
        return await self.repository.get_report(audit_id)

    @staticmethod
    def compare_audits(report_a: AuditReport, report_b: AuditReport) -> ComparisonReport:
        """Build a structured head-to-head comparison between two audit reports."""
        dims_spec = [
            ("overall", "Загальний індекс", report_a.scores.overall, report_b.scores.overall),
            ("seo", "SEO та мета-теги", report_a.scores.seo, report_b.scores.seo),
            ("content_marketing", "Контент і маркетинг", report_a.scores.content_marketing, report_b.scores.content_marketing),
            ("geo", "GEO (AI-пошук)", report_a.scores.geo, report_b.scores.geo),
            ("loading", "Швидкість (Loading)", report_a.scores.loading, report_b.scores.loading),
            ("adaptability", "Адаптивність", report_a.scores.adaptability, report_b.scores.adaptability),
            ("search_presence", "Пошукові системи", report_a.scores.search_presence, report_b.scores.search_presence),
            ("domain_rating", "Domain Rating (DR)", report_a.scores.domain_rating, report_b.scores.domain_rating),
        ]

        dimensions: list[ComparisonDimension] = []
        adv_a: list[str] = []
        adv_b: list[str] = []

        for key, label, va, vb in dims_spec:
            delta = va - vb
            winner = "tie" if delta == 0 else ("A" if delta > 0 else "B")
            dimensions.append(
                ComparisonDimension(
                    key=key,
                    label_uk=label,
                    score_a=va,
                    score_b=vb,
                    delta_a_minus_b=delta,
                    winner=winner,  # type: ignore[arg-type]
                )
            )
            if key != "overall":
                if delta >= 5:
                    adv_a.append(f"{label}: +{delta} балів ({va} проти {vb})")
                elif delta <= -5:
                    adv_b.append(f"{label}: +{-delta} балів ({vb} проти {va})")

        overall_delta = report_a.scores.overall - report_b.scores.overall
        if overall_delta > 0:
            overall_winner = "A"
            summary = (
                f"{report_a.domain} випереджає {report_b.domain} у загальному індексі на {overall_delta} балів "
                f"({report_a.scores.overall} проти {report_b.scores.overall})."
            )
        elif overall_delta < 0:
            overall_winner = "B"
            summary = (
                f"{report_b.domain} випереджає {report_a.domain} у загальному індексі на {-overall_delta} балів "
                f"({report_b.scores.overall} проти {report_a.scores.overall})."
            )
        else:
            overall_winner = "tie"
            summary = (
                f"Обидва ресурси ({report_a.domain} та {report_b.domain}) мають однаковий загальний індекс "
                f"({report_a.scores.overall}/100)."
            )

        return ComparisonReport(
            audit_a=report_a,
            audit_b=report_b,
            dimensions=dimensions,
            overall_winner=overall_winner,  # type: ignore[arg-type]
            summary_uk=summary,
            key_advantages_a=adv_a or ["Рівні показники без значного відриву (>5 балів)."],
            key_advantages_b=adv_b or ["Рівні показники без значного відриву (>5 балів)."],
        )
