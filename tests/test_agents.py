"""Unit and integration tests for multi-agent pipeline, tools, scoring differentiation, and Blackboard."""

from __future__ import annotations

import asyncio
import pytest

from app.agents.core.blackboard import Blackboard, RawPageData, SiteFilesData
from app.agents.core.tools import AgentTool, ToolRegistry
from app.agents.orchestrator import OrchestratorAgent
from app.agents.tools_impl import (
    is_bot_allowed_in_robots,
    normalize_and_validate_url,
    parse_html_document_sync,
    search_seo_knowledge,
    _parse_robots_txt,
)

GOOD_HTML = """<!DOCTYPE html>
<html lang="uk">
<head>
  <meta charset="UTF-8">
  <title>CloudFlow — Автоматизація бізнес-процесів та SaaS API</title>
  <meta name="description" content="Платформа CloudFlow допомагає автоматизувати робочі процеси, інтеграції API та аналітику в реальному часі. Спробуйте безкоштовно 14 днів.">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <meta name="author" content="Олександр Ковальчук">
  <meta name="google-site-verification" content="abc123token">
  <link rel="canonical" href="https://good-saas.example/ ">
  <link rel="icon" href="/favicon.ico">
  <link rel="manifest" href="/manifest.json">
  <link rel="apple-touch-icon" href="/apple-touch-icon.png">
  <link rel="alternate" hreflang="uk" href="https://good-saas.example/">
  <link rel="alternate" hreflang="en" href="https://good-saas.example/en/">
  <link rel="preconnect" href="https://cdn.good-saas.example">
  <meta property="og:title" content="CloudFlow SaaS">
  <meta property="og:description" content="Автоматизація процесів">
  <meta property="og:image" content="https://good-saas.example/og.png">
  <meta property="og:locale" content="uk_UA">
  <meta name="twitter:card" content="summary_large_image">
  <style>
    .grid { display: grid; grid-template-columns: 1fr 1fr; }
    @media (max-width: 768px) { .grid { grid-template-columns: 1fr; } }
  </style>
  <script defer src="/app.js"></script>
  <script async src="https://www.googletagmanager.com/gtag/js?id=G-12345"></script>
  <script type="application/ld+json">
  {
    "@context": "https://schema.org",
    "@type": "SoftwareApplication",
    "name": "CloudFlow",
    "applicationCategory": "BusinessApplication"
  }
  </script>
</head>
<body>
  <header>
    <nav>
      <a href="/pricing">Тарифи та ціни</a>
      <a href="/docs">Документація API</a>
      <a href="/about">Про нас</a>
      <a href="/contact">Контакти</a>
    </nav>
  </header>
  <main>
    <h1>Хмарна SaaS-платформа для автоматизації API та робочих процесів</h1>
    <p>CloudFlow об'єднує інструменти інтеграції, дашборди та моніторинг у єдиній системі. Наші клієнти скорочують витрати часу на рутинні операції на 40 відсотків.</p>
    <h2>Що таке CloudFlow та як працює інтеграція?</h2>
    <p>Ви підключаєте вебхуки або REST API за кілька хвилин. Платформа підтримує автоматичне масштабування, детальну документацію для розробників та прозорі тарифи.</p>
    <ul>
      <li>Миттєва інтеграція з CRM та ERP</li>
      <li>Аналітика в реальному часі</li>
      <li>Підтримка 24/7 та гарантія SLA</li>
    </ul>
    <p>Зв'яжіться з нами: support@good-saas.example або +380441234567. Ознайомтеся з нашою політикою конфіденційності та відгуками клієнтів.</p>
    <img src="/hero.webp" alt="Інтерфейс панелі керування CloudFlow" width="800" height="450" loading="lazy" srcset="/hero-400.webp 400w, /hero.webp 800w">
    <a class="btn cta" href="/signup">Спробувати безкоштовно</a>
    <a href="https://linkedin.com/company/cloudflow">LinkedIn</a>
    <a href="https://github.com/cloudflow">GitHub</a>
    <form><input type="email" placeholder="Email"><button type="submit">Отримати демо</button></form>
    <time datetime="2026-10-01">1 жовтня 2026</time>
  </main>
  <footer><a href="/privacy">Політика конфіденційності</a></footer>
</body>
</html>"""

POOR_HTML = """<!DOCTYPE html>
<html>
<head>
  <title>Home</title>
  <meta name="robots" content="noindex, nofollow">
  <script src="/blocking-1.js"></script>
  <script src="/blocking-2.js"></script>
</head>
<body>
  <center><font size="4">Welcome</font></center>
  <table width="980"><tr><td>
    <p>Lorem ipsum dolor sit amet, consectetur adipiscing elit.</p>
    <img src="/banner.jpg">
    <a href="/more">click here</a>
    <a href="/d">детальніше</a>
  </td></tr></table>
</body>
</html>"""


@pytest.mark.asyncio
async def test_normalize_and_validate_url_ssrf_protection():
    res = await normalize_and_validate_url("example.com")
    assert res["normalized_url"] == "https://example.com/"
    assert res["domain"] == "example.com"

    with pytest.raises(ValueError):
        await normalize_and_validate_url("http://127.0.0.1:8000")

    with pytest.raises(ValueError):
        await normalize_and_validate_url("http://192.168.1.50/admin")

    with pytest.raises(ValueError):
        await normalize_and_validate_url("localhost")


def test_parse_html_and_robots_rules():
    parsed = parse_html_document_sync(GOOD_HTML, "https://good-saas.example/", "good-saas.example")
    assert "CloudFlow" in parsed["title"]
    assert parsed["html_lang"] == "uk"
    assert len(parsed["headings"]) == 2
    assert parsed["headings"][0]["level"] == 1
    assert "Google Analytics (GA4)" in parsed["analytics_tools"]
    assert len(parsed["json_ld"]) == 1
    assert parsed["images"][0]["alt"] == "Інтерфейс панелі керування CloudFlow"

    rules, sitemaps = _parse_robots_txt(
        "User-agent: *\nAllow: /\nUser-agent: GPTBot\nDisallow: /\nSitemap: https://a.com/sitemap.xml\n"
    )
    assert sitemaps == ["https://a.com/sitemap.xml"]
    assert is_bot_allowed_in_robots(rules, "Googlebot", "/")[0] is True
    assert is_bot_allowed_in_robots(rules, "GPTBot", "/")[0] is False


def _build_mock_registry(html: str, domain: str, good_mode: bool) -> ToolRegistry:
    registry = ToolRegistry()

    async def _norm(raw_domain: str):
        return {
            "normalized_url": f"https://{domain}/",
            "domain": domain,
            "hostname": domain,
            "origin": f"https://{domain}",
        }

    async def _fetch_page(url: str, **kwargs):
        headers = (
            {
                "content-encoding": "br",
                "cache-control": "public, max-age=3600",
                "strict-transport-security": "max-age=31536000",
                "content-security-policy": "default-src 'self'",
                "x-content-type-options": "nosniff",
                "x-frame-options": "DENY",
            }
            if good_mode
            else {}
        )
        return RawPageData(
            url=url,
            final_url=url,
            status_code=200,
            ttfb_ms=120.0 if good_mode else 1600.0,
            total_load_ms=260.0 if good_mode else 2900.0,
            size_bytes=len(html.encode("utf-8")),
            http_version="HTTP/2" if good_mode else "HTTP/1.1",
            headers=headers,
            redirect_count=0,
            html=html,
        )

    async def _fetch_site_files(origin: str, **kwargs):
        if good_mode:
            return SiteFilesData(
                robots_txt_present=True,
                robots_txt_content="User-agent: *\nAllow: /\n",
                robots_rules={"*": {"allow": ["/"], "disallow": []}},
                sitemap_xml_present=True,
                sitemap_urls=[f"https://{domain}/", f"https://{domain}/pricing"],
                llms_txt_present=True,
                llms_txt_url=f"https://{domain}/llms.txt",
                llms_txt_content="# CloudFlow\n> SaaS platform for workflow automation and APIs.\n" * 3,
            )
        return SiteFilesData(
            robots_txt_present=True,
            robots_txt_content="User-agent: GPTBot\nDisallow: /\nUser-agent: Googlebot\nDisallow: /\n",
            robots_rules={
                "gptbot": {"allow": [], "disallow": ["/"]},
                "googlebot": {"allow": [], "disallow": ["/"]},
            },
            sitemap_xml_present=False,
            llms_txt_present=False,
        )

    async def _crawl_internal(**kwargs):
        return []

    async def _parse(html: str, page_url: str, root_domain: str):
        return parse_html_document_sync(html, page_url, root_domain)

    async def _css(**kwargs):
        return {
            "inspected": 1 if good_mode else 0,
            "media_queries": 4 if good_mode else 0,
            "has_flex_grid": good_mode,
        }

    async def _ext(domain: str):
        if good_mode:
            return {
                "dns_verifications": ["google-site-verification"],
                "wayback_snapshots": 4,
                "wayback_last_seen": "2026-10-15",
                "common_crawl_found": True,
                "common_crawl_index": "CC-MAIN-2026-40",
                "errors": [],
            }
        return {
            "dns_verifications": [],
            "wayback_snapshots": 0,
            "wayback_last_seen": None,
            "common_crawl_found": False,
            "common_crawl_index": None,
            "errors": [],
        }

    async def _auth(domain: str):
        if good_mode:
            return {
                "tranco_rank": 850,
                "open_pagerank": None,
                "registered_date": "2010-05-01",
                "domain_age_years": 16.5,
                "registrar": "MarkMonitor Inc.",
                "dnssec_enabled": True,
                "wayback_first_year": 2011,
                "wikipedia_en_links": 14,
                "wikipedia_en_samples": [
                    {"title": "CloudFlow", "url": "https://en.wikipedia.org/wiki/CloudFlow"}
                ],
                "wikipedia_uk_links": 4,
                "wikipedia_uk_samples": [
                    {"title": "CloudFlow", "url": "https://uk.wikipedia.org/wiki/CloudFlow"}
                ],
                "hackernews_mentions": 42,
                "hackernews_samples": [
                    {"title": "CloudFlow API v2", "url": "https://news.ycombinator.com/item?id=123"}
                ],
                "errors": [],
            }
        return {
            "tranco_rank": None,
            "open_pagerank": None,
            "registered_date": None,
            "domain_age_years": 0.2,
            "registrar": None,
            "dnssec_enabled": False,
            "wayback_first_year": None,
            "wikipedia_en_links": 0,
            "wikipedia_en_samples": [],
            "wikipedia_uk_links": 0,
            "wikipedia_uk_samples": [],
            "hackernews_mentions": 0,
            "hackernews_samples": [],
            "errors": [],
        }

    for name, fn in [
        ("normalize_and_validate_url", _norm),
        ("fetch_page", _fetch_page),
        ("fetch_site_files", _fetch_site_files),
        ("crawl_internal_pages", _crawl_internal),
        ("parse_html_document", _parse),
        ("inspect_stylesheets", _css),
        ("check_external_presence", _ext),
        ("analyze_domain_authority", _auth),
        ("search_seo_knowledge", search_seo_knowledge),
    ]:
        registry.register(AgentTool(name=name, description=name, parameters_schema={}, handler=fn))
    return registry


@pytest.mark.asyncio
async def test_orchestrator_good_vs_poor_site_differentiation():
    good_orch = OrchestratorAgent(registry=_build_mock_registry(GOOD_HTML, "good-saas.example", True))
    good_bb = Blackboard("audit-good", "good-saas.example", max_pages=1, llm_provider="local")
    good_report = await good_orch.run_audit(good_bb)
    good_bb.finish("completed")

    poor_orch = OrchestratorAgent(registry=_build_mock_registry(POOR_HTML, "poor-site.example", False))
    poor_bb = Blackboard("audit-poor", "poor-site.example", max_pages=1, llm_provider="local")
    poor_report = await poor_orch.run_audit(poor_bb)
    poor_bb.finish("completed")

    assert good_report.scores.overall >= 80
    assert poor_report.scores.overall <= 45
    assert good_report.scores.seo > poor_report.scores.seo + 35
    assert good_report.scores.geo > poor_report.scores.geo + 35
    assert good_report.scores.loading > poor_report.scores.loading + 35
    assert good_report.scores.adaptability > poor_report.scores.adaptability + 40
    assert good_report.scores.search_presence > poor_report.scores.search_presence + 45
    assert good_report.authority.domain_rating > poor_report.authority.domain_rating + 40
    assert len(good_report.authority.referring_domains) >= 3

    assert "SaaS" in good_report.content_marketing.category.category
    assert poor_report.content_marketing.text_quality.has_lorem_ipsum is True
    assert poor_report.search_presence.global_noindex is True
    assert any(r.priority == "critical" for r in poor_report.recommendations)
    assert len(good_report.agent_trace) >= 20
    assert good_report.verification is not None
    assert good_report.verification.passed is True
    assert any(rec.citations for rec in good_report.recommendations)
    assert set(good_report.agent_timings_ms.keys()) == {
        "CrawlerAgent",
        "SEOAgent",
        "ContentMarketingAgent",
        "GEOAgent",
        "PerformanceUXAgent",
        "SearchPresenceAgent",
        "AuthorityAgent",
        "AdvisorAgent",
        "AuditVerifierAgent",
    }


@pytest.mark.asyncio
async def test_blackboard_sse_replay_and_live_stream():
    bb = Blackboard("sse-test", "example.com")
    bb.emit("CrawlerAgent", "Краулер", "thought", "Подія до підписки")

    received = []

    async def _consumer():
        async for item in bb.subscribe():
            received.append(item)

    task = asyncio.create_task(_consumer())
    await asyncio.sleep(0.02)
    bb.emit("SEOAgent", "SEO-агент", "plan", "Жива подія")
    bb.finish("completed")
    await task

    assert len(received) == 3
    assert received[0]["event"]["message"] == "Подія до підписки"
    assert received[1]["event"]["message"] == "Жива подія"
    assert received[2]["type"] == "completed"
