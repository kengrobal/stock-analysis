"""
US stock financial data via yfinance quarterly_income_stmt.
Returns DataFrames compatible with TW modules so app.py needs minimal changes.
"""

import io
import logging
import pandas as pd
import matplotlib
import matplotlib.pyplot as plt
import matplotlib.ticker as mticker

matplotlib.use("Agg")

logger = logging.getLogger(__name__)


def _ensure_font():
    import matplotlib.font_manager as fm
    candidates = ["Microsoft JhengHei", "Microsoft YaHei", "SimHei", "Arial"]
    available = {f.name for f in fm.fontManager.ttflist}
    for font in candidates:
        if font in available:
            matplotlib.rcParams["font.family"] = font
            break
    matplotlib.rcParams["axes.unicode_minus"] = False


def _get_income_stmt(ticker_str: str) -> pd.DataFrame:
    """Return quarterly income statement (rows=items, cols=dates, newest first)."""
    try:
        import yfinance as yf
        try:
            from curl_cffi import requests as cffi_requests
            session = cffi_requests.Session(verify=False, impersonate="chrome110")
            t = yf.Ticker(ticker_str, session=session)
        except Exception:
            t = yf.Ticker(ticker_str)
        df = t.quarterly_income_stmt
        if df is not None and not df.empty:
            return df
    except Exception as e:
        logger.warning(f"yfinance income stmt failed for {ticker_str}: {e}")
    return pd.DataFrame()


def _find_row(df: pd.DataFrame, candidates: list[str]) -> pd.Series | None:
    for k in candidates:
        if k in df.index:
            return df.loc[k]
    for k in candidates:
        matches = [i for i in df.index if k.lower() in str(i).lower()]
        if matches:
            return df.loc[matches[0]]
    return None


_REVENUE_KEYS = ["Total Revenue", "Revenue", "Net Revenue"]
_GROSS_PROFIT_KEYS = ["Gross Profit"]
_EPS_KEYS = ["Diluted EPS", "Basic EPS", "EPS"]


def fetch_us_revenue(ticker_str: str) -> pd.DataFrame:
    """
    Returns quarterly revenue DataFrame: date, revenue_amount, qoq_pct, yoy_pct
    Compatible structure with fetch_revenue but quarterly frequency.
    """
    stmt = _get_income_stmt(ticker_str)
    if stmt.empty:
        return pd.DataFrame()
    row = _find_row(stmt, _REVENUE_KEYS)
    if row is None:
        logger.warning(f"[{ticker_str}] 找不到 Revenue 欄位")
        return pd.DataFrame()

    records = []
    for col in stmt.columns:
        val = row[col]
        if pd.notna(val):
            records.append({"date": pd.Timestamp(col), "revenue_amount": float(val)})

    if not records:
        return pd.DataFrame()

    df = pd.DataFrame(records).sort_values("date").reset_index(drop=True)
    df["mom_pct"] = df["revenue_amount"].pct_change() * 100   # QoQ
    df["yoy_pct"] = df["revenue_amount"].pct_change(4) * 100  # YoY (4 quarters)
    return df


def fetch_us_eps(ticker_str: str) -> dict:
    """Returns {"quarterly": DataFrame(date,eps), "annual": DataFrame(year,eps)}"""
    stmt = _get_income_stmt(ticker_str)
    if stmt.empty:
        return {"quarterly": pd.DataFrame(), "annual": pd.DataFrame()}

    row = _find_row(stmt, _EPS_KEYS)
    if row is None:
        return {"quarterly": pd.DataFrame(), "annual": pd.DataFrame()}

    records = []
    for col in stmt.columns:
        val = row[col]
        if pd.notna(val):
            records.append({"date": pd.Timestamp(col), "eps": float(val)})

    if not records:
        return {"quarterly": pd.DataFrame(), "annual": pd.DataFrame()}

    df = pd.DataFrame(records).sort_values("date").reset_index(drop=True)
    quarterly = df.tail(8).copy()

    df["year"] = df["date"].dt.year
    annual = df.groupby("year")["eps"].sum().reset_index().tail(5)

    return {"quarterly": quarterly, "annual": annual}


def fetch_us_gross_margin(ticker_str: str) -> pd.DataFrame:
    """Returns DataFrame: date, gross_profit, revenue, gross_margin_pct, gm_yoy_ppt"""
    stmt = _get_income_stmt(ticker_str)
    if stmt.empty:
        return pd.DataFrame()

    gp_row = _find_row(stmt, _GROSS_PROFIT_KEYS)
    rv_row = _find_row(stmt, _REVENUE_KEYS)

    if gp_row is None or rv_row is None:
        return pd.DataFrame()

    records = []
    for col in stmt.columns:
        gp = gp_row[col]
        rv = rv_row[col]
        if pd.notna(gp) and pd.notna(rv) and rv != 0:
            records.append({
                "date": pd.Timestamp(col),
                "gross_profit": float(gp),
                "revenue": float(rv),
                "gross_margin_pct": round(float(gp) / float(rv) * 100, 2),
            })

    if not records:
        return pd.DataFrame()

    df = pd.DataFrame(records).sort_values("date").reset_index(drop=True)
    df["gm_yoy_ppt"] = df["gross_margin_pct"].diff(4).round(2)
    return df


# ─── 季營收圖（美股用季，標籤顯示 QoQ/YoY） ─────────────────────────────────

def make_us_revenue_chart(df: pd.DataFrame, company_name: str) -> io.BytesIO | None:
    _ensure_font()
    if df is None or df.empty:
        return None
    try:
        df8 = df.tail(10).copy()

        def qlabel(d):
            q = (d.month - 1) // 3 + 1
            return f"{d.year}Q{q}"

        labels = [qlabel(d) for d in df8["date"]]
        max_val = df8["revenue_amount"].max()
        if max_val >= 1e9:
            divisor, unit = 1e9, "Billion USD"
        elif max_val >= 1e6:
            divisor, unit = 1e6, "Million USD"
        else:
            divisor, unit = 1e3, "Thousand USD"

        fig, axes = plt.subplots(2, 1, figsize=(10, 6), sharex=True)

        ax1 = axes[0]
        ax1.bar(range(len(df8)), df8["revenue_amount"] / divisor,
                color="#1565C0", alpha=0.8, width=0.6)
        ax1.set_title(f"{company_name} 季度營收", fontsize=11, pad=8)
        ax1.set_ylabel(f"Revenue ({unit})", fontsize=8)
        ax1.tick_params(axis="y", labelsize=7)
        ax1.grid(axis="y", linestyle="--", alpha=0.4)
        ax1.yaxis.set_major_formatter(mticker.FuncFormatter(lambda x, _: f"{x:,.1f}"))
        for i, v in enumerate(df8["revenue_amount"] / divisor):
            ax1.text(i, v + v * 0.01, f"{v:.1f}", ha="center", va="bottom", fontsize=6.5)

        ax2 = axes[1]
        yoy = df8["yoy_pct"].fillna(0)
        bar_colors = ["#EF5350" if v >= 0 else "#26A69A" for v in yoy]
        ax2.bar(range(len(df8)), yoy, color=bar_colors, alpha=0.75, width=0.6)
        ax2.axhline(0, color="black", linewidth=0.8, linestyle="--")
        ax2.set_ylabel("YoY (%)", fontsize=8)
        ax2.tick_params(axis="y", labelsize=7)
        ax2.grid(axis="y", linestyle="--", alpha=0.4)
        ax2.set_xticks(range(len(labels)))
        ax2.set_xticklabels(labels, rotation=35, ha="right", fontsize=7)
        ax2.yaxis.set_major_formatter(mticker.FuncFormatter(lambda x, _: f"{x:+.0f}%"))

        plt.tight_layout()
        buf = io.BytesIO()
        fig.savefig(buf, format="png", dpi=130, bbox_inches="tight")
        plt.close(fig)
        buf.seek(0)
        return buf
    except Exception as e:
        logger.error(f"US revenue chart error: {e}")
        plt.close("all")
        return None


def us_revenue_trend_text(df: pd.DataFrame) -> str:
    if df is None or df.empty:
        return "Unable to retrieve revenue data."
    latest = df.iloc[-1]
    d = latest["date"]
    q = (d.month - 1) // 3 + 1
    label = f"{d.year} Q{q}"
    rev = latest["revenue_amount"]
    qoq = latest.get("mom_pct", float("nan"))
    yoy = latest.get("yoy_pct", float("nan"))

    if rev >= 1e9:
        rev_str = f"${rev/1e9:.2f}B"
    elif rev >= 1e6:
        rev_str = f"${rev/1e6:.1f}M"
    else:
        rev_str = f"${rev/1e3:.0f}K"

    lines = [f"最新季度（{label}）營收為 {rev_str}（USD）。"]
    if not pd.isna(qoq):
        lines.append(f"季增率（QoQ）{qoq:+.1f}%。")
    if not pd.isna(yoy):
        direction = "成長" if yoy >= 0 else "衰退"
        lines.append(f"年增率（YoY）{yoy:+.1f}%，較去年同期{direction}。")

    if len(df) >= 3:
        recent3 = df.tail(3)["revenue_amount"]
        if recent3.is_monotonic_increasing:
            lines.append("近三季營收呈連續成長走勢。")
        elif recent3.is_monotonic_decreasing:
            lines.append("近三季營收呈連續下滑走勢。")

    return " ".join(lines)
