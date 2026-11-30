"""AuthorityAgent: evaluates Domain Rating (DR), Referring Domains, domain age, and off-page trust."""

from __future__ import annotations

import math
from collections import Counter
from typing import Any
from urllib.parse import urlparse

from app.agents.core.base import BaseAgent
from app.agents.core.blackboard import Blackboard
from app.models.schemas import (
    DomainAuthorityAnalysis,
    OutboundDomainItem,
    ReferringDomainItem,
    ReferringSampleLink,
)


def _dr_tier_label(dr: int) -> str:
    if dr >= 80:
        return "Лідер ринку (80+)"
    if dr >= 60:
        return "Високий авторитет (60–79)"
    if dr >= 35:
        return "Середній авторитет (35–59)"
    if dr >= 15:
        return "Зростаючий домен (15–34)"
    return "Новий / низький профіль (0–14)"


class AuthorityAgent(BaseAgent):
    name = "AuthorityAgent"
    role = "Агент авторитетності домену (DR)"
    goal = "Оцінити Domain Rating (0–100), визначити підтверджені Referring Domains, вік домену та вихідні посилання."
    allowed_tools = ("analyze_domain_authority",)

    async def perceive(self, blackboard: Blackboard) -> dict[str, Any]:
        return {
            "summary": f"Оцінка Domain Rating (DR) і Referring Domains для '{blackboard.domain}'",
            "domain": blackboard.domain,
            "https": blackboard.target_url.startswith("https://"),
        }

    async def plan(self, blackboard: Blackboard, perception: dict[str, Any]) -> str:
        return (
            "1) Запитати ICANN RDAP (вік домену, реєстратор, DNSSEC), Tranco Global Rank, Wikipedia EN/UK та Hacker News; "
            "2) Сформувати список підтверджених доменів-донорів (Referring Domains) із прикладами сторінок; "
            "3) Зібрати топ вихідних доменів із просканованих сторінок; "
            "4) Розрахувати інтегральний Domain Rating (0–100)."
        )

    async def execute(
        self, blackboard: Blackboard, perception: dict[str, Any]
    ) -> DomainAuthorityAnalysis:
        domain = blackboard.domain
        auth = await self.use_tool(
            "analyze_domain_authority",
            blackboard,
            summary_kwargs={"domain": domain},
            domain=domain,
        )
        ext = blackboard.external_presence or {}

        referring: list[ReferringDomainItem] = []

        wiki_en_cnt = int(auth.get("wikipedia_en_links") or 0)
        if wiki_en_cnt > 0:
            referring.append(
                ReferringDomainItem(
                    source_domain="en.wikipedia.org",
                    authority_tier="high",
                    backlinks_found=wiki_en_cnt,
                    link_type="Енциклопедія / Editorial",
                    sample_pages=[ReferringSampleLink(**s) for s in auth.get("wikipedia_en_samples", [])],
                )
            )

        wiki_uk_cnt = int(auth.get("wikipedia_uk_links") or 0)
        if wiki_uk_cnt > 0:
            referring.append(
                ReferringDomainItem(
                    source_domain="uk.wikipedia.org",
                    authority_tier="high",
                    backlinks_found=wiki_uk_cnt,
                    link_type="Енциклопедія / Editorial (UA)",
                    sample_pages=[ReferringSampleLink(**s) for s in auth.get("wikipedia_uk_samples", [])],
                )
            )

        hn_cnt = int(auth.get("hackernews_mentions") or 0)
        if hn_cnt > 0:
            referring.append(
                ReferringDomainItem(
                    source_domain="news.ycombinator.com",
                    authority_tier="community",
                    backlinks_found=hn_cnt,
                    link_type="ІТ-спільнота (Hacker News)",
                    sample_pages=[ReferringSampleLink(**s) for s in auth.get("hackernews_samples", [])],
                )
            )

        wb_cnt = int(ext.get("wayback_snapshots") or 0)
        wb_year = auth.get("wayback_first_year")
        if wb_cnt > 0 or wb_year:
            referring.append(
                ReferringDomainItem(
                    source_domain="web.archive.org",
                    authority_tier="high",
                    backlinks_found=max(1, wb_cnt),
                    link_type="Веб-архів (Wayback Machine)",
                    sample_pages=[
                        ReferringSampleLink(
                            title=f"Архівні знімки {domain}" + (f" (з {wb_year} р.)" if wb_year else ""),
                            url=f"https://web.archive.org/web/*/{domain}",
                        )
                    ],
                )
            )

        if ext.get("common_crawl_found"):
            referring.append(
                ReferringDomainItem(
                    source_domain="commoncrawl.org",
                    authority_tier="medium",
                    backlinks_found=1,
                    link_type="Відкритий веб-корпус",
                    sample_pages=[
                        ReferringSampleLink(
                            title=f"Індекс {ext.get('common_crawl_index') or 'Common Crawl'}",
                            url="https://index.commoncrawl.org/",
                        )
                    ],
                )
            )

        # Outbound domains from crawled pages
        out_counter: Counter[str] = Counter()
        for pg in blackboard.raw_pages:
            for lk in pg.parsed.get("external_links", []):
                host = (urlparse(lk.get("url", "")).hostname or "").lower().removeprefix("www.")
                if host and host != domain:
                    out_counter[host] += 1

        top_outbound = [
            OutboundDomainItem(domain=d, links_count=c)
            for d, c in out_counter.most_common(10)
        ]

        # Compute transparent Domain Rating (0-100)
        tranco_rank = auth.get("tranco_rank")
        open_pr = auth.get("open_pagerank")
        age_years = auth.get("domain_age_years")
        dnssec = bool(auth.get("dnssec_enabled"))
        https_ok = blackboard.target_url.startswith("https://")

        tranco_pts = 0.0
        if isinstance(tranco_rank, int) and 1 <= tranco_rank <= 1_000_000:
            tranco_pts = max(0.0, 42.0 - 7.0 * math.log10(tranco_rank))

        wiki_total = wiki_en_cnt + wiki_uk_cnt
        wiki_pts = min(24.0, wiki_total * 2.5) if wiki_total > 0 else 0.0
        hn_pts = min(16.0, math.log10(hn_cnt + 1) * 5.0) if hn_cnt > 0 else 0.0
        age_pts = min(12.0, float(age_years)) if age_years is not None else 0.0
        trust_pts = (3.0 if https_ok else 0.0) + (3.0 if dnssec else 0.0)

        heuristic_dr = min(100.0, tranco_pts + wiki_pts + hn_pts + age_pts + trust_pts)
        if open_pr is not None:
            dr = round(min(100.0, max(0.0, (open_pr * 10.0) * 0.7 + heuristic_dr * 0.3)))
        else:
            dr = round(min(100.0, max(0.0, heuristic_dr)))

        est_mentions = sum(r.backlinks_found for r in referring)
        note = (
            "Domain Rating (0–100) розраховується прозоро за відкритими авторитетними сигналами: "
            "глобальний рейтинг Tranco, цитування у статтях Wikipedia EN/UK, згадки в Hacker News, "
            "вік домену за ICANN RDAP / Wayback Machine, DNSSEC та HTTPS"
            + (" + Open PageRank API." if open_pr is not None else " (без платного Ahrefs/Moz API).")
        )

        return DomainAuthorityAnalysis(
            domain_rating=dr,
            dr_label_uk=_dr_tier_label(dr),
            referring_domains_count=len(referring),
            estimated_backlink_mentions=est_mentions,
            tranco_rank=tranco_rank,
            open_pagerank=open_pr,
            domain_age_years=age_years,
            registered_date=auth.get("registered_date"),
            registrar=auth.get("registrar"),
            dnssec_enabled=dnssec,
            wikipedia_en_links=wiki_en_cnt,
            wikipedia_uk_links=wiki_uk_cnt,
            hackernews_mentions=hn_cnt,
            referring_domains=referring,
            top_outbound_domains=top_outbound,
            methodology_note=note,
        )

    async def reflect(self, blackboard: Blackboard, result: DomainAuthorityAnalysis) -> str:
        return (
            f"Domain Rating={result.domain_rating}/100 ({result.dr_label_uk}), "
            f"Referring Domains={result.referring_domains_count}, "
            f"Tranco={result.tranco_rank or 'н/д'}, вік={result.domain_age_years or 'н/д'} р."
        )
