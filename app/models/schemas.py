"""Pydantic v2 schemas for requests, multi-agent traces, audit reports, and comparisons."""

from __future__ import annotations

from typing import Any, Literal, Optional

from pydantic import BaseModel, Field


class AuditRequest(BaseModel):
    """Input payload to start a new SEO & Marketing audit."""

    domain: str = Field(..., min_length=1, max_length=512, description="Домен або URL сайту")
    max_pages: int = Field(5, ge=1, le=20, description="Максимальна кількість сторінок для краулінгу")
    competitor_domain: Optional[str] = Field(None, max_length=512, description="Опціональний домен конкурента")
    llm_provider: Optional[Literal["auto", "local", "ollama", "gemini", "openai"]] = "auto"
    api_key: Optional[str] = Field(None, max_length=512, description="Опціональний API-ключ користувача")


class AgentTraceEvent(BaseModel):
    """Single observable event emitted by an agent onto the Blackboard."""

    id: str
    timestamp: str
    agent_name: str
    role: str
    event_type: Literal[
        "thought",
        "plan",
        "tool_call",
        "observation",
        "reflection",
        "handoff",
        "result",
        "security",
        "error",
    ]
    message: str
    details: dict[str, Any] = Field(default_factory=dict)
    duration_ms: Optional[float] = None


class ScoreBreakdown(BaseModel):
    """Normalized 0-100 scores across all evaluation dimensions."""

    overall: int = Field(0, ge=0, le=100)
    grade: str = "C"
    seo: int = Field(0, ge=0, le=100)
    geo: int = Field(0, ge=0, le=100)
    loading: int = Field(0, ge=0, le=100)
    adaptability: int = Field(0, ge=0, le=100)
    content_marketing: int = Field(0, ge=0, le=100)
    search_presence: int = Field(0, ge=0, le=100)
    domain_rating: int = Field(0, ge=0, le=100)


class MetaTagCheck(BaseModel):
    """Status and assessment of an individual HTML meta tag or head directive."""

    name: str
    value: Optional[str] = None
    status: Literal["ok", "warning", "error", "info"] = "info"
    length: int = 0
    recommended: str = ""
    note: str = ""


class HeadingNode(BaseModel):
    """Single heading tag in DOM order."""

    level: int
    text: str


class HeadingAudit(BaseModel):
    """Evaluation of H1-H6 heading hierarchy and naming quality."""

    h1_count: int = 0
    h1_texts: list[str] = Field(default_factory=list)
    counts_by_level: dict[str, int] = Field(default_factory=dict)
    hierarchy_valid: bool = True
    hierarchy_issues: list[str] = Field(default_factory=list)
    nodes: list[HeadingNode] = Field(default_factory=list)


class ImageAudit(BaseModel):
    """Image accessibility and optimization audit across crawled pages."""

    total_images: int = 0
    with_alt: int = 0
    missing_alt: int = 0
    empty_alt: int = 0
    alt_coverage_pct: float = 0.0
    lazy_loaded: int = 0
    modern_format_count: int = 0
    with_dimensions: int = 0
    sample_missing_alt_urls: list[str] = Field(default_factory=list)


class SecurityHeaderCheck(BaseModel):
    """Security and transport header evaluation."""

    name: str
    present: bool = False
    value: Optional[str] = None
    importance: str = ""


class SEOAnalysis(BaseModel):
    """Detailed Technical & On-Page SEO findings."""

    score: int = 0
    title: Optional[str] = None
    title_length: int = 0
    meta_description: Optional[str] = None
    meta_description_length: int = 0
    canonical_url: Optional[str] = None
    robots_meta: Optional[str] = None
    html_lang: Optional[str] = None
    favicon_present: bool = False
    https_enabled: bool = False
    clean_urls_ratio_pct: float = 100.0
    meta_checks: list[MetaTagCheck] = Field(default_factory=list)
    open_graph_tags: dict[str, str] = Field(default_factory=dict)
    twitter_tags: dict[str, str] = Field(default_factory=dict)
    headings: HeadingAudit = Field(default_factory=HeadingAudit)
    images: ImageAudit = Field(default_factory=ImageAudit)
    naming_issues: list[str] = Field(default_factory=list)
    generic_anchors_count: int = 0
    generic_anchors_samples: list[str] = Field(default_factory=list)
    semantic_tags_found: list[str] = Field(default_factory=list)
    semantic_tags_missing: list[str] = Field(default_factory=list)
    duplicate_titles: list[str] = Field(default_factory=list)
    duplicate_descriptions: list[str] = Field(default_factory=list)
    broken_internal_links: list[str] = Field(default_factory=list)
    internal_links_count: int = 0
    external_links_count: int = 0
    robots_txt_present: bool = False
    sitemap_xml_present: bool = False
    sitemap_urls_count: int = 0
    security_headers: list[SecurityHeaderCheck] = Field(default_factory=list)


class CategoryPrediction(BaseModel):
    """Predicted business/website category with confidence and matched signals."""

    category: str
    subcategory: str = ""
    confidence: int = Field(0, ge=0, le=100)
    signals: list[str] = Field(default_factory=list)
    runner_up: Optional[str] = None


class KeywordItem(BaseModel):
    """Extracted top keyword with frequency and density."""

    term: str
    count: int
    density_pct: float


class TextQualityMetrics(BaseModel):
    """Linguistic, readability, and copy quality indicators."""

    word_count: int = 0
    avg_words_per_page: float = 0.0
    sentence_count: int = 0
    avg_sentence_length: float = 0.0
    readability_score: int = 0
    readability_label: str = "Середня"
    lexical_diversity_ttr: float = 0.0
    text_to_html_ratio_pct: float = 0.0
    detected_languages: list[str] = Field(default_factory=list)
    has_lorem_ipsum: bool = False
    thin_content_pages: int = 0
    long_paragraphs_count: int = 0
    copy_issues: list[str] = Field(default_factory=list)
    top_keywords: list[KeywordItem] = Field(default_factory=list)


class MarketingSignals(BaseModel):
    """Conversion, analytics, and trust indicators for marketing evaluation."""

    cta_count: int = 0
    cta_samples: list[str] = Field(default_factory=list)
    forms_count: int = 0
    analytics_tools: list[str] = Field(default_factory=list)
    social_links: dict[str, str] = Field(default_factory=dict)
    trust_signals: list[str] = Field(default_factory=list)
    missing_marketing_signals: list[str] = Field(default_factory=list)


class ContentMarketingAnalysis(BaseModel):
    """Combined category classification, text quality, and marketing readiness."""

    score: int = 0
    category: CategoryPrediction
    text_quality: TextQualityMetrics = Field(default_factory=TextQualityMetrics)
    marketing: MarketingSignals = Field(default_factory=MarketingSignals)
    ai_copy_critique: Optional[str] = None


class BotAccessRule(BaseModel):
    """Access status for a specific crawler or AI bot in robots.txt."""

    bot_name: str
    owner: str
    allowed: bool
    rule_source: str = "robots.txt"
    note: str = ""


class StructuredDataSummary(BaseModel):
    """JSON-LD and microdata structured schema analysis."""

    json_ld_count: int = 0
    schema_types: list[str] = Field(default_factory=list)
    has_microdata: bool = False
    rich_schema_score: int = 0
    missing_recommended_schemas: list[str] = Field(default_factory=list)


class EEATSignals(BaseModel):
    """Experience, Expertise, Authoritativeness, Trustworthiness & AI citability signals."""

    has_author_info: bool = False
    has_publish_dates: bool = False
    has_about_page_link: bool = False
    has_contact_info: bool = False
    has_privacy_or_terms: bool = False
    faq_headings_count: int = 0
    structured_lists_count: int = 0
    tables_count: int = 0
    outbound_citations_count: int = 0
    citability_score: int = 0


class GeoLocalizationSignals(BaseModel):
    """Geo-targeting and multilingual localization signals."""

    html_lang: Optional[str] = None
    hreflang_tags: list[dict[str, str]] = Field(default_factory=list)
    og_locale: Optional[str] = None
    tld_country_hint: Optional[str] = None
    has_local_business_schema: bool = False
    has_address_or_phone: bool = False


class GEOAnalysis(BaseModel):
    """Generative Engine Optimization (AI Search) & Geo-Localization analysis."""

    score: int = 0
    llms_txt_present: bool = False
    llms_txt_url: Optional[str] = None
    llms_txt_preview: Optional[str] = None
    ai_bots: list[BotAccessRule] = Field(default_factory=list)
    structured_data: StructuredDataSummary = Field(default_factory=StructuredDataSummary)
    eeat: EEATSignals = Field(default_factory=EEATSignals)
    localization: GeoLocalizationSignals = Field(default_factory=GeoLocalizationSignals)
    geo_notes: list[str] = Field(default_factory=list)


class LoadingMetrics(BaseModel):
    """Network latency, payload weight, compression, caching, and render-blocking metrics."""

    score: int = 0
    ttfb_ms: float = 0.0
    total_load_ms: float = 0.0
    avg_page_load_ms: float = 0.0
    html_size_kb: float = 0.0
    http_version: str = "HTTP/1.1"
    compression_encoding: Optional[str] = None
    cache_control: Optional[str] = None
    etag_present: bool = False
    render_blocking_scripts: int = 0
    render_blocking_styles: int = 0
    async_or_defer_scripts: int = 0
    total_scripts: int = 0
    total_stylesheets: int = 0
    resource_hints_count: int = 0
    redirect_count: int = 0
    loading_issues: list[str] = Field(default_factory=list)


class AdaptabilityMetrics(BaseModel):
    """Mobile-friendliness, viewport, responsive CSS, and UX adaptability metrics."""

    score: int = 0
    viewport_present: bool = False
    viewport_content: Optional[str] = None
    viewport_valid: bool = False
    zoom_disabled: bool = False
    media_queries_count: int = 0
    uses_flexbox_or_grid: bool = False
    responsive_images_count: int = 0
    picture_elements_count: int = 0
    pwa_manifest_present: bool = False
    apple_touch_icon_present: bool = False
    fixed_width_tables_count: int = 0
    deprecated_tags_count: int = 0
    stylesheets_inspected: int = 0
    adaptability_issues: list[str] = Field(default_factory=list)


class PerformanceUXAnalysis(BaseModel):
    """Combined Loading and Adaptability metrics."""

    loading: LoadingMetrics = Field(default_factory=LoadingMetrics)
    adaptability: AdaptabilityMetrics = Field(default_factory=AdaptabilityMetrics)


class SearchEnginePresenceItem(BaseModel):
    """Presence, indexability, and verification evidence for a search engine or web index."""

    engine: str
    engine_type: Literal["search_engine", "web_corpus"] = "search_engine"
    status: Literal["confirmed", "indexable", "blocked", "unverified"] = "unverified"
    status_label_uk: str = "Не перевірено"
    bot_name: str = ""
    bot_allowed: Optional[bool] = None
    evidence: list[str] = Field(default_factory=list)
    live_search_url: str = ""


class SearchPresenceAnalysis(BaseModel):
    """Aggregate search engine presence & indexability evaluation."""

    score: int = 0
    global_noindex: bool = False
    dns_verifications: list[str] = Field(default_factory=list)
    meta_verifications: list[str] = Field(default_factory=list)
    wayback_snapshots: int = 0
    wayback_last_seen: Optional[str] = None
    common_crawl_found: bool = False
    common_crawl_index: Optional[str] = None
    engines: list[SearchEnginePresenceItem] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)


class ReferringSampleLink(BaseModel):
    """Sample referring article or thread linking to the analyzed domain."""

    title: str
    url: str


class ReferringDomainItem(BaseModel):
    """Confirmed referring domain with authority tier and sample backlink citations."""

    source_domain: str
    authority_tier: Literal["high", "medium", "community"] = "medium"
    backlinks_found: int = 0
    link_type: str = "editorial"
    sample_pages: list[ReferringSampleLink] = Field(default_factory=list)


class OutboundDomainItem(BaseModel):
    """External domain linked from the audited website."""

    domain: str
    links_count: int = 1


class DomainAuthorityAnalysis(BaseModel):
    """Domain Rating (DR), Referring Domains, domain age, and off-page trust metrics."""

    domain_rating: int = Field(0, ge=0, le=100)
    dr_label_uk: str = "Початковий"
    referring_domains_count: int = 0
    estimated_backlink_mentions: int = 0
    tranco_rank: Optional[int] = None
    open_pagerank: Optional[float] = None
    domain_age_years: Optional[float] = None
    registered_date: Optional[str] = None
    registrar: Optional[str] = None
    dnssec_enabled: bool = False
    wikipedia_en_links: int = 0
    wikipedia_uk_links: int = 0
    hackernews_mentions: int = 0
    referring_domains: list[ReferringDomainItem] = Field(default_factory=list)
    top_outbound_domains: list[OutboundDomainItem] = Field(default_factory=list)
    methodology_note: str = ""


class KnowledgeCitation(BaseModel):
    """Grounded citation linking a recommendation to an indexed knowledge-base chunk."""

    doc_id: str
    chunk_id: str
    title: str
    excerpt: str
    rrf_score: float = 0.0


class SecurityAlert(BaseModel):
    """Prompt-injection or security violation detected on untrusted site inputs."""

    rule: str
    severity: Literal["critical", "high", "medium", "low"] = "high"
    source: str
    snippet: str
    mitigated: bool = True


class LLMCallMetric(BaseModel):
    """Token, cost, and latency telemetry recorded for a single LLM invocation."""

    agent_name: str
    role: str
    provider: str
    model_id: str
    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0
    estimated_cost_usd: float = 0.0
    latency_ms: float = 0.0
    retries: int = 0
    error: Optional[str] = None


class LLMUsageSummary(BaseModel):
    """Aggregated token and cost telemetry across all agents in an audit."""

    calls_count: int = 0
    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0
    estimated_cost_usd: float = 0.0
    models_used: list[str] = Field(default_factory=list)
    calls: list[LLMCallMetric] = Field(default_factory=list)


class VerifierCheck(BaseModel):
    """Single deterministic or model-assisted verification invariant check."""

    name: str
    passed: bool
    details: str


class VerificationVerdict(BaseModel):
    """Fail-closed quality gate verdict emitted by AuditVerifierAgent."""

    passed: bool
    verdict: Literal["pass", "fail"]
    verifier_model: str
    checks: list[VerifierCheck] = Field(default_factory=list)
    issues: list[str] = Field(default_factory=list)
    stripped_invalid_citations: int = 0


class Recommendation(BaseModel):
    """Prioritized, actionable improvement recommendation."""

    id: str
    priority: Literal["critical", "high", "medium", "low"]
    category: str
    title: str
    description: str
    impact: str
    fix_steps: list[str] = Field(default_factory=list)
    code_snippet: Optional[str] = None
    source_agent: str
    citations: list[KnowledgeCitation] = Field(default_factory=list)


class CrawledPageSummary(BaseModel):
    """Compact summary of an individual crawled page."""

    url: str
    status_code: int
    load_time_ms: float
    size_kb: float
    title: Optional[str] = None
    meta_description: Optional[str] = None
    h1: Optional[str] = None
    word_count: int = 0
    issues_count: int = 0
    issues: list[str] = Field(default_factory=list)


class AuditReport(BaseModel):
    """Complete multi-agent SEO & Marketing audit report."""

    audit_id: str
    domain: str
    normalized_url: str
    created_at: str
    duration_seconds: float = 0.0
    status: Literal["running", "completed", "failed"] = "completed"
    error: Optional[str] = None
    reasoning_mode: Literal[
        "local_heuristic",
        "hybrid_ollama",
        "hybrid_gemini",
        "hybrid_openai",
    ] = "local_heuristic"
    executive_summary: str = ""
    scores: ScoreBreakdown = Field(default_factory=ScoreBreakdown)
    pages_crawled: int = 0
    pages: list[CrawledPageSummary] = Field(default_factory=list)
    seo: SEOAnalysis = Field(default_factory=SEOAnalysis)
    content_marketing: ContentMarketingAnalysis
    geo: GEOAnalysis = Field(default_factory=GEOAnalysis)
    performance_ux: PerformanceUXAnalysis = Field(default_factory=PerformanceUXAnalysis)
    search_presence: SearchPresenceAnalysis = Field(default_factory=SearchPresenceAnalysis)
    authority: DomainAuthorityAnalysis = Field(default_factory=DomainAuthorityAnalysis)
    recommendations: list[Recommendation] = Field(default_factory=list)
    security_alerts: list[SecurityAlert] = Field(default_factory=list)
    llm_usage: LLMUsageSummary = Field(default_factory=LLMUsageSummary)
    verification: Optional[VerificationVerdict] = None
    loop_stop_reason: str = "done"
    agent_trace: list[AgentTraceEvent] = Field(default_factory=list)
    agent_timings_ms: dict[str, float] = Field(default_factory=dict)


class HealthResponse(BaseModel):
    """Health check response contract for hosting and uptime monitors."""

    status: Literal["ok"] = "ok"
    version: str = "2.0.0"
    knowledge_chunks: int = 0
    timestamp: str


class KnowledgeSearchRequest(BaseModel):
    """Request payload for hybrid BM25 + vector RRF search."""

    query: str = Field(..., min_length=1, max_length=400)
    top_k: int = Field(5, ge=1, le=20)
    mode: Literal["hybrid", "bm25", "vector"] = "hybrid"


class KnowledgeSearchHit(BaseModel):
    """Single knowledge-base search result."""

    doc_id: str
    chunk_id: str
    title: str
    excerpt: str
    rrf_score: float
    bm25_score: float
    vector_score: float
    bm25_rank: Optional[int] = None
    vector_rank: Optional[int] = None


class KnowledgeSearchResponse(BaseModel):
    """Response payload for hybrid knowledge search."""

    query: str
    mode: str
    hits: list[KnowledgeSearchHit] = Field(default_factory=list)


class KnowledgeAskRequest(BaseModel):
    """Request payload for grounded knowledge Q&A with refusal."""

    query: str = Field(..., min_length=1, max_length=500)
    top_k: int = Field(3, ge=1, le=10)


class KnowledgeAskResponse(BaseModel):
    """Grounded Q&A answer with explicit refusal & injection protection flags."""

    query: str
    answered: bool
    refused: bool
    blocked_injection: bool
    answer: str
    citations: list[KnowledgeSearchHit] = Field(default_factory=list)


class AuditHistoryItem(BaseModel):
    """Lightweight history entry stored in and queried from SQLite."""

    id: str
    domain: str
    normalized_url: str
    category: str
    overall_score: int
    grade: str
    seo_score: int
    geo_score: int
    loading_score: int
    adaptability_score: int
    content_score: int
    search_score: int
    pages_crawled: int
    reasoning_mode: str
    created_at: str
    duration_seconds: float


class ComparisonDimension(BaseModel):
    """Side-by-side comparison on a single metric dimension."""

    key: str
    label_uk: str
    score_a: int
    score_b: int
    delta_a_minus_b: int
    winner: Literal["A", "B", "tie"]


class ComparisonReport(BaseModel):
    """Head-to-head comparison between two completed site audits."""

    audit_a: AuditReport
    audit_b: AuditReport
    dimensions: list[ComparisonDimension] = Field(default_factory=list)
    overall_winner: Literal["A", "B", "tie"]
    summary_uk: str
    key_advantages_a: list[str] = Field(default_factory=list)
    key_advantages_b: list[str] = Field(default_factory=list)
