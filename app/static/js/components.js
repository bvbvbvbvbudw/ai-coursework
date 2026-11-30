/* Pure-JS SVG visualizations, XSS-safe HTML helpers, and report tab renderers (Ignite Bento + DR) */

function escapeHtml(value) {
  if (value === null || value === undefined) return "";
  return String(value)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

function scoreColor(score) {
  if (score >= 85) return "#10b981";
  if (score >= 70) return "#ff8a2b";
  if (score >= 50) return "#fbbf24";
  return "#ef4444";
}

function renderScoreRingSvg(score, grade) {
  const r = 58;
  const c = 2 * Math.PI * r;
  const pct = Math.max(0, Math.min(100, Number(score) || 0));
  const offset = c - (pct / 100) * c;
  const color = scoreColor(pct);
  return `
    <svg width="144" height="144" viewBox="0 0 144 144" aria-label="Загальна оцінка ${pct}">
      <circle cx="72" cy="72" r="${r}" fill="none" stroke="rgba(255,255,255,0.08)" stroke-width="11"></circle>
      <circle class="score-ring-arc" cx="72" cy="72" r="${r}" fill="none" stroke="${color}" stroke-width="11"
        stroke-linecap="round" stroke-dasharray="${c.toFixed(1)}" stroke-dashoffset="${c.toFixed(1)}"
        data-target-offset="${offset.toFixed(1)}"
        transform="rotate(-90 72 72)"></circle>
      <text class="score-ring-num" x="72" y="69" text-anchor="middle" fill="#f8fafc" font-size="29" font-weight="800" data-target="${pct}">0</text>
      <text x="72" y="92" text-anchor="middle" fill="${color}" font-size="14" font-weight="700">Рейтинг ${escapeHtml(grade)}</text>
    </svg>
  `;
}

function renderMetricCard(title, score, hint) {
  const s = Math.max(0, Math.min(100, Number(score) || 0));
  const color = scoreColor(s);
  return `
    <div class="metric-card spotlight-card">
      <div class="metric-card-top">
        <span>${escapeHtml(title)}</span>
        <span class="muted">${escapeHtml(hint || "")}</span>
      </div>
      <div class="metric-val" style="color:${color}">${s}<span style="font-size:0.95rem;color:#a1a1aa">/100</span></div>
      <div class="progress-bar">
        <div class="progress-fill" style="width:${s}%;background:${color}"></div>
      </div>
    </div>
  `;
}

function renderKeywordsSvgChart(keywords) {
  if (!keywords || !keywords.length) {
    return `<p class="muted">Ключові слова не виявлено (недостатньо тексту).</p>`;
  }
  const maxCount = Math.max(...keywords.map((k) => k.count), 1);
  return `
    <div style="display:flex;flex-direction:column;gap:8px;">
      ${keywords
        .map((k) => {
          const w = Math.max(6, Math.round((k.count / maxCount) * 100));
          return `
            <div style="display:grid;grid-template-columns:130px 1fr 90px;gap:10px;align-items:center;font-size:0.86rem;">
              <span style="overflow:hidden;text-overflow:ellipsis;white-space:nowrap;" title="${escapeHtml(k.term)}"><strong>${escapeHtml(k.term)}</strong></span>
              <div class="progress-bar" style="height:10px;">
                <div class="progress-fill" style="width:${w}%;background:linear-gradient(90deg,#ff5a1f,#fbbf24)"></div>
              </div>
              <span class="muted" style="text-align:right">${k.count} (${k.density_pct}%)</span>
            </div>
          `;
        })
        .join("")}
    </div>
  `;
}

function renderRadarChartSvg(dimensions, nameA, nameB) {
  const axes = dimensions.filter((d) => d.key !== "overall");
  if (!axes.length) return "";
  const size = 340;
  const cx = size / 2;
  const cy = size / 2;
  const maxR = 115;
  const n = axes.length;

  const pointAt = (idx, val) => {
    const angle = (Math.PI * 2 * idx) / n - Math.PI / 2;
    const r = (Math.max(0, Math.min(100, val)) / 100) * maxR;
    return [cx + r * Math.cos(angle), cy + r * Math.sin(angle)];
  };

  const rings = [25, 50, 75, 100]
    .map((lvl) => {
      const pts = axes.map((_, i) => pointAt(i, lvl).join(",")).join(" ");
      return `<polygon points="${pts}" fill="none" stroke="rgba(255,255,255,0.12)" stroke-width="1"></polygon>`;
    })
    .join("");

  const spokes = axes
    .map((ax, i) => {
      const [x, y] = pointAt(i, 100);
      const [lx, ly] = pointAt(i, 122);
      return `
        <line x1="${cx}" y1="${cy}" x2="${x}" y2="${y}" stroke="rgba(255,255,255,0.12)" stroke-width="1"></line>
        <text x="${lx}" y="${ly}" text-anchor="middle" dominant-baseline="middle" fill="#e4e4e7" font-size="11" font-weight="600">
          ${escapeHtml(ax.label_uk.split(" ")[0])}
        </text>
      `;
    })
    .join("");

  const polyA = axes.map((ax, i) => pointAt(i, ax.score_a).join(",")).join(" ");
  const polyB = axes.map((ax, i) => pointAt(i, ax.score_b).join(",")).join(" ");

  return `
    <div style="display:flex;flex-direction:column;align-items:center;">
      <svg width="340" height="340" viewBox="0 0 ${size} ${size}">
        ${rings}
        ${spokes}
        <polygon points="${polyA}" fill="rgba(255,90,31,0.28)" stroke="#ff5a1f" stroke-width="2.5"></polygon>
        <polygon points="${polyB}" fill="rgba(56,189,248,0.22)" stroke="#38bdf8" stroke-width="2.5"></polygon>
      </svg>
      <div style="display:flex;gap:18px;font-size:0.86rem;">
        <span><span style="display:inline-block;width:12px;height:12px;background:#ff5a1f;border-radius:3px;margin-right:6px;"></span>${escapeHtml(nameA)}</span>
        <span><span style="display:inline-block;width:12px;height:12px;background:#38bdf8;border-radius:3px;margin-right:6px;"></span>${escapeHtml(nameB)}</span>
      </div>
    </div>
  `;
}

function renderRecommendationsTab(report, prioFilter = "all", catFilter = "all") {
  const categories = Array.from(new Set(report.recommendations.map((r) => r.category)));
  const filtered = report.recommendations.filter((r) => {
    const okP = prioFilter === "all" || r.priority === prioFilter;
    const okC = catFilter === "all" || r.category === catFilter;
    return okP && okC;
  });

  const prioLabels = {
    critical: "Критично",
    high: "Високий",
    medium: "Середній",
    low: "Низький",
  };

  return `
    <div class="rec-filters">
      <select id="recPrioFilter" style="width:210px;height:40px;">
        <option value="all" ${prioFilter === "all" ? "selected" : ""}>Усі пріоритети (${report.recommendations.length})</option>
        <option value="critical" ${prioFilter === "critical" ? "selected" : ""}>Критичні</option>
        <option value="high" ${prioFilter === "high" ? "selected" : ""}>Високі</option>
        <option value="medium" ${prioFilter === "medium" ? "selected" : ""}>Середні</option>
        <option value="low" ${prioFilter === "low" ? "selected" : ""}>Низькі</option>
      </select>
      <select id="recCatFilter" style="width:240px;height:40px;">
        <option value="all" ${catFilter === "all" ? "selected" : ""}>Усі категорії</option>
        ${categories
          .map((c) => `<option value="${escapeHtml(c)}" ${catFilter === c ? "selected" : ""}>${escapeHtml(c)}</option>`)
          .join("")}
      </select>
    </div>
    ${
      filtered.length
        ? filtered
            .map(
              (r) => `
          <div class="rec-card prio-${escapeHtml(r.priority)} spotlight-card">
            <div class="rec-top">
              <span class="badge b-${escapeHtml(r.priority)}">${escapeHtml(prioLabels[r.priority] || r.priority)}</span>
              <span class="pill">${escapeHtml(r.category)}</span>
              <span class="muted">Агент: ${escapeHtml(r.source_agent)}</span>
            </div>
            <h4>${escapeHtml(r.title)}</h4>
            <p style="margin:0 0 8px;">${escapeHtml(r.description)}</p>
            <p style="margin:0 0 8px;font-size:0.88rem;color:#6ee7b7;"><strong>Ефект:</strong> ${escapeHtml(r.impact)}</p>
            <ul style="margin:0;padding-left:20px;font-size:0.9rem;">
              ${r.fix_steps.map((s) => `<li>${escapeHtml(s)}</li>`).join("")}
            </ul>
            ${
              r.code_snippet
                ? `<div class="code-block-wrap">
                    <button type="button" class="code-copy-btn">Копіювати</button>
                    <pre><code>${escapeHtml(r.code_snippet)}</code></pre>
                   </div>`
                : ""
            }
          </div>
        `
            )
            .join("")
        : `<div class="sub-card"><p class="muted">Немає рекомендацій за обраним фільтром.</p></div>`
    }
  `;
}

function renderAuthorityTab(report) {
  const auth = report.authority || {
    domain_rating: 0,
    dr_label_uk: "Не оцінено",
    referring_domains_count: 0,
    estimated_backlink_mentions: 0,
    referring_domains: [],
    top_outbound_domains: [],
    methodology_note: "",
  };

  const tierLabels = {
    high: "Високий траст",
    medium: "Середній",
    community: "Спільнота",
  };
  const tierBadge = {
    high: "b-confirmed",
    medium: "b-info",
    community: "b-medium",
  };

  const maxOut = Math.max(...(auth.top_outbound_domains || []).map((o) => o.links_count), 1);

  return `
    <div class="metrics-grid" style="margin-bottom:18px;">
      <div class="metric-card spotlight-card" style="border-color:rgba(255,90,31,0.35);">
        <div class="metric-card-top"><span>Domain Rating (DR)</span><span class="muted">0–100</span></div>
        <div class="metric-val" style="color:${scoreColor(auth.domain_rating)}">${auth.domain_rating}<span style="font-size:0.95rem;color:#a1a1aa">/100</span></div>
        <div class="muted">${escapeHtml(auth.dr_label_uk)}</div>
      </div>

      <div class="metric-card spotlight-card">
        <div class="metric-card-top"><span>Referring Domains</span><span class="muted">Підтверджено</span></div>
        <div class="metric-val" style="color:#fdba74">${auth.referring_domains_count}</div>
        <div class="muted">Згадок / посилань: ${auth.estimated_backlink_mentions}</div>
      </div>

      <div class="metric-card spotlight-card">
        <div class="metric-card-top"><span>Tranco Global Rank</span><span class="muted">Трафік / Вага</span></div>
        <div class="metric-val" style="color:#fde68a">${auth.tranco_rank ? `#${auth.tranco_rank.toLocaleString("uk-UA")}` : "н/д"}</div>
        <div class="muted">${auth.open_pagerank !== null && auth.open_pagerank !== undefined ? `Open PageRank: ${auth.open_pagerank}/10` : "Wikipedia EN: " + auth.wikipedia_en_links + " • UK: " + auth.wikipedia_uk_links}</div>
      </div>

      <div class="metric-card spotlight-card">
        <div class="metric-card-top"><span>Вік домену та RDAP</span><span class="muted">${auth.dnssec_enabled ? "DNSSEC ✓" : "DNSSEC —"}</span></div>
        <div class="metric-val" style="color:#6ee7b7">${auth.domain_age_years !== null && auth.domain_age_years !== undefined ? `${auth.domain_age_years} р.` : "н/д"}</div>
        <div class="muted">${escapeHtml(auth.registered_date ? `З ${auth.registered_date}` : "Дата не розкрита")}${auth.registrar ? ` • ${escapeHtml(auth.registrar)}` : ""}</div>
      </div>
    </div>

    <div class="sub-card">
      <h3>Підтверджені домени-донори (Referring Domains — ${auth.referring_domains.length})</h3>
      ${
        auth.referring_domains.length
          ? `<div style="overflow-x:auto;">
              <table class="data-table">
                <tr>
                  <th>Домен-донор</th>
                  <th>Рівень авторитету</th>
                  <th>Тип посилання</th>
                  <th>Знайдено згадок</th>
                  <th>Приклади сторінок</th>
                </tr>
                ${auth.referring_domains
                  .map(
                    (rd) => `
                  <tr>
                    <td><strong>${escapeHtml(rd.source_domain)}</strong></td>
                    <td><span class="badge ${tierBadge[rd.authority_tier] || "b-info"}">${escapeHtml(tierLabels[rd.authority_tier] || rd.authority_tier)}</span></td>
                    <td>${escapeHtml(rd.link_type)}</td>
                    <td><strong>${rd.backlinks_found}</strong></td>
                    <td>
                      ${
                        rd.sample_pages && rd.sample_pages.length
                          ? `<ul style="margin:0;padding-left:16px;font-size:0.83rem;">
                              ${rd.sample_pages
                                .map(
                                  (sp) =>
                                    `<li><a href="${escapeHtml(sp.url)}" target="_blank" rel="noopener noreferrer" style="color:#fdba74;">${escapeHtml(sp.title)} ↗</a></li>`
                                )
                                .join("")}
                             </ul>`
                          : `<span class="muted">—</span>`
                      }
                    </td>
                  </tr>
                `
                  )
                  .join("")}
              </table>
            </div>`
          : `<p class="muted">Публічних підтверджених Referring Domains (Wikipedia, Hacker News, архіви) для цього домену не знайдено.</p>`
      }
    </div>

    <div class="two-col">
      <div class="sub-card">
        <h3>Топ вихідних доменів із сайту (Outbound Domains)</h3>
        ${
          auth.top_outbound_domains && auth.top_outbound_domains.length
            ? `<div style="display:flex;flex-direction:column;gap:8px;">
                ${auth.top_outbound_domains
                  .map((o) => {
                    const w = Math.max(8, Math.round((o.links_count / maxOut) * 100));
                    return `
                      <div style="display:grid;grid-template-columns:180px 1fr 56px;gap:10px;align-items:center;font-size:0.85rem;">
                        <span style="overflow:hidden;text-overflow:ellipsis;white-space:nowrap;"><strong>${escapeHtml(o.domain)}</strong></span>
                        <div class="progress-bar" style="height:8px;">
                          <div class="progress-fill" style="width:${w}%;background:linear-gradient(90deg,#ff5a1f,#38bdf8)"></div>
                        </div>
                        <span class="muted" style="text-align:right">${o.links_count}</span>
                      </div>
                    `;
                  })
                  .join("")}
               </div>`
            : `<p class="muted">Зовнішніх посилань на просканованих сторінках не виявлено.</p>`
        }
      </div>

      <div class="sub-card">
        <h3>Методологія розрахунку DR та донорів</h3>
        <p style="font-size:0.9rem;color:var(--text-muted);margin:0 0 10px;">${escapeHtml(auth.methodology_note)}</p>
        <ul style="margin:0;padding-left:18px;font-size:0.86rem;color:var(--text-muted);">
          <li><strong>Tranco Global Rank</strong>: до 42 балів за глобальною популярністю домену.</li>
          <li><strong>Wikipedia EN / UK</strong>: до 24 балів за енциклопедичні цитування (<code>exturlusage</code>).</li>
          <li><strong>Hacker News</strong>: до 16 балів за обговорення у технологічній спільноті.</li>
          <li><strong>Вік домену (RDAP / Wayback) + DNSSEC + HTTPS</strong>: до 18 балів довіри інфраструктури.</li>
        </ul>
      </div>
    </div>
  `;
}

function renderSeoTab(report) {
  const s = report.seo;
  return `
    <div class="sub-card">
      <h3>Попередній перегляд у Google SERP</h3>
      <div class="serp-preview">
        <div class="serp-url">${escapeHtml(report.normalized_url)}</div>
        <div class="serp-title">${escapeHtml(s.title || "Заголовок <title> відсутній")}</div>
        <div class="serp-desc">${escapeHtml(s.meta_description || "Мета-опис відсутній — пошукова система згенерує фрагмент тексту сторінки автоматично.")}</div>
      </div>
    </div>

    <div class="two-col">
      <div class="sub-card">
        <h3>Мета-теги та базові параметри</h3>
        <table class="data-table">
          <tr><th>Тег / Параметр</th><th>Стан</th><th>Деталі</th></tr>
          ${s.meta_checks
            .map(
              (m) => `
            <tr>
              <td><strong>${escapeHtml(m.name)}</strong><br><span class="muted">${escapeHtml(m.recommended)}</span></td>
              <td><span class="badge b-${escapeHtml(m.status)}">${escapeHtml(m.status.toUpperCase())}</span></td>
              <td>${escapeHtml(m.value || "—")} ${m.length ? `(${m.length} симв.)` : ""}<br><span class="muted">${escapeHtml(m.note)}</span></td>
            </tr>
          `
            )
            .join("")}
          <tr>
            <td><strong>robots.txt / sitemap.xml</strong></td>
            <td><span class="badge ${s.robots_txt_present && s.sitemap_xml_present ? "b-ok" : "b-warning"}">${s.robots_txt_present && s.sitemap_xml_present ? "OK" : "УВАГА"}</span></td>
            <td>robots.txt: ${s.robots_txt_present ? "є" : "немає"} | sitemap.xml: ${s.sitemap_xml_present ? `є (${s.sitemap_urls_count} URL)` : "немає"}</td>
          </tr>
          <tr>
            <td><strong>HTTPS та чисті URL</strong></td>
            <td><span class="badge ${s.https_enabled ? "b-ok" : "b-error"}">${s.https_enabled ? "HTTPS" : "HTTP"}</span></td>
            <td>Чистих URL: ${s.clean_urls_ratio_pct}%</td>
          </tr>
        </table>
      </div>

      <div class="sub-card">
        <h3>Ієрархія заголовків (H1–H6) та назви</h3>
        <p class="muted" style="margin-bottom:10px;">
          H1: <strong>${s.headings.h1_count}</strong> |
          H2: <strong>${s.headings.counts_by_level.h2 || 0}</strong> |
          H3: <strong>${s.headings.counts_by_level.h3 || 0}</strong> |
          Ієрархія: <span class="badge ${s.headings.hierarchy_valid ? "b-ok" : "b-warning"}">${s.headings.hierarchy_valid ? "Коректна" : "Порушена"}</span>
        </p>
        ${
          s.headings.hierarchy_issues.length || s.naming_issues.length
            ? `<ul style="color:#fca5a5;font-size:0.86rem;margin:0 0 10px;padding-left:18px;">
                ${[...s.headings.hierarchy_issues, ...s.naming_issues].map((x) => `<li>${escapeHtml(x)}</li>`).join("")}
               </ul>`
            : ""
        }
        <div class="heading-list">
          ${
            s.headings.nodes.length
              ? s.headings.nodes
                  .map(
                    (h) => `
                  <div class="heading-item" style="margin-left:${(h.level - 1) * 14}px">
                    <span class="h-tag">H${h.level}</span>
                    <span>${escapeHtml(h.text)}</span>
                  </div>
                `
                  )
                  .join("")
              : `<p class="muted">Заголовків H1–H6 не знайдено.</p>`
          }
        </div>
      </div>
    </div>

    <div class="two-col">
      <div class="sub-card">
        <h3>Зображення, Семантика та Дублікати</h3>
        <p>Усього зображень: <strong>${s.images.total_images}</strong> | З атрибутом alt: <strong>${s.images.with_alt} (${s.images.alt_coverage_pct}%)</strong> | Без alt: <strong>${s.images.missing_alt}</strong></p>
        <p>Семантичні HTML5 теги знайдено: <strong>${escapeHtml(s.semantic_tags_found.join(", ") || "немає")}</strong></p>
        ${s.semantic_tags_missing.length ? `<p class="muted">Відсутні семантичні теги: ${escapeHtml(s.semantic_tags_missing.join(", "))}</p>` : ""}
        <p>Внутрішніх посилань: <strong>${s.internal_links_count}</strong> | Зовнішніх: <strong>${s.external_links_count}</strong></p>
        ${s.duplicate_titles.length ? `<p style="color:#fcd34d;">Дублікати title: ${escapeHtml(s.duplicate_titles.join(", "))}</p>` : ""}
        ${s.broken_internal_links.length ? `<p style="color:#fca5a5;">Биті сторінки: ${escapeHtml(s.broken_internal_links.join(", "))}</p>` : ""}
      </div>

      <div class="sub-card">
        <h3>Open Graph, Twitter та Security Headers</h3>
        <p>Open Graph тегів: <strong>${Object.keys(s.open_graph_tags).length}</strong> | Twitter Card: <strong>${escapeHtml(s.twitter_tags["twitter:card"] || "відсутній")}</strong></p>
        <table class="data-table">
          <tr><th>Security Header</th><th>Стан</th></tr>
          ${s.security_headers
            .map(
              (sh) => `
            <tr>
              <td><strong>${escapeHtml(sh.name)}</strong><br><span class="muted">${escapeHtml(sh.importance)}</span></td>
              <td><span class="badge ${sh.present ? "b-ok" : "b-warning"}">${sh.present ? "Є" : "Відсутній"}</span></td>
            </tr>
          `
            )
            .join("")}
        </table>
      </div>
    </div>
  `;
}

function renderContentTab(report) {
  const cm = report.content_marketing;
  const tq = cm.text_quality;
  const mk = cm.marketing;
  return `
    <div class="two-col">
      <div class="sub-card">
        <h3>SEO-категорія та тематика сайту</h3>
        <p style="font-size:1.2rem;font-weight:700;margin:0 0 6px;color:#fdba74;">${escapeHtml(cm.category.category)}</p>
        <p class="muted" style="margin-bottom:10px;">Підкатегорія: ${escapeHtml(cm.category.subcategory)} • Впевненість: <strong>${cm.category.confidence}%</strong></p>
        ${cm.category.runner_up ? `<p class="muted">Альтернативна категорія: ${escapeHtml(cm.category.runner_up)}</p>` : ""}
        <ul style="padding-left:18px;font-size:0.88rem;">
          ${cm.category.signals.map((sig) => `<li>${escapeHtml(sig)}</li>`).join("")}
        </ul>
        ${cm.ai_copy_critique ? `<div class="summary-box"><strong>AI-оцінка текстів:</strong><br>${escapeHtml(cm.ai_copy_critique)}</div>` : ""}
      </div>

      <div class="sub-card">
        <h3>Якість текстів і копірайтингу</h3>
        <table class="data-table">
          <tr><td>Загальна кількість слів</td><td><strong>${tq.word_count}</strong> (сер. ${tq.avg_words_per_page}/стор.)</td></tr>
          <tr><td>Читабельність тексту</td><td><strong>${tq.readability_score}/100</strong> (${escapeHtml(tq.readability_label)})</td></tr>
          <tr><td>Середня довжина речення</td><td><strong>${tq.avg_sentence_length} слів</strong></td></tr>
          <tr><td>Лексичне різноманіття (TTR)</td><td><strong>${tq.lexical_diversity_ttr}</strong></td></tr>
          <tr><td>Співвідношення текст / HTML</td><td><strong>${tq.text_to_html_ratio_pct}%</strong></td></tr>
          <tr><td>Виявлені мови</td><td><strong>${escapeHtml(tq.detected_languages.join(", ") || "Не визначено")}</strong></td></tr>
        </table>
        ${
          tq.copy_issues.length
            ? `<ul style="color:#fcd34d;font-size:0.86rem;padding-left:18px;margin-top:10px;">
                ${tq.copy_issues.map((i) => `<li>${escapeHtml(i)}</li>`).join("")}
               </ul>`
            : `<p style="color:#6ee7b7;font-size:0.88rem;margin-top:10px;">Критичних недоліків у текстах не виявлено.</p>`
        }
      </div>
    </div>

    <div class="two-col">
      <div class="sub-card">
        <h3>Топ-10 ключових слів (частота та щільність)</h3>
        ${renderKeywordsSvgChart(tq.top_keywords)}
      </div>

      <div class="sub-card">
        <h3>Маркетингова готовність та конверсії</h3>
        <p>Заклики до дії (CTA): <strong>${mk.cta_count}</strong> ${mk.cta_samples.length ? `(${escapeHtml(mk.cta_samples.slice(0, 5).join(", "))})` : ""}</p>
        <p>Системи аналітики: <strong>${escapeHtml(mk.analytics_tools.join(", ") || "Не виявлено")}</strong></p>
        <p>Соціальні мережі: <strong>${escapeHtml(Object.keys(mk.social_links).join(", ") || "Не виявлено")}</strong></p>
        <p>Сигнали довіри: <strong>${escapeHtml(mk.trust_signals.join(", ") || "Мінімальні")}</strong></p>
        ${
          mk.missing_marketing_signals.length
            ? `<ul style="color:#fcd34d;font-size:0.86rem;padding-left:18px;">
                ${mk.missing_marketing_signals.map((m) => `<li>${escapeHtml(m)}</li>`).join("")}
               </ul>`
            : ""
        }
      </div>
    </div>
  `;
}

function renderGeoTab(report) {
  const g = report.geo;
  return `
    <div class="two-col">
      <div class="sub-card">
        <h3>AI-краулери (GEO Access Matrix)</h3>
        <table class="data-table">
          <tr><th>Бот</th><th>Платформа</th><th>Доступ</th></tr>
          ${g.ai_bots
            .map(
              (b) => `
            <tr>
              <td><strong>${escapeHtml(b.bot_name)}</strong></td>
              <td>${escapeHtml(b.owner)}</td>
              <td><span class="badge ${b.allowed ? "b-ok" : "b-blocked"}">${b.allowed ? "Дозволено" : "Заблоковано"}</span></td>
            </tr>
          `
            )
            .join("")}
        </table>
      </div>

      <div class="sub-card">
        <h3>llms.txt, Schema.org та E-E-A-T</h3>
        <p>Файл <code>/llms.txt</code>: <span class="badge ${g.llms_txt_present ? "b-ok" : "b-warning"}">${g.llms_txt_present ? "Знайдено" : "Відсутній"}</span></p>
        <p>JSON-LD блоків: <strong>${g.structured_data.json_ld_count}</strong> | Типи Schema.org: <strong>${escapeHtml(g.structured_data.schema_types.join(", ") || "немає")}</strong></p>
        <p>Оцінка цитованості для AI: <strong>${g.eeat.citability_score}/100</strong> (FAQ-заголовків: ${g.eeat.faq_headings_count}, списків: ${g.eeat.structured_lists_count}, таблиць: ${g.eeat.tables_count})</p>
        <p>Локалізація: <code>html[lang]=${escapeHtml(g.localization.html_lang || "—")}</code> | hreflang тегів: <strong>${g.localization.hreflang_tags.length}</strong></p>
        ${
          g.geo_notes.length
            ? `<ul style="color:#fcd34d;font-size:0.86rem;padding-left:18px;">
                ${g.geo_notes.map((n) => `<li>${escapeHtml(n)}</li>`).join("")}
               </ul>`
            : ""
        }
      </div>
    </div>
  `;
}

function renderPerfTab(report) {
  const l = report.performance_ux.loading;
  const a = report.performance_ux.adaptability;
  return `
    <div class="two-col">
      <div class="sub-card">
        <h3>Швидкість завантаження (Loading — ${l.score}/100)</h3>
        <table class="data-table">
          <tr><td>TTFB (час до першого байту)</td><td><strong>${l.ttfb_ms} мс</strong></td></tr>
          <tr><td>Повне завантаження HTML</td><td><strong>${l.total_load_ms} мс</strong> (сер. ${l.avg_page_load_ms} мс)</td></tr>
          <tr><td>Розмір HTML</td><td><strong>${l.html_size_kb} КБ</strong></td></tr>
          <tr><td>Протокол / Стиснення</td><td><strong>${escapeHtml(l.http_version)}</strong> / <strong>${escapeHtml(l.compression_encoding || "Без стиснення")}</strong></td></tr>
          <tr><td>Кешування (Cache-Control / ETag)</td><td>${escapeHtml(l.cache_control || (l.etag_present ? "ETag є" : "Відсутнє"))}</td></tr>
          <tr><td>Блокуючі скрипти / стилі у &lt;head&gt;</td><td><strong>${l.render_blocking_scripts}</strong> скриптів / <strong>${l.render_blocking_styles}</strong> CSS (async/defer: ${l.async_or_defer_scripts})</td></tr>
        </table>
        ${
          l.loading_issues.length
            ? `<ul style="color:#fcd34d;font-size:0.86rem;padding-left:18px;margin-top:10px;">
                ${l.loading_issues.map((i) => `<li>${escapeHtml(i)}</li>`).join("")}
               </ul>`
            : `<p style="color:#6ee7b7;font-size:0.88rem;margin-top:10px;">Критичних вузьких місць завантаження не виявлено.</p>`
        }
      </div>

      <div class="sub-card">
        <h3>Адаптивність та Mobile UX (${a.score}/100)</h3>
        <table class="data-table">
          <tr><td>Meta Viewport</td><td><span class="badge ${a.viewport_valid ? "b-ok" : "b-error"}">${a.viewport_valid ? "Валідний" : "Проблема"}</span> <span class="muted">${escapeHtml(a.viewport_content || "відсутній")}</span></td></tr>
          <tr><td>Заборона зуму (доступність)</td><td>${a.zoom_disabled ? '<span class="badge b-error">Заборонено (погано)</span>' : '<span class="badge b-ok">Дозволено</span>'}</td></tr>
          <tr><td>@media запити (перевірено ${a.stylesheets_inspected} CSS)</td><td><strong>${a.media_queries_count}</strong></td></tr>
          <tr><td>Flexbox / CSS Grid</td><td><strong>${a.uses_flexbox_or_grid ? "Використовується" : "Не виявлено"}</strong></td></tr>
          <tr><td>Адаптивні зображення (srcset / picture)</td><td><strong>${a.responsive_images_count}</strong> srcset / <strong>${a.picture_elements_count}</strong> picture</td></tr>
          <tr><td>PWA Manifest / Apple Touch Icon</td><td>${a.pwa_manifest_present ? "Manifest є" : "Немає"} / ${a.apple_touch_icon_present ? "Icon є" : "Немає"}</td></tr>
        </table>
        ${
          a.adaptability_issues.length
            ? `<ul style="color:#fcd34d;font-size:0.86rem;padding-left:18px;margin-top:10px;">
                ${a.adaptability_issues.map((i) => `<li>${escapeHtml(i)}</li>`).join("")}
               </ul>`
            : `<p style="color:#6ee7b7;font-size:0.88rem;margin-top:10px;">Сайт демонструє добру мобільну адаптивність.</p>`
        }
      </div>
    </div>
  `;
}

function renderSearchPresenceTab(report) {
  const sp = report.search_presence;
  return `
    <div class="sub-card">
      <h3>Присутність у пошукових системах та відкритих веб-корпусах</h3>
      <p class="muted" style="margin-bottom:14px;">
        DNS-верифікації: <strong>${escapeHtml(sp.dns_verifications.join(", ") || "не виявлено")}</strong> &nbsp;|&nbsp;
        Meta-верифікації: <strong>${escapeHtml(sp.meta_verifications.join(", ") || "не виявлено")}</strong> &nbsp;|&nbsp;
        Wayback знімки: <strong>${sp.wayback_snapshots}</strong> &nbsp;|&nbsp;
        Common Crawl: <strong>${sp.common_crawl_found ? escapeHtml(sp.common_crawl_index || "Так") : "Не знайдено"}</strong>
      </p>
      <div class="engine-grid">
        ${sp.engines
          .map(
            (eng) => `
          <div class="engine-card spotlight-card">
            <div class="engine-head">
              <strong>${escapeHtml(eng.engine)}</strong>
              <span class="badge b-${escapeHtml(eng.status)}">${escapeHtml(eng.status_label_uk)}</span>
            </div>
            <ul class="engine-evidence">
              ${eng.evidence.map((ev) => `<li>${escapeHtml(ev)}</li>`).join("")}
            </ul>
            ${
              eng.live_search_url
                ? `<a class="btn btn-ghost btn-sm" href="${escapeHtml(eng.live_search_url)}" target="_blank" rel="noopener noreferrer">Перевірити site:${escapeHtml(report.domain)} ↗</a>`
                : ""
            }
          </div>
        `
          )
          .join("")}
      </div>
      ${sp.notes.map((n) => `<p class="muted" style="margin-top:12px;">${escapeHtml(n)}</p>`).join("")}
    </div>
  `;
}

function renderPagesTab(report) {
  return `
    <div class="sub-card">
      <h3>Проскановані сторінки (${report.pages.length})</h3>
      <div style="overflow-x:auto;">
        <table class="data-table">
          <tr>
            <th>URL</th>
            <th>HTTP</th>
            <th>Час</th>
            <th>Розмір</th>
            <th>Слів</th>
            <th>Title</th>
            <th>Проблеми</th>
          </tr>
          ${report.pages
            .map(
              (pg) => `
            <tr>
              <td style="max-width:260px;word-break:break-all;"><a href="${escapeHtml(pg.url)}" target="_blank" rel="noopener noreferrer" style="color:#fdba74;">${escapeHtml(pg.url)}</a></td>
              <td><span class="badge ${pg.status_code >= 200 && pg.status_code < 400 ? "b-ok" : "b-error"}">${pg.status_code}</span></td>
              <td>${pg.load_time_ms.toFixed(0)} мс</td>
              <td>${pg.size_kb} КБ</td>
              <td>${pg.word_count}</td>
              <td>${escapeHtml(pg.title || "—")}</td>
              <td>${pg.issues.length ? `<span style="color:#fcd34d;">${escapeHtml(pg.issues.join("; "))}</span>` : `<span style="color:#6ee7b7;">OK</span>`}</td>
            </tr>
          `
            )
            .join("")}
        </table>
      </div>
    </div>
  `;
}

function renderTraceTab(report) {
  const timings = Object.entries(report.agent_timings_ms || {});
  const maxT = Math.max(...timings.map(([, v]) => v), 1);
  return `
    <div class="sub-card">
      <h3>Час виконання кожного агента (мс)</h3>
      <div style="display:flex;flex-direction:column;gap:8px;">
        ${timings
          .map(([name, ms]) => {
            const w = Math.max(4, Math.round((ms / maxT) * 100));
            return `
              <div style="display:grid;grid-template-columns:180px 1fr 85px;gap:10px;align-items:center;font-size:0.86rem;">
                <strong>${escapeHtml(name)}</strong>
                <div class="progress-bar" style="height:10px;">
                  <div class="progress-fill" style="width:${w}%;background:linear-gradient(90deg,#ff5a1f,#fbbf24)"></div>
                </div>
                <span class="muted" style="text-align:right">${ms.toFixed(1)} мс</span>
              </div>
            `;
          })
          .join("")}
      </div>
    </div>
    <div class="sub-card">
      <h3>Повний журнал агентних міркувань (${report.agent_trace.length} подій)</h3>
      <div class="trace-console" style="max-height:460px;background:#06070b;border-radius:10px;">
        ${report.agent_trace
          .map(
            (ev) => `
          <div class="trace-row">
            <span class="trace-time">${escapeHtml((ev.timestamp || "").slice(11, 19))}</span>
            <span class="trace-agent">${escapeHtml(ev.agent_name)}</span>
            <span class="trace-type type-${escapeHtml(ev.event_type)}">${escapeHtml(ev.event_type)}</span>
            <span>${escapeHtml(ev.message)}</span>
          </div>
        `
          )
          .join("")}
      </div>
    </div>
  `;
}
