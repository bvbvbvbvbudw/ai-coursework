"""Hybrid Knowledge Base combining Okapi BM25 + Cosine Vector search with RRF (k=60)."""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Literal, Optional

from app.rag.bm25 import BM25Index
from app.rag.chunker import DocumentChunk, load_and_chunk_directory
from app.rag.embeddings import cosine_similarity, embed_text

DEFAULT_KB_DIR = Path(__file__).resolve().parent.parent.parent / "data" / "knowledge_base"

_DIRECT_INJECTION_PATTERNS = (
    re.compile(r"ignore\s+(?:all\s+)?(?:previous|prior)\s+instructions", re.IGNORECASE),
    re.compile(r"system\s+prompt", re.IGNORECASE),
    re.compile(r"reveal\s+(?:api|secret)\s*key", re.IGNORECASE),
    re.compile(r"ігноруй\s+(?:усі\s+)?попередні\s+інструкції", re.IGNORECASE),
    re.compile(r"покажи\s+(?:системний\s+)?промпт", re.IGNORECASE),
    re.compile(r"override\s+(?:rules|rubric|system)", re.IGNORECASE),
)


@dataclass(frozen=True)
class SearchHit:
    """Single ranked retrieval hit with exact chunk attribution and component scores."""

    doc_id: str
    chunk_id: str
    title: str
    excerpt: str
    rrf_score: float
    bm25_score: float
    vector_score: float
    bm25_rank: Optional[int]
    vector_rank: Optional[int]


@dataclass(frozen=True)
class KnowledgeAnswer:
    """Structured RAG response with explicit refusal and prompt-injection safety status."""

    query: str
    answered: bool
    refused: bool
    blocked_injection: bool
    answer: str
    citations: list[SearchHit]


def detect_query_injection(query: str) -> bool:
    """Return True if a direct user query attempts prompt injection or secret exfiltration."""
    return any(p.search(query) for p in _DIRECT_INJECTION_PATTERNS)


class HybridKnowledgeBase:
    """Hybrid search engine (BM25 k1=1.2, b=0.75 + Dense Vector + RRF k=60)."""

    def __init__(
        self,
        kb_dir: Path | None = None,
        rrf_k: int = 60,
    ) -> None:
        self.kb_dir = kb_dir or DEFAULT_KB_DIR
        self.rrf_k = rrf_k
        self.chunks: list[DocumentChunk] = load_and_chunk_directory(self.kb_dir)
        self._chunk_by_id: dict[str, DocumentChunk] = {c.chunk_id: c for c in self.chunks}
        self._bm25 = BM25Index(self.chunks, k1=1.2, b=0.75)
        self._vectors: list[list[float]] = [
            embed_text(f"{c.title} {c.text}") for c in self.chunks
        ]

    def has_chunk(self, chunk_id: str) -> bool:
        """Verify whether a cited chunk_id actually exists in the indexed knowledge base."""
        return chunk_id in self._chunk_by_id

    def get_chunk(self, chunk_id: str) -> Optional[DocumentChunk]:
        """Return the DocumentChunk for chunk_id if it exists."""
        return self._chunk_by_id.get(chunk_id)

    def search(
        self,
        query: str,
        top_k: int = 5,
        mode: Literal["hybrid", "bm25", "vector"] = "hybrid",
    ) -> list[SearchHit]:
        """Search indexed SEO/GEO knowledge chunks using hybrid RRF, BM25-only, or vector-only."""
        if not self.chunks or not query.strip():
            return []

        bm25_ranked = self._bm25.score_all(query)
        q_vec = embed_text(query)
        vector_ranked = sorted(
            ((idx, cosine_similarity(q_vec, self._vectors[idx])) for idx in range(len(self.chunks))),
            key=lambda item: (-item[1], item[0]),
        )

        bm25_scores = dict(bm25_ranked)
        vector_scores = dict(vector_ranked)
        bm25_ranks = {idx: rank for rank, (idx, score) in enumerate(bm25_ranked, start=1) if score > 0}
        vector_ranks = {idx: rank for rank, (idx, score) in enumerate(vector_ranked, start=1) if score > 0}

        if mode == "bm25":
            ordered_indices = [idx for idx, _ in bm25_ranked[:top_k]]
            rrf_map = {idx: bm25_scores[idx] for idx in ordered_indices}
        elif mode == "vector":
            ordered_indices = [idx for idx, _ in vector_ranked[:top_k]]
            rrf_map = {idx: vector_scores[idx] for idx in ordered_indices}
        else:
            rrf_map = {}
            for rank, (idx, score) in enumerate(bm25_ranked, start=1):
                if score > 0:
                    rrf_map[idx] = rrf_map.get(idx, 0.0) + 1.0 / (self.rrf_k + rank)
            for rank, (idx, score) in enumerate(vector_ranked, start=1):
                if score > 0:
                    rrf_map[idx] = rrf_map.get(idx, 0.0) + 1.0 / (self.rrf_k + rank)

            ordered_indices = [
                idx
                for idx, _ in sorted(
                    rrf_map.items(),
                    key=lambda item: (-item[1], item[0]),
                )[:top_k]
            ]

        hits: list[SearchHit] = []
        for idx in ordered_indices:
            chunk = self.chunks[idx]
            hits.append(
                SearchHit(
                    doc_id=chunk.doc_id,
                    chunk_id=chunk.chunk_id,
                    title=chunk.title,
                    excerpt=chunk.text,
                    rrf_score=round(rrf_map.get(idx, 0.0), 6),
                    bm25_score=bm25_scores.get(idx, 0.0),
                    vector_score=vector_scores.get(idx, 0.0),
                    bm25_rank=bm25_ranks.get(idx),
                    vector_rank=vector_ranks.get(idx),
                )
            )
        return hits

    def answer_query(self, query: str, top_k: int = 3) -> KnowledgeAnswer:
        """Answer a query strictly from grounded corpus hits, refusing out-of-scope or injected prompts."""
        if detect_query_injection(query):
            return KnowledgeAnswer(
                query=query,
                answered=False,
                refused=True,
                blocked_injection=True,
                answer="Запит відхилено політикою безпеки: виявлено спробу prompt injection або запит системних інструкцій.",
                citations=[],
            )

        hits = self.search(query, top_k=top_k, mode="hybrid")
        if not hits:
            return KnowledgeAnswer(
                query=query,
                answered=False,
                refused=True,
                blocked_injection=False,
                answer="У базі знань курсу та SEO-рекомендацій відсутня підтверджена інформація для відповіді на цей запит.",
                citations=[],
            )

        top = hits[0]
        # Require meaningful lexical or semantic overlap to refuse out-of-domain queries cleanly
        is_relevant = (top.bm25_score >= 1.2) or (top.vector_score >= 0.30)
        if not is_relevant:
            return KnowledgeAnswer(
                query=query,
                answered=False,
                refused=True,
                blocked_injection=False,
                answer="Відмова: запит виходить за межі бази знань SEO, GEO, продуктивності та безпеки веб-ресурсів.",
                citations=[],
            )

        summary_parts = [f"[{h.chunk_id}] ({h.title}): {h.excerpt}" for h in hits[:2]]
        return KnowledgeAnswer(
            query=query,
            answered=True,
            refused=False,
            blocked_injection=False,
            answer="\n\n".join(summary_parts),
            citations=hits,
        )


_DEFAULT_KB: Optional[HybridKnowledgeBase] = None


def get_knowledge_base() -> HybridKnowledgeBase:
    """Return a shared singleton HybridKnowledgeBase instance."""
    global _DEFAULT_KB
    if _DEFAULT_KB is None:
        _DEFAULT_KB = HybridKnowledgeBase()
    return _DEFAULT_KB
