"""GEOAgent: evaluates Generative Engine Optimization (AI search readiness) and Geo-Localization."""

from __future__ import annotations

import re
from typing import Any
from urllib.parse import urlparse

from app.agents.core.base import BaseAgent
from app.agents.core.blackboard import Blackboard
from app.agents.tools_impl import is_bot_allowed_in_robots
from app.models.schemas import (
    BotAccessRule,
    EEATSignals,
    GEOAnalysis,
    GeoLocalizationSignals,
    StructuredDataSummary,
)

AI_BOTS = [
    ("GPTBot", "OpenAI (навчання та індексація)"),
    ("OAI-SearchBot", "OpenAI ChatGPT Search"),
    ("ClaudeBot", "Anthropic Claude"),
    ("PerplexityBot", "Perplexity AI"),
    ("Google-Extended", "Google Gemini / AI Overviews"),
    ("CCBot", "Common Crawl (відкритий корпус)"),
]

RECOMMENDED_SCHEMAS = {"Organization", "WebSite", "BreadcrumbList", "FAQPage"}


class GEOAgent(BaseAgent):
    name = "GEOAgent"
    role = "GEO-агент (AI Search & Локалізація)"
    goal = "Оцінити готовність сайту до генеративних пошукових систем (ChatGPT, Perplexity, AI Overviews) та гео-таргетингу."
    allowed_tools = ()

    async def perceive(self, blackboard: Blackboard) -> dict[str, Any]:
        return {
            "summary": f"Оцінка GEO-готовності для '{blackboard.domain}'",
            "llms_txt_present": blackboard.site_files.llms_txt_present,
            "robots_present": blackboard.site_files.robots_txt_present,
        }

    async def plan(self, blackboard: Blackboard, perception: dict[str, Any]) -> str:
        return (
            "1) Перевірити наявність і зміст /llms.txt; "
            "2) Проаналізувати матрицю доступу AI-краулерів у robots.txt; "
            "3) Оцінити структуровані дані JSON-LD / Microdata; "
            "4) Виміряти сигнали E-E-A-T, цитованості для LLM та гео-локалізації (lang/hreflang)."
        )

    async def execute(self, blackboard: Blackboard, perception: dict[str, Any]) -> GEOAnalysis:
        sf = blackboard.site_files
        home_p = blackboard.raw_pages[0].parsed

        # 1. AI Bot Access Matrix (22 pts)
        ai_bots: list[BotAccessRule] = []
        allowed_count = 0
        for bot_name, owner in AI_BOTS:
            allowed, source = is_bot_allowed_in_robots(sf.robots_rules, bot_name, "/")
            if allowed:
                allowed_count += 1
            ai_bots.append(
                BotAccessRule(
                    bot_name=bot_name,
                    owner=owner,
                    allowed=allowed,
                    rule_source=source,
                    note="Доступ відкрито" if allowed else "Заблоковано в robots.txt",
                )
            )
        bot_score = (allowed_count / len(AI_BOTS)) * 22.0

        # 2. llms.txt (14 pts)
        llms_score = 0.0
        if sf.llms_txt_present:
            llms_score = 14.0 if len(sf.llms_txt_content.strip()) >= 80 else 9.0

        # 3. Structured Data (24 pts)
        schema_types: list[str] = []
        json_ld_count = 0
        has_microdata = False
        for pg in blackboard.raw_pages:
            p = pg.parsed
            blocks = p.get("json_ld", [])
            json_ld_count += len(blocks)
            if p.get("has_microdata"):
                has_microdata = True
            for ld in blocks:
                for node in ([ld] + (ld.get("@graph", []) if isinstance(ld.get("@graph"), list) else [])):
                    if not isinstance(node, dict):
                        continue
                    t = node.get("@type")
                    if isinstance(t, list):
                        for item in t:
                            if str(item) not in schema_types:
                                schema_types.append(str(item))
                    elif isinstance(t, str) and t not in schema_types:
                        schema_types.append(t)

        rich_schema_score = 0
        if json_ld_count > 0:
            rich_schema_score += 45
            rich_schema_score += min(45, len(schema_types) * 15)
        elif has_microdata:
            rich_schema_score += 30
        if any(s in {"FAQPage", "Article", "Product", "Organization", "LocalBusiness"} for s in schema_types):
            rich_schema_score += 10
        rich_schema_score = min(100, rich_schema_score)
        schema_pts = (rich_schema_score / 100.0) * 24.0
        missing_schemas = [s for s in sorted(RECOMMENDED_SCHEMAS) if s not in schema_types]

        # 4. E-E-A-T & AI Citability (25 pts)
        all_links = []
        combined_text = ""
        has_author = False
        has_date = False
        lists_count = 0
        tables_count = 0
        faq_headings = 0
        ext_citations = 0

        for pg in blackboard.raw_pages:
            p = pg.parsed
            if p.get("has_author_meta"):
                has_author = True
            if p.get("has_date_meta"):
                has_date = True
            lists_count += p.get("structured_lists_count", 0)
            tables_count += p.get("tables_count", 0)
            ext_citations += len(p.get("external_links", []))
            for h in p.get("headings", []):
                ht = h["text"].lower()
                if "?" in ht or any(
                    q in ht for q in ("що таке", "як ", "чому ", "faq", "питання", "what is", "how to")
                ):
                    faq_headings += 1
            all_links.extend(p.get("internal_links", []))
            combined_text += " " + p.get("visible_text", "")[:4000]

        low_txt = combined_text.lower()
        all_hrefs = " ".join(lk.get("url", "").lower() for lk in all_links)
        has_about = any(k in all_hrefs for k in ("/about", "/pro-nas", "/company", "/team")) or (
            "про нас" in low_txt or "about us" in low_txt
        )
        has_contact = any(k in all_hrefs for k in ("/contact", "/kontakty")) or bool(
            re.search(r"[\w.+-]+@[\w-]+\.[\w.-]+", combined_text)
        )
        has_privacy = any(k in all_hrefs for k in ("privacy", "terms", "policy")) or (
            "політика конфіденційності" in low_txt or "privacy policy" in low_txt
        )

        citability = 0
        if lists_count > 0:
            citability += 20
        if tables_count > 0:
            citability += 15
        if faq_headings > 0:
            citability += 20
        if has_author or has_date:
            citability += 15
        if has_about and has_contact:
            citability += 15
        if ext_citations > 0:
            citability += 15
        citability = min(100, citability)
        eeat_pts = (citability / 100.0) * 25.0

        # 5. Geo-localization (15 pts)
        html_lang = home_p.get("html_lang")
        hreflang_tags = home_p.get("hreflang_tags", [])
        og_locale = home_p.get("og_tags", {}).get("og:locale")
        tld = "." + urlparse(blackboard.target_url).hostname.split(".")[-1] if urlparse(blackboard.target_url).hostname else ""
        tld_hint = tld if len(tld) == 3 and tld != ".io" else None
        has_local_schema = "LocalBusiness" in schema_types
        has_addr_phone = bool(re.search(r"(\+?\d[\d\s\-()]{8,}\d)", combined_text))

        loc_pts = 0.0
        if html_lang:
            loc_pts += 6.0
        if hreflang_tags:
            loc_pts += 4.0
        if og_locale:
            loc_pts += 2.0
        if has_local_schema or has_addr_phone:
            loc_pts += 3.0

        geo_notes: list[str] = []
        if not sf.llms_txt_present:
            geo_notes.append("Відсутній файл /llms.txt — стандартний орієнтир для LLM-пошуковиків.")
        if allowed_count < len(AI_BOTS):
            blocked = [b.bot_name for b in ai_bots if not b.allowed]
            geo_notes.append(f"У robots.txt заблоковано AI-ботів: {', '.join(blocked)}.")
        if json_ld_count == 0:
            geo_notes.append("Відсутня розмітка Schema.org (JSON-LD), що знижує шанси на цитування в AI Overviews.")
        if not hreflang_tags:
            geo_notes.append("Не знайдено тегів hreflang для мультирегіонального/багатомовного таргетингу.")

        total_score = max(0, min(100, round(bot_score + llms_score + schema_pts + eeat_pts + loc_pts)))

        return GEOAnalysis(
            score=total_score,
            llms_txt_present=sf.llms_txt_present,
            llms_txt_url=sf.llms_txt_url,
            llms_txt_preview=sf.llms_txt_content[:500] if sf.llms_txt_present else None,
            ai_bots=ai_bots,
            structured_data=StructuredDataSummary(
                json_ld_count=json_ld_count,
                schema_types=schema_types,
                has_microdata=has_microdata,
                rich_schema_score=rich_schema_score,
                missing_recommended_schemas=missing_schemas,
            ),
            eeat=EEATSignals(
                has_author_info=has_author,
                has_publish_dates=has_date,
                has_about_page_link=has_about,
                has_contact_info=has_contact,
                has_privacy_or_terms=has_privacy,
                faq_headings_count=faq_headings,
                structured_lists_count=lists_count,
                tables_count=tables_count,
                outbound_citations_count=ext_citations,
                citability_score=citability,
            ),
            localization=GeoLocalizationSignals(
                html_lang=html_lang,
                hreflang_tags=hreflang_tags[:12],
                og_locale=og_locale,
                tld_country_hint=tld_hint,
                has_local_business_schema=has_local_schema,
                has_address_or_phone=has_addr_phone,
            ),
            geo_notes=geo_notes,
        )

    async def reflect(self, blackboard: Blackboard, result: GEOAnalysis) -> str:
        allowed = sum(1 for b in result.ai_bots if b.allowed)
        return (
            f"GEO-оцінка: {result.score}/100. "
            f"llms.txt={'так' if result.llms_txt_present else 'ні'}, "
            f"AI-ботів дозволено {allowed}/{len(result.ai_bots)}, "
            f"JSON-LD блоків={result.structured_data.json_ld_count}."
        )
