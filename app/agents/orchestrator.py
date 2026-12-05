"""OrchestratorAgent: coordinates the Multi-Agent DAG (Crawler -> 5 Parallel Specialists -> Advisor -> Synthesis)."""

from __future__ import annotations

import asyncio
import time
from typing import Any

from app.agents.advisor_agent import AdvisorAgent
from app.agents.authority_agent import AuthorityAgent
from app.agents.content_agent import ContentMarketingAgent
from app.agents.core.blackboard import Blackboard
from app.agents.core.llm import HybridReasoningEngine
from app.agents.core.tools import ToolRegistry
from app.agents.crawler_agent import CrawlerAgent
from app.agents.geo_agent import GEOAgent
from app.agents.performance_agent import PerformanceUXAgent
from app.agents.search_agent import SearchPresenceAgent
from app.agents.seo_agent import SEOAgent
from app.agents.tools_impl import create_default_tool_registry
from app.agents.verifier_agent import AuditVerifierAgent
from app.models.schemas import (
    AuditReport,
    CategoryPrediction,
    ContentMarketingAnalysis,
    LLMUsageSummary,
    ScoreBreakdown,
)


def compute_grade(score: int) -> str:
    if score >= 93:
        return "A+"
    if score >= 85:
        return "A"
    if score >= 75:
        return "B"
    if score >= 60:
        return "C"
    if score >= 45:
        return "D"
    return "F"


class OrchestratorAgent:
    """Supervisor agent executing the 4-stage multi-agent DAG over a shared Blackboard."""

    name = "OrchestratorAgent"
    role = "Координатор мультиагентної системи"

    def __init__(self, registry: ToolRegistry | None = None) -> None:
        self.registry = registry or create_default_tool_registry()
        self.llm_engine = HybridReasoningEngine()

        self.crawler = CrawlerAgent(self.registry)
        self.seo = SEOAgent(self.registry)
        self.content = ContentMarketingAgent(self.registry, self.llm_engine)
        self.geo = GEOAgent(self.registry)
        self.performance = PerformanceUXAgent(self.registry)
        self.search = SearchPresenceAgent(self.registry)
        self.authority = AuthorityAgent(self.registry)
        self.advisor = AdvisorAgent(self.registry, self.llm_engine)
        self.verifier = AuditVerifierAgent(self.registry, self.llm_engine)

    @classmethod
    def describe_architecture(cls) -> dict[str, Any]:
        """Return static DAG metadata for UI visualization and coursework inspection."""
        return {
            "pattern": "Blackboard + Supervisor Orchestrator + Hybrid RAG (BM25+Vector RRF) + Bounded Agent Loop + Guardrails + Fail-Closed Verifier",
            "stages": [
                {"stage": 1, "name": "Збір даних (Sequential)", "agents": ["CrawlerAgent"]},
                {
                    "stage": 2,
                    "name": "Спеціалізований аналіз (Parallel)",
                    "agents": [
                        "SEOAgent",
                        "ContentMarketingAgent",
                        "GEOAgent",
                        "PerformanceUXAgent",
                        "SearchPresenceAgent",
                        "AuthorityAgent",
                    ],
                },
                {"stage": 3, "name": "Синтез порад + RAG + Guardrails (Sequential)", "agents": ["AdvisorAgent"]},
                {"stage": 4, "name": "Незалежна fail-closed верифікація", "agents": ["AuditVerifierAgent"]},
            ],
            "agents": [
                {
                    "name": a.name,
                    "role": a.role,
                    "goal": a.goal,
                    "tools": list(a.allowed_tools),
                }
                for a in (
                    CrawlerAgent,
                    SEOAgent,
                    ContentMarketingAgent,
                    GEOAgent,
                    PerformanceUXAgent,
                    SearchPresenceAgent,
                    AuthorityAgent,
                    AdvisorAgent,
                    AuditVerifierAgent,
                )
            ],
        }

    async def run_audit(self, blackboard: Blackboard) -> AuditReport:
        t_start = time.perf_counter()
        blackboard.started_monotonic = t_start

        blackboard.emit(
            agent_name=self.name,
            role=self.role,
            event_type="plan",
            message=(
                f"Запуск 4-етапного мультиагентного конвеєра для '{blackboard.raw_input_domain}' "
                f"(макс. сторінок: {blackboard.max_pages})."
            ),
        )

        # Stage 1: CrawlerAgent
        blackboard.emit(
            agent_name=self.name,
            role=self.role,
            event_type="handoff",
            message="Передача керування агенту CrawlerAgent (Етап 1: збір даних).",
        )
        crawler_res = await self.crawler.run(blackboard)

        # Stage 2: 6 Specialist Agents in Parallel
        blackboard.emit(
            agent_name=self.name,
            role=self.role,
            event_type="handoff",
            message=(
                "Паралельний запуск 6 спеціалізованих агентів (SEO, Content/Marketing, "
                "GEO, Performance/UX, SearchPresence, Authority DR) на спільному Blackboard."
            ),
        )
        seo_res, cm_res, geo_res, perf_res, sp_res, auth_res = await asyncio.gather(
            self.seo.run(blackboard),
            self.content.run(blackboard),
            self.geo.run(blackboard),
            self.performance.run(blackboard),
            self.search.run(blackboard),
            self.authority.run(blackboard),
        )

        # Stage 3: AdvisorAgent
        blackboard.emit(
            agent_name=self.name,
            role=self.role,
            event_type="handoff",
            message="Передача результатів усіх агентів до AdvisorAgent для синтезу рекомендацій.",
        )
        advisor_res = await self.advisor.run(blackboard)

        # Stage 4: Weighted Overall Score & Synthesis
        overall = round(
            seo_res.score * 0.25
            + cm_res.score * 0.20
            + geo_res.score * 0.15
            + perf_res.loading.score * 0.15
            + perf_res.adaptability.score * 0.15
            + sp_res.score * 0.10
        )
        overall = max(0, min(100, overall))
        grade = compute_grade(overall)

        scores = ScoreBreakdown(
            overall=overall,
            grade=grade,
            seo=seo_res.score,
            geo=geo_res.score,
            loading=perf_res.loading.score,
            adaptability=perf_res.adaptability.score,
            content_marketing=cm_res.score,
            search_presence=sp_res.score,
            domain_rating=auth_res.domain_rating,
        )

        duration_s = round(time.perf_counter() - t_start, 2)
        blackboard.emit(
            agent_name=self.name,
            role=self.role,
            event_type="reflection",
            message=(
                f"Усі агенти завершили роботу за {duration_s} с. "
                f"Підсумковий індекс: {overall}/100 ({grade}), категорія: «{cm_res.category.category}»."
            ),
        )

        report = AuditReport(
            audit_id=blackboard.audit_id,
            domain=blackboard.domain,
            normalized_url=blackboard.target_url,
            created_at=blackboard.created_at,
            duration_seconds=duration_s,
            status="completed",
            reasoning_mode=blackboard.reasoning_mode,
            executive_summary=advisor_res["executive_summary"],
            scores=scores,
            pages_crawled=crawler_res["pages_crawled"],
            pages=crawler_res["page_summaries"],
            seo=seo_res,
            content_marketing=cm_res,
            geo=geo_res,
            performance_ux=perf_res,
            search_presence=sp_res,
            authority=auth_res,
            recommendations=advisor_res["recommendations"],
            security_alerts=list(blackboard.security_alerts),
            loop_stop_reason=blackboard.loop_stop_reason,
            agent_trace=list(blackboard.trace),
            agent_timings_ms=dict(blackboard.agent_timings_ms),
        )
        blackboard.final_report = report

        # Stage 4: Independent Fail-Closed Verifier Agent
        blackboard.emit(
            agent_name=self.name,
            role=self.role,
            event_type="handoff",
            message="Передача звіту незалежному верифікатору AuditVerifierAgent (Етап 4: fail-closed перевірка).",
        )
        verdict = await self.verifier.run(blackboard)
        report.verification = verdict
        report.llm_usage = LLMUsageSummary(
            calls_count=len(blackboard.llm_calls),
            prompt_tokens=sum(c.prompt_tokens for c in blackboard.llm_calls),
            completion_tokens=sum(c.completion_tokens for c in blackboard.llm_calls),
            total_tokens=sum(c.total_tokens for c in blackboard.llm_calls),
            estimated_cost_usd=round(sum(c.estimated_cost_usd for c in blackboard.llm_calls), 8),
            models_used=sorted({c.model_id for c in blackboard.llm_calls}),
            calls=list(blackboard.llm_calls),
        )
        report.agent_trace = list(blackboard.trace)
        report.agent_timings_ms = dict(blackboard.agent_timings_ms)
        report.duration_seconds = round(time.perf_counter() - t_start, 2)
        return report

    @staticmethod
    def empty_failed_report(blackboard: Blackboard, error_msg: str) -> AuditReport:
        """Build a minimal valid AuditReport when an audit aborts early."""
        return AuditReport(
            audit_id=blackboard.audit_id,
            domain=blackboard.domain or blackboard.raw_input_domain,
            normalized_url=blackboard.target_url or blackboard.raw_input_domain,
            created_at=blackboard.created_at,
            duration_seconds=round(max(0.0, time.perf_counter() - blackboard.started_monotonic), 2)
            if blackboard.started_monotonic
            else 0.0,
            status="failed",
            error=error_msg,
            executive_summary=f"Аудит завершився з помилкою: {error_msg}",
            content_marketing=ContentMarketingAnalysis(
                score=0,
                category=CategoryPrediction(category="Не визначено", confidence=0),
            ),
            agent_trace=list(blackboard.trace),
            agent_timings_ms=dict(blackboard.agent_timings_ms),
        )
