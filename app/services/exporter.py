"""Report exporters: JSON, standalone printable HTML, and Cyrillic-safe ReportLab PDF."""

from __future__ import annotations

import html
import io
from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from app.models.schemas import AuditReport

_FONT_REGISTERED = False
_FONT_REGULAR = "Helvetica"
_FONT_BOLD = "Helvetica-Bold"


def _ensure_cyrillic_fonts() -> tuple[str, str]:
    """Register Unicode Cyrillic TTF fonts for ReportLab on macOS/Linux/Windows."""
    global _FONT_REGISTERED, _FONT_REGULAR, _FONT_BOLD
    if _FONT_REGISTERED:
        return _FONT_REGULAR, _FONT_BOLD

    candidates = [
        (
            "/System/Library/Fonts/Supplemental/Arial.ttf",
            "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
        ),
        (
            "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        ),
        (
            "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
            "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
        ),
        (
            "C:/Windows/Fonts/arial.ttf",
            "C:/Windows/Fonts/arialbd.ttf",
        ),
    ]
    for reg_path, bold_path in candidates:
        if Path(reg_path).exists():
            pdfmetrics.registerFont(TTFont("CourseworkSans", reg_path))
            _FONT_REGULAR = "CourseworkSans"
            if Path(bold_path).exists():
                pdfmetrics.registerFont(TTFont("CourseworkSans-Bold", bold_path))
                _FONT_BOLD = "CourseworkSans-Bold"
            else:
                _FONT_BOLD = "CourseworkSans"
            break

    _FONT_REGISTERED = True
    return _FONT_REGULAR, _FONT_BOLD


def export_json(report: AuditReport) -> bytes:
    """Serialize full AuditReport to pretty UTF-8 JSON bytes."""
    return report.model_dump_json(indent=2).encode("utf-8")


def export_html(report: AuditReport) -> bytes:
    """Render a standalone, printable Ukrainian HTML report with embedded CSS."""
    e = html.escape
    recs_html = "".join(
        f"""
        <div class="rec rec-{e(r.priority)}">
            <div class="rec-head">
                <span class="badge badge-{e(r.priority)}">{e(r.priority.upper())}</span>
                <span class="rec-cat">{e(r.category)}</span>
                <span class="rec-agent">{e(r.source_agent)}</span>
            </div>
            <h4>{e(r.title)}</h4>
            <p>{e(r.description)}</p>
            <p class="impact"><strong>Очікуваний ефект:</strong> {e(r.impact)}</p>
            <ul>{"".join(f"<li>{e(step)}</li>" for step in r.fix_steps)}</ul>
            {f"<pre><code>{e(r.code_snippet)}</code></pre>" if r.code_snippet else ""}
        </div>
        """
        for r in report.recommendations
    )

    engines_rows = "".join(
        f"<tr><td>{e(eng.engine)}</td><td>{e(eng.status_label_uk)}</td>"
        f"<td>{e(', '.join(eng.evidence[:2]))}</td></tr>"
        for eng in report.search_presence.engines
    )

    doc = f"""<!DOCTYPE html>
<html lang="uk">
<head>
<meta charset="UTF-8">
<title>SEO та Маркетинговий Звіт — {e(report.domain)}</title>
<style>
  body {{ font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Arial, sans-serif; color: #0f172a; margin: 0; padding: 32px; background: #f8fafc; }}
  .container {{ max-width: 960px; margin: 0 auto; background: #ffffff; padding: 36px; border-radius: 14px; box-shadow: 0 4px 24px rgba(15,23,42,0.08); }}
  h1 {{ margin-top: 0; font-size: 26px; color: #0f172a; }}
  .meta {{ color: #475569; font-size: 14px; margin-bottom: 24px; }}
  .print-btn {{ background: #2563eb; color: #fff; border: none; padding: 10px 18px; border-radius: 8px; cursor: pointer; font-weight: 600; float: right; }}
  .grid {{ display: grid; grid-template-columns: repeat(4, 1fr); gap: 12px; margin: 20px 0 28px; }}
  .card {{ border: 1px solid #e2e8f0; border-radius: 10px; padding: 14px; background: #f8fafc; }}
  .card .val {{ font-size: 24px; font-weight: 700; color: #1d4ed8; }}
  .card .lbl {{ font-size: 12px; color: #475569; margin-top: 4px; }}
  .summary {{ background: #eff6ff; border-left: 4px solid #2563eb; padding: 16px; border-radius: 8px; margin-bottom: 24px; line-height: 1.55; }}
  table {{ width: 100%; border-collapse: collapse; margin: 16px 0 24px; font-size: 13px; }}
  th, td {{ border: 1px solid #e2e8f0; padding: 9px 12px; text-align: left; vertical-align: top; }}
  th {{ background: #f1f5f9; }}
  .rec {{ border: 1px solid #e2e8f0; border-radius: 10px; padding: 16px; margin-bottom: 14px; page-break-inside: avoid; }}
  .rec-head {{ display: flex; gap: 10px; align-items: center; margin-bottom: 8px; font-size: 12px; }}
  .badge {{ padding: 2px 8px; border-radius: 999px; font-weight: 700; color: #fff; }}
  .badge-critical {{ background: #dc2626; }}
  .badge-high {{ background: #ea580c; }}
  .badge-medium {{ background: #d97706; }}
  .badge-low {{ background: #0284c7; }}
  .rec h4 {{ margin: 4px 0 8px; }}
  pre {{ background: #0f172a; color: #e2e8f0; padding: 12px; border-radius: 8px; overflow-x: auto; font-size: 12px; }}
  @media print {{ body {{ background: #fff; padding: 0; }} .container {{ box-shadow: none; padding: 0; }} .print-btn {{ display: none; }} }}
</style>
</head>
<body>
<div class="container">
  <button class="print-btn" onclick="window.print()">Друкувати / PDF</button>
  <h1>Аудит SEO та маркетингової якості: {e(report.domain)}</h1>
  <div class="meta">
    URL: {e(report.normalized_url)} &nbsp;|&nbsp;
    Категорія: <strong>{e(report.content_marketing.category.category)}</strong> ({report.content_marketing.category.confidence}%) &nbsp;|&nbsp;
    Сторінок перевірено: {report.pages_crawled} &nbsp;|&nbsp;
    Час: {report.duration_seconds} с
  </div>

  <div class="grid">
    <div class="card"><div class="val">{report.scores.overall}/100 ({e(report.scores.grade)})</div><div class="lbl">Загальний індекс</div></div>
    <div class="card"><div class="val">{report.scores.seo}/100</div><div class="lbl">SEO та мета-теги</div></div>
    <div class="card"><div class="val">{report.scores.content_marketing}/100</div><div class="lbl">Контент і маркетинг</div></div>
    <div class="card"><div class="val">{report.scores.geo}/100</div><div class="lbl">GEO (AI-пошук)</div></div>
    <div class="card"><div class="val">{report.scores.loading}/100</div><div class="lbl">Loading (швидкість)</div></div>
    <div class="card"><div class="val">{report.scores.adaptability}/100</div><div class="lbl">Адаптивність</div></div>
    <div class="card"><div class="val">{report.scores.search_presence}/100</div><div class="lbl">Пошукові системи</div></div>
    <div class="card"><div class="val">{report.authority.domain_rating}/100</div><div class="lbl">Domain Rating (DR)</div></div>
    <div class="card"><div class="val">{report.authority.referring_domains_count}</div><div class="lbl">Referring Domains</div></div>
    <div class="card"><div class="val">{report.performance_ux.loading.ttfb_ms:.0f} мс</div><div class="lbl">TTFB сервера</div></div>
  </div>

  <div class="summary"><strong>Резюме мультиагентної системи:</strong><br>{e(report.executive_summary)}</div>

  <h2>Мета-теги та основні параметри</h2>
  <table>
    <tr><th>Параметр</th><th>Значення</th><th>Статус</th></tr>
    <tr><td>Title</td><td>{e(report.seo.title or 'Відсутній')} ({report.seo.title_length} симв.)</td><td>{'OK' if report.seo.title else 'Помилка'}</td></tr>
    <tr><td>Meta Description</td><td>{e(report.seo.meta_description or 'Відсутній')} ({report.seo.meta_description_length} симв.)</td><td>{'OK' if report.seo.meta_description else 'Помилка'}</td></tr>
    <tr><td>H1 на головній</td><td>{e(', '.join(report.seo.headings.h1_texts) or 'Відсутній')}</td><td>Кількість: {report.seo.headings.h1_count}</td></tr>
    <tr><td>Viewport</td><td>{e(report.performance_ux.adaptability.viewport_content or 'Відсутній')}</td><td>{'Валідний' if report.performance_ux.adaptability.viewport_valid else 'Потребує уваги'}</td></tr>
  </table>

  <h2>Присутність у пошукових системах</h2>
  <table>
    <tr><th>Система / Індекс</th><th>Статус</th><th>Докази</th></tr>
    {engines_rows}
  </table>

  <h2>Пріоритезовані поради щодо виправлення ({len(report.recommendations)})</h2>
  {recs_html}
</div>
</body>
</html>"""
    return doc.encode("utf-8")


def export_pdf(report: AuditReport) -> bytes:
    """Generate a Cyrillic-ready PDF audit report using ReportLab."""
    font_reg, font_bold = _ensure_cyrillic_fonts()
    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf,
        pagesize=A4,
        leftMargin=16 * mm,
        rightMargin=16 * mm,
        topMargin=16 * mm,
        bottomMargin=16 * mm,
        title=f"SEO Audit - {report.domain}",
    )

    styles = getSampleStyleSheet()
    title_style = ParagraphStyle(
        "UkTitle",
        parent=styles["Heading1"],
        fontName=font_bold,
        fontSize=17,
        leading=21,
        textColor=colors.HexColor("#0f172a"),
        spaceAfter=6,
    )
    h2_style = ParagraphStyle(
        "UkH2",
        parent=styles["Heading2"],
        fontName=font_bold,
        fontSize=12.5,
        leading=16,
        textColor=colors.HexColor("#1e3a8a"),
        spaceBefore=12,
        spaceAfter=6,
    )
    body_style = ParagraphStyle(
        "UkBody",
        parent=styles["BodyText"],
        fontName=font_reg,
        fontSize=9.5,
        leading=13.5,
        textColor=colors.HexColor("#1e293b"),
        spaceAfter=5,
    )
    small_style = ParagraphStyle(
        "UkSmall",
        parent=body_style,
        fontSize=8.5,
        leading=12,
        textColor=colors.HexColor("#475569"),
    )

    e = html.escape
    story: list = []

    story.append(Paragraph(f"Звіт SEO та маркетингового аудиту: {e(report.domain)}", title_style))
    story.append(
        Paragraph(
            f"URL: {e(report.normalized_url)} | Категорія: {e(report.content_marketing.category.category)} "
            f"({report.content_marketing.category.confidence}%) | Сторінок: {report.pages_crawled}",
            small_style,
        )
    )
    story.append(Spacer(1, 6))

    score_rows = [
        [
            Paragraph("<b>Метрика</b>", body_style),
            Paragraph("<b>Оцінка</b>", body_style),
            Paragraph("<b>Метрика</b>", body_style),
            Paragraph("<b>Оцінка</b>", body_style),
        ],
        [
            Paragraph("Загальний індекс", body_style),
            Paragraph(f"{report.scores.overall}/100 ({e(report.scores.grade)})", body_style),
            Paragraph("Loading (швидкість)", body_style),
            Paragraph(f"{report.scores.loading}/100 ({report.performance_ux.loading.ttfb_ms:.0f} мс TTFB)", body_style),
        ],
        [
            Paragraph("SEO та Мета-теги", body_style),
            Paragraph(f"{report.scores.seo}/100", body_style),
            Paragraph("Адаптивність", body_style),
            Paragraph(f"{report.scores.adaptability}/100", body_style),
        ],
        [
            Paragraph("Контент і маркетинг", body_style),
            Paragraph(f"{report.scores.content_marketing}/100", body_style),
            Paragraph("GEO (AI-пошук)", body_style),
            Paragraph(f"{report.scores.geo}/100", body_style),
        ],
        [
            Paragraph("Пошукові системи", body_style),
            Paragraph(f"{report.scores.search_presence}/100", body_style),
            Paragraph("Domain Rating (DR)", body_style),
            Paragraph(f"{report.authority.domain_rating}/100 (RD: {report.authority.referring_domains_count})", body_style),
        ],
        [
            Paragraph("Слів у тексті", body_style),
            Paragraph(f"{report.content_marketing.text_quality.word_count}", body_style),
            Paragraph("Tranco Rank", body_style),
            Paragraph(f"#{report.authority.tranco_rank}" if report.authority.tranco_rank else "н/д", body_style),
        ],
    ]
    tbl = Table(score_rows, colWidths=[45 * mm, 42 * mm, 45 * mm, 44 * mm])
    tbl.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#e2e8f0")),
                ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#cbd5e1")),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("TOPPADDING", (0, 0), (-1, -1), 5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
            ]
        )
    )
    story.append(tbl)
    story.append(Spacer(1, 8))

    story.append(Paragraph("Виконавче резюме", h2_style))
    story.append(Paragraph(e(report.executive_summary), body_style))

    story.append(Paragraph("Ключові мета-теги", h2_style))
    story.append(Paragraph(f"<b>Title:</b> {e(report.seo.title or 'Відсутній')} ({report.seo.title_length} симв.)", body_style))
    story.append(
        Paragraph(
            f"<b>Description:</b> {e(report.seo.meta_description or 'Відсутній')} ({report.seo.meta_description_length} симв.)",
            body_style,
        )
    )
    story.append(
        Paragraph(
            f"<b>H1:</b> {e(', '.join(report.seo.headings.h1_texts) or 'Відсутній')} | "
            f"<b>Alt-покриття:</b> {report.seo.images.alt_coverage_pct}%",
            body_style,
        )
    )

    story.append(Paragraph("Пошукові системи та веб-корпуси", h2_style))
    eng_rows = [
        [Paragraph("<b>Система</b>", body_style), Paragraph("<b>Статус</b>", body_style)]
    ]
    for eng in report.search_presence.engines:
        eng_rows.append(
            [Paragraph(e(eng.engine), body_style), Paragraph(e(eng.status_label_uk), body_style)]
        )
    eng_tbl = Table(eng_rows, colWidths=[70 * mm, 106 * mm])
    eng_tbl.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#e2e8f0")),
                ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#cbd5e1")),
                ("TOPPADDING", (0, 0), (-1, -1), 4),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
            ]
        )
    )
    story.append(eng_tbl)

    story.append(Paragraph(f"Поради щодо виправлення ({len(report.recommendations)})", h2_style))
    for r in report.recommendations:
        story.append(
            Paragraph(
                f"<b>[{e(r.priority.upper())}] {e(r.title)}</b> ({e(r.category)})",
                body_style,
            )
        )
        story.append(Paragraph(e(r.description), small_style))
        for step in r.fix_steps:
            story.append(Paragraph(f"• {e(step)}", small_style))
        story.append(Spacer(1, 4))

    doc.build(story)
    return buf.getvalue()
