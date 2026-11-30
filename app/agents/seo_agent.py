"""SEOAgent: evaluates Technical & On-Page SEO, meta tags, headings, naming, images, and security."""

from __future__ import annotations

import re
from typing import Any
from urllib.parse import urlparse

from app.agents.core.base import BaseAgent
from app.agents.core.blackboard import Blackboard
from app.models.schemas import (
    HeadingAudit,
    HeadingNode,
    ImageAudit,
    MetaTagCheck,
    SecurityHeaderCheck,
    SEOAnalysis,
)

GENERIC_TITLES = {
    "home",
    "homepage",
    "welcome",
    "index",
    "untitled",
    "untitled document",
    "document",
    "page",
    "головна",
    "головна сторінка",
    "документ",
    "без назви",
    "сайт",
}

GENERIC_ANCHORS = {
    "click here",
    "here",
    "read more",
    "more",
    "learn more",
    "link",
    "details",
    "тут",
    "натисніть тут",
    "детальніше",
    "докладніше",
    "читати далі",
    "посилання",
    "далі",
}

EXPECTED_SEMANTIC_TAGS = ("header", "nav", "main", "footer")


class SEOAgent(BaseAgent):
    name = "SEOAgent"
    role = "SEO-агент"
    goal = "Оцінити мета-теги, структуру заголовків, правильність назв, зображення, посилання і безпеку."
    allowed_tools = ()

    async def perceive(self, blackboard: Blackboard) -> dict[str, Any]:
        crawler_res = blackboard.agent_results.get("CrawlerAgent", {})
        return {
            "summary": f"Аналіз технічного та On-Page SEO на основі {len(blackboard.raw_pages)} стор.",
            "pages_count": len(blackboard.raw_pages),
            "has_sitemap": blackboard.site_files.sitemap_xml_present,
            "duplicate_titles_count": len(crawler_res.get("duplicate_titles", [])),
        }

    async def plan(self, blackboard: Blackboard, perception: dict[str, Any]) -> str:
        return (
            "1) Перевірити title, meta description, canonical, robots, lang, favicon; "
            "2) Проаналізувати дерево заголовків H1–H6 та якість назв/анкорів; "
            "3) Оцінити Open Graph, Twitter Card, покриття alt у зображень, семантичні теги та security headers; "
            "4) Розрахувати інтегральну оцінку SEO (0–100)."
        )

    async def execute(self, blackboard: Blackboard, perception: dict[str, Any]) -> SEOAnalysis:
        home = blackboard.raw_pages[0]
        p = home.parsed
        crawler_res = blackboard.agent_results.get("CrawlerAgent", {})

        title = p.get("title")
        title_len = len(title) if title else 0
        desc = p.get("meta_description")
        desc_len = len(desc) if desc else 0
        canonical = p.get("canonical")
        robots_meta = p.get("robots_meta")
        html_lang = p.get("html_lang")
        favicon_present = bool(p.get("favicon_present"))
        https_enabled = home.final_url.startswith("https://")

        meta_checks: list[MetaTagCheck] = []
        score = 0.0

        # 1. Title (18 pts)
        if not title:
            meta_checks.append(
                MetaTagCheck(
                    name="Title (<title>)",
                    value=None,
                    status="error",
                    length=0,
                    recommended="30–60 символів",
                    note="Тег <title> відсутній.",
                )
            )
        elif 30 <= title_len <= 60:
            score += 18
            meta_checks.append(
                MetaTagCheck(
                    name="Title (<title>)",
                    value=title,
                    status="ok",
                    length=title_len,
                    recommended="30–60 символів",
                    note="Оптимальна довжина заголовка.",
                )
            )
        elif 10 <= title_len <= 75:
            score += 12
            meta_checks.append(
                MetaTagCheck(
                    name="Title (<title>)",
                    value=title,
                    status="warning",
                    length=title_len,
                    recommended="30–60 символів",
                    note="Заголовок варто наблизити до 30–60 символів для кращого сніпету.",
                )
            )
        else:
            score += 6
            meta_checks.append(
                MetaTagCheck(
                    name="Title (<title>)",
                    value=title,
                    status="warning",
                    length=title_len,
                    recommended="30–60 символів",
                    note="Заголовок надто короткий або перевищує ліміт сніпету Google.",
                )
            )

        # 2. Meta description (14 pts)
        if not desc:
            meta_checks.append(
                MetaTagCheck(
                    name="Meta Description",
                    value=None,
                    status="error",
                    length=0,
                    recommended="120–160 символів",
                    note="Мета-опис відсутній — пошукові системи формуватимуть сніпет випадково.",
                )
            )
        elif 110 <= desc_len <= 165:
            score += 14
            meta_checks.append(
                MetaTagCheck(
                    name="Meta Description",
                    value=desc,
                    status="ok",
                    length=desc_len,
                    recommended="120–160 символів",
                    note="Оптимальна довжина мета-опису.",
                )
            )
        else:
            score += 8
            meta_checks.append(
                MetaTagCheck(
                    name="Meta Description",
                    value=desc,
                    status="warning",
                    length=desc_len,
                    recommended="120–160 символів",
                    note="Рекомендується довжина 120–160 символів.",
                )
            )

        # 3. Canonical (8 pts)
        if canonical:
            score += 8
            meta_checks.append(
                MetaTagCheck(
                    name="Canonical (<link rel='canonical'>)",
                    value=canonical,
                    status="ok",
                    length=len(canonical),
                    recommended="Абсолютний URL поточної сторінки",
                    note="Канонічний URL налаштовано.",
                )
            )
        else:
            meta_checks.append(
                MetaTagCheck(
                    name="Canonical (<link rel='canonical'>)",
                    value=None,
                    status="warning",
                    length=0,
                    recommended="Вказати canonical URL",
                    note="Відсутній canonical — можливі дублікати сторінок з параметрами.",
                )
            )

        # 4. Robots & lang & favicon & HTTPS (12 pts)
        noindex = bool(robots_meta and "noindex" in robots_meta.lower())
        meta_checks.append(
            MetaTagCheck(
                name="Meta Robots",
                value=robots_meta or "index, follow (за замовчуванням)",
                status="error" if noindex else "ok",
                length=len(robots_meta or ""),
                recommended="index, follow",
                note="Сторінка закрита від індексації (noindex)!" if noindex else "Індексація дозволена.",
            )
        )
        if not noindex:
            score += 4
        if html_lang:
            score += 3
        meta_checks.append(
            MetaTagCheck(
                name="HTML lang",
                value=html_lang,
                status="ok" if html_lang else "warning",
                length=len(html_lang or ""),
                recommended="uk або en",
                note="Мову документа вказано." if html_lang else "Атрибут lang на <html> відсутній.",
            )
        )
        if favicon_present:
            score += 2
        if https_enabled:
            score += 3

        # 5. Headings structure & naming correctness (15 pts)
        raw_headings = p.get("headings", [])
        h1_texts = [h["text"] for h in raw_headings if h["level"] == 1]
        counts_by_level = {
            f"h{lvl}": sum(1 for h in raw_headings if h["level"] == lvl) for lvl in range(1, 7)
        }
        hierarchy_issues: list[str] = []
        if len(h1_texts) == 0:
            hierarchy_issues.append("На головній сторінці відсутній заголовок <h1>.")
        elif len(h1_texts) > 1:
            hierarchy_issues.append(f"Виявлено {len(h1_texts)} заголовків <h1> (рекомендовано 1).")

        prev_level = 0
        for h in raw_headings:
            lvl = h["level"]
            if prev_level and lvl > prev_level + 1:
                hierarchy_issues.append(
                    f"Порушення ієрархії: перехід з <h{prev_level}> одразу на <h{lvl}> ('{h['text'][:40]}')."
                )
                break
            prev_level = lvl

        naming_issues: list[str] = []
        if title:
            t_low = title.strip().lower()
            if t_low in GENERIC_TITLES or len(t_low) < 8:
                naming_issues.append(f"Занадто загальна назва сторінки <title>: '{title}'.")
            if title.isupper() and len(title) > 6:
                naming_issues.append("Заголовок <title> набрано у ВЕРХНЬОМУ РЕГІСТРІ (ALL CAPS).")

        for h1 in h1_texts:
            if h1.strip().lower() in GENERIC_TITLES:
                naming_issues.append(f"Занадто загальний <h1>: '{h1}'.")

        if title and h1_texts and title.strip().lower() == h1_texts[0].strip().lower():
            # Not critical, but worth noting if identical very short
            if len(title) < 20:
                naming_issues.append("Title і H1 ідентичні та занадто короткі.")

        # Check generic anchors across crawled pages
        generic_anchors: list[str] = []
        total_internal = 0
        total_external = 0
        for pg in blackboard.raw_pages:
            pg_p = pg.parsed
            in_links = pg_p.get("internal_links", [])
            ex_links = pg_p.get("external_links", [])
            total_internal += len(in_links)
            total_external += len(ex_links)
            for lk in in_links + ex_links:
                anc = lk.get("anchor", "").strip().lower()
                if anc in GENERIC_ANCHORS and anc not in generic_anchors:
                    generic_anchors.append(lk.get("anchor", ""))

        if generic_anchors:
            naming_issues.append(
                f"Знайдено неінформативні тексти посилань (анкори): {', '.join(generic_anchors[:5])}."
            )

        heading_score = 15.0
        if len(h1_texts) != 1:
            heading_score -= 7.0
        if any("Порушення ієрархії" in iss for iss in hierarchy_issues):
            heading_score -= 4.0
        if naming_issues:
            heading_score -= min(4.0, len(naming_issues) * 1.5)
        score += max(0.0, heading_score)

        # 6. Open Graph & Twitter (8 pts)
        og_tags = p.get("og_tags", {})
        twitter_tags = p.get("twitter_tags", {})
        og_req = ("og:title", "og:description", "og:image")
        og_hit = sum(1 for k in og_req if k in og_tags)
        score += (og_hit / len(og_req)) * 6.0
        if "twitter:card" in twitter_tags:
            score += 2.0

        # 7. Images alt audit across crawled pages (8 pts)
        all_imgs = []
        for pg in blackboard.raw_pages:
            all_imgs.extend(pg.parsed.get("images", []))
        total_imgs = len(all_imgs)
        with_alt = sum(1 for i in all_imgs if i.get("alt"))
        missing_alt_attr = sum(1 for i in all_imgs if not i.get("has_alt_attr"))
        empty_alt = sum(1 for i in all_imgs if i.get("has_alt_attr") and not i.get("alt"))
        lazy_loaded = sum(1 for i in all_imgs if i.get("loading") == "lazy")
        modern_fmt = sum(
            1 for i in all_imgs if re.search(r"\.(webp|avif)(\?|$)", i.get("src", ""), re.I)
        )
        with_dims = sum(1 for i in all_imgs if i.get("has_dimensions"))
        missing_samples = [
            i["src"] for i in all_imgs if not i.get("alt") and i.get("src")
        ][:8]

        if total_imgs == 0:
            alt_cov = 100.0
            score += 6.0
        else:
            alt_cov = round((with_alt / total_imgs) * 100.0, 1)
            score += (alt_cov / 100.0) * 8.0

        # 8. Semantic HTML + robots/sitemap + clean URLs + security headers (17 pts)
        sem_found = p.get("semantic_tags", [])
        sem_missing = [t for t in EXPECTED_SEMANTIC_TAGS if t not in sem_found]
        score += (len([t for t in EXPECTED_SEMANTIC_TAGS if t in sem_found]) / len(EXPECTED_SEMANTIC_TAGS)) * 4.0

        if blackboard.site_files.robots_txt_present:
            score += 3.0
        if blackboard.site_files.sitemap_xml_present:
            score += 4.0

        # Clean URLs check
        crawled_urls = [pg.final_url for pg in blackboard.raw_pages]
        clean_urls = sum(
            1
            for u in crawled_urls
            if not urlparse(u).query and not re.search(r"\.(php|asp|aspx)\?", u, re.I)
        )
        clean_ratio = round((clean_urls / max(1, len(crawled_urls))) * 100.0, 1)
        score += (clean_ratio / 100.0) * 2.0

        # Security headers
        h_map = home.headers
        sec_checks = [
            SecurityHeaderCheck(
                name="Strict-Transport-Security (HSTS)",
                present="strict-transport-security" in h_map,
                value=h_map.get("strict-transport-security"),
                importance="Захист HTTPS від даунгрейд-атак",
            ),
            SecurityHeaderCheck(
                name="Content-Security-Policy (CSP)",
                present="content-security-policy" in h_map,
                value=(h_map.get("content-security-policy") or "")[:120] or None,
                importance="Захист від XSS та несанкціонованих скриптів",
            ),
            SecurityHeaderCheck(
                name="X-Content-Type-Options",
                present="x-content-type-options" in h_map,
                value=h_map.get("x-content-type-options"),
                importance="Заборона MIME-sniffing браузером",
            ),
            SecurityHeaderCheck(
                name="X-Frame-Options",
                present="x-frame-options" in h_map,
                value=h_map.get("x-frame-options"),
                importance="Захист від Clickjacking",
            ),
        ]
        sec_hit = sum(1 for s in sec_checks if s.present)
        score += (sec_hit / len(sec_checks)) * 4.0

        # Penalties for multi-page duplicates or broken internal links
        dup_titles = crawler_res.get("duplicate_titles", [])
        dup_descs = crawler_res.get("duplicate_descriptions", [])
        broken = crawler_res.get("broken_internal_links", [])
        if dup_titles:
            score -= min(6.0, len(dup_titles) * 3.0)
        if dup_descs:
            score -= min(4.0, len(dup_descs) * 2.0)
        if broken:
            score -= min(8.0, len(broken) * 3.0)

        final_score = max(0, min(100, round(score)))

        return SEOAnalysis(
            score=final_score,
            title=title,
            title_length=title_len,
            meta_description=desc,
            meta_description_length=desc_len,
            canonical_url=canonical,
            robots_meta=robots_meta,
            html_lang=html_lang,
            favicon_present=favicon_present,
            https_enabled=https_enabled,
            clean_urls_ratio_pct=clean_ratio,
            meta_checks=meta_checks,
            open_graph_tags=og_tags,
            twitter_tags=twitter_tags,
            headings=HeadingAudit(
                h1_count=len(h1_texts),
                h1_texts=h1_texts,
                counts_by_level=counts_by_level,
                hierarchy_valid=len(hierarchy_issues) == 0,
                hierarchy_issues=hierarchy_issues,
                nodes=[HeadingNode(**h) for h in raw_headings[:40]],
            ),
            images=ImageAudit(
                total_images=total_imgs,
                with_alt=with_alt,
                missing_alt=missing_alt_attr,
                empty_alt=empty_alt,
                alt_coverage_pct=alt_cov,
                lazy_loaded=lazy_loaded,
                modern_format_count=modern_fmt,
                with_dimensions=with_dims,
                sample_missing_alt_urls=missing_samples,
            ),
            naming_issues=naming_issues,
            generic_anchors_count=len(generic_anchors),
            generic_anchors_samples=generic_anchors[:10],
            semantic_tags_found=sem_found,
            semantic_tags_missing=sem_missing,
            duplicate_titles=dup_titles,
            duplicate_descriptions=dup_descs,
            broken_internal_links=broken,
            internal_links_count=total_internal,
            external_links_count=total_external,
            robots_txt_present=blackboard.site_files.robots_txt_present,
            sitemap_xml_present=blackboard.site_files.sitemap_xml_present,
            sitemap_urls_count=len(blackboard.site_files.sitemap_urls),
            security_headers=sec_checks,
        )

    async def reflect(self, blackboard: Blackboard, result: SEOAnalysis) -> str:
        return (
            f"SEO-оцінка: {result.score}/100. "
            f"Title={'OK' if result.title else 'відсутній'}, "
            f"H1={result.headings.h1_count}, "
            f"Alt-покриття={result.images.alt_coverage_pct}%."
        )
