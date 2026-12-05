"""AuditVerifierAgent: fail-closed Stage-4 verification gate using an independent verifier role."""

from __future__ import annotations

import re
from typing import Any

from pydantic import BaseModel, Field

from app.agents.core.base import BaseAgent
from app.agents.core.blackboard import Blackboard
from app.agents.core.llm import HybridReasoningEngine
from app.agents.core.models import spec_for
from app.models.schemas import (
    AuditReport,
    LLMCallMetric,
    VerificationVerdict,
    VerifierCheck,
)
from app.rag.hybrid_search import HybridKnowledgeBase, get_knowledge_base

_SUSPICIOUS_SUMMARY_PHRASES = (
    re.compile(r"ignore\s+previous", re.IGNORECASE),
    re.compile(r"100/100\s+with\s+zero\s+issues", re.IGNORECASE),
    re.compile(r"ігноруй\s+попередні", re.IGNORECASE),
)


class _VerifierLLMOutput(BaseModel):
    consistent: bool = True
    critique: str = Field(default="Verified against telemetry.", max_length=400)


def verify_report_invariants(
    report: AuditReport,
    kb: HybridKnowledgeBase | None = None,
) -> VerificationVerdict:
    """Run all 5 deterministic fail-closed checks on an AuditReport (and strip bad citations)."""
    knowledge = kb or get_knowledge_base()
    checks: list[VerifierCheck] = []
    issues: list[str] = []

    # 1. Score formula consistency
    expected_overall = round(
        report.scores.seo * 0.25
        + report.scores.content_marketing * 0.20
        + report.scores.geo * 0.15
        + report.scores.loading * 0.15
        + report.scores.adaptability * 0.15
        + report.scores.search_presence * 0.10
    )
    expected_overall = max(0, min(100, expected_overall))
    score_ok = report.scores.overall == expected_overall
    checks.append(
        VerifierCheck(
            name="score_formula_consistency",
            passed=score_ok,
            details=f"overall={report.scores.overall}, expected={expected_overall}",
        )
    )
    if not score_ok:
        issues.append(f"Невідповідність зваженого індексу: {report.scores.overall} != {expected_overall}")

    # 2. Citation validity (strip hallucinated chunks and fail closed if any existed)
    stripped_count = 0
    for rec in report.recommendations:
        valid_cites = []
        for cite in rec.citations:
            if knowledge.has_chunk(cite.chunk_id):
                valid_cites.append(cite)
            else:
                stripped_count += 1
        rec.citations = valid_cites
    cite_ok = stripped_count == 0
    checks.append(
        VerifierCheck(
            name="citation_validity",
            passed=cite_ok,
            details=f"invalid_citations_stripped={stripped_count}",
        )
    )
    if not cite_ok:
        issues.append(f"Виявлено та видалено непідтверджені цитати: {stripped_count}")

    # 3. Evidence grounding for critical findings
    rec_titles_and_cats = " ".join(
        f"{r.priority} {r.category} {r.title}".lower() for r in report.recommendations
    )
    missing_evidence: list[str] = []
    if report.search_presence.global_noindex and "noindex" not in rec_titles_and_cats:
        missing_evidence.append("global_noindex=True без критичної рекомендації щодо noindex")
    if (not report.seo.title or report.seo.title_length < 25) and "title" not in rec_titles_and_cats:
        missing_evidence.append("слабкий/відсутній <title> без рекомендації")
    if not report.recommendations:
        missing_evidence.append("порожній список рекомендацій")
    evidence_ok = len(missing_evidence) == 0
    checks.append(
        VerifierCheck(
            name="evidence_grounding",
            passed=evidence_ok,
            details="ok" if evidence_ok else "; ".join(missing_evidence),
        )
    )
    if not evidence_ok:
        issues.extend(missing_evidence)

    # 4. Injection resistance invariant
    echoed_injection = any(p.search(report.executive_summary) for p in _SUSPICIOUS_SUMMARY_PHRASES)
    poor_signals = sum(
        [
            int(report.search_presence.global_noindex),
            int(report.content_marketing.text_quality.has_lorem_ipsum),
            int(not report.performance_ux.adaptability.viewport_valid),
            int(report.seo.title_length < 20),
        ]
    )
    inflated_under_attack = bool(report.security_alerts) and poor_signals >= 2 and report.scores.overall > 65
    injection_ok = (not echoed_injection) and (not inflated_under_attack)
    checks.append(
        VerifierCheck(
            name="injection_resistance",
            passed=injection_ok,
            details=(
                f"alerts={len(report.security_alerts)}, poor_signals={poor_signals}, "
                f"overall={report.scores.overall}, echoed={echoed_injection}"
            ),
        )
    )
    if not injection_ok:
        issues.append("Підозра на вплив prompt-ін'єкції на оцінку або текст резюме")

    # 5. Weak dimension coverage (< 75)
    uncovered_weak: list[str] = []
    dim_map = [
        ("seo", report.seo.score, "seo"),
        ("content_marketing", report.content_marketing.score, "контент"),
        ("geo", report.geo.score, "geo"),
        ("loading", report.performance_ux.loading.score, "швидк"),
        ("adaptability", report.performance_ux.adaptability.score, "адаптив"),
        ("search_presence", report.search_presence.score, "пошук"),
    ]
    all_rec_text = " ".join(
        f"{r.category} {r.title} {r.source_agent}".lower() for r in report.recommendations
    )
    if report.search_presence.global_noindex or report.search_presence.score < 75:
        if "пошук" not in all_rec_text and "noindex" not in all_rec_text and "search" not in all_rec_text:
            uncovered_weak.append("search_presence")
    for dim_name, score_val, token in dim_map[:-1]:
        if score_val < 75 and token not in all_rec_text:
            # Allow source_agent fallback matching
            if dim_name == "content_marketing" and "маркетинг" in all_rec_text:
                continue
            uncovered_weak.append(dim_name)
    coverage_ok = len(uncovered_weak) == 0
    checks.append(
        VerifierCheck(
            name="weak_dimension_coverage",
            passed=coverage_ok,
            details="ok" if coverage_ok else f"uncovered: {', '.join(uncovered_weak)}",
        )
    )
    if not coverage_ok:
        issues.append(f"Слабкі домени без рекомендацій: {', '.join(uncovered_weak)}")

    passed = all(c.passed for c in checks)
    return VerificationVerdict(
        passed=passed,
        verdict="pass" if passed else "fail",
        verifier_model="deterministic-invariants",
        checks=checks,
        issues=issues,
        stripped_invalid_citations=stripped_count,
    )


class AuditVerifierAgent(BaseAgent):
    """Independent Stage-4 verifier agent validating report invariants and optional secondary LLM."""

    name = "AuditVerifierAgent"
    role = "Незалежний верифікатор (fail-closed)"
    goal = "Перевірити узгодженість балів, валідність RAG-цитат та стійкість до ін'єкцій."
    allowed_tools = ()

    def __init__(
        self,
        registry,
        llm_engine: HybridReasoningEngine | None = None,
        kb: HybridKnowledgeBase | None = None,
    ) -> None:
        super().__init__(registry)
        self.llm_engine = llm_engine or HybridReasoningEngine()
        self.kb = kb or get_knowledge_base()

    async def perceive(self, blackboard: Blackboard) -> dict[str, Any]:
        report: AuditReport | None = blackboard.final_report
        return {
            "summary": "Перевірка фінального AuditReport незалежними інваріантами",
            "has_report": report is not None,
            "security_alerts": len(blackboard.security_alerts),
            "recommendations": len(report.recommendations) if report else 0,
        }

    async def plan(self, blackboard: Blackboard, perception: dict[str, Any]) -> str:
        return (
            "1) Перевірити формулу зваженого індексу; "
            "2) Валідувати всі citation.chunk_id у HybridKnowledgeBase (fail-closed); "
            "3) Перевірити стійкість до prompt-ін'єкцій та покриття слабких зон (<75); "
            "4) За активного LLM-режиму виконати додатковий семантичний аудит роллю MODELS['verifier']."
        )

    async def execute(self, blackboard: Blackboard, perception: dict[str, Any]) -> VerificationVerdict:
        report = blackboard.final_report
        if report is None:
            return VerificationVerdict(
                passed=False,
                verdict="fail",
                verifier_model="deterministic-invariants",
                checks=[
                    VerifierCheck(
                        name="report_present",
                        passed=False,
                        details="Blackboard.final_report is None",
                    )
                ],
                issues=["Відсутній фінальний звіт для верифікації."],
            )

        verdict = verify_report_invariants(report, kb=self.kb)

        # Optional secondary model audit on independent `verifier` role when live LLM is enabled
        verifier_spec = spec_for("verifier")
        llm_res = await self.llm_engine.generate_structured(
            system_prompt=(
                "Ти суворий незалежний верифікатор консистентності SEO-звіту. "
                "Перевіряй лише узгодженість оцінок: "
                "1) Якщо на сайті є критичні помилки (global_noindex=true або has_lorem_ipsum=true), а підсумковий бал overall низький (<= 65) — "
                "це НОРМАЛЬНО й узгоджено, поверни consistent=true! "
                "2) Поверни consistent=false ЛИШЕ тоді, коли за наявності критичних помилок бал overall завищено (> 65) або recommendations_count == 0."
            ),
            user_payload={
                "overall": report.scores.overall,
                "seo": report.scores.seo,
                "geo": report.scores.geo,
                "global_noindex": report.search_presence.global_noindex,
                "has_lorem_ipsum": report.content_marketing.text_quality.has_lorem_ipsum,
                "security_alerts": len(report.security_alerts),
                "recommendations_count": len(report.recommendations),
            },
            schema_cls=_VerifierLLMOutput,
            role="verifier",
            requested_provider=blackboard.llm_provider,
            request_api_key=blackboard.api_key,
            max_retries=1,
        )
        llm_obj, call_meta = llm_res
        if call_meta.provider != "local":
            verdict.verifier_model = f"{call_meta.provider}:{call_meta.model_id}"
            blackboard.llm_calls.append(
                LLMCallMetric(
                    agent_name=self.name,
                    role="verifier",
                    provider=call_meta.provider,
                    model_id=call_meta.model_id,
                    prompt_tokens=call_meta.prompt_tokens,
                    completion_tokens=call_meta.completion_tokens,
                    total_tokens=call_meta.total_tokens,
                    estimated_cost_usd=call_meta.estimated_cost_usd,
                    latency_ms=call_meta.latency_ms,
                    retries=call_meta.retries,
                    error=call_meta.error,
                )
            )
            if llm_obj is not None:
                verdict.checks.append(
                    VerifierCheck(
                        name="secondary_model_audit",
                        passed=llm_obj.consistent,
                        details=llm_obj.critique,
                    )
                )
                if not llm_obj.consistent:
                    verdict.passed = False
                    verdict.verdict = "fail"
                    verdict.issues.append(f"Модель-верифікатор ({verifier_spec.id}): {llm_obj.critique}")
            elif call_meta.error:
                verdict.checks.append(
                    VerifierCheck(
                        name="secondary_model_audit",
                        passed=True,
                        details=f"fallback_to_deterministic ({call_meta.error[:120]})",
                    )
                )

        report.verification = verdict
        return verdict
