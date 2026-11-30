# Пояснювальна документація до курсової роботи
## Тема: «Агент для SEO та маркетингового аналізу веб-ресурсів»
**Дисципліна:** Агентна інженерія (Agentic Engineering)

---

## 1. Постановка задачі та актуальність

Сучасні веб-ресурси оцінюються не лише класичними пошуковими системами (Google, Bing, DuckDuckGo), а й генеративними AI-платформами (ChatGPT Search, Perplexity, Google AI Overviews). Традиційні однопотокові чекери перевіряють лише окремі технічні теги й не пояснюють логіку ухвалення рішень.

**Мета роботи:** спроєктувати та реалізувати робочу мультиагентну веб-систему, яка за доменним ім’ям виконує автономний збір даних, класифікує категорію ресурсу, оцінює якість мета-тегів, заголовків, назв, текстів, показники **SEO**, **GEO**, **Loading**, **Адаптивності**, присутність у пошукових системах і формує обґрунтовані поради щодо виправлення з прозорим трасуванням міркувань агентів.

---

## 2. Архітектура мультиагентної системи

У проєкті застосовано чотири ключові патерни **Агентної інженерії**:
1. **Blackboard (Спільна дошка оголошень)** — `app/agents/core/blackboard.py`: централізована робоча пам’ять, куди краулер записує сирі HTML-сторінки та службові файли, а спеціалізовані агенти паралельно читають контекст і публікують свої результати та події трасування (`AgentTraceEvent`).
2. **Supervisor / Orchestrator DAG** — `app/agents/orchestrator.py`: керує 4-етапним орієнтованим ациклічним графом виконання (Sequential збір → Parallel аналіз → Sequential синтез → Фінальна рефлексія).
3. **Formal Agentic Loop (`Perceive → Plan → Execute → Reflect`)** — `app/agents/core/base.py`: кожен агент явно сприймає стан Blackboard, формує текстовий план, виконує аналіз через контрольовані інструменти та проводить самоперевірку (рефлексію) повноти результатів.
4. **Observable Tool Registry** — `app/agents/core/tools.py`: ізольований реєстр інструментів, що перевіряє права доступу агента (`allowed_tools`), заміряє час виконання та автоматично транслює події `tool_call` і `observation` у live-інтерфейс через Server-Sent Events (SSE).

### 2.1 Діаграма мультиагентного конвеєра

```mermaid
flowchart TD
    U["Користувач (Веб-інтерфейс SPA)"] -->|POST /api/audits| API["FastAPI + AuditManager"]
    API -->|Створює| BB["Blackboard (Спільна пам'ять + SSE шина)"]
    API -->|Запускає| ORCH["OrchestratorAgent (Етап 1–4)"]

    ORCH -->|Етап 1: Sequential| CRAWL["CrawlerAgent"]
    CRAWL -->|Tool Use| T1["normalize_and_validate_url / fetch_page / fetch_site_files / crawl_internal_pages / parse_html_document"]
    T1 -->|Запис HTML + DOM| BB

    ORCH -->|Етап 2: asyncio.gather Parallel| SEO["SEOAgent"]
    ORCH -->|Етап 2: Parallel| CM["ContentMarketingAgent"]
    ORCH -->|Етап 2: Parallel| GEO["GEOAgent"]
    ORCH -->|Етап 2: Parallel| PERF["PerformanceUXAgent"]
    ORCH -->|Етап 2: Parallel| SEARCH["SearchPresenceAgent"]

    PERF -->|Tool Use| T2["inspect_stylesheets"]
    SEARCH -->|Tool Use| T3["check_external_presence (DoH, Wayback, Common Crawl)"]
    CM -->|Опціонально| LLM["HybridReasoningEngine (Local / Gemini / OpenAI)"]

    SEO --> BB
    CM --> BB
    GEO --> BB
    PERF --> BB
    SEARCH --> BB

    ORCH -->|Етап 3: Sequential| ADV["AdvisorAgent (Поради + Код-сніпети + Рефлексія)"]
    ADV -->|Читає всі результати| BB
    ADV -->|Опціонально| LLM
    ORCH -->|Етап 4: Агрегація| REP["AuditReport → SQLite + PDF / HTML / JSON"]
```

### 2.2 Діаграма послідовності (Real-Time SSE)

```mermaid
sequenceDiagram
    participant UI as Браузер (SPA)
    participant API as FastAPI REST/SSE
    participant BB as Blackboard
    participant ORC as OrchestratorAgent
    participant AGT as Агенти (Stages 1-3)

    UI->>API: POST /api/audits {domain, max_pages}
    API-->>UI: 200 OK {audit_id}
    UI->>API: GET /api/audits/{id}/stream (EventSource)
    API->>BB: subscribe()
    ORC->>AGT: Запуск Stage 1 -> Stage 2 (parallel) -> Stage 3
    loop Кожен крок агента
        AGT->>BB: emit(thought / plan / tool_call / observation / reflection)
        BB-->>API: queue.put(event)
        API-->>UI: data: {"type":"trace","event":...}
    end
    ORC->>API: Збереження у SQLite
    BB-->>API: {"type":"completed"}
    UI->>API: GET /api/audits/{id}
    API-->>UI: Повний AuditReport JSON
```

---

## 3. Опис агентів та їхніх інструментів

| Агент | Роль | Вхідні дані з Blackboard | Інструменти | Вихідний результат |
|---|---|---|---|---|
| `OrchestratorAgent` | Координатор конвеєра | Запит аудиту | Усі через підпорядкованих агентів | `AuditReport` + зведений індекс |
| `CrawlerAgent` | Агент-краулер | `raw_input_domain`, `max_pages` | `normalize_and_validate_url`, `fetch_page`, `fetch_site_files`, `crawl_internal_pages`, `parse_html_document` | `RawPageData[]`, `SiteFilesData`, дублікати, биті лінки |
| `SEOAgent` | SEO-агент | DOM-дерева та заголовки | — (чистий аналіз Blackboard) | `SEOAnalysis` (0–100) |
| `ContentMarketingAgent` | Агент контенту та маркетингу | Видимий текст, посилання, JSON-LD, скрипти | `HybridReasoningEngine` | `ContentMarketingAnalysis` + категорія сайту |
| `GEOAgent` | Агент GEO та локалізації | `robots.txt`, `llms.txt`, JSON-LD, `lang`/`hreflang` | — | `GEOAnalysis` (0–100) |
| `PerformanceUXAgent` | Агент швидкості та адаптивності | TTFB, розмір, HTTP-заголовки, DOM | `inspect_stylesheets` | `LoadingMetrics` + `AdaptabilityMetrics` |
| `SearchPresenceAgent` | Агент пошукової присутності | `robots.txt`, мета-теги, домен | `check_external_presence` | `SearchPresenceAnalysis` (5 пошуковиків + 2 корпуси) |
| `AdvisorAgent` | Агент-стратег і радник | Усі 5 спеціалізованих звітів | `HybridReasoningEngine` | `Recommendation[]` + `executive_summary` |

---

## 4. Математична модель оцінювання

Підсумковий інтегральний індекс якості веб-ресурсу $S_{\text{total}} \in [0, 100]$ обчислюється як зважена сума шести доменних оцінок:

$$S_{\text{total}} = \text{round}\big(0.25 \cdot S_{\text{SEO}} + 0.20 \cdot S_{\text{Content}} + 0.15 \cdot S_{\text{GEO}} + 0.15 \cdot S_{\text{Loading}} + 0.15 \cdot S_{\text{Adapt}} + 0.10 \cdot S_{\text{Search}}\big)$$

### Літерна шкала (Grade)
- **A+**: $93 \le S_{\text{total}} \le 100$
- **A**: $85 \le S_{\text{total}} < 93$
- **B**: $75 \le S_{\text{total}} < 85$
- **C**: $60 \le S_{\text{total}} < 75$
- **D**: $45 \le S_{\text{total}} < 60$
- **F**: $S_{\text{total}} < 45$

### Класифікація SEO-категорії сайту
`ContentMarketingAgent` використовує мультисигнальну модель зваженого голосування між 8 категоріями (*Інтернет-магазин*, *SaaS / IT-продукт*, *Корпоративний сайт / B2B*, *Медіа / Блог*, *Освіта / EdTech*, *Сервіс / Послуги*, *Портфоліо / Лендінг*, *Довідковий / Державний портал*). Сумарний бал категорії складається з:
- збігів типів `Schema.org` JSON-LD ($+18$ балів за тип);
- частоти входження предметної української/англійської лексики ($+5$ балів за маркер, до $45$);
- структурних патернів URL внутрішніх посилань ($+7$ балів, до $25$).

---

## 5. Гібридне міркування та безпека

1. **Автономність без зовнішніх ключів**: `HybridReasoningEngine` у режимі `auto` або `local` генерує повний звіт, класифікацію та персоналізовані рекомендації локально. Якщо користувач передає ключ Gemini або OpenAI, система виконує запит з жорстким таймаутом (15 с) та структурованим JSON-виводом; у разі збою автоматично відбувається прозорий fallback на локальний рушій із записом події у Blackboard.
2. **SSRF-захист**: інструмент `normalize_and_validate_url` блокує приватні, loopback (`127.0.0.1`, `localhost`) та link-local IP-адреси за замовчуванням (`ALLOW_LOCAL_TARGETS=false`).
3. **Захист від XSS у фронтенді**: усі дані, отримані з зовнішніх сайтів (title, meta, URL, заголовки, анкори), проходять санітизацію функцією `escapeHtml()` перед вставкою у DOM.
4. **Етичність перевірки пошукових систем**: замість обходу CAPTCHA на сторінках пошукової видачі, `SearchPresenceAgent` аналізує офіційно відкриті сигнали: `robots.txt` для кожного бота, `X-Robots-Tag`, `sitemap.xml`, DNS TXT записи через Cloudflare DoH, HTML-теги верифікації, архів **Wayback Machine CDX** та веб-корпус **Common Crawl**.

---

## 6. Збереження даних та звітність

Історія аудитів зберігається в реляційній базі **SQLite** (`data/audits.db`) у таблиці `audits` із індексованими числовими оцінками та повним серіалізованим JSON-звітом. Підтримується миттєвий експорт у:
- **PDF** (генератор `ReportLab` із підключенням Unicode TrueType шрифтів з підтримкою кирилиці);
- **HTML** (автономний стилізований документ із `@media print`);
- **JSON** (повна структура `AuditReport` для інтеграції з іншими системами).
