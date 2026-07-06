"""
PDF report generator using ReportLab Platypus.
Assembles all data sections into a structured Chinese-language investment report.
"""

import io
import logging
from datetime import datetime
from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_LEFT, TA_JUSTIFY
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import cm
from reportlab.platypus import (
    BaseDocTemplate, Frame, PageTemplate, Paragraph, Spacer,
    Table, TableStyle, Image, HRFlowable, KeepTogether, PageBreak,
)
from reportlab.platypus.flowables import Flowable

from modules.font_manager import get_font_name
from config import OUTPUT_DIR, DISCLAIMER

logger = logging.getLogger(__name__)

PAGE_W, PAGE_H = A4
MARGIN = 1.8 * cm


def _make_styles(font: str) -> dict:
    s = {
        "title": ParagraphStyle(
            "ReportTitle", fontName=font, fontSize=20, leading=26,
            alignment=TA_CENTER, spaceAfter=6, textColor=colors.HexColor("#0D2149"),
        ),
        "subtitle": ParagraphStyle(
            "ReportSubtitle", fontName=font, fontSize=11, leading=15,
            alignment=TA_CENTER, spaceAfter=4, textColor=colors.HexColor("#4A4A4A"),
        ),
        "section": ParagraphStyle(
            "SectionHeader", fontName=font, fontSize=13, leading=17,
            spaceAfter=6, spaceBefore=14,
            textColor=colors.white,
            backColor=colors.HexColor("#1565C0"),
            leftIndent=-MARGIN + 0.3 * cm,
            rightIndent=-MARGIN + 0.3 * cm,
            borderPadding=(4, 8, 4, 8),
        ),
        "subsection": ParagraphStyle(
            "SubSection", fontName=font, fontSize=11, leading=15,
            spaceAfter=4, spaceBefore=8,
            textColor=colors.HexColor("#1565C0"),
        ),
        "body": ParagraphStyle(
            "Body", fontName=font, fontSize=9, leading=14,
            alignment=TA_JUSTIFY, spaceAfter=4,
        ),
        "body_small": ParagraphStyle(
            "BodySmall", fontName=font, fontSize=8, leading=12,
            alignment=TA_JUSTIFY, spaceAfter=3,
        ),
        "caption": ParagraphStyle(
            "Caption", fontName=font, fontSize=7.5, leading=11,
            alignment=TA_CENTER, textColor=colors.HexColor("#666666"),
        ),
        "disclaimer": ParagraphStyle(
            "Disclaimer", fontName=font, fontSize=7.5, leading=11,
            alignment=TA_CENTER, textColor=colors.HexColor("#888888"),
            borderPadding=(6, 6, 6, 6),
        ),
        "news_title": ParagraphStyle(
            "NewsTitle", fontName=font, fontSize=9, leading=13,
            spaceAfter=1, textColor=colors.HexColor("#1565C0"),
        ),
        "news_meta": ParagraphStyle(
            "NewsMeta", fontName=font, fontSize=7.5, leading=11,
            textColor=colors.HexColor("#777777"), spaceAfter=4,
        ),
        "rating_label": ParagraphStyle(
            "RatingLabel", fontName=font, fontSize=9, leading=13,
            textColor=colors.HexColor("#BF360C"),
        ),
        "table_header": ParagraphStyle(
            "TableHeader", fontName=font, fontSize=8.5, leading=12,
            alignment=TA_CENTER, textColor=colors.white,
        ),
        "table_cell": ParagraphStyle(
            "TableCell", fontName=font, fontSize=8, leading=11,
            alignment=TA_CENTER,
        ),
        "table_cell_left": ParagraphStyle(
            "TableCellLeft", fontName=font, fontSize=8, leading=11,
            alignment=TA_LEFT,
        ),
    }
    return s


def _header_footer(canvas, doc, company_name: str, stock_id: str, report_date: str):
    canvas.saveState()
    font = get_font_name()

    # Header line
    canvas.setStrokeColor(colors.HexColor("#1565C0"))
    canvas.setLineWidth(1.5)
    canvas.line(MARGIN, PAGE_H - MARGIN + 0.2 * cm, PAGE_W - MARGIN, PAGE_H - MARGIN + 0.2 * cm)
    canvas.setFont(font, 8)
    canvas.setFillColor(colors.HexColor("#4A4A4A"))
    canvas.drawString(MARGIN, PAGE_H - MARGIN + 0.4 * cm, f"{company_name}（{stock_id}）投資分析報告")
    canvas.drawRightString(PAGE_W - MARGIN, PAGE_H - MARGIN + 0.4 * cm, report_date)

    # Footer line
    canvas.setLineWidth(0.8)
    canvas.line(MARGIN, MARGIN - 0.3 * cm, PAGE_W - MARGIN, MARGIN - 0.3 * cm)
    canvas.setFont(font, 7)
    canvas.setFillColor(colors.HexColor("#888888"))
    canvas.drawCentredString(PAGE_W / 2, MARGIN - 0.55 * cm, f"第 {doc.page} 頁")
    canvas.restoreState()


def _img_from_buf(buf: io.BytesIO, width: float, max_height: float = 12 * cm) -> Image | None:
    if buf is None:
        return None
    try:
        buf.seek(0)
        from PIL import Image as PILImage
        pil = PILImage.open(buf)
        w_px, h_px = pil.size
        aspect = h_px / w_px
        height = min(width * aspect, max_height)
        buf.seek(0)
        img = Image(buf, width=width, height=height)
        return img
    except Exception as e:
        logger.warning(f"Image creation failed: {e}")
        return None


def _no_data_paragraph(styles: dict, msg: str = "資料暫時無法取得") -> Paragraph:
    return Paragraph(f"⚠ {msg}", styles["body_small"])


def _section_header(text: str, styles: dict) -> list:
    return [
        Spacer(1, 0.3 * cm),
        Paragraph(text, styles["section"]),
        Spacer(1, 0.2 * cm),
    ]


def _build_basic_info_table(stock_info: dict, price_stats: dict, styles: dict) -> Table:
    font = get_font_name()
    h_style = styles["table_header"]
    c_style = styles["table_cell"]

    report_date = datetime.now().strftime("%Y年%m月%d日")
    latest_price = price_stats.get("latest_price", "N/A")
    latest_date = price_stats.get("latest_date", "")
    change_1y = price_stats.get("change_1y_pct")
    high_1y = price_stats.get("high_1y", "N/A")
    low_1y = price_stats.get("low_1y", "N/A")

    price_str = f"{latest_price:.2f}" if isinstance(latest_price, float) else str(latest_price)
    change_str = (f"{change_1y:+.1f}%" if isinstance(change_1y, float) else "N/A")

    data = [
        [Paragraph("項目", h_style), Paragraph("資訊", h_style)],
        [Paragraph("公司名稱", c_style), Paragraph(stock_info.get("company_name", "N/A"), c_style)],
        [Paragraph("股票代號", c_style), Paragraph(stock_info.get("stock_id", "N/A"), c_style)],
        [Paragraph("產業分類", c_style), Paragraph(stock_info.get("industry", "N/A"), c_style)],
        [Paragraph("市場別", c_style), Paragraph(stock_info.get("market_type", "N/A"), c_style)],
        [Paragraph("報告日期", c_style), Paragraph(report_date, c_style)],
        [Paragraph(f"最新股價（{latest_date}）", c_style), Paragraph(price_str + " 元", c_style)],
        [Paragraph("近一年高點 / 低點", c_style), Paragraph(f"{high_1y:.2f} / {low_1y:.2f} 元" if isinstance(high_1y, float) else "N/A", c_style)],
        [Paragraph("近一年漲跌幅", c_style), Paragraph(change_str, c_style)],
    ]

    col_w = [(PAGE_W - 2 * MARGIN) * r for r in [0.38, 0.62]]
    tbl = Table(data, colWidths=col_w)
    tbl.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1565C0")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.HexColor("#F5F8FF"), colors.white]),
        ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#CCCCCC")),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
        ("LEFTPADDING", (0, 0), (-1, -1), 8),
        ("RIGHTPADDING", (0, 0), (-1, -1), 8),
    ]))
    return tbl


def _build_revenue_table(df, styles: dict) -> Table | None:
    if df is None or df.empty:
        return None
    import pandas as pd
    font = get_font_name()
    h_style = styles["table_header"]
    c_style = styles["table_cell"]
    col_w = [(PAGE_W - 2 * MARGIN) * r for r in [0.22, 0.26, 0.26, 0.26]]

    rows = [
        [Paragraph(h, h_style) for h in ["月份", "月營收（千元）", "月增率", "年增率"]]
    ]
    df_show = df.tail(12).iloc[::-1]
    for _, row in df_show.iterrows():
        date_str = row["date"].strftime("%Y-%m")
        rev = f"{row['revenue_amount']:,.0f}" if pd.notna(row.get("revenue_amount")) else "N/A"
        mom = f"{row['mom_pct']:+.1f}%" if pd.notna(row.get("mom_pct")) else "-"
        yoy = f"{row['yoy_pct']:+.1f}%" if pd.notna(row.get("yoy_pct")) else "-"
        rows.append([Paragraph(date_str, c_style), Paragraph(rev, c_style),
                     Paragraph(mom, c_style), Paragraph(yoy, c_style)])

    tbl = Table(rows, colWidths=col_w)
    tbl.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1565C0")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.HexColor("#F5F8FF"), colors.white]),
        ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#CCCCCC")),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
        ("LEFTPADDING", (0, 0), (-1, -1), 6),
    ]))
    return tbl


def _build_eps_table(eps_data: dict, styles: dict) -> Table | None:
    quarterly = eps_data.get("quarterly")
    if quarterly is None or quarterly.empty:
        return None
    import pandas as pd
    h_style = styles["table_header"]
    c_style = styles["table_cell"]
    col_w = [(PAGE_W - 2 * MARGIN) * r for r in [0.35, 0.35, 0.30]]

    rows = [[Paragraph(h, h_style) for h in ["季度", "EPS（元）", "YoY"]]]
    q_sorted = quarterly.sort_values("date", ascending=False)
    prev_year_map = {}
    for _, row in quarterly.iterrows():
        yr = row["date"].year - 1
        qn = (row["date"].month - 1) // 3 + 1
        key = (yr, qn)
        prev_year_map[key] = row["eps"]

    for _, row in q_sorted.iterrows():
        d = row["date"]
        qn = (d.month - 1) // 3 + 1
        label = f"{d.year} Q{qn}"
        eps_val = f"{row['eps']:.2f}"
        prev = prev_year_map.get((d.year, qn))
        if prev is not None and prev != 0:
            yoy = (row["eps"] - prev) / abs(prev) * 100
            yoy_str = f"{yoy:+.1f}%"
        else:
            yoy_str = "-"
        rows.append([Paragraph(label, c_style), Paragraph(eps_val, c_style), Paragraph(yoy_str, c_style)])

    tbl = Table(rows, colWidths=col_w)
    tbl.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1565C0")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.HexColor("#F5F8FF"), colors.white]),
        ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#CCCCCC")),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
        ("LEFTPADDING", (0, 0), (-1, -1), 6),
    ]))
    return tbl


def _build_ratings_section(ratings_data: dict, styles: dict) -> list:
    story = []
    items = ratings_data.get("items", [])
    raw_news = ratings_data.get("raw_news", [])
    note = ratings_data.get("note", "")

    if note:
        story.append(Paragraph(note, styles["body_small"]))
        story.append(Spacer(1, 0.2 * cm))

    if items:
        h_style = styles["table_header"]
        c_style = styles["table_cell"]
        cl_style = styles["table_cell_left"]
        col_w = [(PAGE_W - 2 * MARGIN) * r for r in [0.12, 0.12, 0.14, 0.12, 0.50]]
        header = [Paragraph(h, h_style) for h in ["日期", "來源", "券商", "評等", "目標價/標題"]]
        rows = [header]
        for item in items[:10]:
            tp_title = f"目標價: {item['target_price']} 元" if item.get("target_price") else item.get("title", "")[:40]
            rows.append([
                Paragraph(item.get("date", "")[:10], c_style),
                Paragraph(item.get("source", ""), c_style),
                Paragraph(item.get("broker", "-"), c_style),
                Paragraph(item.get("rating", "-"), c_style),
                Paragraph(tp_title, cl_style),
            ])
        tbl = Table(rows, colWidths=col_w)
        tbl.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#BF360C")),
            ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
            ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.HexColor("#FFF3E0"), colors.white]),
            ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#CCCCCC")),
            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
            ("TOPPADDING", (0, 0), (-1, -1), 4),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
            ("LEFTPADDING", (0, 0), (-1, -1), 5),
        ]))
        story.append(tbl)
        story.append(Spacer(1, 0.3 * cm))

    # Show raw news if structured data was not enough
    if not items and raw_news:
        story.append(Paragraph("相關新聞摘要（公開可得）：", styles["subsection"]))
        for item in raw_news[:8]:
            story.append(Paragraph(
                f'<a href="{item.url}" color="blue">{item.title}</a>',
                styles["news_title"],
            ))
            meta = f"{item.source}｜{item.publish_date}"
            if item.snippet:
                meta += f"｜{item.snippet[:80]}"
            story.append(Paragraph(meta, styles["news_meta"]))

    if not items and not raw_news:
        story.append(Paragraph("查無一致公開資料，僅整理公開可得資訊。", styles["body_small"]))

    return story


def _build_news_section(news_data: dict, styles: dict) -> list:
    story = []
    grouped = news_data.get("grouped", {})
    errors = news_data.get("errors", {})

    sections = [
        ("近期產業走向", "industry_trends"),
        ("個股分析重點", "stock_analysis"),
        ("近期新聞摘要", "recent_news"),
    ]

    for section_label, key in sections:
        items = grouped.get(key, [])
        story.append(Paragraph(section_label, styles["subsection"]))
        if not items:
            story.append(_no_data_paragraph(styles, "此分類暫無相關新聞"))
        else:
            for item in items:
                title_text = f'<a href="{item.url}" color="#1565C0">{item.title}</a>' if item.url else item.title
                story.append(Paragraph(title_text, styles["news_title"]))
                meta_parts = [p for p in [item.source, item.publish_date] if p]
                meta = "｜".join(meta_parts)
                if item.snippet:
                    meta += f"｜{item.snippet[:100]}"
                story.append(Paragraph(meta, styles["news_meta"]))
        story.append(Spacer(1, 0.15 * cm))

    if errors:
        err_text = "資料來源失敗：" + "、".join(f"{k}({v[:30]})" for k, v in errors.items())
        story.append(Paragraph(err_text, styles["body_small"]))
    if news_data.get("used_fallback"):
        story.append(Paragraph("※ 個股新聞不足，部分內容已退回至產業新聞。", styles["body_small"]))

    return story


def generate_pdf(
    stock_info: dict,
    price_result: dict,
    revenue_df,
    revenue_chart: io.BytesIO | None,
    revenue_text: str,
    eps_data: dict,
    eps_chart: io.BytesIO | None,
    eps_text: str,
    news_result: dict,
    ratings_data: dict,
) -> Path:
    """
    Build a complete PDF investment report.
    Returns the output file path.
    """
    font = get_font_name()
    styles = _make_styles(font)

    company_name = stock_info.get("company_name", "未知公司")
    stock_id = stock_info.get("stock_id", "")
    report_date = datetime.now().strftime("%Y年%m月%d日")
    import re as _re
    _safe_name = _re.sub(r'[\\/*?:"<>|]', "_", company_name)
    filename = f"{stock_id}_{_safe_name}_投資分析報告_{datetime.now().strftime('%Y%m%d_%H%M%S')}.pdf"
    out_path = OUTPUT_DIR / filename

    content_w = PAGE_W - 2 * MARGIN

    doc = BaseDocTemplate(
        str(out_path),
        pagesize=A4,
        leftMargin=MARGIN,
        rightMargin=MARGIN,
        topMargin=MARGIN + 0.6 * cm,
        bottomMargin=MARGIN + 0.4 * cm,
    )

    frame = Frame(
        doc.leftMargin, doc.bottomMargin,
        doc.width, doc.height,
        id="main",
    )

    def _on_page(canvas, doc):
        _header_footer(canvas, doc, company_name, stock_id, report_date)

    doc.addPageTemplates([PageTemplate(id="main", frames=[frame], onPage=_on_page)])

    story = []

    # ── Cover / Title ──────────────────────────────────────────────────────
    story.append(Spacer(1, 1.5 * cm))
    story.append(Paragraph(f"{company_name}（{stock_id}）", styles["title"]))
    story.append(Paragraph("台股投資分析報告", styles["subtitle"]))
    story.append(Paragraph(f"報告日期：{report_date}", styles["subtitle"]))
    story.append(HRFlowable(width="100%", thickness=1.5, color=colors.HexColor("#1565C0"),
                            spaceAfter=12))

    # ── 1. Basic Info ──────────────────────────────────────────────────────
    story += _section_header("一、個股基本資訊", styles)
    price_stats = price_result.get("stats", {})
    story.append(_build_basic_info_table(stock_info, price_stats, styles))

    # ── 2. Price Charts ────────────────────────────────────────────────────
    story += _section_header("二、股價走勢分析", styles)
    price_charts = price_result.get("charts", {})
    if price_charts:
        for label in ["3個月", "6個月", "1年"]:
            buf = price_charts.get(label)
            if buf:
                img = _img_from_buf(buf, content_w, max_height=9 * cm)
                if img:
                    story.append(KeepTogether([img, Paragraph(f"圖：近{label}股價走勢", styles["caption"])]))
                    story.append(Spacer(1, 0.3 * cm))
    else:
        story.append(_no_data_paragraph(styles, "股價圖表資料無法取得"))

    if price_stats:
        latest_p = price_stats.get("latest_price", "N/A")
        latest_d = price_stats.get("latest_date", "")
        chg = price_stats.get("change_1y_pct")
        hi = price_stats.get("high_1y")
        lo = price_stats.get("low_1y")
        summary_text = (
            f"最新收盤價（{latest_d}）：{latest_p:.2f} 元；"
            f"近一年最高 {hi:.2f} 元、最低 {lo:.2f} 元；"
            f"近一年漲跌幅 {chg:+.1f}%。"
            if all(isinstance(v, float) for v in [latest_p, chg, hi, lo] if v != "N/A")
            else ""
        )
        if summary_text:
            story.append(Paragraph(summary_text, styles["body"]))

    # ── 3. Revenue ─────────────────────────────────────────────────────────
    story += _section_header("三、近兩年營收分析", styles)
    if revenue_chart:
        img = _img_from_buf(revenue_chart, content_w, max_height=10 * cm)
        if img:
            story.append(KeepTogether([img, Paragraph("圖：月營收及年增率", styles["caption"])]))
            story.append(Spacer(1, 0.3 * cm))
    if revenue_text:
        story.append(Paragraph(revenue_text, styles["body"]))
    story.append(Spacer(1, 0.2 * cm))
    rev_table = _build_revenue_table(revenue_df, styles)
    if rev_table:
        story.append(Paragraph("月營收明細（近 12 個月）：", styles["subsection"]))
        story.append(rev_table)
    else:
        story.append(_no_data_paragraph(styles, "營收資料無法取得"))

    # ── 4. EPS ─────────────────────────────────────────────────────────────
    story += _section_header("四、EPS 分析", styles)
    if eps_chart:
        img = _img_from_buf(eps_chart, content_w, max_height=8 * cm)
        if img:
            story.append(KeepTogether([img, Paragraph("圖：季度及年度 EPS", styles["caption"])]))
            story.append(Spacer(1, 0.3 * cm))
    if eps_text:
        story.append(Paragraph(eps_text, styles["body"]))
    story.append(Spacer(1, 0.2 * cm))
    eps_table = _build_eps_table(eps_data, styles)
    if eps_table:
        story.append(Paragraph("季度 EPS 明細（近 8 季）：", styles["subsection"]))
        story.append(eps_table)
    else:
        story.append(_no_data_paragraph(styles, "EPS 資料無法取得"))

    # ── 5. News ────────────────────────────────────────────────────────────
    story += _section_header("五、新聞與研究摘要", styles)
    story += _build_news_section(news_result, styles)

    # ── 6. Ratings ─────────────────────────────────────────────────────────
    story += _section_header("六、目標價與投資評等（公開可得資訊）", styles)
    story += _build_ratings_section(ratings_data, styles)

    # ── Disclaimer ─────────────────────────────────────────────────────────
    story.append(Spacer(1, 0.5 * cm))
    story.append(HRFlowable(width="100%", thickness=0.8, color=colors.HexColor("#AAAAAA"),
                            spaceAfter=6))
    story.append(Paragraph(DISCLAIMER, styles["disclaimer"]))

    doc.build(story)
    logger.info(f"PDF saved to {out_path}")
    return out_path
