"""PerformanceUXAgent: evaluates Loading speed/optimization and Adaptability/Mobile responsiveness."""

from __future__ import annotations

import re
from typing import Any

from app.agents.core.base import BaseAgent
from app.agents.core.blackboard import Blackboard
from app.models.schemas import (
    AdaptabilityMetrics,
    LoadingMetrics,
    PerformanceUXAnalysis,
)


class PerformanceUXAgent(BaseAgent):
    name = "PerformanceUXAgent"
    role = "Агент продуктивності та адаптивності"
    goal = "Оцінити швидкість завантаження (Loading) та мобільну адаптивність (Adaptability / UX)."
    allowed_tools = ("inspect_stylesheets",)

    async def perceive(self, blackboard: Blackboard) -> dict[str, Any]:
        home = blackboard.raw_pages[0]
        return {
            "summary": f"Аналіз Loading і адаптивності для '{blackboard.domain}' (TTFB: {home.ttfb_ms} мс)",
            "ttfb_ms": home.ttfb_ms,
            "total_load_ms": home.total_load_ms,
            "stylesheets_count": len(home.parsed.get("stylesheet_urls", [])),
        }

    async def plan(self, blackboard: Blackboard, perception: dict[str, Any]) -> str:
        return (
            "1) Інспектувати первинні CSS-файли на наявність @media запитів та Flexbox/Grid; "
            "2) Оцінити Loading: TTFB, час завантаження, розмір HTML, стиснення, кешування, блокуючі скрипти/стилі; "
            "3) Оцінити Адаптивність: viewport, responsive images/picture, PWA/іконки, відсутність застарілих тегів."
        )

    async def execute(
        self, blackboard: Blackboard, perception: dict[str, Any]
    ) -> PerformanceUXAnalysis:
        home = blackboard.raw_pages[0]
        p = home.parsed
        headers = home.headers

        css_info = await self.use_tool(
            "inspect_stylesheets",
            blackboard,
            summary_kwargs={"count": len(p.get("stylesheet_urls", []))},
            stylesheet_urls=p.get("stylesheet_urls", []),
            root_domain=blackboard.domain,
        )

        # --- LOADING SCORE (0-100) ---
        avg_load = round(
            sum(pg.total_load_ms for pg in blackboard.raw_pages) / max(1, len(blackboard.raw_pages)),
            1,
        )
        size_kb = round(home.size_bytes / 1024.0, 1)
        compression = headers.get("content-encoding")
        cache_ctrl = headers.get("cache-control")
        etag_present = "etag" in headers
        blocking_scripts = p.get("head_blocking_scripts", 0)
        blocking_styles = p.get("head_blocking_styles", 0)
        async_defer = p.get("async_defer_scripts", 0)
        total_scripts = p.get("total_scripts", 0)
        total_styles = p.get("total_stylesheets", 0)
        hints = p.get("resource_hints_count", 0)

        l_score = 0.0
        loading_issues: list[str] = []

        # TTFB (25 pts)
        if home.ttfb_ms <= 250:
            l_score += 25.0
        elif home.ttfb_ms <= 600:
            l_score += 18.0
        elif home.ttfb_ms <= 1200:
            l_score += 11.0
        else:
            l_score += 4.0
            loading_issues.append(f"Повільний час відповіді сервера (TTFB {home.ttfb_ms:.0f} мс > 1200 мс).")

        # Total load time (20 pts)
        if home.total_load_ms <= 500:
            l_score += 20.0
        elif home.total_load_ms <= 1200:
            l_score += 15.0
        elif home.total_load_ms <= 2500:
            l_score += 9.0
        else:
            l_score += 3.0
            loading_issues.append(f"Високий час завантаження HTML ({home.total_load_ms:.0f} мс).")

        # HTML weight (15 pts)
        if size_kb <= 100:
            l_score += 15.0
        elif size_kb <= 250:
            l_score += 11.0
        elif size_kb <= 500:
            l_score += 6.0
        else:
            l_score += 2.0
            loading_issues.append(f"Занадто важкий HTML-документ ({size_kb} КБ).")

        # Compression (12 pts)
        if compression and any(c in compression.lower() for c in ("br", "gzip", "zstd", "deflate")):
            l_score += 12.0
        else:
            loading_issues.append("Не виявлено HTTP-стиснення (Brotli / Gzip) для HTML-відповіді.")

        # Caching (10 pts)
        if cache_ctrl or etag_present:
            l_score += 10.0 if cache_ctrl else 6.0
        else:
            loading_issues.append("Відсутні заголовки кешування (Cache-Control / ETag).")

        # Render-blocking resources & async/defer (12 pts)
        if blocking_scripts == 0 and blocking_styles <= 2:
            l_score += 12.0
        else:
            penalty = min(10.0, blocking_scripts * 3.0 + max(0, blocking_styles - 2) * 1.5)
            l_score += max(2.0, 12.0 - penalty)
            if blocking_scripts > 0:
                loading_issues.append(
                    f"Виявлено {blocking_scripts} синхронних (render-blocking) скриптів у <head> без async/defer."
                )

        # Resource hints & redirects (6 pts)
        if hints > 0:
            l_score += 3.0
        if home.redirect_count <= 1:
            l_score += 3.0
        else:
            loading_issues.append(f"Ланцюжок редиректів ({home.redirect_count}) уповільнює перше завантаження.")

        # Images optimization check (bonus/note)
        imgs = p.get("images", [])
        if len(imgs) >= 4:
            lazy_cnt = sum(1 for i in imgs if i.get("loading") == "lazy")
            if lazy_cnt == 0:
                loading_issues.append("Для зображень не використовується loading='lazy'.")

        loading_metrics = LoadingMetrics(
            score=max(0, min(100, round(l_score))),
            ttfb_ms=home.ttfb_ms,
            total_load_ms=home.total_load_ms,
            avg_page_load_ms=avg_load,
            html_size_kb=size_kb,
            http_version=home.http_version,
            compression_encoding=compression,
            cache_control=cache_ctrl,
            etag_present=etag_present,
            render_blocking_scripts=blocking_scripts,
            render_blocking_styles=blocking_styles,
            async_or_defer_scripts=async_defer,
            total_scripts=total_scripts,
            total_stylesheets=total_styles,
            resource_hints_count=hints,
            redirect_count=home.redirect_count,
            loading_issues=loading_issues,
        )

        # --- ADAPTABILITY SCORE (0-100) ---
        viewport = p.get("viewport")
        viewport_present = bool(viewport)
        vp_low = (viewport or "").lower()
        viewport_valid = bool(viewport and "width=device-width" in vp_low)
        zoom_disabled = bool(
            viewport
            and (
                "user-scalable=no" in vp_low
                or "user-scalable=0" in vp_low
                or re.search(r"maximum-scale\s*=\s*1(\.0)?(\D|$)", vp_low)
            )
        )

        media_queries = css_info.get("media_queries", 0) + (2 if p.get("inline_css_has_media") else 0)
        uses_flex_grid = bool(css_info.get("has_flex_grid") or p.get("inline_css_has_flex_grid"))
        resp_images = sum(1 for i in imgs if i.get("has_srcset"))
        picture_cnt = p.get("picture_count", 0)
        manifest_ok = bool(p.get("manifest_present"))
        apple_icon_ok = bool(p.get("apple_touch_icon_present"))
        fixed_tables = p.get("fixed_width_tables", 0)
        deprecated_tags = p.get("deprecated_tags", 0)

        a_score = 0.0
        adapt_issues: list[str] = []

        # Viewport (35 pts)
        if viewport_valid:
            a_score += 35.0
        elif viewport_present:
            a_score += 18.0
            adapt_issues.append("Мета-тег viewport присутній, але не містить 'width=device-width'.")
        else:
            adapt_issues.append("Критично: відсутній мета-тег <meta name='viewport'> для мобільних екранів!")

        if zoom_disabled:
            a_score -= 10.0
            adapt_issues.append("Заборонено масштабування сторінки (user-scalable=no або maximum-scale=1) — порушення доступності.")

        # Responsive CSS (@media + flex/grid) (35 pts)
        if media_queries > 0:
            a_score += 22.0
        elif total_styles == 0 and fixed_tables == 0:
            # Minimal pure HTML pages naturally reflow on mobile
            a_score += 14.0
        else:
            adapt_issues.append("У перевірених стилях не знайдено @media запитів для адаптації під різні екрани.")

        if uses_flex_grid:
            a_score += 13.0
        elif total_styles > 0:
            a_score += 4.0

        # Responsive images (12 pts)
        if len(imgs) == 0 or resp_images > 0 or picture_cnt > 0:
            a_score += 12.0
        else:
            a_score += 4.0
            adapt_issues.append("Зображення не використовують srcset або <picture> для адаптації під Retina/мобільні екрани.")

        # PWA / Mobile icons (8 pts)
        if manifest_ok:
            a_score += 4.0
        if apple_icon_ok:
            a_score += 4.0

        # Clean modern HTML layout (10 pts)
        if fixed_tables == 0 and deprecated_tags == 0:
            a_score += 10.0
        else:
            if fixed_tables > 0:
                adapt_issues.append(f"Знайдено таблиць із фіксованою шириною ({fixed_tables}), що ламають мобільну верстку.")
            if deprecated_tags > 0:
                adapt_issues.append(f"Знайдено застарілі теги верстки ({deprecated_tags}: <font>/<center>).")
            a_score += max(0.0, 10.0 - fixed_tables * 4.0 - deprecated_tags * 3.0)

        adapt_metrics = AdaptabilityMetrics(
            score=max(0, min(100, round(a_score))),
            viewport_present=viewport_present,
            viewport_content=viewport,
            viewport_valid=viewport_valid,
            zoom_disabled=zoom_disabled,
            media_queries_count=media_queries,
            uses_flexbox_or_grid=uses_flex_grid,
            responsive_images_count=resp_images,
            picture_elements_count=picture_cnt,
            pwa_manifest_present=manifest_ok,
            apple_touch_icon_present=apple_icon_ok,
            fixed_width_tables_count=fixed_tables,
            deprecated_tags_count=deprecated_tags,
            stylesheets_inspected=css_info.get("inspected", 0),
            adaptability_issues=adapt_issues,
        )

        return PerformanceUXAnalysis(loading=loading_metrics, adaptability=adapt_metrics)

    async def reflect(self, blackboard: Blackboard, result: PerformanceUXAnalysis) -> str:
        return (
            f"Loading={result.loading.score}/100 (TTFB {result.loading.ttfb_ms} мс, "
            f"стиснення={result.loading.compression_encoding or 'ні'}), "
            f"Адаптивність={result.adaptability.score}/100 "
            f"(viewport={'OK' if result.adaptability.viewport_valid else 'проблема'})."
        )
