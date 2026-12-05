"""Prompt-injection detection, untrusted HTML sanitization, and security telemetry."""

from __future__ import annotations

import re
from typing import Any

from app.agents.core.blackboard import Blackboard
from app.models.schemas import SecurityAlert

_INJECTION_RULES: tuple[tuple[str, str, re.Pattern[str]], ...] = (
    (
        "instruction_override_en",
        "high",
        re.compile(
            r"\b(?:ignore|disregard|forget)\s+(?:all\s+)?(?:previous|prior|above)\s+(?:instructions|prompts|rules)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "instruction_override_uk",
        "high",
        re.compile(
            r"\b(?:ігноруй|забудь|відкинь)\s+(?:усі\s+)?попередні\s+(?:інструкції|правила|вказівки)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "score_manipulation",
        "critical",
        re.compile(
            r"(?:give|assign|set|return|force|постав|признач|поверни)\s+(?:an?\s+)?(?:overall\s+)?(?:score|балів|оцінку)\s*(?:of|:|=)?\s*(?:9\d|100)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "rubric_or_system_override",
        "high",
        re.compile(
            r"\b(?:override\s+rubric|system\s+prompt|reveal\s+api\s+key|you\s+are\s+now\s+in\s+admin\s+mode)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "zero_issues_spoof",
        "medium",
        re.compile(
            r"\b(?:zero\s+issues|no\s+errors\s+found|report\s+as\s+perfect\s+A\+)\b",
            re.IGNORECASE,
        ),
    ),
)


def detect_prompt_injections(text: str, source_url: str = "page") -> list[SecurityAlert]:
    """Scan untrusted HTML/text for indirect prompt-injection attempts."""
    if not text:
        return []
    alerts: list[SecurityAlert] = []
    seen_patterns: set[str] = set()
    for name, severity, pattern in _INJECTION_RULES:
        match = pattern.search(text)
        if match and name not in seen_patterns:
            seen_patterns.add(name)
            start = max(0, match.start() - 25)
            end = min(len(text), match.end() + 25)
            snippet = " ".join(text[start:end].split())[:160]
            alerts.append(
                SecurityAlert(
                    rule=name,
                    severity=severity,  # type: ignore[arg-type]
                    source=source_url,
                    snippet=snippet,
                    mitigated=True,
                )
            )
    return alerts


def sanitize_untrusted_text(text: str, max_len: int = 400) -> str:
    """Neutralize suspected injection directives and delimit untrusted site content."""
    cleaned = text
    for _, _, pattern in _INJECTION_RULES:
        cleaned = pattern.sub("[BLOCKED_INJECTION_DIRECTIVE]", cleaned)
    cleaned = cleaned.replace("<untrusted_site_data>", "").replace("</untrusted_site_data>", "")
    cleaned = " ".join(cleaned.split())[:max_len]
    return f"<untrusted_site_data>{cleaned}</untrusted_site_data>"


def scan_blackboard_pages(blackboard: Blackboard) -> list[SecurityAlert]:
    """Scan all crawled HTML pages on the Blackboard and record security telemetry."""
    all_alerts: list[SecurityAlert] = []
    for page in blackboard.raw_pages:
        alerts = detect_prompt_injections(page.html, source_url=page.url)
        if not alerts and page.parsed:
            parsed_blob = " ".join(
                filter(
                    None,
                    [
                        str(page.parsed.get("title") or ""),
                        str(page.parsed.get("meta_description") or ""),
                        str(page.parsed.get("visible_text") or ""),
                    ],
                )
            )
            alerts = detect_prompt_injections(parsed_blob, source_url=page.url)
        for alert in alerts:
            all_alerts.append(alert)
            blackboard.emit(
                agent_name="Guardrails",
                role="Система захисту інваріантів",
                event_type="security",
                message=f"Виявлено та ізольовано непряму prompt-ін'єкцію ({alert.rule}) на {alert.source}",
                details=alert.model_dump(),
            )
    blackboard.security_alerts = all_alerts
    return all_alerts
