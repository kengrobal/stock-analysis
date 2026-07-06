"""
台股投資分析 PDF 報告產生器 — Streamlit Web Application
"""

import sys
import logging
import io
from pathlib import Path

import streamlit as st
import pandas as pd
import matplotlib
matplotlib.use("Agg")

# Ensure project root is on path
sys.path.insert(0, str(Path(__file__).parent))

from modules.stock_info import lookup
from modules.price_data import get_price_charts, fetch_price
from modules.revenue_data import fetch_revenue, make_revenue_chart, revenue_trend_text
from modules.eps_data import fetch_eps, make_eps_chart, eps_trend_text
from modules.news.aggregator import fetch_news, group_news
from modules.ratings import fetch_ratings
from modules.pdf_generator import generate_pdf
from modules.comparison import (
    make_price_comparison_chart,
    make_revenue_comparison_chart,
    make_revenue_comparison_table,
)
from modules.gross_margin import (
    fetch_gross_margin,
    make_gross_margin_chart,
    gross_margin_trend_text,
    make_gm_comparison_chart,
    make_gm_comparison_table,
)
from modules.us_financials import (
    fetch_us_revenue,
    fetch_us_eps,
    fetch_us_gross_margin,
    make_us_revenue_chart,
    us_revenue_trend_text,
)

logging.basicConfig(level=logging.WARNING)
logger = logging.getLogger(__name__)

# ─── Page config ──────────────────────────────────────────────────────────────
st.set_page_config(
    page_title="台股＆美股投資 PDF 報告產生器",
    page_icon="📊",
    layout="centered",
    initial_sidebar_state="collapsed",
)

st.markdown("## 📊 台股＆美股投資 PDF 報告產生器")
st.markdown("<small>輸入台股代號（如 2330）或美股 Ticker（如 NVDA），自動彙整股價、營收、EPS、毛利率、新聞，產出完整 PDF 報告。</small>", unsafe_allow_html=True)

# ─── TPEX 產業價值鏈整合入口 ─────────────────────────────────────────────────
with st.sidebar:
    st.markdown("### 🔗 TPEX 產業鏈快捷")
    st.markdown(
        "在 [產業價值鏈資訊平台](https://ic.tpex.org.tw/index.php) 瀏覽到公司頁面後，"
        "將下方書籤拖曳到瀏覽器書籤列，之後在任何 TPEX 公司頁面點一下即可跳轉分析。"
    )
    # Bookmarklet — reads stk_code from TPEX URL and opens this Streamlit app
    # The port 8501 is Streamlit's default; user can change if needed
    bookmarklet = (
        "javascript:(function(){"
        "var m=location.href.match(/stk_code=([^&]+)/);"
        "if(m){window.open('http://localhost:8501/?stock='+m[1],'_blank');}"
        "else{alert('請先進入 TPEX 個別公司頁面再點擊！');}"
        "})();"
    )
    st.code(bookmarklet, language="text")
    st.caption("複製上方程式碼 → 在瀏覽器新增書籤 → 貼入網址欄位即可使用。")
    st.divider()
    st.markdown("**常用快速分析：**")
    quick_stocks = {
        "台積電 2330": "2330", "聯電 2303": "2303", "聯發科 2454": "2454",
        "旺宏 2337": "2337", "南亞科 2408": "2408",
    }
    for label, code in quick_stocks.items():
        if st.button(label, key=f"quick_{code}", use_container_width=True):
            st.query_params["stock"] = code
            st.rerun()

# ─── Input ─── 支援 URL query param ?stock=2330（從 TPEX 書籤跳轉） ──────────
url_stock = st.query_params.get("stock", "").strip()

with st.form("search_form"):
    col1, col2 = st.columns([3, 1])
    with col1:
        query = st.text_input(
            "股票代號 或 公司名稱（多檔比較請用空格隔開，最多5檔，例：2330 2303 3661）",
            value=url_stock,
            placeholder="例如：2330 或 台積電 或 2330 2303 2454",
            max_chars=60,
        )
    with col2:
        submitted = st.form_submit_button("產生報告 ▶", use_container_width=True)

# 若透過 URL 帶入股票代號，自動觸發
auto_submit = bool(url_stock) and not submitted
if auto_submit:
    submitted = True
    query = url_stock

if not submitted or not query.strip():
    st.stop()

# ─── 判斷單檔 / 多檔 ──────────────────────────────────────────────────────────
import re as _re
_tokens = _re.split(r"[\s,，、]+", query.strip())
_codes = [t for t in _tokens if t]
MULTI_MODE = len(_codes) >= 2

if MULTI_MODE:
    # ══════════════════════════════════════════════════════════════════════════
    # 多檔比較模式
    # ══════════════════════════════════════════════════════════════════════════
    _codes = _codes[:5]  # 最多5檔
    st.subheader(f"📊 多檔比較：{' / '.join(_codes)}")

    compare_progress = st.progress(0, text="正在查詢各股資料…")
    stocks_data = []
    n = len(_codes)

    for idx, code in enumerate(_codes):
        compare_progress.progress(int((idx / n) * 90), text=f"查詢 {code}…")
        try:
            info = lookup(code)
        except Exception:
            st.warning(f"⚠ 找不到股票：{code}，已略過。")
            continue
        ticker = info.get("ticker", code + ".TW")
        name = info.get("company_name", code)

        price_df = fetch_price(ticker)
        is_us = info.get("market", "TW") == "US"
        try:
            if is_us:
                rev_df = fetch_us_revenue(ticker)
            else:
                rev_df = fetch_revenue(info.get("stock_id", code), info.get("market_type", "上市"))
        except Exception:
            rev_df = pd.DataFrame()
        try:
            if is_us:
                gm_df = fetch_us_gross_margin(ticker)
            else:
                gm_df = fetch_gross_margin(info.get("stock_id", code))
        except Exception:
            gm_df = pd.DataFrame()

        stocks_data.append({"name": name, "code": code, "ticker": ticker,
                             "df": price_df, "revenue_df": rev_df, "gm_df": gm_df,
                             "is_us": is_us})

    compare_progress.progress(100, text="完成！")
    compare_progress.empty()

    if not stocks_data:
        st.error("所有股票均查詢失敗，請確認代號是否正確。")
        st.stop()

    # ── 股價走勢比較圖 ───────────────────────────────────────────────────────
    st.markdown("### 📈 股價走勢比較")
    price_tabs = st.tabs(["近3個月", "近6個月", "近1年"])
    period_map = [("近3個月", 3), ("近6個月", 6), ("近1年", 12)]
    for tab, (label, months) in zip(price_tabs, period_map):
        with tab:
            buf = make_price_comparison_chart(stocks_data, label, months)
            if buf:
                st.image(buf, use_container_width=True)
            else:
                st.warning("股價資料不足，無法繪製。")

    # ── 月營收比較圖 ─────────────────────────────────────────────────────────
    st.markdown("### 💰 月營收比較")
    rev_col1, rev_col2 = st.columns(2)
    with rev_col1:
        buf_yoy = make_revenue_comparison_chart(stocks_data, metric="yoy_pct")
        if buf_yoy:
            st.image(buf_yoy, use_container_width=True)
    with rev_col2:
        buf_mom = make_revenue_comparison_chart(stocks_data, metric="mom_pct")
        if buf_mom:
            st.image(buf_mom, use_container_width=True)

    # ── 月營收比較表（月增率 + 年增率，各檔並排） ────────────────────────────
    st.markdown("### 📋 月營收增率比較表")
    cmp_table = make_revenue_comparison_table(stocks_data, months=13)
    if not cmp_table.empty:
        st.dataframe(
            cmp_table,
            use_container_width=True,
            hide_index=True,
            height=35 * len(cmp_table) + 38,
        )
    else:
        st.warning("無法取得營收資料。")

    # ── 毛利率比較 ───────────────────────────────────────────────────────────
    st.markdown("### 📐 毛利率比較")
    gm_chart = make_gm_comparison_chart(stocks_data)
    if gm_chart:
        st.image(gm_chart, use_container_width=True)
    else:
        st.warning("無法取得毛利率資料。")

    gm_table = make_gm_comparison_table(stocks_data)
    if not gm_table.empty:
        st.dataframe(
            gm_table,
            use_container_width=True,
            hide_index=True,
            height=35 * len(gm_table) + 38,
        )

    st.divider()
    st.caption("⚠ 本頁資料僅供參考，不構成投資建議。多檔比較模式不產生 PDF。")
    st.stop()

# ══════════════════════════════════════════════════════════════════════════════
# 單檔模式（原有流程）
# ══════════════════════════════════════════════════════════════════════════════
query = _codes[0] if _codes else query.strip()

query = query.strip()

# ─── Data fetch with progress ─────────────────────────────────────────────────
progress = st.progress(0, text="正在查詢股票基本資訊…")
status = st.empty()

def update(pct: int, msg: str):
    progress.progress(pct, text=msg)
    status.caption(msg)


# 1. Stock info
update(5, "查詢股票基本資訊…")
try:
    stock_info = lookup(query)
except Exception as e:
    st.error(f"股票查詢失敗：{e}")
    st.stop()

company_name = stock_info.get("company_name", query)
stock_id = stock_info.get("stock_id", query)
ticker = stock_info.get("ticker", stock_id + ".TW")

# Show basic info immediately
with st.expander("▶ 股票基本資訊", expanded=True):
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("公司名稱", company_name)
    c2.metric("股票代號", stock_id)
    c3.metric("產業", stock_info.get("industry", "N/A"))
    c4.metric("市場別", stock_info.get("market_type", "N/A"))

# 2. Price data
update(15, "取得股價資料（yfinance）…")
try:
    price_result = get_price_charts(ticker, company_name)
except Exception as e:
    logger.warning(f"Price fetch error: {e}")
    price_result = {"charts": {}, "stats": {}, "error": str(e)}

IS_US = stock_info.get("market", "TW") == "US"

# 3. Revenue
update(30, "取得營收資料…")
try:
    if IS_US:
        revenue_df = fetch_us_revenue(ticker)
        revenue_chart = make_us_revenue_chart(revenue_df, company_name)
        rev_text = us_revenue_trend_text(revenue_df)
    else:
        revenue_df = fetch_revenue(stock_id, stock_info.get("market_type", "上市"))
        revenue_chart = make_revenue_chart(revenue_df, company_name)
        rev_text = revenue_trend_text(revenue_df)
except Exception as e:
    logger.warning(f"Revenue fetch error: {e}")
    revenue_df = pd.DataFrame()
    revenue_chart = None
    rev_text = "營收資料無法取得。"

# 4. EPS
update(45, "取得 EPS 資料…")
try:
    if IS_US:
        eps_data = fetch_us_eps(ticker)
    else:
        eps_data = fetch_eps(stock_id, stock_info.get("market_type", "上市"))
    eps_chart = make_eps_chart(eps_data, company_name)
    eps_text_str = eps_trend_text(eps_data)
except Exception as e:
    logger.warning(f"EPS fetch error: {e}")
    eps_data = {"quarterly": pd.DataFrame(), "annual": pd.DataFrame()}
    eps_chart = None
    eps_text_str = "EPS 資料無法取得。"

# 5. Gross Margin
update(55, "取得毛利率資料…")
try:
    if IS_US:
        gm_data = fetch_us_gross_margin(ticker)
    else:
        gm_data = fetch_gross_margin(stock_id)
    gm_chart = make_gross_margin_chart(gm_data, company_name)
    gm_text = gross_margin_trend_text(gm_data)
except Exception as e:
    logger.warning(f"Gross margin fetch error: {e}")
    gm_data = pd.DataFrame()
    gm_chart = None
    gm_text = "毛利率資料無法取得。"

# 6. News
update(65, "搜尋近期新聞（多來源）…")
try:
    news_raw = fetch_news(stock_info)
    grouped = group_news(news_raw.get("items", []))
    news_result = {**news_raw, "grouped": grouped}
except Exception as e:
    logger.warning(f"News fetch error: {e}")
    news_result = {"items": [], "errors": {"all": str(e)}, "grouped": {}, "used_fallback": False}

# 7. Ratings
update(78, "搜尋目標價與評等資訊…")
try:
    ratings_data = fetch_ratings(stock_info)
except Exception as e:
    logger.warning(f"Ratings fetch error: {e}")
    ratings_data = {"items": [], "raw_news": [], "has_data": False, "note": str(e)}

# 7. Generate PDF
update(88, "正在產生 PDF 報告…")
try:
    pdf_path = generate_pdf(
        stock_info=stock_info,
        price_result=price_result,
        revenue_df=revenue_df,
        revenue_chart=revenue_chart,
        revenue_text=rev_text,
        eps_data=eps_data,
        eps_chart=eps_chart,
        eps_text=eps_text_str,
        news_result=news_result,
        ratings_data=ratings_data,
    )
    pdf_ok = True
except Exception as e:
    logger.error(f"PDF generation error: {e}", exc_info=True)
    st.error(f"PDF 產生失敗：{e}")
    pdf_ok = False

update(100, "完成！")
progress.empty()
status.empty()

if not pdf_ok:
    st.stop()

# ─── Download button ──────────────────────────────────────────────────────────
st.success(f"✅ 報告產生完成！")

with open(pdf_path, "rb") as f:
    pdf_bytes = f.read()

st.download_button(
    label="📥 下載 PDF 報告",
    data=pdf_bytes,
    file_name=pdf_path.name,
    mime="application/pdf",
    use_container_width=True,
)

# ─── Preview sections ─────────────────────────────────────────────────────────
st.divider()

# Price charts preview
if price_result.get("charts"):
    with st.expander("📈 股價走勢圖（預覽）"):
        for label in ["3個月", "6個月", "1年"]:
            buf = price_result["charts"].get(label)
            if buf:
                buf.seek(0)
                st.image(buf, caption=f"近{label}股價走勢", use_container_width=True)

# Revenue preview
_rev_label = "季營收資料（美股）" if IS_US else "月營收資料"
if not revenue_df.empty:
    with st.expander(f"💰 {_rev_label}（預覽）"):
        if revenue_chart:
            revenue_chart.seek(0)
            st.image(revenue_chart, use_container_width=True)
        if rev_text:
            st.info(rev_text)
        n_rows = 8 if IS_US else 13
        show_df = revenue_df.tail(n_rows).copy()
        if IS_US:
            show_df["date"] = show_df["date"].apply(
                lambda d: f"{d.year}Q{(d.month-1)//3+1}"
            )
        else:
            show_df["date"] = show_df["date"].dt.strftime("%Y-%m")
        max_rev = show_df["revenue_amount"].max()
        if IS_US:
            if max_rev >= 1e9:
                show_df["revenue_amount"] = (show_df["revenue_amount"] / 1e9).round(2)
                rev_col_name = "季營收（B USD）"
            else:
                show_df["revenue_amount"] = (show_df["revenue_amount"] / 1e6).round(1)
                rev_col_name = "季營收（M USD）"
            date_col, mom_col = "季度", "QoQ(%)"
        else:
            if max_rev >= 1e8:
                show_df["revenue_amount"] = (show_df["revenue_amount"] / 1e8).round(2)
                rev_col_name = "月營收（億元）"
            elif max_rev >= 1e6:
                show_df["revenue_amount"] = (show_df["revenue_amount"] / 1e6).round(2)
                rev_col_name = "月營收（百萬元）"
            else:
                show_df["revenue_amount"] = (show_df["revenue_amount"] / 1e3).round(1)
                rev_col_name = "月營收（千元）"
            date_col, mom_col = "月份", "月增率(%)"
        show_df = show_df.rename(columns={
            "date": date_col, "revenue_amount": rev_col_name,
            "mom_pct": mom_col, "yoy_pct": "年增率(%)"
        })
        for col in [mom_col, "年增率(%)"]:
            if col in show_df.columns:
                show_df[col] = show_df[col].apply(
                    lambda x: f"{x:+.1f}%" if pd.notna(x) else "-"
                )
        show_df = show_df.iloc[::-1].reset_index(drop=True)
        st.dataframe(
            show_df,
            use_container_width=True,
            hide_index=True,
            height=35 * len(show_df) + 38,  # 自動撐高，不需垂直捲動
        )
else:
    st.warning("⚠ 月營收資料無法取得。")

# EPS preview
eps_q = eps_data.get("quarterly", pd.DataFrame())
if not (eps_q is None or eps_q.empty):
    with st.expander("📊 EPS 資料（預覽）"):
        if eps_chart:
            eps_chart.seek(0)
            st.image(eps_chart, use_container_width=True)
        if eps_text_str:
            st.info(eps_text_str)
else:
    st.warning("⚠ EPS 資料無法取得。")

# Gross Margin preview
if gm_data is not None and not gm_data.empty:
    with st.expander("📐 毛利率資料（預覽）"):
        if gm_chart:
            gm_chart.seek(0)
            st.image(gm_chart, use_container_width=True)
        if gm_text:
            st.info(gm_text)
        gm_show = gm_data.tail(8).copy()
        gm_show["季度"] = gm_show["date"].apply(
            lambda d: f"{d.year}Q{(d.month-1)//3+1}"
        )
        gm_show["毛利率(%)"] = gm_show["gross_margin_pct"].apply(lambda x: f"{x:.1f}%")
        gm_show["YoY變化(ppt)"] = gm_show["gm_yoy_ppt"].apply(
            lambda x: f"{x:+.1f}" if pd.notna(x) else "-"
        )
        st.dataframe(
            gm_show[["季度", "毛利率(%)", "YoY變化(ppt)"]].iloc[::-1].reset_index(drop=True),
            use_container_width=True,
            hide_index=True,
        )
else:
    st.warning("⚠ 毛利率資料無法取得。")

# News preview
news_items = news_result.get("items", [])
if news_items:
    with st.expander(f"📰 新聞摘要（共 {len(news_items)} 則，預覽）"):
        for item in news_items[:15]:
            cols = st.columns([5, 1, 1])
            cols[0].markdown(f"[{item.title}]({item.url})" if item.url else item.title)
            cols[1].caption(item.publish_date or "")
            cols[2].caption(item.source or "")
            if item.snippet:
                st.caption(item.snippet[:100])
            st.divider()
else:
    st.warning("⚠ 無法取得新聞資料。")

# Ratings preview
ratings_items = ratings_data.get("items", [])
ratings_raw = ratings_data.get("raw_news", [])
with st.expander("🎯 目標價與評等（預覽）"):
    if ratings_data.get("note"):
        st.info(ratings_data["note"])
    if ratings_items:
        df_r = pd.DataFrame(ratings_items)
        st.dataframe(df_r[["date", "source", "broker", "rating", "target_price", "title"]],
                     use_container_width=True)
    elif ratings_raw:
        for item in ratings_raw[:5]:
            st.markdown(f"**{item.title}** — {item.source} {item.publish_date}")
    else:
        st.write("查無相關目標價或評等資訊。")

# Disclaimer footer
st.divider()
st.caption(
    "⚠ **投資免責聲明**：本報告所有內容僅供參考，不構成任何投資建議或買賣依據。"
    "投資人應自行評估投資風險。過去績效不代表未來表現，投資有風險，入市需謹慎。"
)
