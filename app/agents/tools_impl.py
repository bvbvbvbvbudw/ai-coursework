"""Concrete Agent Tools registered into ToolRegistry for crawling, DOM parsing, CSS inspection, and external presence checks."""

from __future__ import annotations

import asyncio
import ipaddress
import json
import re
import socket
import time
from datetime import datetime, timezone
from typing import Any, Optional
from urllib.parse import quote, urljoin, urlparse, urlunparse
from xml.etree import ElementTree as ET

import httpx
from bs4 import BeautifulSoup

from app.agents.core.blackboard import RawPageData, SiteFilesData
from app.agents.core.tools import AgentTool, ToolRegistry
from app.config import settings

MAX_HTML_BYTES = 5 * 1024 * 1024  # 5 MB safety limit
SKIP_EXTENSIONS = (
    ".pdf", ".jpg", ".jpeg", ".png", ".gif", ".webp", ".svg", ".ico",
    ".css", ".js", ".mjs", ".woff", ".woff2", ".ttf", ".eot", ".mp4",
    ".mp3", ".webm", ".avi", ".zip", ".tar", ".gz", ".rar", ".xml", ".json",
)

VERIFICATION_PREFIXES = (
    "google-site-verification=",
    "msvalidate.01=",
    "yandex-verification=",
    "apple-domain-verification=",
    "facebook-domain-verification=",
    "ahrefs-site-verification_",
)


def _is_private_or_loopback(hostname: str) -> bool:
    """Return True if hostname resolves to or is a private/loopback/link-local IP."""
    lowered = hostname.lower().strip("[]")
    if lowered in {"localhost", "127.0.0.1", "::1", "0.0.0.0"} or lowered.endswith(".local"):
        return True
    try:
        ip = ipaddress.ip_address(lowered)
        return ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved or ip.is_multicast
    except ValueError:
        pass

    try:
        infos = socket.getaddrinfo(lowered, None, proto=socket.IPPROTO_TCP)
        for info in infos:
            addr = info[4][0]
            ip = ipaddress.ip_address(addr)
            if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved:
                return True
    except OSError:
        # DNS may not resolve in offline test environments; let HTTP fetch handle it.
        return False
    return False


async def normalize_and_validate_url(raw_domain: str) -> dict[str, str]:
    """Validate user-supplied domain or URL and normalize it to an HTTPS URL."""
    cleaned = (raw_domain or "").strip()
    if not cleaned:
        raise ValueError("Вкажіть доменне ім'я або URL сайту.")

    if not re.match(r"^https?://", cleaned, flags=re.IGNORECASE):
        cleaned = f"https://{cleaned}"

    parsed = urlparse(cleaned)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise ValueError(f"Некоректний формат домену або URL: '{raw_domain}'.")

    hostname = (parsed.hostname or "").lower()
    if not hostname or "." not in hostname and hostname != "localhost":
        raise ValueError(f"Некоректне доменне ім'я: '{hostname}'.")

    if not settings.allow_local_targets and _is_private_or_loopback(hostname):
        raise ValueError(
            f"Доступ до локальних або приватних адрес ({hostname}) заборонено політикою безпеки."
        )

    path = parsed.path or "/"
    normalized = urlunparse((parsed.scheme.lower(), parsed.netloc.lower(), path, "", parsed.query, ""))
    return {
        "normalized_url": normalized,
        "domain": hostname.removeprefix("www."),
        "hostname": hostname,
        "origin": f"{parsed.scheme.lower()}://{parsed.netloc.lower()}",
    }


def _default_headers() -> dict[str, str]:
    return {
        "User-Agent": settings.user_agent,
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "uk-UA,uk;q=0.9,en-US;q=0.8,en;q=0.7",
        "Accept-Encoding": "gzip, deflate, br",
    }


async def _single_http_get(client: httpx.AsyncClient, url: str) -> RawPageData:
    t0 = time.perf_counter()
    try:
        async with client.stream("GET", url, headers=_default_headers()) as resp:
            ttfb_ms = (time.perf_counter() - t0) * 1000.0
            chunks: list[bytes] = []
            total_bytes = 0
            async for chunk in resp.aiter_bytes():
                total_bytes += len(chunk)
                if total_bytes > MAX_HTML_BYTES:
                    break
                chunks.append(chunk)
            total_ms = (time.perf_counter() - t0) * 1000.0
            raw_bytes = b"".join(chunks)
            encoding = resp.encoding or "utf-8"
            html_text = raw_bytes.decode(encoding, errors="replace")
            headers_lower = {k.lower(): v for k, v in resp.headers.items()}
            return RawPageData(
                url=url,
                final_url=str(resp.url),
                status_code=resp.status_code,
                ttfb_ms=round(ttfb_ms, 2),
                total_load_ms=round(total_ms, 2),
                size_bytes=len(raw_bytes),
                http_version=resp.http_version or "HTTP/1.1",
                headers=headers_lower,
                redirect_count=len(resp.history),
                html=html_text,
            )
    except Exception as exc:
        total_ms = (time.perf_counter() - t0) * 1000.0
        return RawPageData(
            url=url,
            final_url=url,
            status_code=0,
            ttfb_ms=round(total_ms, 2),
            total_load_ms=round(total_ms, 2),
            size_bytes=0,
            http_version="unknown",
            headers={},
            redirect_count=0,
            html="",
            error=str(exc),
        )


async def fetch_page(
    url: str,
    client: Optional[httpx.AsyncClient] = None,
    allow_http_fallback: bool = True,
) -> RawPageData:
    """Fetch a single web page with timing, headers, and optional HTTPS->HTTP fallback."""
    async def _run(c: httpx.AsyncClient) -> RawPageData:
        page = await _single_http_get(c, url)
        if page.status_code == 0 and allow_http_fallback and url.startswith("https://"):
            http_url = "http://" + url[len("https://"):]
            fallback = await _single_http_get(c, http_url)
            if fallback.status_code > 0:
                return fallback
        return page

    if client is not None:
        return await _run(client)

    async with httpx.AsyncClient(
        timeout=settings.request_timeout,
        follow_redirects=True,
        max_redirects=5,
        verify=True,
    ) as owned_client:
        return await _run(owned_client)


def _parse_robots_txt(content: str) -> tuple[dict[str, dict[str, list[str]]], list[str]]:
    """Parse robots.txt into {user_agent: {'allow': [...], 'disallow': [...]}} and Sitemap URLs."""
    rules: dict[str, dict[str, list[str]]] = {}
    sitemaps: list[str] = []
    current_agents: list[str] = []

    for raw_line in content.splitlines():
        line = raw_line.split("#", 1)[0].strip()
        if not line or ":" not in line:
            continue
        key, val = line.split(":", 1)
        key_l = key.strip().lower()
        val_s = val.strip()

        if key_l == "user-agent":
            agent = val_s.lower()
            if current_agents and (
                rules.get(current_agents[-1], {}).get("allow")
                or rules.get(current_agents[-1], {}).get("disallow")
            ):
                current_agents = [agent]
            else:
                current_agents.append(agent)
            rules.setdefault(agent, {"allow": [], "disallow": []})
        elif key_l == "disallow":
            targets = current_agents or ["*"]
            for agent in targets:
                rules.setdefault(agent, {"allow": [], "disallow": []})
                rules[agent]["disallow"].append(val_s)
        elif key_l == "allow":
            targets = current_agents or ["*"]
            for agent in targets:
                rules.setdefault(agent, {"allow": [], "disallow": []})
                rules[agent]["allow"].append(val_s)
        elif key_l == "sitemap" and val_s:
            sitemaps.append(val_s)

    return rules, sitemaps


def is_bot_allowed_in_robots(
    rules: dict[str, dict[str, list[str]]],
    bot_name: str,
    path: str = "/",
) -> tuple[bool, str]:
    """Evaluate longest-match Allow/Disallow rule for a bot user-agent."""
    if not rules:
        return True, "robots.txt відсутній (дозволено за замовчуванням)"

    bot_l = bot_name.lower()
    matched_group = None
    source = "robots.txt (*)"
    if bot_l in rules:
        matched_group = rules[bot_l]
        source = f"robots.txt ({bot_name})"
    elif "*" in rules:
        matched_group = rules["*"]

    if not matched_group:
        return True, "Правил блокування не знайдено"

    best_len = -1
    allowed = True
    for p in matched_group.get("disallow", []):
        if not p:
            continue
        if path.startswith(p) and len(p) > best_len:
            best_len = len(p)
            allowed = False
    for p in matched_group.get("allow", []):
        if not p:
            continue
        if path.startswith(p) and len(p) >= best_len:
            best_len = len(p)
            allowed = True

    if best_len == -1:
        return True, source
    return allowed, source


def _extract_sitemap_locs(xml_text: str) -> tuple[list[str], list[str]]:
    """Return (page_urls, child_sitemap_urls) from XML sitemap."""
    page_urls: list[str] = []
    child_sitemaps: list[str] = []
    try:
        root = ET.fromstring(xml_text.strip())
    except ET.ParseError:
        return page_urls, child_sitemaps

    tag_lower = root.tag.lower()
    if tag_lower.endswith("sitemapindex"):
        for elem in root.iter():
            if elem.tag.lower().endswith("loc") and elem.text:
                child_sitemaps.append(elem.text.strip())
    else:
        for elem in root.iter():
            if elem.tag.lower().endswith("loc") and elem.text:
                page_urls.append(elem.text.strip())
    return page_urls[:200], child_sitemaps[:5]


async def fetch_site_files(
    origin: str,
    client: Optional[httpx.AsyncClient] = None,
) -> SiteFilesData:
    """Concurrently fetch robots.txt, sitemap.xml, and llms.txt from the target origin."""
    data = SiteFilesData()

    async def _get_text(c: httpx.AsyncClient, url: str) -> tuple[int, str]:
        try:
            r = await c.get(url, headers=_default_headers())
            if r.status_code == 200:
                return r.status_code, r.text[:500_000]
            return r.status_code, ""
        except Exception:
            return 0, ""

    async def _run(c: httpx.AsyncClient) -> SiteFilesData:
        robots_url = urljoin(origin + "/", "robots.txt")
        default_sitemap_url = urljoin(origin + "/", "sitemap.xml")
        llms_url = urljoin(origin + "/", "llms.txt")
        llms_full_url = urljoin(origin + "/", ".well-known/llms.txt")

        (r_code, r_txt), (s_code, s_txt), (l_code, l_txt), (lf_code, lf_txt) = await asyncio.gather(
            _get_text(c, robots_url),
            _get_text(c, default_sitemap_url),
            _get_text(c, llms_url),
            _get_text(c, llms_full_url),
        )

        if r_code == 200 and r_txt.strip() and "<html" not in r_txt[:200].lower():
            data.robots_txt_present = True
            data.robots_txt_content = r_txt
            rules, declared_sitemaps = _parse_robots_txt(r_txt)
            data.robots_rules = rules
            data.sitemap_urls_declared = declared_sitemaps

        if l_code == 200 and l_txt.strip() and "<html" not in l_txt[:200].lower():
            data.llms_txt_present = True
            data.llms_txt_url = llms_url
            data.llms_txt_content = l_txt[:8000]
        elif lf_code == 200 and lf_txt.strip() and "<html" not in lf_txt[:200].lower():
            data.llms_txt_present = True
            data.llms_txt_url = llms_full_url
            data.llms_txt_content = lf_txt[:8000]

        sitemap_candidates: list[str] = []
        if s_code == 200 and "<urlset" in s_txt.lower() or "<sitemapindex" in s_txt.lower():
            data.sitemap_xml_present = True
            pages, children = _extract_sitemap_locs(s_txt)
            data.sitemap_urls.extend(pages)
            sitemap_candidates.extend(children)
        elif data.sitemap_urls_declared:
            sitemap_candidates.extend(data.sitemap_urls_declared[:3])

        if sitemap_candidates:
            for sm_url in sitemap_candidates[:3]:
                code, xml_txt = await _get_text(c, sm_url)
                if code == 200 and ("<urlset" in xml_txt.lower() or "<sitemapindex" in xml_txt.lower()):
                    data.sitemap_xml_present = True
                    pages, _ = _extract_sitemap_locs(xml_txt)
                    for u in pages:
                        if u not in data.sitemap_urls:
                            data.sitemap_urls.append(u)
                    if len(data.sitemap_urls) >= 200:
                        break

        return data

    if client is not None:
        return await _run(client)

    async with httpx.AsyncClient(
        timeout=settings.request_timeout,
        follow_redirects=True,
        max_redirects=3,
    ) as owned:
        return await _run(owned)


def _normalize_internal_candidate(base_url: str, href: str, root_domain: str) -> Optional[str]:
    if not href:
        return None
    href = href.strip()
    if href.startswith(("#", "mailto:", "tel:", "javascript:", "data:")):
        return None
    resolved = urljoin(base_url, href)
    parsed = urlparse(resolved)
    if parsed.scheme not in {"http", "https"}:
        return None
    host = (parsed.hostname or "").lower().removeprefix("www.")
    if host != root_domain:
        return None
    path_lower = parsed.path.lower()
    if any(path_lower.endswith(ext) for ext in SKIP_EXTENSIONS):
        return None
    clean = urlunparse((parsed.scheme, parsed.netloc.lower(), parsed.path or "/", "", "", ""))
    return clean


async def crawl_internal_pages(
    homepage: RawPageData,
    site_files: SiteFilesData,
    root_domain: str,
    max_pages: int,
    client: Optional[httpx.AsyncClient] = None,
) -> list[RawPageData]:
    """Select and concurrently crawl up to max_pages - 1 internal same-domain URLs."""
    if max_pages <= 1 or not homepage.html:
        return []

    soup = BeautifulSoup(homepage.html, "lxml")
    seen: set[str] = {
        urlunparse((
            urlparse(homepage.final_url).scheme,
            urlparse(homepage.final_url).netloc.lower(),
            urlparse(homepage.final_url).path or "/",
            "",
            "",
            "",
        ))
    }
    candidates: list[str] = []

    # Prioritize nav/header links first, then body links, then sitemap URLs
    nav_links = soup.select("header a[href], nav a[href]")
    all_links = nav_links + soup.select("a[href]")
    for tag in all_links:
        cand = _normalize_internal_candidate(homepage.final_url, str(tag.get("href", "")), root_domain)
        if cand and cand not in seen:
            seen.add(cand)
            candidates.append(cand)
        if len(candidates) >= (max_pages - 1) * 2:
            break

    for sm_url in site_files.sitemap_urls:
        cand = _normalize_internal_candidate(homepage.final_url, sm_url, root_domain)
        if cand and cand not in seen:
            seen.add(cand)
            candidates.append(cand)
        if len(candidates) >= (max_pages - 1) * 2:
            break

    to_crawl = candidates[: max_pages - 1]
    if not to_crawl:
        return []

    sem = asyncio.Semaphore(4)

    async def _bounded_fetch(c: httpx.AsyncClient, url: str) -> RawPageData:
        async with sem:
            return await fetch_page(url, client=c, allow_http_fallback=False)

    if client is not None:
        return list(await asyncio.gather(*[_bounded_fetch(client, u) for u in to_crawl]))

    async with httpx.AsyncClient(
        timeout=settings.request_timeout,
        follow_redirects=True,
        max_redirects=5,
    ) as owned:
        return list(await asyncio.gather(*[_bounded_fetch(owned, u) for u in to_crawl]))


def parse_html_document_sync(html: str, page_url: str, root_domain: str) -> dict[str, Any]:
    """Parse HTML into structured SEO, Content, GEO, Performance, and Marketing features."""
    if not html:
        return {
            "title": None,
            "meta_description": None,
            "canonical": None,
            "robots_meta": None,
            "html_lang": None,
            "viewport": None,
            "og_tags": {},
            "twitter_tags": {},
            "hreflang_tags": [],
            "favicon_present": False,
            "manifest_present": False,
            "apple_touch_icon_present": False,
            "headings": [],
            "visible_text": "",
            "word_count": 0,
            "paragraphs": [],
            "internal_links": [],
            "external_links": [],
            "images": [],
            "picture_count": 0,
            "json_ld": [],
            "has_microdata": False,
            "semantic_tags": [],
            "head_blocking_scripts": 0,
            "head_blocking_styles": 0,
            "async_defer_scripts": 0,
            "total_scripts": 0,
            "total_stylesheets": 0,
            "stylesheet_urls": [],
            "resource_hints_count": 0,
            "inline_css_has_media": False,
            "inline_css_has_flex_grid": False,
            "fixed_width_tables": 0,
            "deprecated_tags": 0,
            "analytics_tools": [],
            "cta_samples": [],
            "forms_count": 0,
            "social_links": {},
            "meta_verifications": [],
            "structured_lists_count": 0,
            "tables_count": 0,
            "has_author_meta": False,
            "has_date_meta": False,
            "raw_html_len": 0,
        }

    soup = BeautifulSoup(html, "lxml")

    html_tag = soup.find("html")
    html_lang = html_tag.get("lang").strip() if html_tag and html_tag.get("lang") else None

    title_tag = soup.find("title")
    title = title_tag.get_text(" ", strip=True) if title_tag else None

    meta_description: Optional[str] = None
    robots_meta: Optional[str] = None
    viewport: Optional[str] = None
    og_tags: dict[str, str] = {}
    twitter_tags: dict[str, str] = {}
    meta_verifications: list[str] = []
    has_author_meta = False
    has_date_meta = False

    for meta in soup.find_all("meta"):
        name = (meta.get("name") or "").strip().lower()
        prop = (meta.get("property") or "").strip().lower()
        content = (meta.get("content") or "").strip()

        if name == "description" and content and not meta_description:
            meta_description = content
        elif name == "robots" and content:
            robots_meta = content
        elif name == "viewport" and content:
            viewport = content
        elif name == "author" and content:
            has_author_meta = True
        elif name in {"article:published_time", "pubdate", "date", "dc.date"} and content:
            has_date_meta = True

        if prop.startswith("og:") and content:
            og_tags[prop] = content
            if prop == "og:article:published_time":
                has_date_meta = True
        if (name.startswith("twitter:") or prop.startswith("twitter:")) and content:
            twitter_tags[name or prop] = content

        if name in {
            "google-site-verification",
            "msvalidate.01",
            "yandex-verification",
            "p:domain_verify",
            "facebook-domain-verification",
        } and content:
            meta_verifications.append(f"{name}")

    canonical: Optional[str] = None
    hreflang_tags: list[dict[str, str]] = []
    favicon_present = False
    manifest_present = False
    apple_touch_icon_present = False
    stylesheet_urls: list[str] = []
    head_blocking_styles = 0
    resource_hints_count = 0

    head = soup.find("head")
    for link in soup.find_all("link"):
        rels = [r.lower() for r in (link.get("rel") or [])]
        href = (link.get("href") or "").strip()
        if "canonical" in rels and href and not canonical:
            canonical = urljoin(page_url, href)
        if "alternate" in rels and link.get("hreflang") and href:
            hreflang_tags.append({"hreflang": str(link.get("hreflang")), "href": urljoin(page_url, href)})
        if any(r in rels for r in ("icon", "shortcut")):
            favicon_present = True
        if "apple-touch-icon" in rels:
            apple_touch_icon_present = True
        if "manifest" in rels:
            manifest_present = True
        if "stylesheet" in rels and href:
            abs_css = urljoin(page_url, href)
            stylesheet_urls.append(abs_css)
            media = (link.get("media") or "").strip().lower()
            if head and link in head.descendants and media not in {"print", "speech"}:
                head_blocking_styles += 1
        if any(r in rels for r in ("preconnect", "preload", "dns-prefetch", "prefetch")):
            resource_hints_count += 1

    # Scripts & analytics detection
    total_scripts = 0
    head_blocking_scripts = 0
    async_defer_scripts = 0
    analytics_found: set[str] = set()
    analytics_patterns = {
        "Google Analytics (GA4)": ("googletagmanager.com/gtag", "google-analytics.com", "gtag("),
        "Google Tag Manager": ("googletagmanager.com/gtm.js", "gtm-"),
        "Meta / Facebook Pixel": ("connect.facebook.net", "fbq("),
        "Microsoft Clarity": ("clarity.ms",),
        "Hotjar": ("static.hotjar.com", "hj("),
        "Plausible": ("plausible.io/js",),
        "Matomo": ("matomo.js", "piwik.js"),
    }

    for script in soup.find_all("script"):
        total_scripts += 1
        src = (script.get("src") or "").strip()
        is_async_defer = script.has_attr("async") or script.has_attr("defer") or (
            (script.get("type") or "").lower() == "module"
        )
        if is_async_defer:
            async_defer_scripts += 1
        elif head and script in head.descendants and src:
            head_blocking_scripts += 1

        combined = f"{src} {script.string or ''}".lower()
        for tool_name, needles in analytics_patterns.items():
            if any(n in combined for n in needles):
                analytics_found.add(tool_name)

    # Inline CSS checks
    inline_css = " ".join((s.string or "") for s in soup.find_all("style"))
    inline_css_has_media = "@media" in inline_css.lower()
    inline_css_has_flex_grid = bool(
        re.search(r"display\s*:\s*(flex|grid|inline-flex|inline-grid)", inline_css, re.I)
    )

    # Headings
    headings: list[dict[str, Any]] = []
    for lvl in range(1, 7):
        for h in soup.find_all(f"h{lvl}"):
            txt = h.get_text(" ", strip=True)
            if txt:
                headings.append({"level": lvl, "text": txt[:200]})
    # Preserve DOM order for headings
    ordered_headings: list[dict[str, Any]] = []
    for tag in soup.find_all(["h1", "h2", "h3", "h4", "h5", "h6"]):
        txt = tag.get_text(" ", strip=True)
        if txt:
            ordered_headings.append({"level": int(tag.name[1]), "text": txt[:200]})

    # JSON-LD extraction
    json_ld_blocks: list[dict[str, Any]] = []
    for script in soup.find_all("script", attrs={"type": re.compile(r"application/ld\+json", re.I)}):
        raw_json = (script.string or "").strip()
        if not raw_json:
            continue
        try:
            parsed_ld = json.loads(raw_json)
            if isinstance(parsed_ld, list):
                json_ld_blocks.extend(item for item in parsed_ld if isinstance(item, dict))
            elif isinstance(parsed_ld, dict):
                json_ld_blocks.append(parsed_ld)
        except json.JSONDecodeError:
            continue

    has_microdata = bool(soup.find(attrs={"itemscope": True}) or soup.find(attrs={"itemtype": True}))

    # Semantic tags
    semantic_candidates = ["header", "nav", "main", "footer", "article", "section", "aside"]
    semantic_tags = [t for t in semantic_candidates if soup.find(t) is not None]

    # Images
    images: list[dict[str, Any]] = []
    for img in soup.find_all("img"):
        src = (img.get("src") or img.get("data-src") or "").strip()
        alt = img.get("alt")
        images.append(
            {
                "src": urljoin(page_url, src) if src else "",
                "has_alt_attr": alt is not None,
                "alt": (alt or "").strip() if alt is not None else "",
                "loading": (img.get("loading") or "").strip().lower(),
                "has_dimensions": bool(img.get("width") and img.get("height")),
                "has_srcset": bool(img.get("srcset")),
            }
        )
    picture_count = len(soup.find_all("picture"))

    # Links & social
    internal_links: list[dict[str, str]] = []
    external_links: list[dict[str, str]] = []
    social_links: dict[str, str] = {}
    social_domains = {
        "Facebook": ("facebook.com", "fb.com"),
        "Instagram": ("instagram.com",),
        "LinkedIn": ("linkedin.com",),
        "X / Twitter": ("twitter.com", "x.com"),
        "YouTube": ("youtube.com", "youtu.be"),
        "Telegram": ("t.me", "telegram.me"),
        "TikTok": ("tiktok.com",),
        "GitHub": ("github.com",),
    }

    for a in soup.find_all("a", href=True):
        href = str(a.get("href", "")).strip()
        if not href or href.startswith(("#", "javascript:", "mailto:", "tel:")):
            continue
        abs_url = urljoin(page_url, href)
        p = urlparse(abs_url)
        if p.scheme not in {"http", "https"}:
            continue
        anchor = a.get_text(" ", strip=True)[:120]
        host = (p.hostname or "").lower().removeprefix("www.")
        if host == root_domain:
            internal_links.append({"url": abs_url, "anchor": anchor})
        else:
            external_links.append({"url": abs_url, "anchor": anchor})
            for s_name, s_hosts in social_domains.items():
                if any(host == sh or host.endswith("." + sh) for sh in s_hosts):
                    social_links.setdefault(s_name, abs_url)

    # CTA & forms
    cta_regex = re.compile(
        r"(купити|замовити|спробувати|розпочати|реєстрац|отримати|зв.?язатися|залишити\s+заявку|"
        r"консультац|демо|підписатися|кошик|buy|order|get\s+started|sign\s*up|start\s+free|"
        r"contact|request\s+demo|subscribe|book\s+now|try\s+free)",
        re.I,
    )
    cta_samples: list[str] = []
    for elem in soup.find_all(["button", "a"]):
        cls = " ".join(elem.get("class") or []).lower()
        txt = elem.get_text(" ", strip=True)
        if not txt or len(txt) > 60:
            continue
        if cta_regex.search(txt) or (elem.name == "button") or any(
            k in cls for k in ("btn", "cta", "button")
        ):
            if txt not in cta_samples:
                cta_samples.append(txt)
            if len(cta_samples) >= 12:
                break

    forms_count = len(soup.find_all("form"))
    structured_lists_count = len(soup.find_all(["ul", "ol"]))
    tables_count = len(soup.find_all("table"))
    fixed_width_tables = sum(
        1
        for tbl in soup.find_all("table")
        if str(tbl.get("width", "")).isdigit() and int(str(tbl.get("width"))) > 420
    )
    deprecated_tags = len(soup.find_all(["font", "center", "marquee", "blink"]))

    # Visible text extraction (clone-like cleanup via decompose on a fresh parse or strip tags)
    text_soup = BeautifulSoup(html, "lxml")
    for tag in text_soup(["script", "style", "noscript", "svg", "template"]):
        tag.decompose()
    paragraphs = [
        p.get_text(" ", strip=True)
        for p in text_soup.find_all("p")
        if p.get_text(" ", strip=True)
    ]
    visible_text = text_soup.get_text(" ", strip=True)
    visible_text = re.sub(r"\s+", " ", visible_text).strip()
    words = re.findall(r"[A-Za-zА-Яа-яІіЇїЄєҐґ0-9'-]{2,}", visible_text)

    if text_soup.find("time"):
        has_date_meta = True

    return {
        "title": title,
        "meta_description": meta_description,
        "canonical": canonical,
        "robots_meta": robots_meta,
        "html_lang": html_lang,
        "viewport": viewport,
        "og_tags": og_tags,
        "twitter_tags": twitter_tags,
        "hreflang_tags": hreflang_tags,
        "favicon_present": favicon_present,
        "manifest_present": manifest_present,
        "apple_touch_icon_present": apple_touch_icon_present,
        "headings": ordered_headings,
        "visible_text": visible_text[:100_000],
        "word_count": len(words),
        "paragraphs": paragraphs[:200],
        "internal_links": internal_links,
        "external_links": external_links,
        "images": images,
        "picture_count": picture_count,
        "json_ld": json_ld_blocks,
        "has_microdata": has_microdata,
        "semantic_tags": semantic_tags,
        "head_blocking_scripts": head_blocking_scripts,
        "head_blocking_styles": head_blocking_styles,
        "async_defer_scripts": async_defer_scripts,
        "total_scripts": total_scripts,
        "total_stylesheets": len(stylesheet_urls),
        "stylesheet_urls": stylesheet_urls[:10],
        "resource_hints_count": resource_hints_count,
        "inline_css_has_media": inline_css_has_media,
        "inline_css_has_flex_grid": inline_css_has_flex_grid,
        "fixed_width_tables": fixed_width_tables,
        "deprecated_tags": deprecated_tags,
        "analytics_tools": sorted(analytics_found),
        "cta_samples": cta_samples,
        "forms_count": forms_count,
        "social_links": social_links,
        "meta_verifications": meta_verifications,
        "structured_lists_count": structured_lists_count,
        "tables_count": tables_count,
        "has_author_meta": has_author_meta,
        "has_date_meta": has_date_meta,
        "raw_html_len": len(html),
    }


async def parse_html_document(html: str, page_url: str, root_domain: str) -> dict[str, Any]:
    """Async wrapper around BeautifulSoup HTML parsing."""
    return parse_html_document_sync(html, page_url, root_domain)


async def inspect_stylesheets(
    stylesheet_urls: list[str],
    root_domain: str,
    client: Optional[httpx.AsyncClient] = None,
) -> dict[str, Any]:
    """Fetch up to 2 primary same-origin CSS files to detect @media queries and flex/grid."""
    same_origin = [
        u
        for u in stylesheet_urls
        if (urlparse(u).hostname or "").lower().removeprefix("www.") == root_domain
    ][:2]
    if not same_origin:
        return {"inspected": 0, "media_queries": 0, "has_flex_grid": False}

    async def _fetch_css(c: httpx.AsyncClient, url: str) -> str:
        try:
            r = await c.get(url, headers=_default_headers())
            if r.status_code == 200:
                return r.text[:250_000]
        except Exception:
            pass
        return ""

    if client is not None:
        texts = await asyncio.gather(*[_fetch_css(client, u) for u in same_origin])
    else:
        async with httpx.AsyncClient(timeout=4.0, follow_redirects=True) as owned:
            texts = await asyncio.gather(*[_fetch_css(owned, u) for u in same_origin])

    combined = "\n".join(t for t in texts if t)
    media_count = len(re.findall(r"@media\b", combined, re.I))
    has_flex_grid = bool(
        re.search(r"display\s*:\s*(flex|grid|inline-flex|inline-grid)", combined, re.I)
    )
    return {
        "inspected": sum(1 for t in texts if t),
        "media_queries": media_count,
        "has_flex_grid": has_flex_grid,
    }


async def check_external_presence(domain: str) -> dict[str, Any]:
    """Query sanctioned public endpoints (DoH DNS TXT, Wayback CDX, Common Crawl) safely."""
    result: dict[str, Any] = {
        "dns_verifications": [],
        "wayback_snapshots": 0,
        "wayback_last_seen": None,
        "common_crawl_found": False,
        "common_crawl_index": None,
        "errors": [],
    }

    async with httpx.AsyncClient(timeout=settings.external_api_timeout) as client:

        async def _check_dns_txt() -> None:
            try:
                resp = await client.get(
                    "https://cloudflare-dns.com/dns-query",
                    params={"name": domain, "type": "TXT"},
                    headers={"Accept": "application/dns-json"},
                )
                if resp.status_code == 200:
                    data = resp.json()
                    for ans in data.get("Answer", []) or []:
                        val = str(ans.get("data", "")).strip('" ')
                        for prefix in VERIFICATION_PREFIXES:
                            if prefix in val.lower():
                                provider = prefix.rstrip("=_")
                                if provider not in result["dns_verifications"]:
                                    result["dns_verifications"].append(provider)
            except Exception as exc:
                result["errors"].append(f"DoH DNS TXT: {exc}")

        async def _check_wayback() -> None:
            try:
                resp = await client.get(
                    "https://web.archive.org/cdx/search/cdx",
                    params={
                        "url": domain,
                        "output": "json",
                        "limit": "5",
                        "fl": "timestamp,statuscode",
                        "collapse": "timestamp:6",
                    },
                )
                if resp.status_code == 200:
                    rows = resp.json()
                    if isinstance(rows, list) and len(rows) > 1:
                        entries = rows[1:]
                        result["wayback_snapshots"] = len(entries)
                        ts = str(entries[-1][0])
                        if len(ts) >= 8:
                            result["wayback_last_seen"] = f"{ts[0:4]}-{ts[4:6]}-{ts[6:8]}"
                        else:
                            result["wayback_last_seen"] = ts
            except Exception as exc:
                result["errors"].append(f"Wayback CDX: {exc}")

        async def _check_common_crawl() -> None:
            try:
                coll_resp = await client.get("https://index.commoncrawl.org/collinfo.json")
                if coll_resp.status_code != 200:
                    return
                collections = coll_resp.json()
                if not isinstance(collections, list) or not collections:
                    return
                latest = collections[0]
                cdx_api = latest.get("cdx-api")
                index_id = latest.get("id")
                if not cdx_api:
                    return
                q_resp = await client.get(
                    cdx_api,
                    params={"url": f"{domain}/*", "output": "json", "limit": "2"},
                )
                if q_resp.status_code == 200 and q_resp.text.strip():
                    result["common_crawl_found"] = True
                    result["common_crawl_index"] = index_id
            except Exception as exc:
                result["errors"].append(f"Common Crawl: {exc}")

        await asyncio.gather(_check_dns_txt(), _check_wayback(), _check_common_crawl())

    return result


async def analyze_domain_authority(domain: str) -> dict[str, Any]:
    """Collect off-page domain authority, Tranco rank, RDAP age, and referring domains from open APIs."""
    result: dict[str, Any] = {
        "tranco_rank": None,
        "open_pagerank": None,
        "registered_date": None,
        "domain_age_years": None,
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
    wiki_headers = {
        "User-Agent": "CourseworkSEOAgent/1.0 (https://example.org/coursework; student@example.org)"
    }

    async with httpx.AsyncClient(
        timeout=settings.external_api_timeout,
        follow_redirects=True,
        headers=wiki_headers,
    ) as client:

        async def _check_rdap() -> None:
            try:
                resp = await client.get(f"https://rdap.org/domain/{domain}")
                if resp.status_code != 200:
                    return
                data = resp.json()
                sec = data.get("secureDNS") or {}
                result["dnssec_enabled"] = bool(sec.get("delegationSigned"))

                for ev in data.get("events", []) or []:
                    if str(ev.get("eventAction", "")).lower() == "registration":
                        dt_raw = str(ev.get("eventDate", ""))
                        if len(dt_raw) >= 10:
                            result["registered_date"] = dt_raw[:10]
                            try:
                                reg_dt = datetime.fromisoformat(dt_raw.replace("Z", "+00:00"))
                                age = (datetime.now(timezone.utc) - reg_dt).days / 365.25
                                result["domain_age_years"] = round(max(0.0, age), 1)
                            except ValueError:
                                pass
                        break

                for ent in data.get("entities", []) or []:
                    roles = [str(r).lower() for r in (ent.get("roles") or [])]
                    if "registrar" in roles:
                        vcard = ent.get("vcardArray")
                        if isinstance(vcard, list) and len(vcard) > 1 and isinstance(vcard[1], list):
                            for item in vcard[1]:
                                if isinstance(item, list) and item[0] == "fn" and len(item) >= 4:
                                    result["registrar"] = str(item[3])[:120]
                                    break
                        if not result["registrar"] and ent.get("handle"):
                            result["registrar"] = str(ent["handle"])[:120]
                        break
            except Exception as exc:
                result["errors"].append(f"RDAP: {exc}")

        async def _check_tranco() -> None:
            try:
                resp = await client.get(f"https://tranco-list.eu/api/ranks/domain/{domain}")
                if resp.status_code == 200:
                    ranks = resp.json().get("ranks") or []
                    if ranks and isinstance(ranks[0], dict) and ranks[0].get("rank"):
                        result["tranco_rank"] = int(ranks[0]["rank"])
            except Exception as exc:
                result["errors"].append(f"Tranco: {exc}")

        async def _check_wikipedia(lang: str) -> None:
            try:
                resp = await client.get(
                    f"https://{lang}.wikipedia.org/w/api.php",
                    params={
                        "action": "query",
                        "list": "exturlusage",
                        "euquery": domain,
                        "eunamespace": "0",
                        "eulimit": "15",
                        "format": "json",
                    },
                )
                if resp.status_code != 200:
                    return
                data = resp.json()
                items = (data.get("query") or {}).get("exturlusage") or []
                seen_titles: set[str] = set()
                samples: list[dict[str, str]] = []
                for it in items:
                    title = str(it.get("title", "")).strip()
                    if not title or title in seen_titles:
                        continue
                    seen_titles.add(title)
                    if len(samples) < 5:
                        slug = quote(title.replace(" ", "_"), safe="/:@!$&'()*+,;=")
                        samples.append(
                            {
                                "title": title,
                                "url": f"https://{lang}.wikipedia.org/wiki/{slug}",
                            }
                        )
                # Note: Wikipedia returns up to 15 per page; if 'continue' exists, there are >= 15+
                count = len(items)
                if data.get("continue"):
                    count = max(count, 25)
                result[f"wikipedia_{lang}_links"] = count
                result[f"wikipedia_{lang}_samples"] = samples
            except Exception as exc:
                result["errors"].append(f"Wikipedia {lang}: {exc}")

        async def _check_hackernews() -> None:
            try:
                resp = await client.get(
                    "https://hn.algolia.com/api/v1/search",
                    params={
                        "query": domain,
                        "restrictSearchableAttributes": "url",
                        "hitsPerPage": "8",
                    },
                )
                if resp.status_code != 200:
                    return
                data = resp.json()
                nb_hits = int(data.get("nbHits") or 0)
                hits = data.get("hits") or []
                result["hackernews_mentions"] = max(nb_hits, len(hits))
                samples: list[dict[str, str]] = []
                for h in hits[:5]:
                    oid = h.get("objectID")
                    title = str(h.get("title") or h.get("url") or domain).strip()
                    if oid:
                        samples.append(
                            {
                                "title": title[:120],
                                "url": f"https://news.ycombinator.com/item?id={oid}",
                            }
                        )
                result["hackernews_samples"] = samples
            except Exception as exc:
                result["errors"].append(f"Hacker News: {exc}")

        async def _check_wayback_oldest() -> None:
            try:
                resp = await client.get(
                    "https://web.archive.org/cdx/search/cdx",
                    params={"url": domain, "output": "json", "limit": "1", "fl": "timestamp"},
                )
                if resp.status_code == 200:
                    rows = resp.json()
                    if isinstance(rows, list) and len(rows) > 1:
                        ts = str(rows[1][0])
                        if len(ts) >= 4 and ts[:4].isdigit():
                            result["wayback_first_year"] = int(ts[:4])
            except Exception as exc:
                result["errors"].append(f"Wayback age: {exc}")

        async def _check_open_pagerank() -> None:
            if not settings.openpagerank_api_key:
                return
            try:
                resp = await client.get(
                    "https://openpagerank.com/api/v1.0/getPageRank",
                    params={"domains[]": domain},
                    headers={"API-OPR": settings.openpagerank_api_key},
                )
                if resp.status_code == 200:
                    items = resp.json().get("response") or []
                    if items and items[0].get("page_rank_decimal") is not None:
                        result["open_pagerank"] = float(items[0]["page_rank_decimal"])
            except Exception as exc:
                result["errors"].append(f"OpenPageRank: {exc}")

        await asyncio.gather(
            _check_rdap(),
            _check_tranco(),
            _check_wikipedia("en"),
            _check_wikipedia("uk"),
            _check_hackernews(),
            _check_wayback_oldest(),
            _check_open_pagerank(),
        )

    if result["domain_age_years"] is None and result["wayback_first_year"]:
        years = max(0.0, datetime.now(timezone.utc).year - result["wayback_first_year"])
        result["domain_age_years"] = round(float(years), 1)

    return result


async def search_seo_knowledge(query: str, top_k: int = 3) -> list[dict[str, Any]]:
    """Hybrid BM25 + Vector RRF knowledge search returning grounded chunk citations."""
    from app.rag.hybrid_search import get_knowledge_base

    kb = get_knowledge_base()
    hits = kb.search(query, top_k=top_k, mode="hybrid")
    return [
        {
            "doc_id": h.doc_id,
            "chunk_id": h.chunk_id,
            "title": h.title,
            "excerpt": h.excerpt,
            "rrf_score": h.rrf_score,
            "bm25_score": h.bm25_score,
            "vector_score": h.vector_score,
        }
        for h in hits
    ]


def create_default_tool_registry() -> ToolRegistry:
    """Create and populate the default ToolRegistry used by all agents."""
    registry = ToolRegistry()
    registry.register(
        AgentTool(
            name="normalize_and_validate_url",
            description="Валідація та нормалізація домену або URL з перевіркою SSRF.",
            parameters_schema={"raw_domain": "string"},
            handler=normalize_and_validate_url,
            category="network",
        )
    )
    registry.register(
        AgentTool(
            name="fetch_page",
            description="Завантаження HTML-сторінки з вимірюванням TTFB, часу завантаження та заголовків.",
            parameters_schema={"url": "string"},
            handler=fetch_page,
            category="crawler",
        )
    )
    registry.register(
        AgentTool(
            name="fetch_site_files",
            description="Отримання robots.txt, sitemap.xml та llms.txt цільового домену.",
            parameters_schema={"origin": "string"},
            handler=fetch_site_files,
            category="crawler",
        )
    )
    registry.register(
        AgentTool(
            name="crawl_internal_pages",
            description="Асинхронний мультисторінковий краулінг внутрішніх сторінок домену.",
            parameters_schema={"max_pages": "integer"},
            handler=crawl_internal_pages,
            category="crawler",
        )
    )
    registry.register(
        AgentTool(
            name="parse_html_document",
            description="Поглиблений DOM-парсинг мета-тегів, заголовків, зображень, скриптів, JSON-LD і тексту.",
            parameters_schema={"page_url": "string"},
            handler=parse_html_document,
            category="parser",
        )
    )
    registry.register(
        AgentTool(
            name="inspect_stylesheets",
            description="Інспекція первинних CSS-файлів для перевірки @media запитів та Flexbox/Grid.",
            parameters_schema={"stylesheet_urls": "list[string]"},
            handler=inspect_stylesheets,
            category="performance",
        )
    )
    registry.register(
        AgentTool(
            name="check_external_presence",
            description="Перевірка присутності домену через DoH DNS TXT, Wayback Machine CDX та Common Crawl.",
            parameters_schema={"domain": "string"},
            handler=check_external_presence,
            category="search",
        )
    )
    registry.register(
        AgentTool(
            name="analyze_domain_authority",
            description="Збір сигналів Domain Rating і Referring Domains через RDAP, Tranco, Wikipedia EN/UK та Hacker News.",
            parameters_schema={"domain": "string"},
            handler=analyze_domain_authority,
            category="authority",
        )
    )
    registry.register(
        AgentTool(
            name="search_seo_knowledge",
            description="Гібридний пошук (BM25 + Vector + RRF k=60) у базі знань стандартів SEO/GEO/безпеки з цитуванням chunk_id.",
            parameters_schema={"query": "string", "top_k": "integer"},
            handler=search_seo_knowledge,
            category="rag",
        )
    )
    return registry
