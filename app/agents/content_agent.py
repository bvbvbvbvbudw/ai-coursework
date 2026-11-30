"""ContentMarketingAgent: classifies website SEO category, evaluates copy quality, keywords, and marketing readiness."""

from __future__ import annotations

import re
from collections import Counter
from typing import Any

from app.agents.core.base import BaseAgent
from app.agents.core.blackboard import Blackboard
from app.agents.core.llm import HybridReasoningEngine
from app.models.schemas import (
    CategoryPrediction,
    ContentMarketingAnalysis,
    KeywordItem,
    MarketingSignals,
    TextQualityMetrics,
)

STOPWORDS = {
    # English
    "the", "and", "for", "with", "that", "this", "from", "your", "you", "are", "was",
    "were", "have", "has", "had", "not", "but", "can", "all", "our", "out", "use",
    "about", "more", "will", "one", "get", "how", "what", "when", "who", "which",
    "into", "than", "then", "also", "been", "they", "their", "them", "its", "it's",
    "http", "https", "www", "com", "org",
    # Ukrainian
    "для", "та", "що", "це", "як", "про", "на", "до", "від", "при", "або", "але",
    "вже", "ще", "щоб", "коли", "якщо", "тому", "можна", "більше", "також", "вас",
    "наш", "наші", "ваш", "ваші", "вони", "вона", "він", "воно", "буде", "були",
    "бути", "є", "із", "за", "під", "над", "між", "без", "через", "після", "перед",
    "всі", "усі", "тут", "там", "де", "хто", "який", "яка", "яке", "які", "свої",
}

CATEGORY_TAXONOMY: dict[str, dict[str, Any]] = {
    "Інтернет-магазин (E-commerce)": {
        "subcategory": "Роздрібна / онлайн-торгівля",
        "schemas": {"Product", "Offer", "ItemList", "ShoppingCart"},
        "keywords": (
            "кошик", "купити", "ціна", "доставка", "оплата", "товар", "товари", "каталог",
            "знижка", "акція", "наявності", "замовлення", "cart", "checkout", "shop",
            "store", "price", "add to cart", "shipping", "product", "products", "buy now",
        ),
        "url_hints": ("/cart", "/checkout", "/shop", "/product", "/catalog", "/category"),
    },
    "SaaS / IT-продукт": {
        "subcategory": "Програмне забезпечення та хмарні сервіси",
        "schemas": {"SoftwareApplication", "WebApplication", "APIReference"},
        "keywords": (
            "api", "sdk", "cloud", "dashboard", "integration", "integrations", "pricing",
            "free trial", "saas", "workflow", "automation", "developer", "docs",
            "documentation", "platform", "тариф", "тарифи", "хмарний", "інтеграція",
            "автоматизація", "платформа", "документація", "демо",
        ),
        "url_hints": ("/pricing", "/docs", "/features", "/integrations", "/changelog", "/app"),
    },
    "Корпоративний сайт / B2B": {
        "subcategory": "Компанія, агенція або підприємство",
        "schemas": {"Organization", "Corporation", "LocalBusiness"},
        "keywords": (
            "про компанію", "наші клієнти", "партнери", "рішення", "кейси", "бізнес",
            "b2b", "послуги", "команда", "про нас", "about us", "solutions", "enterprise",
            "clients", "case studies", "company", "services", "partners",
        ),
        "url_hints": ("/about", "/services", "/cases", "/clients", "/contact", "/company"),
    },
    "Медіа / Блог / Новини": {
        "subcategory": "Контентний портал та публікації",
        "schemas": {"NewsArticle", "BlogPosting", "Article", "Blog"},
        "keywords": (
            "новини", "стаття", "статті", "блог", "редакція", "читати", "журнал",
            "аналітика", "коментарі", "автор", "публікація", "news", "blog", "article",
            "articles", "editorial", "author", "published", "magazine", "stories",
        ),
        "url_hints": ("/news", "/blog", "/articles", "/posts", "/tag", "/author"),
    },
    "Освіта / EdTech": {
        "subcategory": "Курси, навчання та академії",
        "schemas": {"Course", "EducationalOrganization", "LearningResource"},
        "keywords": (
            "курс", "курси", "навчання", "школа", "академія", "університет", "студент",
            "лекція", "програма", "сертифікат", "course", "courses", "learning",
            "academy", "university", "tutorial", "curriculum", "certificate", "students",
        ),
        "url_hints": ("/courses", "/learn", "/academy", "/lessons", "/syllabus"),
    },
    "Сервіс / Послуги": {
        "subcategory": "Локальні або професійні послуги",
        "schemas": {"Service", "ProfessionalService", "LocalBusiness"},
        "keywords": (
            "запис", "консультація", "майстер", "ремонт", "сервіс", "прайс", "відгуки",
            "графік роботи", "адреса", "телефон", "appointment", "booking", "consultation",
            "service", "repair", "reviews", "schedule",
        ),
        "url_hints": ("/booking", "/services", "/price", "/reviews", "/contacts"),
    },
    "Портфоліо / Лендінг": {
        "subcategory": "Персональний бренд або промо-сторінка",
        "schemas": {"Person", "CreativeWork", "ProfilePage"},
        "keywords": (
            "портфоліо", "проєкти", "проекти", "резюме", "дизайнер", "розробник",
            "мої роботи", "portfolio", "projects", "work", "resume", "cv", "hire me",
        ),
        "url_hints": ("/portfolio", "/work", "/projects", "/resume"),
    },
    "Довідковий / Державний / Документаційний портал": {
        "subcategory": "Інформаційна база, довідка або інституція",
        "schemas": {"GovernmentOrganization", "TechArticle", "FAQPage", "Dataset"},
        "keywords": (
            "довідка", "закон", "реєстр", "міністерство", "державний", "портал",
            "інструкція", "енциклопедія", "reference", "documentation", "manual",
            "specification", "government", "official", "example", "domain", "wiki",
        ),
        "url_hints": ("/wiki", "/reference", "/manual", "/guide", "/faq", "/help"),
    },
}


class ContentMarketingAgent(BaseAgent):
    name = "ContentMarketingAgent"
    role = "Агент контенту та маркетингу"
    goal = "Визначити SEO-категорію сайту, якість текстів і маркетингову готовність до конверсій."
    allowed_tools = ()

    def __init__(self, registry, llm_engine: HybridReasoningEngine | None = None) -> None:
        super().__init__(registry)
        self.llm_engine = llm_engine or HybridReasoningEngine()

    async def perceive(self, blackboard: Blackboard) -> dict[str, Any]:
        total_words = sum(pg.parsed.get("word_count", 0) for pg in blackboard.raw_pages)
        return {
            "summary": f"Оцінка категорії та контенту ({total_words} слів на {len(blackboard.raw_pages)} стор.)",
            "total_words": total_words,
            "pages": len(blackboard.raw_pages),
        }

    async def plan(self, blackboard: Blackboard, perception: dict[str, Any]) -> str:
        return (
            "1) Класифікувати тематику / SEO-категорію сайту за DOM, JSON-LD, URL та лексикою; "
            "2) Оцінити якість текстів (читабельність, лексичне різноманіття, ключові слова, спам/Lorem); "
            "3) Виявити маркетингові сигнали (CTA, аналітика, форми, соцмережі, довіра); "
            "4) За наявності API-ключа додатково збагатити оцінку через LLM."
        )

    def _classify_category(self, blackboard: Blackboard) -> CategoryPrediction:
        home = blackboard.raw_pages[0]
        p = home.parsed
        combined_text = " ".join(
            [
                p.get("title") or "",
                p.get("meta_description") or "",
                " ".join(h["text"] for h in p.get("headings", [])),
                " ".join(pg.parsed.get("visible_text", "")[:4000] for pg in blackboard.raw_pages[:3]),
            ]
        ).lower()

        all_links = [lk.get("url", "").lower() for lk in p.get("internal_links", [])]
        schema_types = set()
        for ld in p.get("json_ld", []):
            t = ld.get("@type")
            if isinstance(t, list):
                schema_types.update(str(x) for x in t)
            elif isinstance(t, str):
                schema_types.add(t)

        scores: dict[str, float] = {}
        matched_signals: dict[str, list[str]] = {}

        for cat_name, spec in CATEGORY_TAXONOMY.items():
            cat_score = 0.0
            signals: list[str] = []

            hit_schemas = schema_types & spec["schemas"]
            if hit_schemas:
                cat_score += len(hit_schemas) * 18.0
                signals.append(f"JSON-LD: {', '.join(sorted(hit_schemas))}")

            kw_hits = [kw for kw in spec["keywords"] if kw in combined_text]
            if kw_hits:
                cat_score += min(45.0, len(kw_hits) * 5.0)
                signals.append(f"Ключові маркери: {', '.join(kw_hits[:5])}")

            url_hits = [h for h in spec["url_hints"] if any(h in u for u in all_links)]
            if url_hits:
                cat_score += min(25.0, len(url_hits) * 7.0)
                signals.append(f"URL-структура: {', '.join(url_hits[:4])}")

            scores[cat_name] = cat_score
            matched_signals[cat_name] = signals

        ranked = sorted(scores.items(), key=lambda x: x[1], reverse=True)
        best_cat, best_score = ranked[0]
        runner_up = ranked[1][0] if len(ranked) > 1 and ranked[1][1] > 0 else None

        if best_score <= 5:
            best_cat = "Корпоративний сайт / Інформаційний ресурс"
            confidence = 45
            signals = ["Базова структура інформаційного веб-ресурсу"]
            subcat = "Загальна категорія"
        else:
            total_top = best_score + (ranked[1][1] if len(ranked) > 1 else 0) + 15.0
            confidence = max(42, min(96, round((best_score / total_top) * 100)))
            signals = matched_signals[best_cat]
            subcat = CATEGORY_TAXONOMY[best_cat]["subcategory"]

        return CategoryPrediction(
            category=best_cat,
            subcategory=subcat,
            confidence=confidence,
            signals=signals[:6],
            runner_up=runner_up,
        )

    def _analyze_text_quality(self, blackboard: Blackboard) -> tuple[TextQualityMetrics, float]:
        texts = [pg.parsed.get("visible_text", "") for pg in blackboard.raw_pages if pg.parsed.get("visible_text")]
        full_text = " ".join(texts)
        words_raw = re.findall(r"[A-Za-zА-Яа-яІіЇїЄєҐґ0-9'-]{2,}", full_text)
        total_words = len(words_raw)
        avg_words = round(total_words / max(1, len(blackboard.raw_pages)), 1)

        sentences = [s.strip() for s in re.split(r"[.!?]+", full_text) if len(s.strip()) > 3]
        sentence_count = len(sentences)
        avg_sentence_len = round(total_words / max(1, sentence_count), 1)

        # Lexical diversity (Type-Token Ratio on a 1000-word window to avoid length bias)
        sample_words = [w.lower() for w in words_raw[:1000]]
        ttr = round(len(set(sample_words)) / max(1, len(sample_words)), 3)

        # Readability heuristic (0-100): ideal avg sentence length 11-20 words
        if total_words < 30:
            readability = 35
            r_label = "Недостатньо тексту"
        else:
            penalty = abs(avg_sentence_len - 15.5) * 2.5
            readability = max(20, min(98, round(95 - penalty)))
            if readability >= 75:
                r_label = "Висока (легко читається)"
            elif readability >= 50:
                r_label = "Середня"
            else:
                r_label = "Складна (довгі речення)"

        # Text-to-HTML ratio on homepage
        home_p = blackboard.raw_pages[0].parsed
        raw_len = max(1, home_p.get("raw_html_len", 1))
        text_ratio = round((len(home_p.get("visible_text", "")) / raw_len) * 100.0, 1)

        # Language detection
        cyrillic_chars = len(re.findall(r"[А-Яа-яІіЇїЄєҐґ]", full_text))
        uk_specific = len(re.findall(r"[ІіЇїЄєҐґ]", full_text))
        latin_chars = len(re.findall(r"[A-Za-z]", full_text))
        langs: list[str] = []
        if cyrillic_chars > 30:
            langs.append("Українська" if uk_specific > 0 or (home_p.get("html_lang") or "").lower().startswith("uk") else "Кирилиця")
        if latin_chars > 30:
            langs.append("Англійська")
        if not langs and home_p.get("html_lang"):
            langs.append(str(home_p.get("html_lang")))

        has_lorem = "lorem ipsum" in full_text.lower()
        thin_pages = sum(1 for pg in blackboard.raw_pages if pg.parsed.get("word_count", 0) < 200)
        long_paragraphs = sum(
            1
            for pg in blackboard.raw_pages
            for par in pg.parsed.get("paragraphs", [])
            if len(par.split()) > 120
        )

        # Top keywords
        filtered_tokens = [
            w.lower()
            for w in words_raw
            if len(w) >= 3 and w.lower() not in STOPWORDS and not w.isdigit()
        ]
        counts = Counter(filtered_tokens)
        top_keywords = [
            KeywordItem(
                term=term,
                count=cnt,
                density_pct=round((cnt / max(1, total_words)) * 100.0, 2),
            )
            for term, cnt in counts.most_common(10)
        ]

        copy_issues: list[str] = []
        if has_lorem:
            copy_issues.append("Виявлено шаблонний текст 'Lorem ipsum'!")
        if thin_pages > 0:
            copy_issues.append(f"Сторінок зі слабким текстовим наповненням (< 200 слів): {thin_pages}.")
        if long_paragraphs > 0:
            copy_issues.append(f"Занадто довгих абзаців (> 120 слів): {long_paragraphs} — варто розбити підзаголовками.")
        if text_ratio < 8.0:
            copy_issues.append(f"Низьке співвідношення тексту до HTML ({text_ratio}%).")

        # Subscore (0-55 pts)
        t_score = 0.0
        if avg_words >= 400:
            t_score += 22.0
        elif avg_words >= 200:
            t_score += 15.0
        elif avg_words >= 80:
            t_score += 9.0
        else:
            t_score += 3.0

        t_score += (readability / 100.0) * 15.0
        t_score += min(10.0, ttr * 18.0)
        t_score += min(8.0, (text_ratio / 20.0) * 8.0)
        if has_lorem:
            t_score -= 18.0

        metrics = TextQualityMetrics(
            word_count=total_words,
            avg_words_per_page=avg_words,
            sentence_count=sentence_count,
            avg_sentence_length=avg_sentence_len,
            readability_score=readability,
            readability_label=r_label,
            lexical_diversity_ttr=ttr,
            text_to_html_ratio_pct=text_ratio,
            detected_languages=langs,
            has_lorem_ipsum=has_lorem,
            thin_content_pages=thin_pages,
            long_paragraphs_count=long_paragraphs,
            copy_issues=copy_issues,
            top_keywords=top_keywords,
        )
        return metrics, max(0.0, min(55.0, t_score))

    def _analyze_marketing(self, blackboard: Blackboard) -> tuple[MarketingSignals, float]:
        ctas: list[str] = []
        forms_total = 0
        analytics: set[str] = set()
        social: dict[str, str] = {}
        combined_text = ""

        for pg in blackboard.raw_pages:
            p = pg.parsed
            for c in p.get("cta_samples", []):
                if c not in ctas:
                    ctas.append(c)
            forms_total += p.get("forms_count", 0)
            analytics.update(p.get("analytics_tools", []))
            for s_k, s_v in p.get("social_links", {}).items():
                social.setdefault(s_k, s_v)
            combined_text += " " + p.get("visible_text", "")[:4000]

        low_txt = combined_text.lower()
        trust_signals: list[str] = []
        if re.search(r"[\w.+-]+@[\w-]+\.[\w.-]+", combined_text):
            trust_signals.append("Email-контакт на сторінці")
        if re.search(r"(\+?\d[\d\s\-()]{8,}\d)", combined_text):
            trust_signals.append("Номер телефону")
        if any(k in low_txt for k in ("privacy", "політика конфіденційності", "terms", "умови використання")):
            trust_signals.append("Політика конфіденційності / Умови")
        if any(k in low_txt for k in ("відгуки", "reviews", "testimonials", "клієнти", "trusted by")):
            trust_signals.append("Соціальний доказ (відгуки / клієнти)")
        if forms_total > 0:
            trust_signals.append(f"Інтерактивні форми ({forms_total})")

        missing: list[str] = []
        if not ctas:
            missing.append("Не виявлено чітких закликів до дії (CTA-кнопок)")
        if not analytics:
            missing.append("Не виявлено систем веб-аналітики (GA4 / GTM / Clarity / Plausible)")
        if not social:
            missing.append("Відсутні посилання на соціальні мережі бренду")
        if not trust_signals:
            missing.append("Недостатньо сигналів довіри (контакти, відгуки, політика конфіденційності)")

        m_score = 0.0
        m_score += min(15.0, len(ctas) * 4.0)
        m_score += 10.0 if analytics else 0.0
        m_score += min(8.0, len(social) * 3.0)
        m_score += min(12.0, len(trust_signals) * 3.5)

        return (
            MarketingSignals(
                cta_count=len(ctas),
                cta_samples=ctas[:10],
                forms_count=forms_total,
                analytics_tools=sorted(analytics),
                social_links=social,
                trust_signals=trust_signals,
                missing_marketing_signals=missing,
            ),
            min(45.0, m_score),
        )

    async def execute(
        self, blackboard: Blackboard, perception: dict[str, Any]
    ) -> ContentMarketingAnalysis:
        category = self._classify_category(blackboard)
        text_quality, text_score = self._analyze_text_quality(blackboard)
        marketing, mkt_score = self._analyze_marketing(blackboard)

        total_score = max(0, min(100, round(text_score + mkt_score)))
        ai_critique: str | None = None

        # Optional hybrid LLM enrichment
        home_p = blackboard.raw_pages[0].parsed
        llm_data, mode, err = await self.llm_engine.generate_json(
            system_prompt=(
                "Ти старший SEO- та маркетинг-стратег. Відповідай суворо у JSON з ключами: "
                "category_refinement (рядок або null) та copy_critique (короткий аналіз якості "
                "тексту, назви та маркетингової переконливості українською, до 3 речень)."
            ),
            user_payload={
                "domain": blackboard.domain,
                "title": home_p.get("title"),
                "meta_description": home_p.get("meta_description"),
                "predicted_category": category.category,
                "word_count": text_quality.word_count,
                "top_keywords": [k.term for k in text_quality.top_keywords[:6]],
                "cta_samples": marketing.cta_samples[:5],
                "sample_text": home_p.get("visible_text", "")[:1500],
            },
            requested_provider=blackboard.llm_provider,
            request_api_key=blackboard.api_key,
        )
        if llm_data:
            blackboard.reasoning_mode = mode
            if llm_data.get("category_refinement"):
                category.subcategory = str(llm_data["category_refinement"])[:120]
            if llm_data.get("copy_critique"):
                ai_critique = str(llm_data["copy_critique"])[:600]
        elif err:
            blackboard.emit(
                agent_name=self.name,
                role=self.role,
                event_type="observation",
                message=f"Зовнішній LLM недоступний ({err}); використано локальний алгоритм оцінки.",
            )

        return ContentMarketingAnalysis(
            score=total_score,
            category=category,
            text_quality=text_quality,
            marketing=marketing,
            ai_copy_critique=ai_critique,
        )

    async def reflect(self, blackboard: Blackboard, result: ContentMarketingAnalysis) -> str:
        return (
            f"Категорія: '{result.category.category}' ({result.category.confidence}%), "
            f"оцінка контенту та маркетингу: {result.score}/100, "
            f"слів={result.text_quality.word_count}, CTA={result.marketing.cta_count}."
        )
