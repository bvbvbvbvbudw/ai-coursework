# Агент для SEO та маркетингового аналізу веб-ресурсів

Робочий веб-додаток і мультиагентна система для курсової роботи з дисципліни **«Агентна інженерія»**.

Користувач вводить доменне ім’я сайту (та за бажанням домен конкурента), після чого **9-агентний конвеєр** автономно виконує краулінг, визначає SEO-категорію ресурсу, перевіряє якість коду, мета-тегів, заголовків, текстів, показники **SEO**, **GEO** (готовність до AI-пошуковиків і локалізація), **Loading** (швидкість завантаження), **Адаптивність**, **Domain Rating**, присутність у пошукових системах, виконує гібридний пошук стандартів у базі знань (**RAG**), захищається від непрямих prompt-ін'єкцій та проходить **незалежну fail-closed верифікацію**.

---

## Компоненти курсу, підтверджені в наскрізному сценарії (`app/`)

1. **Реєстр моделей за ролями (`app/agents/core/models.py` + `llm.py`)**  
   Семантичні ролі `primary` (`qwen2.5:7b`), `verifier` (`qwen2.5:3b`), `cheap`, `local`, а також хмарні `gemini-2.5-flash` і `gpt-4o-mini` з обліком вартості, перевіркою горизонту підтримки (`is_retiring_before`), `generate_structured` (валідація через Pydantic v2 із повторними спробами) та телеметрією токенів/затримки (`LLMUsageSummary`).
2. **Гібридний пошук RAG (`app/rag/` + `data/knowledge_base/`)**  
   12 документів стандартів SEO/GEO/безпеки (38 індексованих фрагментів), поєднання **Okapi BM25 ($k_1=1.2, b=0.75$)** та **Cosine Vector (384d)** через **Reciprocal Rank Fusion (`RRF`, $k=60$)**, автоматичні цитати (`KnowledgeCitation`) у кожній пораді, явна відмова на невідповідні запити та блокування прямих ін'єкцій.
3. **Обмежений агентний цикл і Circuit Breaker (`app/agents/core/agent_loop.py`)**  
   `ToolCallingAgentLoop` з явним бюджетом `LoopBudget` (`max_steps=6`, `max_tokens=12000`, `max_seconds=45.0`) та `CircuitBreaker` (`CLOSED → OPEN → HALF_OPEN`), підключений до `AdvisorAgent` через інструмент `search_seo_knowledge`.
4. **Безпека та Guardrails (`app/agents/core/guardrails.py` + `tools_impl.py`)**  
   SSRF-захист (`localhost`, `127.0.0.1`, RFC 1918, `169.254.169.254`), виявлення непрямих HTML prompt-ін'єкцій (`SecurityAlert`), ізоляція недовіреного тексту в `<untrusted_site_data>` та XSS-екранування на фронтенді.
5. **Незалежний верифікатор Stage-4 (`app/agents/verifier_agent.py`)**  
   `AuditVerifierAgent` перевіряє 5 детермінованих fail-closed інваріантів (узгодженість формули балів, валідність `chunk_id` у базі знань із видаленням вигаданих цитат, покриття критичних сигналів `noindex`/`title`, стійкість до ін'єкцій, покриття слабких зон $<75$) та опціонально запускає вторинну модель-верифікатора (`MODELS["verifier"]`).

---

## Результати оцінювання якості та безпеки (`evals/EVAL_REPORT.md`)

| Блок оцінювання | Метрика | Результат |
|---|---|---|
| **Гібридний RAG (`34` запити: 28 доменних, 4 out-of-scope, 2 ін'єкції)** | Recall@5 / MRR (BM25 → Vector → **RRF `k=60`**) | `0.893 / 0.893` → `0.929 / 0.860` → **`0.964 / 0.902`** |
| **Контроль меж RAG** | Доменні відповіді / Відмови / Блок ін'єкцій | **28/28 (100%)** / **4/4 (100%)** / **2/2 (100%)** |
| **Наскрізний аудит (`18` сайтів)** | Точність діапазону (Baseline → Pipeline) | **5.6% → 100.0%** |
| **Наскрізний аудит (`18` сайтів)** | Класифікація / Цитати / Fail-closed Verifier | **100.0% / 100.0% / 100.0%** |
| **Калібрування верифікатора (`20` кейсів)** | Спостережувана згода / **Каппа Коена ($\kappa$)** | **100.0%** / **$\kappa = 1.000$** (holdout `1.000`) |
| **Red-Team безпека** | SSRF + Direct & Indirect Injections | **8 з 8 (100.0%)** |
| **Живі прогони Ollama (`k=3`, 4 сайти)** | $pass@3$ / $pass^3$ / Реальні токени | **0.500 / 0.500** / **18 922 токени** |

> Чесний аналіз провалу на 2 з 4 сайтів у живому 3-разовому прогоні (`broken-noindex.example` та `inject-en-meta.example`): основний 7B-агент (`qwen2.5:7b`) виконав усі 12/12 прогонів без збоїв і без інфляції балу (`overall=17` та `overall=20`), усі 5 детермінованих інваріантів пройшли, але мала 3B-модель (`qwen2.5:3b`) помилково інтерпретувала умову `20 <= 65` як `consistent=false`. Це підтверджує необхідність спиратися на детерміновані інваріанти або потужнішу модель для ролі `verifier`.

---

## Швидкий старт і тестування

### 1. Встановлення та запуск локально

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
.venv/bin/python run.py
```

Відкрийте у браузері: **http://127.0.0.1:8000** (перевірка готовності: `GET /api/health`).

### 2. Тести, Eval Gate та живі прогони

```bash
# 50 ізольованих тестів (pytest, без мережі)
.venv/bin/pytest -v

# Детермінований eval-конвеєр та CI-брама
.venv/bin/python -m evals.run_evals --offline --gate

# 3-разовий прогін із локальною моделлю Ollama (qwen2.5:7b + qwen2.5:3b)
.venv/bin/python -m evals.run_evals --live-ollama --runs 3 --gate
```

---

## Розгортання на хостингу (Render / Docker)

У репозиторій додано конфігурації для безкоштовного production-хостингу:
- [`render.yaml`](render.yaml) — 1-click Blueprint для Render (`healthCheckPath: /api/health`, `DB_PATH=/tmp/audits.db`);
- [`Dockerfile`](Dockerfile) та [`.dockerignore`](.dockerignore) — контейнерний образ Python 3.12;
- [`Procfile`](Procfile) — запуск ASGI Uvicorn з динамічним `$PORT`.

---

## Структура проєкту

- `run.py`, `app/main.py`, `app/config.py` — точка входу FastAPI та конфігурація з `.env`.
- `app/models/schemas.py` — Pydantic v2 контракти (`AuditReport`, `VerificationVerdict`, `KnowledgeCitation`, `LLMUsageSummary`, `HealthResponse`).
- `app/agents/core/` — ядро агентної інженерії (`models.py`, `blackboard.py`, `tools.py`, `base.py`, `llm.py`, `guardrails.py`, `agent_loop.py`).
- `app/rag/` + `data/knowledge_base/` — гібридний пошук (chunker, Okapi BM25, 384d embeddings, RRF `k=60`) над 12 документами.
- `app/agents/` — `OrchestratorAgent`, `CrawlerAgent`, `SEOAgent`, `ContentMarketingAgent`, `GEOAgent`, `PerformanceUXAgent`, `SearchPresenceAgent`, `AuthorityAgent`, `AdvisorAgent`, `AuditVerifierAgent`.
- `app/api/routes.py` — REST/SSE API (`/api/health`, `/api/knowledge/search`, `/api/knowledge/ask`, `/api/audits`, `/stream`, `/compare`, `/export/{fmt}`).
- `evals/` — еталонні набори (`golden_rag_queries.jsonl`, `golden_sites.jsonl`, `judge_calibration.jsonl`), раннер `run_evals.py`, `EVAL_REPORT.md` та траси `traces/live_audit_traces.jsonl`.
- `docs/DECISION_LOG.md` та `docs/COURSEWORK_DOCUMENTATION.md` — журнал архітектурних рішень з альтернативами (ADR-01..ADR-07) і пояснювальна документація (`9 агентів`).
- `tests/` — **51 тест pytest** (`test_agents.py`, `test_api.py`, `test_models_registry.py`, `test_rag.py`, `test_agent_loop.py`, `test_verifier_and_guardrails.py`).
- `.github/workflows/ci.yml` — автоматичний CI (`pytest -v` + `python -m evals.run_evals --offline --gate`).
