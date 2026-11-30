/* Main SPA controller: handles navigation, animations, live SSE streaming, DR/Authority tab, comparison, and history */

const AGENT_ORDER = [
  { id: "OrchestratorAgent", label: "Координатор" },
  { id: "CrawlerAgent", label: "Краулер" },
  { id: "SEOAgent", label: "SEO-агент" },
  { id: "ContentMarketingAgent", label: "Контент / Марк." },
  { id: "GEOAgent", label: "GEO (AI Search)" },
  { id: "PerformanceUXAgent", label: "Loading / UX" },
  { id: "SearchPresenceAgent", label: "Пошуковики" },
  { id: "AuthorityAgent", label: "Domain Rating" },
  { id: "AdvisorAgent", label: "Агент-радник" },
];

const state = {
  currentReport: null,
  activeTab: "recs",
  recPrioFilter: "all",
  recCatFilter: "all",
  eventSource: null,
  history: [],
  doneAgents: new Set(),
};

function $(id) {
  return document.getElementById(id);
}

function showToast(message) {
  const container = $("toastContainer");
  if (!container) return;
  const toast = document.createElement("div");
  toast.className = "toast";
  toast.textContent = message;
  container.appendChild(toast);
  setTimeout(() => {
    toast.style.opacity = "0";
    toast.style.transition = "opacity 0.25s ease";
    setTimeout(() => toast.remove(), 260);
  }, 2400);
}

function initSpotlightCards() {
  document.addEventListener("mousemove", (e) => {
    const card = e.target.closest(".spotlight-card");
    if (!card) return;
    const rect = card.getBoundingClientRect();
    card.style.setProperty("--mx", `${e.clientX - rect.left}px`);
    card.style.setProperty("--my", `${e.clientY - rect.top}px`);
  });
}

function initScrollReveals() {
  const targets = document.querySelectorAll(".reveal");
  if (!("IntersectionObserver" in window)) {
    targets.forEach((el) => el.classList.add("visible"));
    return;
  }
  const obs = new IntersectionObserver(
    (entries) => {
      entries.forEach((entry) => {
        if (entry.isIntersecting) {
          entry.target.classList.add("visible");
          obs.unobserve(entry.target);
        }
      });
    },
    { threshold: 0.08 }
  );
  targets.forEach((el) => obs.observe(el));
}

function animateScoreRing(containerEl) {
  const arc = containerEl.querySelector(".score-ring-arc");
  const numEl = containerEl.querySelector(".score-ring-num");
  if (arc) {
    const targetOffset = arc.getAttribute("data-target-offset");
    requestAnimationFrame(() => {
      requestAnimationFrame(() => {
        arc.style.strokeDashoffset = targetOffset;
      });
    });
  }
  if (numEl) {
    const target = parseInt(numEl.getAttribute("data-target") || "0", 10);
    const start = performance.now();
    const duration = 750;
    const tick = (now) => {
      const t = Math.min(1, (now - start) / duration);
      const eased = 1 - Math.pow(1 - t, 3);
      numEl.textContent = String(Math.round(target * eased));
      if (t < 1) requestAnimationFrame(tick);
    };
    requestAnimationFrame(tick);
  }
}

function showView(viewName) {
  document.querySelectorAll(".view").forEach((v) => v.classList.remove("active"));
  document.querySelectorAll(".nav-btn").forEach((b) => b.classList.remove("active"));
  const target = $(`view-${viewName}`);
  if (target) target.classList.add("active");
  const navBtn = document.querySelector(`.nav-btn[data-view="${viewName}"]`);
  if (navBtn) navBtn.classList.add("active");

  if (viewName === "history") loadHistory();
  if (viewName === "compare") loadCompareOptions();
  window.scrollTo({ top: 0, behavior: "smooth" });
}

function getAiSettings() {
  return {
    provider: sessionStorage.getItem("seo_llm_provider") || "auto",
    apiKey: sessionStorage.getItem("seo_llm_api_key") || "",
  };
}

function syncAiBadge() {
  const { provider, apiKey } = getAiSettings();
  const badge = $("aiModeBadge");
  if (provider === "local" || (!apiKey && provider === "auto")) {
    badge.textContent = "Локальний";
  } else if (provider === "gemini" || (provider === "auto" && apiKey && !apiKey.startsWith("sk-"))) {
    badge.textContent = "Гібрид (Gemini)";
  } else {
    badge.textContent = "Гібрид (OpenAI)";
  }
}

async function loadArchitecture() {
  try {
    const res = await fetch("/api/agents/architecture");
    if (!res.ok) return;
    const data = await res.json();
    const acc = $("archAccordion");
    if (!acc) return;

    const agentMap = {};
    (data.agents || []).forEach((a) => {
      agentMap[a.name] = a;
    });
    agentMap["OrchestratorAgent"] = {
      name: "OrchestratorAgent",
      role: "Координатор мультиагентної системи",
      goal: "Зважена агрегація індексів, інтеграція Domain Rating, присвоєння грейду (A+…F) та фінальна рефлексія.",
      tools: ["Blackboard Synthesis", "Weighted Scoring"],
    };

    const stages = data.stages || [];
    acc.innerHTML = stages
      .map((st, idx) => {
        const cards = (st.agents || [])
          .map((agentName) => {
            const a = agentMap[agentName] || { name: agentName, role: "Агент", goal: "", tools: [] };
            return `
              <div class="arch-card">
                <h4>${escapeHtml(a.name)}</h4>
                <div class="role">${escapeHtml(a.role)}</div>
                <p>${escapeHtml(a.goal)}</p>
                <div class="tool-tags">
                  ${
                    (a.tools || []).length
                      ? a.tools.map((t) => `<span class="tool-tag">${escapeHtml(t)}</span>`).join("")
                      : `<span class="tool-tag">Blackboard reasoning</span>`
                  }
                </div>
              </div>
            `;
          })
          .join("");

        return `
          <div class="accordion-item ${idx === 0 || idx === 1 ? "open" : ""}">
            <button type="button" class="accordion-trigger">
              <div class="acc-title-wrap">
                <span class="acc-stage-badge">Етап ${st.stage}</span>
                <span class="acc-title">${escapeHtml(st.name)}</span>
                <span class="muted">(${(st.agents || []).length} агент.)</span>
              </div>
              <svg class="acc-chevron" width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2"><path d="m6 9 6 6 6-6"/></svg>
            </button>
            <div class="accordion-body">
              <div class="arch-grid">${cards}</div>
            </div>
          </div>
        `;
      })
      .join("");

    acc.querySelectorAll(".accordion-trigger").forEach((btn) => {
      btn.addEventListener("click", () => {
        btn.closest(".accordion-item").classList.toggle("open");
      });
    });
  } catch (_) {}
}

function initLiveDag() {
  state.doneAgents.clear();
  $("liveProgressFill").style.width = "5%";
  $("liveProgressLabel").textContent = `0 / ${AGENT_ORDER.length} агентів`;
  const dag = $("liveAgentDag");
  dag.innerHTML = AGENT_ORDER.map(
    (a) => `
    <div class="dag-node" id="dag-${a.id}">
      <div class="dag-node-top">
        <span>${escapeHtml(a.label)}</span>
        <span class="dag-dot">○</span>
      </div>
      <div class="dag-node-name">${escapeHtml(a.id)}</div>
      <div class="dag-node-state">Очікує</div>
    </div>
  `
  ).join("");
}

function updateLiveDagFromEvent(ev) {
  const node = $(`dag-${ev.agent_name}`);
  if (!node) return;
  const stateEl = node.querySelector(".dag-node-state");
  const dotEl = node.querySelector(".dag-dot");

  if (ev.event_type === "result") {
    node.classList.remove("active");
    node.classList.add("done");
    dotEl.textContent = "✓";
    stateEl.textContent = ev.duration_ms ? `Готово (${ev.duration_ms.toFixed(0)} мс)` : "Готово";
    state.doneAgents.add(ev.agent_name);
    const pct = Math.min(95, Math.round((state.doneAgents.size / AGENT_ORDER.length) * 100));
    $("liveProgressFill").style.width = `${Math.max(8, pct)}%`;
    $("liveProgressLabel").textContent = `${state.doneAgents.size} / ${AGENT_ORDER.length} агентів`;
  } else if (ev.event_type === "error") {
    node.classList.remove("active");
    node.classList.add("error");
    dotEl.textContent = "!";
    stateEl.textContent = "Помилка";
  } else if (!node.classList.contains("done")) {
    node.classList.add("active");
    dotEl.textContent = "●";
    stateEl.textContent = ev.event_type === "tool_call" ? "Виконує інструмент" : "Міркує...";
  }
}

function appendLiveTraceRow(ev, count) {
  const consoleEl = $("liveTraceConsole");
  const row = document.createElement("div");
  row.className = "trace-row";
  row.innerHTML = `
    <span class="trace-time">${escapeHtml((ev.timestamp || "").slice(11, 19))}</span>
    <span class="trace-agent">${escapeHtml(ev.agent_name)}</span>
    <span class="trace-type type-${escapeHtml(ev.event_type)}">${escapeHtml(ev.event_type)}</span>
    <span>${escapeHtml(ev.message)}</span>
  `;
  consoleEl.appendChild(row);
  consoleEl.scrollTop = consoleEl.scrollHeight;
  $("liveEventCount").textContent = `${count} подій`;
}

async function runSingleAuditWithStream(domain, maxPages, showLiveUi = true) {
  const ai = getAiSettings();
  const resp = await fetch("/api/audits", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      domain,
      max_pages: maxPages,
      llm_provider: ai.provider,
      api_key: ai.apiKey || null,
    }),
  });
  if (!resp.ok) {
    const err = await resp.json().catch(() => ({}));
    throw new Error(err.detail || "Не вдалося запустити аудит.");
  }
  const { audit_id } = await resp.json();

  if (showLiveUi) {
    $("livePipelinePanel").classList.remove("hidden");
    $("livePipelineSubtitle").textContent = `Ціль: ${domain} (ID: ${audit_id})`;
    $("liveStatusPill").className = "status-pill running";
    $("liveStatusPill").textContent = "Виконується...";
    $("liveTraceConsole").innerHTML = "";
    $("liveEventCount").textContent = "0 подій";
    initLiveDag();
    $("livePipelinePanel").scrollIntoView({ behavior: "smooth", block: "nearest" });
  }

  await new Promise((resolve, reject) => {
    if (state.eventSource) {
      state.eventSource.close();
    }
    const es = new EventSource(`/api/audits/${audit_id}/stream`);
    state.eventSource = es;
    let evCount = 0;

    es.onmessage = (msg) => {
      const data = JSON.parse(msg.data);
      if (data.type === "trace" && data.event) {
        evCount += 1;
        if (showLiveUi) {
          updateLiveDagFromEvent(data.event);
          appendLiveTraceRow(data.event, evCount);
        }
      } else if (data.type === "completed") {
        es.close();
        if (showLiveUi) {
          const orch = $("dag-OrchestratorAgent");
          if (orch) {
            orch.classList.remove("active");
            orch.classList.add("done");
            orch.querySelector(".dag-dot").textContent = "✓";
            orch.querySelector(".dag-node-state").textContent = "Завершено";
          }
          $("liveProgressFill").style.width = "100%";
          $("liveProgressLabel").textContent = `${AGENT_ORDER.length} / ${AGENT_ORDER.length} агентів`;
          $("liveStatusPill").className = "status-pill completed";
          $("liveStatusPill").textContent = "Завершено";
        }
        resolve();
      } else if (data.type === "failed") {
        es.close();
        if (showLiveUi) {
          $("liveStatusPill").className = "status-pill failed";
          $("liveStatusPill").textContent = "Помилка";
        }
        reject(new Error(data.error || "Аудит завершився з помилкою."));
      }
    };

    es.onerror = () => {
      es.close();
      reject(new Error("Втрачено SSE-з'єднання під час виконання аудиту."));
    };
  });

  const repResp = await fetch(`/api/audits/${audit_id}`);
  if (!repResp.ok) throw new Error("Не вдалося завантажити готовий звіт.");
  return await repResp.json();
}

function renderReport(report) {
  state.currentReport = report;
  $("navReportBtn").disabled = false;

  const modeLabels = {
    local_heuristic: "Локальний експертний режим",
    hybrid_gemini: "Гібридний режим (Gemini)",
    hybrid_openai: "Гібридний режим (OpenAI)",
  };

  const auth = report.authority || {
    domain_rating: report.scores.domain_rating || 0,
    dr_label_uk: "Не оцінено",
    referring_domains_count: 0,
    tranco_rank: null,
    domain_age_years: null,
  };

  const tabs = [
    { id: "recs", label: `Поради та виправлення (${report.recommendations.length})` },
    { id: "authority", label: `Domain Rating & Посилання (${auth.referring_domains_count})` },
    { id: "seo", label: "SEO та Мета-теги" },
    { id: "content", label: "Контент і Маркетинг" },
    { id: "geo", label: "GEO (AI & Локалізація)" },
    { id: "perf", label: "Loading та Адаптивність" },
    { id: "search", label: "Пошукові системи" },
    { id: "pages", label: `Сторінки (${report.pages.length})` },
    { id: "trace", label: `Трасування (${report.agent_trace.length})` },
  ];

  const container = $("reportContainer");
  container.innerHTML = `
    <div class="report-bento-hero">
      <div class="report-hero-card score-ring-wrap spotlight-card">
        ${renderScoreRingSvg(report.scores.overall, report.scores.grade)}
      </div>

      <div class="report-hero-card spotlight-card">
        <div class="report-meta-top">
          <div>
            <h1 class="report-title">${escapeHtml(report.domain)}</h1>
            <div class="muted">${escapeHtml(report.normalized_url)} • Сторінок: ${report.pages_crawled} • Час: ${report.duration_seconds} с</div>
          </div>
          <div class="export-bar">
            <a class="btn btn-ghost btn-sm" href="/api/audits/${escapeHtml(report.audit_id)}/export/pdf" target="_blank">⬇ PDF</a>
            <a class="btn btn-ghost btn-sm" href="/api/audits/${escapeHtml(report.audit_id)}/export/html" target="_blank">⬇ HTML</a>
            <a class="btn btn-ghost btn-sm" href="/api/audits/${escapeHtml(report.audit_id)}/export/json" target="_blank">⬇ JSON</a>
          </div>
        </div>

        <div class="report-badges">
          <span class="pill pill-cat">${escapeHtml(report.content_marketing.category.category)} (${report.content_marketing.category.confidence}%)</span>
          <span class="pill pill-mode">${escapeHtml(modeLabels[report.reasoning_mode] || report.reasoning_mode)}</span>
          <span class="pill">TTFB: ${report.performance_ux.loading.ttfb_ms.toFixed(0)} мс</span>
        </div>

        <div class="summary-box">${escapeHtml(report.executive_summary)}</div>
      </div>

      <div class="report-hero-card dr-tile spotlight-card">
        <div class="dr-tile-top">
          <span>Domain Rating</span>
          <span>DR</span>
        </div>
        <div>
          <div class="dr-big-num">${auth.domain_rating}<span>/100</span></div>
          <div class="muted">${escapeHtml(auth.dr_label_uk)}</div>
        </div>
        <div class="dr-mini-stats">
          <div><span class="muted">Ref. Domains</span><strong>${auth.referring_domains_count}</strong></div>
          <div><span class="muted">Tranco Rank</span><strong>${auth.tranco_rank ? `#${auth.tranco_rank.toLocaleString("uk-UA")}` : "н/д"}</strong></div>
          <div><span class="muted">Вік домену</span><strong>${auth.domain_age_years !== null && auth.domain_age_years !== undefined ? `${auth.domain_age_years} р.` : "н/д"}</strong></div>
          <div><span class="muted">Wiki / HN</span><strong>${(auth.wikipedia_en_links || 0) + (auth.wikipedia_uk_links || 0)} / ${auth.hackernews_mentions || 0}</strong></div>
        </div>
        <button type="button" class="btn btn-ghost btn-sm" id="jumpToDrTabBtn">Детальніше про DR →</button>
      </div>
    </div>

    <div class="metrics-grid">
      ${renderMetricCard("SEO та Мета-теги", report.scores.seo, "вага 25%")}
      ${renderMetricCard("Контент і Маркетинг", report.scores.content_marketing, "вага 20%")}
      ${renderMetricCard("GEO (AI-пошук)", report.scores.geo, "вага 15%")}
      ${renderMetricCard("Loading (швидкість)", report.scores.loading, "вага 15%")}
      ${renderMetricCard("Адаптивність", report.scores.adaptability, "вага 15%")}
      ${renderMetricCard("Пошукові системи", report.scores.search_presence, "вага 10%")}
      ${renderMetricCard("Domain Rating (DR)", auth.domain_rating, "авторитет")}
    </div>

    <div class="tabs-bar" id="reportTabsBar">
      ${tabs
        .map(
          (t) => `<button class="tab-btn ${state.activeTab === t.id ? "active" : ""}" data-tab="${t.id}">${escapeHtml(t.label)}</button>`
        )
        .join("")}
    </div>

    <div id="reportTabContent"></div>
  `;

  animateScoreRing(container);
  renderActiveTabContent();

  const jumpBtn = $("jumpToDrTabBtn");
  if (jumpBtn) {
    jumpBtn.addEventListener("click", () => {
      state.activeTab = "authority";
      document.querySelectorAll("#reportTabsBar .tab-btn").forEach((b) => {
        b.classList.toggle("active", b.dataset.tab === "authority");
      });
      renderActiveTabContent();
      $("reportTabsBar").scrollIntoView({ behavior: "smooth", block: "start" });
    });
  }

  document.querySelectorAll("#reportTabsBar .tab-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      state.activeTab = btn.dataset.tab;
      document.querySelectorAll("#reportTabsBar .tab-btn").forEach((b) => b.classList.remove("active"));
      btn.classList.add("active");
      renderActiveTabContent();
    });
  });
}

function renderActiveTabContent() {
  const report = state.currentReport;
  if (!report) return;
  const target = $("reportTabContent");
  switch (state.activeTab) {
    case "recs":
      target.innerHTML = renderRecommendationsTab(report, state.recPrioFilter, state.recCatFilter);
      const pf = $("recPrioFilter");
      const cf = $("recCatFilter");
      if (pf) {
        pf.addEventListener("change", (e) => {
          state.recPrioFilter = e.target.value;
          renderActiveTabContent();
        });
      }
      if (cf) {
        cf.addEventListener("change", (e) => {
          state.recCatFilter = e.target.value;
          renderActiveTabContent();
        });
      }
      target.querySelectorAll(".code-copy-btn").forEach((btn) => {
        btn.addEventListener("click", async () => {
          const code = btn.nextElementSibling?.textContent || "";
          try {
            await navigator.clipboard.writeText(code);
            showToast("Код скопійовано до буфера обміну ✓");
          } catch (_) {
            showToast("Не вдалося скопіювати автоматично");
          }
        });
      });
      break;
    case "authority":
      target.innerHTML = renderAuthorityTab(report);
      break;
    case "seo":
      target.innerHTML = renderSeoTab(report);
      break;
    case "content":
      target.innerHTML = renderContentTab(report);
      break;
    case "geo":
      target.innerHTML = renderGeoTab(report);
      break;
    case "perf":
      target.innerHTML = renderPerfTab(report);
      break;
    case "search":
      target.innerHTML = renderSearchPresenceTab(report);
      break;
    case "pages":
      target.innerHTML = renderPagesTab(report);
      break;
    case "trace":
      target.innerHTML = renderTraceTab(report);
      break;
  }
}

async function openSavedAudit(auditId) {
  const resp = await fetch(`/api/audits/${auditId}`);
  if (!resp.ok) return;
  const report = await resp.json();
  state.activeTab = "recs";
  renderReport(report);
  showView("report");
}

async function loadHistory() {
  const q = ($("historySearchInput").value || "").trim();
  const url = q ? `/api/audits?domain=${encodeURIComponent(q)}` : "/api/audits";
  const resp = await fetch(url);
  if (!resp.ok) return;
  const items = await resp.json();
  state.history = items;

  const container = $("historyListContainer");
  if (!items.length) {
    container.innerHTML = `<p class="muted">Історія аудитів порожня. Запустіть перший аналіз сайту!</p>`;
    return;
  }

  container.innerHTML = `
    <div style="overflow-x:auto;">
      <table class="data-table">
        <tr>
          <th>Домен</th>
          <th>Категорія</th>
          <th>Індекс</th>
          <th>SEO</th>
          <th>GEO</th>
          <th>Loading</th>
          <th>Адапт.</th>
          <th>Дата</th>
          <th>Дії</th>
        </tr>
        ${items
          .map(
            (it) => `
          <tr>
            <td><strong>${escapeHtml(it.domain)}</strong><br><span class="muted">${it.pages_crawled} стор.</span></td>
            <td>${escapeHtml(it.category)}</td>
            <td><span class="badge" style="background:${scoreColor(it.overall_score)}22;color:${scoreColor(it.overall_score)}">${it.overall_score}/100 (${escapeHtml(it.grade)})</span></td>
            <td>${it.seo_score}</td>
            <td>${it.geo_score}</td>
            <td>${it.loading_score}</td>
            <td>${it.adaptability_score}</td>
            <td class="muted">${escapeHtml((it.created_at || "").replace("T", " ").slice(0, 16))}</td>
            <td style="display:flex;gap:6px;flex-wrap:wrap;">
              <button class="btn btn-primary btn-sm" onclick="openSavedAudit('${escapeHtml(it.id)}')">Відкрити</button>
              <button class="btn btn-danger btn-sm" onclick="deleteSavedAudit('${escapeHtml(it.id)}')">Видалити</button>
            </td>
          </tr>
        `
          )
          .join("")}
      </table>
    </div>
  `;
}

async function deleteSavedAudit(auditId) {
  await fetch(`/api/audits/${auditId}`, { method: "DELETE" });
  showToast("Запис видалено з історії");
  loadHistory();
}

async function loadCompareOptions(preselectA = null, preselectB = null) {
  const resp = await fetch("/api/audits");
  if (!resp.ok) return;
  const items = await resp.json();
  const selA = $("compareSelectA");
  const selB = $("compareSelectB");
  if (!items.length) {
    selA.innerHTML = `<option value="">Немає аудитів</option>`;
    selB.innerHTML = `<option value="">Немає аудитів</option>`;
    return;
  }
  const opts = items
    .map(
      (it) =>
        `<option value="${escapeHtml(it.id)}">${escapeHtml(it.domain)} (${it.overall_score}/100, ${(it.created_at || "").slice(0, 10)})</option>`
    )
    .join("");
  selA.innerHTML = opts;
  selB.innerHTML = opts;
  if (preselectA) selA.value = preselectA;
  if (preselectB) selB.value = preselectB;
  else if (items.length > 1) selB.selectedIndex = 1;
}

async function runComparison(idA = null, idB = null) {
  const a = idA || $("compareSelectA").value;
  const b = idB || $("compareSelectB").value;
  if (!a || !b) return;
  const resp = await fetch("/api/compare", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ audit_id_a: a, audit_id_b: b }),
  });
  if (!resp.ok) {
    $("compareResultContainer").innerHTML = `<div class="alert alert-error">Не вдалося виконати порівняння.</div>`;
    return;
  }
  const cmp = await resp.json();
  renderComparisonResult(cmp);
}

function renderComparisonResult(cmp) {
  $("compareResultContainer").innerHTML = `
    <div class="summary-box" style="margin-bottom:18px;">${escapeHtml(cmp.summary_uk)}</div>
    <div class="two-col">
      <div class="sub-card">
        <h3>Радар порівняння</h3>
        ${renderRadarChartSvg(cmp.dimensions, cmp.audit_a.domain, cmp.audit_b.domain)}
      </div>
      <div class="sub-card">
        <h3>Матриця показників</h3>
        <table class="data-table">
          <tr>
            <th>Категорія</th>
            <th>${escapeHtml(cmp.audit_a.domain)}</th>
            <th>${escapeHtml(cmp.audit_b.domain)}</th>
            <th>Різниця</th>
          </tr>
          ${cmp.dimensions
            .map(
              (d) => `
            <tr>
              <td><strong>${escapeHtml(d.label_uk)}</strong></td>
              <td>${d.score_a}</td>
              <td>${d.score_b}</td>
              <td><span class="badge ${d.delta_a_minus_b > 0 ? "b-ok" : d.delta_a_minus_b < 0 ? "b-warning" : "b-info"}">${d.delta_a_minus_b > 0 ? "+" : ""}${d.delta_a_minus_b}</span></td>
            </tr>
          `
            )
            .join("")}
        </table>
      </div>
    </div>
    <div class="two-col">
      <div class="sub-card">
        <h3>Ключові переваги: ${escapeHtml(cmp.audit_a.domain)}</h3>
        <ul style="padding-left:18px;">${cmp.key_advantages_a.map((x) => `<li>${escapeHtml(x)}</li>`).join("")}</ul>
      </div>
      <div class="sub-card">
        <h3>Ключові переваги: ${escapeHtml(cmp.audit_b.domain)}</h3>
        <ul style="padding-left:18px;">${cmp.key_advantages_b.map((x) => `<li>${escapeHtml(x)}</li>`).join("")}</ul>
      </div>
    </div>
  `;
}

document.addEventListener("DOMContentLoaded", () => {
  syncAiBadge();
  initSpotlightCards();
  initScrollReveals();
  loadArchitecture();

  document.querySelectorAll(".nav-btn").forEach((btn) => {
    btn.addEventListener("click", () => showView(btn.dataset.view));
  });
  $("brandLogo").addEventListener("click", () => showView("analyze"));

  document.querySelectorAll(".chip").forEach((chip) => {
    chip.addEventListener("click", () => {
      $("domainInput").value = chip.dataset.domain;
      $("domainInput").focus();
    });
  });

  const toggleCompBtn = $("toggleCompetitorBtn");
  const compWrap = $("competitorWrap");
  if (toggleCompBtn && compWrap) {
    toggleCompBtn.addEventListener("click", () => {
      compWrap.classList.toggle("hidden");
      if (!compWrap.classList.contains("hidden")) {
        $("competitorInput").focus();
      }
    });
  }

  const scrollLauncher = $("scrollToLauncherBtn");
  if (scrollLauncher) {
    scrollLauncher.addEventListener("click", () => {
      window.scrollTo({ top: 0, behavior: "smooth" });
      setTimeout(() => $("domainInput")?.focus(), 350);
    });
  }

  // AI Modal
  $("openAiModalBtn").addEventListener("click", () => {
    const { provider, apiKey } = getAiSettings();
    $("llmProviderSelect").value = provider;
    $("llmApiKeyInput").value = apiKey;
    $("aiModal").classList.remove("hidden");
  });
  const closeModal = () => $("aiModal").classList.add("hidden");
  $("closeAiModalBtn").addEventListener("click", closeModal);
  $("closeAiBackdrop").addEventListener("click", closeModal);
  $("clearAiKeyBtn").addEventListener("click", () => {
    sessionStorage.removeItem("seo_llm_api_key");
    sessionStorage.setItem("seo_llm_provider", "auto");
    $("llmApiKeyInput").value = "";
    $("llmProviderSelect").value = "auto";
    syncAiBadge();
    showToast("Налаштування AI скинуто на локальний режим");
    closeModal();
  });
  $("saveAiSettingsBtn").addEventListener("click", () => {
    sessionStorage.setItem("seo_llm_provider", $("llmProviderSelect").value);
    const key = $("llmApiKeyInput").value.trim();
    if (key) sessionStorage.setItem("seo_llm_api_key", key);
    else sessionStorage.removeItem("seo_llm_api_key");
    syncAiBadge();
    showToast("AI-налаштування збережено ✓");
    closeModal();
  });

  // Audit Form Submit
  $("auditForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    const domain = $("domainInput").value.trim();
    const competitor = $("competitorInput").value.trim();
    const maxPages = parseInt($("maxPagesSelect").value, 10) || 5;
    const errBox = $("analyzeError");
    errBox.classList.add("hidden");
    if (!domain) return;

    const btn = $("startAuditBtn");
    btn.disabled = true;
    btn.querySelector("span").textContent = "Працюють...";

    try {
      const reportA = await runSingleAuditWithStream(domain, maxPages, true);
      state.activeTab = "recs";
      renderReport(reportA);
      showToast(`Аудит ${reportA.domain} завершено (${reportA.scores.overall}/100)`);

      if (competitor) {
        $("livePipelineSubtitle").textContent = `Аудит конкурента: ${competitor}...`;
        const reportB = await runSingleAuditWithStream(competitor, maxPages, false);
        await loadCompareOptions(reportA.audit_id, reportB.audit_id);
        await runComparison(reportA.audit_id, reportB.audit_id);
        showView("compare");
      } else {
        showView("report");
      }
    } catch (err) {
      errBox.textContent = err.message || "Сталася помилка під час аудиту.";
      errBox.classList.remove("hidden");
    } finally {
      btn.disabled = false;
      btn.querySelector("span").textContent = "Запустити";
    }
  });

  $("refreshHistoryBtn").addEventListener("click", loadHistory);
  $("historySearchInput").addEventListener("input", () => loadHistory());
  $("runCompareBtn").addEventListener("click", () => runComparison());
});

window.openSavedAudit = openSavedAudit;
window.deleteSavedAudit = deleteSavedAudit;
