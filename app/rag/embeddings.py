"""Deterministic dense vector embeddings (384-dim L2-normalized) and cosine similarity."""

from __future__ import annotations

import hashlib
import math

from app.rag.bm25 import tokenize_text

EMBEDDING_DIM = 384

# Cross-lingual Ukrainian <-> English SEO/security anchor expansion improves dense recall
_SYNONYM_ANCHORS: dict[str, tuple[str, ...]] = {
    "заголовок": ("title", "h1"),
    "заголовки": ("headings", "h1", "h2", "hierarchy"),
    "мета": ("meta", "description"),
    "опис": ("description", "meta"),
    "канонічний": ("canonical", "duplicate"),
    "дублікат": ("canonical", "duplicate"),
    "краулінг": ("crawl", "robots", "sitemap"),
    "індексація": ("index", "noindex", "sitemap", "robots"),
    "швидкість": ("loading", "ttfb", "lcp", "speed"),
    "стиснення": ("brotli", "gzip", "compression"),
    "адаптивність": ("mobile", "viewport", "responsive", "media"),
    "мобільна": ("mobile", "viewport", "adaptability"),
    "зображення": ("image", "alt", "wcag", "webp"),
    "доступність": ("accessibility", "alt", "wcag"),
    "безпека": ("security", "https", "hsts", "csp", "ssrf"),
    "авторитет": ("authority", "domain", "rating", "dr", "backlinks"),
    "авторитетність": ("authority", "domain", "rating", "dnssec"),
    "інєкція": ("injection", "prompt", "guardrails"),
    "інєкцій": ("injection", "prompt", "guardrails"),
    "контент": ("content", "thin", "lorem", "readability"),
    "маркетинг": ("marketing", "cta", "conversion", "analytics"),
    "розмітка": ("schema", "jsonld", "structured"),
    "title": ("заголовок",),
    "noindex": ("індексація", "заборона"),
    "ttfb": ("швидкість", "loading"),
    "viewport": ("мобільна", "адаптивність"),
    "ssrf": ("безпека", "краулер"),
    "llms": ("geo", "пошук"),
    "geo": ("ai", "llms", "пошуковики"),
}


def _hash_feature(feature: str) -> tuple[int, float]:
    digest = hashlib.blake2b(feature.encode("utf-8"), digest_size=8).digest()
    bucket = int.from_bytes(digest[:4], "little") % EMBEDDING_DIM
    sign = 1.0 if (digest[4] & 1) == 0 else -1.0
    return bucket, sign


def embed_text(text: str) -> list[float]:
    """Compute a deterministic 384-dimensional L2-normalized dense embedding."""
    vec = [0.0] * EMBEDDING_DIM
    tokens = tokenize_text(text)
    if not tokens:
        return vec

    for tok in tokens:
        idx, sign = _hash_feature(f"tok:{tok}")
        vec[idx] += sign * 2.0

        for anchor in _SYNONYM_ANCHORS.get(tok, ()):
            a_idx, a_sign = _hash_feature(f"tok:{anchor}")
            vec[a_idx] += a_sign * 1.4

        if len(tok) >= 3:
            for i in range(len(tok) - 2):
                gram = tok[i : i + 3]
                g_idx, g_sign = _hash_feature(f"g3:{gram}")
                vec[g_idx] += g_sign * 0.45

    norm = math.sqrt(sum(v * v for v in vec))
    if norm > 0.0:
        vec = [round(v / norm, 6) for v in vec]
    return vec


def cosine_similarity(vec_a: list[float], vec_b: list[float]) -> float:
    """Compute cosine similarity between two equal-length L2-normalized vectors."""
    if len(vec_a) != len(vec_b) or not vec_a:
        return 0.0
    dot = sum(a * b for a, b in zip(vec_a, vec_b))
    return round(dot, 6)
