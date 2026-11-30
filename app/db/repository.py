"""Async SQLite repository for storing and querying SEO & Marketing audit reports."""

from __future__ import annotations

from pathlib import Path
from typing import Optional

import aiosqlite

from app.models.schemas import AuditHistoryItem, AuditReport

CREATE_TABLE_SQL = """
CREATE TABLE IF NOT EXISTS audits (
    id TEXT PRIMARY KEY,
    domain TEXT NOT NULL,
    normalized_url TEXT NOT NULL,
    category TEXT NOT NULL,
    overall_score INTEGER NOT NULL,
    grade TEXT NOT NULL,
    seo_score INTEGER NOT NULL,
    geo_score INTEGER NOT NULL,
    loading_score INTEGER NOT NULL,
    adaptability_score INTEGER NOT NULL,
    content_score INTEGER NOT NULL,
    search_score INTEGER NOT NULL,
    pages_crawled INTEGER NOT NULL,
    reasoning_mode TEXT NOT NULL,
    created_at TEXT NOT NULL,
    duration_seconds REAL NOT NULL,
    report_json TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_audits_created_at ON audits (created_at DESC);
CREATE INDEX IF NOT EXISTS idx_audits_domain ON audits (domain);
"""


class AuditRepository:
    """Async SQLite data access layer for AuditReport records."""

    def __init__(self, db_path: str) -> None:
        self.db_path = db_path

    async def init_db(self) -> None:
        Path(self.db_path).parent.mkdir(parents=True, exist_ok=True)
        async with aiosqlite.connect(self.db_path) as db:
            await db.executescript(CREATE_TABLE_SQL)
            await db.commit()

    async def save_report(self, report: AuditReport) -> None:
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute(
                """
                INSERT OR REPLACE INTO audits (
                    id, domain, normalized_url, category,
                    overall_score, grade, seo_score, geo_score,
                    loading_score, adaptability_score, content_score, search_score,
                    pages_crawled, reasoning_mode, created_at, duration_seconds, report_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    report.audit_id,
                    report.domain,
                    report.normalized_url,
                    report.content_marketing.category.category,
                    report.scores.overall,
                    report.scores.grade,
                    report.scores.seo,
                    report.scores.geo,
                    report.scores.loading,
                    report.scores.adaptability,
                    report.scores.content_marketing,
                    report.scores.search_presence,
                    report.pages_crawled,
                    report.reasoning_mode,
                    report.created_at,
                    report.duration_seconds,
                    report.model_dump_json(),
                ),
            )
            await db.commit()

    async def get_report(self, audit_id: str) -> Optional[AuditReport]:
        async with aiosqlite.connect(self.db_path) as db:
            async with db.execute(
                "SELECT report_json FROM audits WHERE id = ?", (audit_id,)
            ) as cursor:
                row = await cursor.fetchone()
                if not row:
                    return None
                return AuditReport.model_validate_json(row[0])

    async def list_history(
        self, limit: int = 50, domain_filter: Optional[str] = None
    ) -> list[AuditHistoryItem]:
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            if domain_filter:
                query = (
                    "SELECT id, domain, normalized_url, category, overall_score, grade, "
                    "seo_score, geo_score, loading_score, adaptability_score, content_score, "
                    "search_score, pages_crawled, reasoning_mode, created_at, duration_seconds "
                    "FROM audits WHERE domain LIKE ? ORDER BY created_at DESC LIMIT ?"
                )
                params: tuple = (f"%{domain_filter.strip().lower()}%", limit)
            else:
                query = (
                    "SELECT id, domain, normalized_url, category, overall_score, grade, "
                    "seo_score, geo_score, loading_score, adaptability_score, content_score, "
                    "search_score, pages_crawled, reasoning_mode, created_at, duration_seconds "
                    "FROM audits ORDER BY created_at DESC LIMIT ?"
                )
                params = (limit,)

            async with db.execute(query, params) as cursor:
                rows = await cursor.fetchall()
                return [AuditHistoryItem(**dict(r)) for r in rows]

    async def delete_report(self, audit_id: str) -> bool:
        async with aiosqlite.connect(self.db_path) as db:
            cursor = await db.execute("DELETE FROM audits WHERE id = ?", (audit_id,))
            await db.commit()
            return cursor.rowcount > 0
