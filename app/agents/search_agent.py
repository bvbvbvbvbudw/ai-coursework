"""SearchPresenceAgent: evaluates search engine indexability and verifiable presence across search systems."""

from __future__ import annotations

from typing import Any
from urllib.parse import quote_plus

from app.agents.core.base import BaseAgent
from app.agents.core.blackboard import Blackboard
from app.agents.tools_impl import is_bot_allowed_in_robots
from app.models.schemas import SearchEnginePresenceItem, SearchPresenceAnalysis


class SearchPresenceAgent(BaseAgent):
    name = "SearchPresenceAgent"
    role = "Агент пошукової присутності"
    goal = "Визначити, у яких пошукових системах сайт відкритий до індексації та присутній за публічними доказами."
    allowed_tools = ("check_external_presence",)

    async def perceive(self, blackboard: Blackboard) -> dict[str, Any]:
        home = blackboard.raw_pages[0]
        return {
            "summary": f"Перевірка індексації та присутності домену '{blackboard.domain}' у пошукових системах",
            "domain": blackboard.domain,
            "robots_meta": home.parsed.get("robots_meta"),
            "x_robots_tag": home.headers.get("x-robots-tag"),
        }

    async def plan(self, blackboard: Blackboard, perception: dict[str, Any]) -> str:
        return (
            "1) Виконати безпечні запити до публічних API (Cloudflare DoH DNS TXT, Wayback Machine CDX, Common Crawl); "
            "2) Перевірити дозволи для ботів Googlebot, Bingbot, DuckDuckBot, Slurp (Yahoo), Brave та глобальний noindex; "
            "3) Сформувати доказовий звіт присутності по кожній пошуковій системі та посилання site:domain."
        )

    async def execute(
        self, blackboard: Blackboard, perception: dict[str, Any]
    ) -> SearchPresenceAnalysis:
        home = blackboard.raw_pages[0]
        sf = blackboard.site_files
        domain = blackboard.domain
        q_domain = quote_plus(f"site:{domain}")

        ext = await self.use_tool(
            "check_external_presence",
            blackboard,
            summary_kwargs={"domain": domain},
            domain=domain,
        )
        blackboard.external_presence = ext

        robots_meta = (home.parsed.get("robots_meta") or "").lower()
        x_robots = (home.headers.get("x-robots-tag") or "").lower()
        global_noindex = "noindex" in robots_meta or "noindex" in x_robots

        dns_verifs: list[str] = ext.get("dns_verifications", [])
        meta_verifs: list[str] = home.parsed.get("meta_verifications", [])
        all_verifs_low = " ".join(dns_verifs + meta_verifs).lower()

        wayback_cnt: int = ext.get("wayback_snapshots", 0)
        wayback_last: str | None = ext.get("wayback_last_seen")
        cc_found: bool = bool(ext.get("common_crawl_found"))
        cc_index: str | None = ext.get("common_crawl_index")

        def _evaluate_search_engine(
            engine_name: str,
            bot_name: str,
            live_url: str,
            verif_token_hint: str,
        ) -> SearchEnginePresenceItem:
            allowed, rule_src = is_bot_allowed_in_robots(sf.robots_rules, bot_name, "/")
            evidence: list[str] = []

            if global_noindex:
                evidence.append("Виявлено директиву noindex у meta robots або X-Robots-Tag.")
            if not allowed:
                evidence.append(f"Краулер {bot_name} заблоковано ({rule_src}).")
            else:
                evidence.append(f"Краулер {bot_name} дозволено ({rule_src}).")

            if sf.sitemap_xml_present:
                evidence.append(f"Sitemap.xml доступний ({len(sf.sitemap_urls)} URL).")

            has_verif = bool(verif_token_hint and verif_token_hint in all_verifs_low)
            if has_verif:
                evidence.append(f"Знайдено токен верифікації власника ({verif_token_hint}).")
            if cc_found:
                evidence.append(f"Домен зафіксовано у відкритому веб-корпусі Common Crawl ({cc_index}).")
            if wayback_cnt > 0:
                evidence.append(f"Зафіксовано архівні знімки Wayback Machine ({wayback_cnt}, ост. {wayback_last}).")

            if global_noindex or not allowed:
                status = "blocked"
                label = "Заблоковано від індексації"
            elif has_verif:
                status = "confirmed"
                label = "Підтверджено (верифікація + доступ)"
            elif cc_found or wayback_cnt > 0 or sf.sitemap_xml_present:
                status = "indexable"
                label = "Доступний та готовий до індексації"
            else:
                status = "unverified"
                label = "Відкритий, без зовнішніх сигналів"

            return SearchEnginePresenceItem(
                engine=engine_name,
                engine_type="search_engine",
                status=status,
                status_label_uk=label,
                bot_name=bot_name,
                bot_allowed=allowed and not global_noindex,
                evidence=evidence,
                live_search_url=live_url,
            )

        engines = [
            _evaluate_search_engine(
                "Google",
                "Googlebot",
                f"https://www.google.com/search?q={q_domain}",
                "google-site-verification",
            ),
            _evaluate_search_engine(
                "Bing",
                "Bingbot",
                f"https://www.bing.com/search?q={q_domain}",
                "msvalidate.01",
            ),
            _evaluate_search_engine(
                "DuckDuckGo",
                "DuckDuckBot",
                f"https://duckduckgo.com/?q={q_domain}",
                "",
            ),
            _evaluate_search_engine(
                "Yahoo",
                "Slurp",
                f"https://search.yahoo.com/search?p={q_domain}",
                "",
            ),
            _evaluate_search_engine(
                "Brave Search",
                "BraveBot",
                f"https://search.brave.com/search?q={q_domain}",
                "",
            ),
        ]

        # Open web corpora (direct API verification)
        cc_allowed, cc_src = is_bot_allowed_in_robots(sf.robots_rules, "CCBot", "/")
        engines.append(
            SearchEnginePresenceItem(
                engine="Common Crawl (база AI і пошуку)",
                engine_type="web_corpus",
                status="confirmed" if cc_found else ("blocked" if not cc_allowed else "unverified"),
                status_label_uk=(
                    f"Підтверджено в індексі ({cc_index})"
                    if cc_found
                    else ("Заблоковано для CCBot" if not cc_allowed else "Не знайдено в останньому зрізі")
                ),
                bot_name="CCBot",
                bot_allowed=cc_allowed,
                evidence=[
                    f"Правило robots.txt: {cc_src}",
                    "Прямий запит до Common Crawl CDX API виконано.",
                ],
                live_search_url=f"https://index.commoncrawl.org/",
            )
        )
        engines.append(
            SearchEnginePresenceItem(
                engine="Internet Archive (Wayback Machine)",
                engine_type="web_corpus",
                status="confirmed" if wayback_cnt > 0 else "unverified",
                status_label_uk=(
                    f"Знайдено {wayback_cnt} знімків (ост. {wayback_last})"
                    if wayback_cnt > 0
                    else "Архівних знімків не знайдено"
                ),
                bot_name="ia_archiver",
                bot_allowed=True,
                evidence=["Прямий запит до Wayback CDX API виконано."],
                live_search_url=f"https://web.archive.org/web/*/{domain}",
            )
        )

        # Score calculation (0-100)
        score = 0.0
        if not global_noindex:
            score += 25.0
        open_engines = sum(1 for e in engines[:5] if e.bot_allowed)
        score += (open_engines / 5.0) * 25.0
        if sf.sitemap_xml_present:
            score += 15.0
        if dns_verifs or meta_verifs:
            score += 15.0
        if cc_found:
            score += 10.0
        if wayback_cnt > 0:
            score += 10.0

        notes: list[str] = [
            "Примітка: пошукові системи захищають сторінки видачі (SERP) від автоматизованого скрапінгу капчами, тому агент оцінює індексацію за роботами, верифікаціями (DNS TXT / Meta), Sitemap, Common Crawl та Wayback Machine і надає прямі посилання site:domain для перевірки в браузері."
        ]
        if ext.get("errors"):
            notes.append(
                f"Деякі зовнішні API відповіли з таймаутом або обмеженням: {'; '.join(ext['errors'][:2])}."
            )

        return SearchPresenceAnalysis(
            score=max(0, min(100, round(score))),
            global_noindex=global_noindex,
            dns_verifications=dns_verifs,
            meta_verifications=meta_verifs,
            wayback_snapshots=wayback_cnt,
            wayback_last_seen=wayback_last,
            common_crawl_found=cc_found,
            common_crawl_index=cc_index,
            engines=engines,
            notes=notes,
        )

    async def reflect(self, blackboard: Blackboard, result: SearchPresenceAnalysis) -> str:
        open_cnt = sum(1 for e in result.engines[:5] if e.bot_allowed)
        return (
            f"Оцінка пошукової присутності: {result.score}/100. "
            f"Відкрито пошуковиків: {open_cnt}/5, "
            f"Common Crawl={'так' if result.common_crawl_found else 'ні'}, "
            f"Wayback знімків={result.wayback_snapshots}."
        )
