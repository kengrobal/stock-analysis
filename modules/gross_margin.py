"""
Fetch quarterly gross margin data for Taiwan stocks.
Source: FinMind TaiwanStockFinancialStatements (GrossProfit + Revenue)
"""

import io
import logging
import requests
import pandas as pd
import matplotlib
import matplotlib.pyplot as plt
import matplotlib.ticker as mticker

matplotlib.use("Agg")

from config import VERIFY_SSL, HEADERS, REQUEST_TIMEOUT, FINMIND_API

logger = logging.getLogger(__name__)

# FinMind type field candidates (Chinese or English may vary by stock/period)
_GROSS_PROFIT_KEYS = ["GrossProfit", "營業毛利（毛損）淨額", "營業毛利", "毛利", "毛利淨額"]
_REVENUE_KEYS = ["Revenue", "營業收入合計", "營業收入", "收入合計"]


def _ensure_font():
    import matplotlib.font_manager as fm
    candidates = ["Microsoft JhengHei", "Microsoft YaHei", "SimHei", "Noto Sans CJK TC"]
    available = {f.name for f in fm.fontManager.ttflist}
    for font in candidates:
        if font in available:
            matplotlib.rcParams["font.family"] = font
            break
    matplotlib.rcParams["axes.unicode_minus"] = False


def _pick(df: pd.DataFrame, keys: list[str]) -> pd.DataFrame | None:
    """Return rows matching any of the candidate type keys."""
    for k in keys:
        sub = df[df["type"] == k]
        if not sub.empty:
            return sub
    # Fuzzy fallback
    for k in keys:
        sub = df[df["type"].str.contains(k, na=False, case=False)]
        if not sub.empty:
            return sub
    return None


def fetch_gross_margin(stock_id: str) -> pd.DataFrame:
    """
    Returns DataFrame: date, gross_profit, revenue, gross_margin_pct, gm_yoy_ppt
    gross_margin_pct: 毛利率 (%)
    gm_yoy_ppt: 年增（percentage points）
    """
    try:
        resp = requests.get(
            FINMIND_API,
            params={
                "dataset": "TaiwanStockFinancialStatements",
                "data_id": stock_id,
                "start_date": "2019-01-01",
            },
            headers=HEADERS,
            timeout=REQUEST_TIMEOUT,
            verify=VERIFY_SSL,
        )
        data = resp.json()
        if data.get("status") != 200 or not data.get("data"):
            return pd.DataFrame()

        df = pd.DataFrame(data["data"])
        df["value"] = pd.to_numeric(df["value"], errors="coerce")

        gp_df = _pick(df, _GROSS_PROFIT_KEYS)
        rv_df = _pick(df, _REVENUE_KEYS)

        if gp_df is None or rv_df is None:
            logger.warning(f"[{stock_id}] 找不到毛利或營收欄位。可用 types: {df['type'].unique()[:15]}")
            return pd.DataFrame()

        gp = gp_df[["date", "value"]].copy().rename(columns={"value": "gross_profit"})
        rv = rv_df[["date", "value"]].copy().rename(columns={"value": "revenue"})
        gp["date"] = pd.to_datetime(gp["date"])
        rv["date"] = pd.to_datetime(rv["date"])

        merged = pd.merge(gp, rv, on="date", how="inner")
        merged = merged.sort_values("date").drop_duplicates("date").reset_index(drop=True)
        merged["gross_margin_pct"] = (merged["gross_profit"] / merged["revenue"] * 100).round(2)
        merged.dropna(subset=["gross_margin_pct"], inplace=True)
        # YoY change in percentage points
        merged["gm_yoy_ppt"] = merged["gross_margin_pct"].diff(4).round(2)

        return merged[["date", "gross_profit", "revenue", "gross_margin_pct", "gm_yoy_ppt"]]

    except Exception as e:
        logger.warning(f"Gross margin fetch failed for {stock_id}: {e}")
        return pd.DataFrame()


def make_gross_margin_chart(df: pd.DataFrame, company_name: str) -> io.BytesIO | None:
    """Bar chart of quarterly gross margin % with YoY ppt overlay."""
    _ensure_font()
    if df is None or df.empty:
        return None
    try:
        df8 = df.tail(10).copy()

        def qlabel(d):
            q = (d.month - 1) // 3 + 1
            return f"{d.year}Q{q}"

        labels = [qlabel(d) for d in df8["date"]]
        gm = df8["gross_margin_pct"].values
        ppt = df8["gm_yoy_ppt"].fillna(0).values

        fig, ax1 = plt.subplots(figsize=(10, 4))
        bar_colors = ["#1565C0"] * len(gm)
        bars = ax1.bar(range(len(gm)), gm, color=bar_colors, alpha=0.75, width=0.55, label="毛利率(%)")
        ax1.set_ylabel("毛利率 (%)", fontsize=8)
        ax1.set_ylim(0, max(gm) * 1.25 if gm.max() > 0 else 100)
        ax1.tick_params(axis="y", labelsize=7)
        ax1.set_xticks(range(len(labels)))
        ax1.set_xticklabels(labels, rotation=35, ha="right", fontsize=7)
        ax1.set_title(f"{company_name} 季度毛利率", fontsize=11, pad=8)
        ax1.grid(axis="y", linestyle="--", alpha=0.35)

        # Annotate bar values
        for i, v in enumerate(gm):
            ax1.text(i, v + 0.3, f"{v:.1f}%", ha="center", va="bottom", fontsize=6.5)

        # YoY ppt as line on secondary axis
        ax2 = ax1.twinx()
        line_colors = ["#E53935" if v >= 0 else "#26A69A" for v in ppt]
        ax2.plot(range(len(ppt)), ppt, color="#E53935", linewidth=1.3,
                 marker="o", markersize=4, linestyle="--", label="YoY變化(ppt)")
        ax2.axhline(0, color="gray", linewidth=0.6, linestyle=":")
        ax2.set_ylabel("年增變化 (ppt)", fontsize=8, color="#E53935")
        ax2.tick_params(axis="y", labelsize=7, colors="#E53935")
        ax2.yaxis.set_major_formatter(mticker.FuncFormatter(lambda x, _: f"{x:+.1f}"))

        # Legend
        lines1, labels1 = ax1.get_legend_handles_labels()
        lines2, labels2 = ax2.get_legend_handles_labels()
        ax1.legend(lines1 + lines2, labels1 + labels2, fontsize=7, loc="upper left")

        plt.tight_layout()
        buf = io.BytesIO()
        fig.savefig(buf, format="png", dpi=130, bbox_inches="tight")
        plt.close(fig)
        buf.seek(0)
        return buf
    except Exception as e:
        logger.error(f"Gross margin chart error: {e}")
        plt.close("all")
        return None


def gross_margin_trend_text(df: pd.DataFrame) -> str:
    if df is None or df.empty:
        return "無法取得毛利率資料。"
    latest = df.iloc[-1]
    d = latest["date"]
    q = (d.month - 1) // 3 + 1
    label = f"{d.year}年第{q}季"
    gm = latest["gross_margin_pct"]
    ppt = latest["gm_yoy_ppt"]

    lines = [f"最新季度（{label}）毛利率為 {gm:.1f}%。"]
    if pd.notna(ppt):
        direction = "擴張" if ppt >= 0 else "收縮"
        lines.append(f"較去年同期{direction} {abs(ppt):.1f} 個百分點（ppt）。")

    # 近4季趨勢
    if len(df) >= 4:
        last4 = df.tail(4)["gross_margin_pct"]
        if last4.is_monotonic_increasing:
            lines.append("近四季毛利率持續擴張。")
        elif last4.is_monotonic_decreasing:
            lines.append("近四季毛利率持續收縮，需留意成本壓力。")
        else:
            avg = last4.mean()
            lines.append(f"近四季毛利率走勢震盪，均值約 {avg:.1f}%。")

    return " ".join(lines)


# ─── 多檔比較用 ───────────────────────────────────────────────────────────────

def make_gm_comparison_chart(
    stocks: list[dict],  # [{"name": str, "gm_df": DataFrame}, ...]
) -> io.BytesIO | None:
    """Line chart of gross margin % for multiple stocks (last 8 quarters)."""
    _ensure_font()
    from modules.comparison import COLORS
    try:
        fig, axes = plt.subplots(1, 2, figsize=(12, 4))

        def qlabel(d):
            q = (d.month - 1) // 3 + 1
            return f"{d.year}Q{q}"

        all_labels = []
        for i, s in enumerate(stocks):
            df = s.get("gm_df")
            if df is None or df.empty:
                continue
            df8 = df.tail(8).copy()
            labels = [qlabel(d) for d in df8["date"]]
            if len(labels) > len(all_labels):
                all_labels = labels
            color = COLORS[i % len(COLORS)]

            # Left: gross margin %
            axes[0].plot(range(len(df8)), df8["gross_margin_pct"].values,
                         color=color, linewidth=1.6, marker="o", markersize=4, label=s["name"])
            # Right: YoY ppt
            axes[1].plot(range(len(df8)), df8["gm_yoy_ppt"].fillna(0).values,
                         color=color, linewidth=1.6, marker="o", markersize=4, label=s["name"])

        for ax, title, ylabel, fmt in [
            (axes[0], "毛利率（%）比較", "毛利率 (%)",
             mticker.FuncFormatter(lambda x, _: f"{x:.0f}%")),
            (axes[1], "毛利率年增變化（ppt）比較", "YoY 變化 (ppt)",
             mticker.FuncFormatter(lambda x, _: f"{x:+.1f}")),
        ]:
            ax.set_title(title, fontsize=10, pad=6)
            ax.set_ylabel(ylabel, fontsize=8)
            ax.set_xticks(range(len(all_labels)))
            ax.set_xticklabels(all_labels, rotation=35, ha="right", fontsize=7)
            ax.tick_params(axis="y", labelsize=7)
            ax.grid(axis="y", linestyle="--", alpha=0.35)
            ax.legend(fontsize=7)
            ax.yaxis.set_major_formatter(fmt)

        axes[1].axhline(0, color="gray", linewidth=0.8, linestyle="--")

        plt.tight_layout()
        buf = io.BytesIO()
        fig.savefig(buf, format="png", dpi=130, bbox_inches="tight")
        plt.close(fig)
        buf.seek(0)
        return buf
    except Exception as e:
        logger.error(f"GM comparison chart error: {e}")
        plt.close("all")
        return None


def make_gm_comparison_table(stocks: list[dict]) -> pd.DataFrame:
    """Wide table: 季度 | A 毛利率% | A YoY ppt | B 毛利率% | ..."""
    def qlabel(d):
        q = (d.month - 1) // 3 + 1
        return f"{d.year}Q{q}"

    all_quarters = set()
    for s in stocks:
        df = s.get("gm_df")
        if df is not None and not df.empty:
            for d in df.tail(8)["date"]:
                all_quarters.add(qlabel(d))

    if not all_quarters:
        return pd.DataFrame()

    quarter_list = sorted(all_quarters, reverse=True)
    result = pd.DataFrame({"季度": quarter_list})

    for s in stocks:
        df = s.get("gm_df")
        name = s["name"]
        if df is None or df.empty:
            result[f"{name} 毛利率%"] = "-"
            result[f"{name} YoY(ppt)"] = "-"
            continue
        df8 = df.tail(8).copy()
        df8["季度"] = df8["date"].apply(qlabel)
        df8 = df8.set_index("季度")

        def fmt_gm(q):
            if q not in df8.index:
                return "-"
            v = df8.loc[q, "gross_margin_pct"]
            return f"{v:.1f}%" if pd.notna(v) else "-"

        def fmt_ppt(q):
            if q not in df8.index:
                return "-"
            v = df8.loc[q, "gm_yoy_ppt"]
            return f"{v:+.1f}" if pd.notna(v) else "-"

        result[f"{name} 毛利率%"] = result["季度"].apply(fmt_gm)
        result[f"{name} YoY(ppt)"] = result["季度"].apply(fmt_ppt)

    return result
