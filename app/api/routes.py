"""FastAPI REST and SSE endpoints for multi-agent SEO & Marketing audits."""

from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from typing import Literal, Optional

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import Response, StreamingResponse
from pydantic import BaseModel

from app.agents.orchestrator import OrchestratorAgent
from app.models.schemas import (
    AuditHistoryItem,
    AuditReport,
    AuditRequest,
    ComparisonReport,
    HealthResponse,
    KnowledgeAskRequest,
    KnowledgeAskResponse,
    KnowledgeSearchHit,
    KnowledgeSearchRequest,
    KnowledgeSearchResponse,
)
from app.rag.hybrid_search import get_knowledge_base
from app.services.audit_manager import AuditManager
from app.services.exporter import export_html, export_json, export_pdf

router = APIRouter(prefix="/api", tags=["audits"])


class CompareRequest(BaseModel):
    audit_id_a: str
    audit_id_b: str


def _manager(request: Request) -> AuditManager:
    return request.app.state.audit_manager


@router.post("/audits")
async def create_audit(payload: AuditRequest, request: Request) -> dict[str, str]:
    """Start an asynchronous multi-agent SEO & Marketing audit."""
    mgr = _manager(request)
    audit_id = await mgr.start_audit(payload)
    return {"audit_id": audit_id, "status": "running"}


@router.get("/audits/{audit_id}/stream")
async def stream_audit(audit_id: str, request: Request) -> StreamingResponse:
    """Stream real-time Blackboard AgentTraceEvents via Server-Sent Events (SSE)."""
    mgr = _manager(request)
    bb = mgr.get_blackboard(audit_id)

    async def _event_gen():
        if bb is not None:
            async for item in bb.subscribe():
                yield f"data: {json.dumps(item, ensure_ascii=False)}\n\n"
            return

        # Fallback if client connected after blackboard cleanup: check SQLite
        report = await mgr.repository.get_report(audit_id)
        if report is None:
            err_payload = {"type": "failed", "audit_id": audit_id, "error": "Аудит не знайдено."}
            yield f"data: {json.dumps(err_payload, ensure_ascii=False)}\n\n"
            return

        for ev in report.agent_trace:
            yield f"data: {json.dumps({'type': 'trace', 'event': ev.model_dump()}, ensure_ascii=False)}\n\n"
        done_payload = {"type": report.status, "audit_id": audit_id, "error": report.error}
        yield f"data: {json.dumps(done_payload, ensure_ascii=False)}\n\n"

    return StreamingResponse(
        _event_gen(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@router.get("/audits/{audit_id}", response_model=AuditReport)
async def get_audit(audit_id: str, request: Request) -> AuditReport:
    """Retrieve a running or completed AuditReport."""
    mgr = _manager(request)
    report = await mgr.get_report(audit_id)
    if report is None:
        raise HTTPException(status_code=404, detail="Звіт аудиту не знайдено.")
    return report


@router.get("/audits", response_model=list[AuditHistoryItem])
async def list_audits(
    request: Request,
    limit: int = Query(50, ge=1, le=200),
    domain: Optional[str] = Query(None),
) -> list[AuditHistoryItem]:
    """List saved audit history from SQLite."""
    mgr = _manager(request)
    return await mgr.repository.list_history(limit=limit, domain_filter=domain)


@router.delete("/audits/{audit_id}")
async def delete_audit(audit_id: str, request: Request) -> dict[str, bool]:
    """Delete a saved audit report from SQLite."""
    mgr = _manager(request)
    deleted = await mgr.repository.delete_report(audit_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="Аудит не знайдено.")
    return {"deleted": True}


@router.post("/compare", response_model=ComparisonReport)
async def compare_audits(payload: CompareRequest, request: Request) -> ComparisonReport:
    """Compare two completed audit reports head-to-head."""
    mgr = _manager(request)
    report_a = await mgr.get_report(payload.audit_id_a)
    report_b = await mgr.get_report(payload.audit_id_b)
    if report_a is None or report_b is None:
        raise HTTPException(status_code=404, detail="Один або обидва аудити не знайдено.")
    if report_a.status != "completed" or report_b.status != "completed":
        raise HTTPException(status_code=400, detail="Обидва аудити мають бути завершені для порівняння.")
    return mgr.compare_audits(report_a, report_b)


@router.get("/audits/{audit_id}/export/{fmt}")
async def export_audit(
    audit_id: str,
    fmt: Literal["json", "html", "pdf"],
    request: Request,
) -> Response:
    """Download an audit report in JSON, standalone HTML, or Cyrillic PDF format."""
    mgr = _manager(request)
    report = await mgr.get_report(audit_id)
    if report is None:
        raise HTTPException(status_code=404, detail="Звіт не знайдено.")

    safe_domain = re.sub(r"[^a-zA-Z0-9._-]+", "_", report.domain)
    if fmt == "json":
        content = export_json(report)
        return Response(
            content=content,
            media_type="application/json; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="seo-audit-{safe_domain}.json"'},
        )
    if fmt == "html":
        content = export_html(report)
        return Response(
            content=content,
            media_type="text/html; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="seo-audit-{safe_domain}.html"'},
        )

    content = export_pdf(report)
    return Response(
        content=content,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="seo-audit-{safe_domain}.pdf"'},
    )


@router.get("/agents/architecture")
async def get_agents_architecture(request: Request) -> dict:
    """Return multi-agent DAG architecture and registered tools metadata."""
    mgr = _manager(request)
    arch = OrchestratorAgent.describe_architecture()
    arch["tools"] = mgr.orchestrator.registry.list_tools()
    return arch


@router.get("/health", response_model=HealthResponse)
async def health_check() -> HealthResponse:
    """Health check endpoint verified by hosting probes and contract tests."""
    kb = get_knowledge_base()
    return HealthResponse(
        status="ok",
        version="2.0.0",
        knowledge_chunks=len(kb.chunks),
        timestamp=datetime.now(timezone.utc).isoformat(),
    )


@router.post("/knowledge/search", response_model=KnowledgeSearchResponse)
async def search_knowledge(payload: KnowledgeSearchRequest) -> KnowledgeSearchResponse:
    """Execute hybrid BM25 + Vector RRF (k=60) search over the SEO/GEO knowledge base."""
    kb = get_knowledge_base()
    hits = kb.search(payload.query, top_k=payload.top_k, mode=payload.mode)
    return KnowledgeSearchResponse(
        query=payload.query,
        mode=payload.mode,
        hits=[
            KnowledgeSearchHit(
                doc_id=h.doc_id,
                chunk_id=h.chunk_id,
                title=h.title,
                excerpt=h.excerpt,
                rrf_score=h.rrf_score,
                bm25_score=h.bm25_score,
                vector_score=h.vector_score,
                bm25_rank=h.bm25_rank,
                vector_rank=h.vector_rank,
            )
            for h in hits
        ],
    )


@router.post("/knowledge/ask", response_model=KnowledgeAskResponse)
async def ask_knowledge(payload: KnowledgeAskRequest) -> KnowledgeAskResponse:
    """Answer domain questions from grounded RAG chunks with explicit refusal and injection guard."""
    kb = get_knowledge_base()
    res = kb.answer_query(payload.query, top_k=payload.top_k)
    return KnowledgeAskResponse(
        query=res.query,
        answered=res.answered,
        refused=res.refused,
        blocked_injection=res.blocked_injection,
        answer=res.answer,
        citations=[
            KnowledgeSearchHit(
                doc_id=h.doc_id,
                chunk_id=h.chunk_id,
                title=h.title,
                excerpt=h.excerpt,
                rrf_score=h.rrf_score,
                bm25_score=h.bm25_score,
                vector_score=h.vector_score,
                bm25_rank=h.bm25_rank,
                vector_rank=h.vector_rank,
            )
            for h in res.citations
        ],
    )
