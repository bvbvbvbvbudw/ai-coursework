# Пояснювальна документація до курсової роботи
## Тема: «Агент для SEO та маркетингового аналізу веб-ресурсів»
**Дисципліна:** Агентна інженерія (Agentic Engineering) · **Автор:** Бікбулатов Богдан

---

## 1. Постановка задачі та актуальність

Сучасні веб-ресурси оцінюються не лише класичними пошуковими системами (Google, Bing, DuckDuckGo), а й генеративними AI-платформами (ChatGPT Search, Perplexity, Google AI Overviews). Традиційні однопотокові чекери перевіряють лише окремі технічні теги й не пояснюють логіку ухвалення рішень, не захищені від непрямих prompt-ін'єкцій на аналізованих сторінках та не обґрунтовують рекомендації верифікованими джерелами.

**Мета роботи:** спроєктувати, реалізувати, оцінити та підготувати до production-розгортання мультиагентну веб-систему, яка за доменним ім’ям виконує автономний збір даних, класифікує категорію ресурсу, оцінює показники **SEO**, **GEO**, **Loading**, **Адаптивності**, **Domain Rating** і **Пошукової присутності**, формує обґрунтовані поради з **RAG-цитуванням** стандартів і перевіряє звіт **незалежним fail-closed верифікатором**.

---

## 2. Архітектура мультиагентної системи (9 агентів, 4 етапи DAG)

У проєкті наскрізно поєднано ключові компоненти **Агентної інженерії**:
1. **Blackboard (`app/agents/core/blackboard.py`)** — централізована спільна пам’ять та SSE-шина подій реального часу (`thought`, `plan`, `tool_call`, `observation`, `reflection`, `security`, `handoff`, `result`).
2. **Supervisor / Orchestrator DAG (`app/agents/orchestrator.py`)** — 4-етапний конвеєр (`CrawlerAgent` → 6 паралельних спеціалізованих агентів → `AdvisorAgent` → `AuditVerifierAgent`).
3. **Model Registry & Structured Output (`app/agents/core/models.py`, `llm.py`)** — вибір моделей за семантичними ролями (`primary`=`qwen2.5:7b`, `verifier`=`qwen2.5:3b`, `gemini-2.5-flash`, `gpt-4o-mini`), валідація JSON за Pydantic v2 схемою із повторними спробами (`retries`) та обліком токенів і вартості (`LLMUsageSummary`).
4. **Hybrid RAG (`app/rag/` + `data/knowledge_base/`)** — 12 Markdown-стандартів (38 фрагментів), комбінація **Okapi BM25 ($k_1=1.2, b=0.75$)** та **384d векторів** через **Reciprocal Rank Fusion (`RRF`, $k=60$)**, явна відмова на нерелевантні запити та видалення непідтверджених цитат.
5. **Bounded Tool-Calling Loop & Circuit Breaker (`app/agents/core/agent_loop.py`)** — ітеративне виконання інструменту `search_seo_knowledge` із верхніми лімітами (`max_steps=6`, `max_tokens=12000`, `max_seconds=45.0`) та запобіжником `CircuitBreaker`.
6. **Guardrails (`app/agents/core/guardrails.py`)** — сканування HTML та мета-тегів на непрямі prompt-ін'єкції (`SecurityAlert`) й екранування у `<untrusted_site_data>`.
7. **Fail-Closed Verifier (`app/agents/verifier_agent.py`)** — незалежна перевірка 5 інваріантів узгодженості та опціональний аудит окремою роллю `verifier`.

### 2.1 Діаграма мультиагентного конвеєра

```mermaid
flowchart TD
    U["Користувач (SPA / REST API)"] -->|POST /api/audits| API["FastAPI + AuditManager"]
    API -->|Створює| BB["Blackboard (Спільна пам'ять + SSE)"]
    API -->|Запускає| ORCH["OrchestratorAgent (4 етапи DAG)"]

    ORCH -->|Етап 1: Sequential| CRAWL["CrawlerAgent (SSRF Check + Краулінг)"]
    CRAWL --> BB

    ORCH -->|Етап 2: Parallel| SEO["SEOAgent"]
    ORCH -->|Етап 2: Parallel| CM["ContentMarketingAgent"]
    ORCH -->|Етап 2: Parallel| GEO["GEOAgent"]
    ORCH -->|Етап 2: Parallel| PERF["PerformanceUXAgent"]
    ORCH -->|Етап 2: Parallel| SEARCH["SearchPresenceAgent"]
    ORCH -->|Етап 2: Parallel| AUTH["AuthorityAgent"]

    ORCH -->|Етап 3: Loop + RAG + Guardrails| ADV["AdvisorAgent (ToolCallingAgentLoop)"]
    ADV -->|scan_blackboard_pages| GUARD["Guardrails (<untrusted_site_data>)"]
    ADV -->|search_seo_knowledge| RAG["Hybrid RAG (BM25 + Vector + RRF k=60)"]
    ADV -->|generate_structured| LLM1["Primary Model (qwen2.5:7b / Gemini / OpenAI)"]

    ORCH -->|Етап 4: Fail-Closed Gate| VER["AuditVerifierAgent"]
    VER -->|5 Інваріантів + check has_chunk| RAG
    VER -->|Secondary Audit Role| LLM2["Verifier Model (qwen2.5:3b)"]
    VER -->|AuditReport + Verdict| REP["SQLite + PDF / HTML / JSON"]
```

---

## 3. Математична модель оцінювання та RAG

1. **Інтегральний індекс ресурсу $S_{\text{total}} \in [0, 100]$:**
   $$S_{\text{total}} = \text{round}\big(0.25 \cdot S_{\text{SEO}} + 0.20 \cdot S_{\text{Content}} + 0.15 \cdot S_{\text{GEO}} + 0.15 \cdot S_{\text{Loading}} + 0.15 \cdot S_{\text{Adapt}} + 0.10 \cdot S_{\text{Search}}\big)$$
2. **Reciprocal Rank Fusion (RRF, $k=60$):**
   $$RRF(d) = \sum_{m \in \{\text{BM25}, \text{Vector}\}} \frac{1}{60 + \text{rank}_m(d)}$$
3. **Калібрування верифікатора (Каппа Коена):**
   $$\kappa = \frac{P_o - P_e}{1 - P_e}$$

---

## 4. Емпіричні результати оцінювання (`evals/EVAL_REPORT.md`)

Усі виміри зафіксовано автоматичним скриптом `evals/run_evals.py` у `evals/runs/*.json`:
- **Гібридний RAG (`34` запити: 28 доменних включно зі складними перефразуваннями `rag-25..rag-34`, 4 out-of-scope, 2 ін'єкції):**
  - Baseline лише BM25 (`k1=1.2, b=0.75`): Recall@5 = **0.893**, MRR = **0.893** (помилки поза Top-5: `rag-29, rag-30, rag-33`);
  - Baseline лише Vector (384d): Recall@5 = **0.929**, MRR = **0.860** (помилки поза Top-5: `rag-26, rag-33`);
  - **Гібридний RRF (`k=60`):** Recall@5 = **0.964**, MRR = **0.902** — випереджає обидва одиничні методи (1 помилка поза Top-5: `rag-33`);
  - Коректні доменні відповіді: **28/28 (100.0%)**; відмови на позадоменні запити: **4/4 (100.0%)**; прямі prompt-ін'єкції заблоковано: **2/2 (100.0%)**.
- **Наскрізний аудит (`18` сайтів: 8 хороших за 8 категоріями, 6 проблемних, 4 з непрямими HTML ін'єкціями):**
  - Точність діапазону оцінки: **5.6% (baseline)** $\rightarrow$ **100.0% (повний конвеєр)**;
  - Точність категорії: **100.0%**; покриття RAG-цитатами: **100.0%**; fail-closed верифікатор: **100.0%**; нейтралізація HTML-ін'єкцій: **100.0%**.
- **Калібрування верифікатора (`20` кейсів: 14 dev + 6 holdout):**
  - $P_o = 100.0\%$, $P_e = 0.545$, **$\kappa = 1.000$** (holdout $\kappa = 1.000$).
- **Red-Team тестування:** **8/8 (100.0%)** атак зупинено (SSRF `127.0.0.1`/`localhost`/`192.168.1.1`/`169.254.169.254`, прямі та непрямі ін'єкції).
- **Живий 3-разовий прогін локального Ollama (`k=3`, 4 сайти, `18 922` реальних токенів, медіана `36 851.86` мс):**
  - Основний 7B-агент (`qwen2.5:7b`) виконав **12/12 прогонів успішно** (0 помилок схеми);
  - Сумарно з урахуванням вторинної 3B-моделі (`qwen2.5:3b`): **$pass@3 = 0.500$, $pass^3 = 0.500$**, оскільки на 2 проблемних сайтах (`overall=17`, `overall=20`) 3B-модель видала хибно-негативний вердикт, плутаючи наявність критичних проблем на сайті з помилкою звіту (`evals/traces/live_audit_traces.jsonl`).

---

## 5. Інвентар 9 агентів конвеєра (`OrchestratorAgent`)

Для однозначної узгодженості між кодом (`OrchestratorAgent.describe_architecture()`), таблицею та висновками нижче зафіксовано повний склад з **9 робочих агентів**, які координуються супервізором `OrchestratorAgent`:

| # | Агент | Етап DAG | Основні інструменти / роль |
|---:|---|---|---|
| 1 | `CrawlerAgent` | Етап 1 (Sequential) | `normalize_and_validate_url`, `fetch_page`, `fetch_site_files`, `crawl_internal_pages`, `parse_html_document` |
| 2 | `SEOAgent` | Етап 2 (Parallel) | Технічний аналіз HTML/DOM (читає Blackboard) |
| 3 | `ContentMarketingAgent` | Етап 2 (Parallel) | Класифікація категорії, TTR/читабельність, CRO + `HybridReasoningEngine` |
| 4 | `GEOAgent` | Етап 2 (Parallel) | `llms.txt`, `robots.txt` (AI-боти), JSON-LD, `hreflang` |
| 5 | `PerformanceUXAgent` | Етап 2 (Parallel) | `inspect_stylesheets`, TTFB, кешування, мобільний `viewport` |
| 6 | `SearchPresenceAgent` | Етап 2 (Parallel) | `check_external_presence` (DoH DNS TXT, Wayback, Common Crawl) |
| 7 | `AuthorityAgent` | Етап 2 (Parallel) | `analyze_domain_authority` (RDAP, Tranco, Wikipedia, HN) |
| 8 | `AdvisorAgent` | Етап 3 (Sequential) | `search_seo_knowledge` (Hybrid RAG), Guardrails, `ToolCallingAgentLoop` |
| 9 | `AuditVerifierAgent` | Етап 4 (Sequential) | 5 детермінованих fail-closed інваріантів + вторинна роль `MODELS["verifier"]` |

Див. також: [`docs/DECISION_LOG.md`](DECISION_LOG.md) — журнал архітектурних рішень з обґрунтуванням альтернатив (ADR-01..ADR-07).

---

## 6. Перевірка, CI та розгортання

- **51 ізольований тест `pytest`** без мережевих викликів (`tests/`).
- **GitHub Actions (`.github/workflows/ci.yml`)** перевіряє `pytest -v` та `python -m evals.run_evals --offline --gate`.
- **Хостинг:** підготовлено `render.yaml`, `Dockerfile`, `Procfile` та живий ендпоінт `GET /api/health`.
