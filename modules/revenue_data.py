"""
Fetch monthly revenue data for Taiwan stocks.
Primary: FinMind TaiwanStockMonthRevenue API
Fallback: MOPS ajax scraping
"""

import io
import logging
import requests
import pandas as pd
import matplotlib
import matplotlib.pyplot as plt
import matplotlib.ticker as ticker

matplotlib.use("Agg")

from config import VERIFY_SSL, HEADERS, REQUEST_TIMEOUT, FINMIND_API

logger = logging.getLogger(__name__)


def _fetch_finmind(stock_id: str) -> pd.DataFrame:
    try:
        resp = requests.get(
            FINMIND_API,
            params={
                "dataset": "TaiwanStockMonthRevenue",
                "data_id": stock_id,
                "start_date": "2022-01-01",
            },
            headers=HEADERS,
            timeout=REQUEST_TIMEOUT,
            verify=VERIFY_SSL,
        )
        data = resp.json()
        if data.get("status") == 200 and data.get("data"):
            df = pd.DataFrame(data["data"])
            df["date"] = pd.to_datetime(df["date"])
            # FinMind 的 date 是「公告月份」（次月），需往回推一個月還原為實際營收月份
            df["date"] = df["date"] - pd.DateOffset(months=1)
            df["date"] = df["date"].dt.to_period("M").dt.to_timestamp()
            df = df.sort_values("date").reset_index(drop=True)
            df.rename(columns={"revenue": "revenue_amount"}, inplace=True)
            return df[["date", "revenue_amount"]]
    except Exception as e:
        logger.warning(f"FinMind revenue fetch failed for {stock_id}: {e}")
    return pd.DataFrame()


def _fetch_mops(stock_id: str, market_type: str = "sii") -> pd.DataFrame:
    """
    Scrape monthly revenue from MOPS.
    market_type: 'sii' (上市) or 'otc' (上櫃)
    """
    typek = "otc" if "上櫃" in market_type else "sii"
    url = "https://mops.twse.com.tw/mops/web/ajax_t05st10_ifrs"
    payload = {
        "encodeURIComponent": "1",
        "step": "1",
        "firstin": "1",
        "off": "1",
        "keyword4": "",
        "code1": "",
        "TYPEK": typek,
        "co_id": stock_id,
        "year": "",
        "month": "",
    }
    try:
        resp = requests.post(url, data=payload, headers=HEADERS, timeout=REQUEST_TIMEOUT, verify=VERIFY_SSL)
        resp.encoding = "utf-8"
        tables = pd.read_html(resp.text, flavor="lxml")
        for tbl in tables:
            # Look for table that has month revenue columns
            col_str = " ".join(str(c) for c in tbl.columns)
            if "當月營收" in col_str or "月份" in col_str:
                return _parse_mops_revenue_table(tbl, stock_id)
    except Exception as e:
        logger.warning(f"MOPS revenue fetch failed for {stock_id}: {e}")
    return pd.DataFrame()


def _parse_mops_revenue_table(tbl: pd.DataFrame, stock_id: str) -> pd.DataFrame:
    rows = []
    try:
        for _, row in tbl.iterrows():
            year_col = None
            month_col = None
            rev_col = None
            for c in tbl.columns:
                cs = str(c)
                if "年度" in cs or "年" == cs:
                    year_col = c
                if "月份" in cs or "月" == cs:
                    month_col = c
                if "當月營收" in cs:
                    rev_col = c
            if year_col and month_col and rev_col:
                y = str(row[year_col]).strip()
                m = str(row[month_col]).strip()
                r = str(row[rev_col]).replace(",", "").strip()
                if y.isdigit() and m.isdigit() and r.replace(".", "").isdigit():
                    year = int(y) + 1911 if int(y) < 200 else int(y)
                    date = pd.Timestamp(year=year, month=int(m), day=1)
                    rows.append({"date": date, "revenue_amount": float(r)})
    except Exception as e:
        logger.warning(f"MOPS revenue table parse error: {e}")
    if rows:
        df = pd.DataFrame(rows).sort_values("date").reset_index(drop=True)
        return df
    return pd.DataFrame()


def fetch_revenue(stock_id: str, market_type: str = "上市") -> pd.DataFrame:
    """
    Returns DataFrame with columns: date, revenue_amount, mom_pct, yoy_pct.
    Falls back gracefully.
    """
    df = _fetch_finmind(stock_id)
    if df.empty:
        df = _fetch_mops(stock_id, market_type)
    if df.empty:
        return df

    df = df.sort_values("date").drop_duplicates("date").reset_index(drop=True)
    df["revenue_amount"] = pd.to_numeric(df["revenue_amount"], errors="coerce")
    df.dropna(subset=["revenue_amount"], inplace=True)

    # 上市櫃公司在「次月10日前」公告前一個月營收，
    # 因此當月（或未來月）不可能是有效的營收月份，一律剔除。
    current_month_start = pd.Timestamp.today().replace(day=1).normalize()
    df = df[df["date"] < current_month_start].reset_index(drop=True)

    if df.empty:
        return df

    # MoM %
    df["mom_pct"] = df["revenue_amount"].pct_change() * 100
    # YoY %
    df["yoy_pct"] = df["revenue_amount"].pct_change(12) * 100

    return df


def _ensure_font():
    import matplotlib.font_manager as fm
    candidates = ["Microsoft JhengHei", "Microsoft YaHei", "SimHei", "Noto Sans CJK TC"]
    available = {f.name for f in fm.fontManager.ttflist}
    for font in candidates:
        if font in available:
            matplotlib.rcParams["font.family"] = font
            break
    matplotlib.rcParams["axes.unicode_minus"] = False


def make_revenue_chart(df: pd.DataFrame, company_name: str) -> io.BytesIO | None:
    _ensure_font()
    if df is None or df.empty:
        return None
    try:
        df2 = df.tail(24).copy()
        labels = [d.strftime("%Y-%m") for d in df2["date"]]

        # Auto-detect unit: FinMind returns full TWD; MOPS returns thousands
        max_val = df2["revenue_amount"].max()
        if max_val >= 1e8:
            divisor, unit_label = 1e8, "億元"
        elif max_val >= 1e6:
            divisor, unit_label = 1e6, "百萬元"
        else:
            divisor, unit_label = 1e3, "千元"

        fig, axes = plt.subplots(2, 1, figsize=(10, 6), sharex=True)

        # Revenue bars
        ax1 = axes[0]
        colors = ["#1565C0"] * len(df2)
        ax1.bar(range(len(df2)), df2["revenue_amount"] / divisor, color=colors, alpha=0.8, width=0.6)
        ax1.set_title(f"{company_name} 近兩年月營收", fontsize=11, pad=8)
        ax1.set_ylabel(f"營收（{unit_label}）", fontsize=8)
        ax1.tick_params(axis="y", labelsize=7)
        ax1.grid(axis="y", linestyle="--", alpha=0.4)
        ax1.yaxis.set_major_formatter(ticker.FuncFormatter(lambda x, _: f"{x:,.0f}"))

        # YoY line
        ax2 = axes[1]
        yoy = df2["yoy_pct"].fillna(0)
        bar_colors = ["#EF5350" if v >= 0 else "#26A69A" for v in yoy]
        ax2.bar(range(len(df2)), yoy, color=bar_colors, alpha=0.75, width=0.6)
        ax2.axhline(0, color="black", linewidth=0.8, linestyle="--")
        ax2.set_ylabel("年增率 (%)", fontsize=8)
        ax2.tick_params(axis="y", labelsize=7)
        ax2.grid(axis="y", linestyle="--", alpha=0.4)

        # x-axis labels
        step = max(1, len(labels) // 12)
        ax2.set_xticks(range(0, len(labels), step))
        ax2.set_xticklabels(labels[::step], rotation=40, ha="right", fontsize=6.5)

        plt.tight_layout()
        buf = io.BytesIO()
        fig.savefig(buf, format="png", dpi=130, bbox_inches="tight")
        plt.close(fig)
        buf.seek(0)
        return buf
    except Exception as e:
        logger.error(f"Revenue chart error: {e}")
        plt.close("all")
        return None


def revenue_trend_text(df: pd.DataFrame) -> str:
    """Generate a short rule-based trend summary."""
    if df is None or df.empty:
        return "無法取得營收資料，無法進行趨勢分析。"
    df2 = df.tail(6).copy()
    latest = df2.iloc[-1]
    rev = latest["revenue_amount"]
    mom = latest.get("mom_pct", float("nan"))
    yoy = latest.get("yoy_pct", float("nan"))

    date_str = latest["date"].strftime("%Y年%m月")
    if rev >= 1e10:
        rev_str = f"{rev/1e8:.0f} 億元"
    elif rev >= 1e8:
        rev_str = f"{rev/1e8:.2f} 億元"
    elif rev >= 1e6:
        rev_str = f"{rev/1e6:.1f} 百萬元"
    else:
        rev_str = f"{rev/1e3:.1f} 千元"

    lines = [f"最新月份（{date_str}）營收為 {rev_str}。"]

    if not pd.isna(mom):
        direction = "成長" if mom >= 0 else "衰退"
        lines.append(f"月增率（MoM）{mom:+.1f}%，較上月{direction}。")
    if not pd.isna(yoy):
        direction = "成長" if yoy >= 0 else "衰退"
        lines.append(f"年增率（YoY）{yoy:+.1f}%，較去年同期{direction}。")

    # 3-month trend
    if len(df2) >= 3:
        recent3 = df2.tail(3)["revenue_amount"]
        if recent3.is_monotonic_increasing:
            lines.append("近三個月營收呈連續成長走勢。")
        elif recent3.is_monotonic_decreasing:
            lines.append("近三個月營收呈連續下滑走勢。")
        else:
            lines.append("近三個月營收走勢震盪，無明顯方向。")

    return " ".join(lines)
