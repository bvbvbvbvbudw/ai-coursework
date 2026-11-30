"""CrawlerAgent: fetches homepage, site discovery files, internal pages, and parses DOM."""

from __future__ import annotations

from collections import Counter
from typing import Any
from urllib.parse import urlparse

from app.agents.core.base import BaseAgent
from app.agents.core.blackboard import Blackboard, RawPageData
from app.models.schemas import CrawledPageSummary


class CrawlerAgent(BaseAgent):
    name = "CrawlerAgent"
    role = "Агент-краулер"
    goal = "Зібрати HTML-сторінки сайту, robots.txt, sitemap.xml, llms.txt та сформувати DOM-зріз."
    allowed_tools = (
        "normalize_and_validate_url",
        "fetch_page",
        "fetch_site_files",
        "crawl_internal_pages",
        "parse_html_document",
    )

    async def perceive(self, blackboard: Blackboard) -> dict[str, Any]:
        return {
            "summary": f"Підготовка до краулінгу '{blackboard.raw_input_domain}' (ліміт: {blackboard.max_pages} стор.)",
            "raw_input": blackboard.raw_input_domain,
            "max_pages": blackboard.max_pages,
        }

    async def plan(self, blackboard: Blackboard, perception: dict[str, Any]) -> str:
        return (
            "1) Валідувати та нормалізувати URL; "
            "2) Завантажити головну сторінку та службові файли (robots.txt, sitemap.xml, llms.txt); "
            "3) Виконати мультисторінковий краулінг внутрішніх посилань; "
            "4) Провести DOM-парсинг кожної сторінки і виявити дублікати / биті посилання."
        )

    async def execute(self, blackboard: Blackboard, perception: dict[str, Any]) -> dict[str, Any]:
        norm = await self.use_tool(
            "normalize_and_validate_url",
            blackboard,
            summary_kwargs={"raw_domain": blackboard.raw_input_domain},
            raw_domain=blackboard.raw_input_domain,
        )
        blackboard.target_url = norm["normalized_url"]
        blackboard.domain = norm["domain"]
        origin = norm["origin"]

        homepage: RawPageData = await self.use_tool(
            "fetch_page",
            blackboard,
            summary_kwargs={"url": blackboard.target_url},
            url=blackboard.target_url,
        )
        if homepage.status_code == 0 or not homepage.html:
            err_detail = homepage.error or f"HTTP {homepage.status_code}"
            raise RuntimeError(
                f"Не вдалося завантажити цільовий сайт {blackboard.target_url}: {err_detail}"
            )

        # Update origin/domain in case of redirect (e.g., http->https or apex->www)
        final_parsed = urlparse(homepage.final_url)
        final_origin = f"{final_parsed.scheme}://{final_parsed.netloc}"
        blackboard.target_url = homepage.final_url
        blackboard.domain = (final_parsed.hostname or blackboard.domain).lower().removeprefix("www.")

        site_files = await self.use_tool(
            "fetch_site_files",
            blackboard,
            summary_kwargs={"origin": final_origin or origin},
            origin=final_origin or origin,
        )
        blackboard.site_files = site_files

        internal_pages: list[RawPageData] = []
        if blackboard.max_pages > 1:
            internal_pages = await self.use_tool(
                "crawl_internal_pages",
                blackboard,
                summary_kwargs={"max_pages": blackboard.max_pages},
                homepage=homepage,
                site_files=site_files,
                root_domain=blackboard.domain,
                max_pages=blackboard.max_pages,
            )

        all_pages = [homepage] + internal_pages
        for page in all_pages:
            if page.html:
                page.parsed = await self.use_tool(
                    "parse_html_document",
                    blackboard,
                    summary_kwargs={"page_url": page.final_url},
                    html=page.html,
                    page_url=page.final_url,
                    root_domain=blackboard.domain,
                )
            else:
                page.parsed = {}

        blackboard.raw_pages = all_pages

        # Build summaries and cross-page checks
        title_counter: Counter[str] = Counter()
        desc_counter: Counter[str] = Counter()
        broken_links: list[str] = []
        page_summaries: list[CrawledPageSummary] = []

        for page in all_pages:
            parsed = page.parsed
            t = parsed.get("title")
            d = parsed.get("meta_description")
            if t:
                title_counter[t] += 1
            if d:
                desc_counter[d] += 1

            issues: list[str] = []
            if page.status_code >= 400 or page.status_code == 0:
                issues.append(f"Помилка HTTP {page.status_code}")
                broken_links.append(f"{page.final_url} (HTTP {page.status_code})")
            else:
                if not t:
                    issues.append("Відсутній <title>")
                if not d:
                    issues.append("Відсутній meta description")
                h1s = [h["text"] for h in parsed.get("headings", []) if h["level"] == 1]
                if not h1s:
                    issues.append("Відсутній <h1>")
                elif len(h1s) > 1:
                    issues.append(f"Кілька <h1> ({len(h1s)})")
                if parsed.get("word_count", 0) < 150:
                    issues.append("Мало тексту (< 150 слів)")

            h1_first = next(
                (h["text"] for h in parsed.get("headings", []) if h["level"] == 1),
                None,
            )
            page_summaries.append(
                CrawledPageSummary(
                    url=page.final_url,
                    status_code=page.status_code,
                    load_time_ms=page.total_load_ms,
                    size_kb=round(page.size_bytes / 1024.0, 1),
                    title=t,
                    meta_description=d,
                    h1=h1_first,
                    word_count=parsed.get("word_count", 0),
                    issues_count=len(issues),
                    issues=issues,
                )
            )

        duplicate_titles = [t for t, c in title_counter.items() if c > 1]
        duplicate_descriptions = [d for d, c in desc_counter.items() if c > 1]

        return {
            "pages_crawled": len(all_pages),
            "page_summaries": page_summaries,
            "duplicate_titles": duplicate_titles,
            "duplicate_descriptions": duplicate_descriptions,
            "broken_internal_links": broken_links,
        }

    async def reflect(self, blackboard: Blackboard, result: Any) -> str:
        count = result.get("pages_crawled", 0)
        broken = len(result.get("broken_internal_links", []))
        return (
            f"Краулінг завершено: зібрано {count} стор., "
            f"robots.txt={'так' if blackboard.site_files.robots_txt_present else 'ні'}, "
            f"sitemap.xml={'так' if blackboard.site_files.sitemap_xml_present else 'ні'}, "
            f"битих внутрішніх сторінок={broken}."
        )
