"""
Multi-stock comparison charts and tables (up to 5 stocks).
"""

import io
import logging
import pandas as pd
import matplotlib
import matplotlib.pyplot as plt
import matplotlib.dates as mdates
import matplotlib.ticker as mticker

matplotlib.use("Agg")

logger = logging.getLogger(__name__)

COLORS = ["#1565C0", "#E53935", "#2E7D32", "#F57C00", "#6A1B9A"]


def _ensure_font():
    import matplotlib.font_manager as fm
    candidates = ["Microsoft JhengHei", "Microsoft YaHei", "SimHei", "Noto Sans CJK TC"]
    available = {f.name for f in fm.fontManager.ttflist}
    for font in candidates:
        if font in available:
            matplotlib.rcParams["font.family"] = font
            break
    matplotlib.rcParams["axes.unicode_minus"] = False


def make_price_comparison_chart(
    stocks: list[dict],   # [{"name": "台積電", "ticker": "2330.TW", "df": DataFrame}, ...]
    period_label: str = "1年",
    period_months: int = 12,
) -> io.BytesIO | None:
    """
    Overlay normalized price lines (base=100) for multiple stocks.
    No volume chart.
    """
    _ensure_font()
    try:
        fig, ax = plt.subplots(figsize=(11, 4.5))

        for i, s in enumerate(stocks):
            df = s.get("df")
            if df is None or df.empty:
                continue
            # Slice to period
            end = df.index[-1]
            start = end - pd.DateOffset(months=period_months)
            sliced = df[df.index >= start]["Close"].dropna()
            if sliced.empty:
                continue
            # Normalize to 100
            normalized = sliced / sliced.iloc[0] * 100
            color = COLORS[i % len(COLORS)]
            ax.plot(normalized.index, normalized.values,
                    color=color, linewidth=1.6, label=s["name"])

        ax.axhline(100, color="gray", linewidth=0.8, linestyle="--", alpha=0.5)
        ax.set_title(f"股價走勢比較（近{period_label}，基準=100）", fontsize=11, pad=8)
        ax.set_ylabel("相對報酬（基準=100）", fontsize=8)
        ax.xaxis.set_major_formatter(mdates.DateFormatter("%Y-%m"))
        ax.xaxis.set_major_locator(mdates.MonthLocator())
        plt.setp(ax.xaxis.get_majorticklabels(), rotation=30, ha="right", fontsize=7)
        ax.tick_params(axis="y", labelsize=7)
        ax.grid(axis="y", linestyle="--", alpha=0.35)
        ax.legend(fontsize=8, loc="upper left")

        plt.tight_layout()
        buf = io.BytesIO()
        fig.savefig(buf, format="png", dpi=130, bbox_inches="tight")
        plt.close(fig)
        buf.seek(0)
        return buf
    except Exception as e:
        logger.error(f"Price comparison chart error: {e}")
        plt.close("all")
        return None


def make_revenue_comparison_chart(
    stocks: list[dict],   # [{"name": str, "revenue_df": DataFrame}, ...]
    metric: str = "yoy_pct",   # "yoy_pct" or "mom_pct"
) -> io.BytesIO | None:
    """
    Line chart of revenue YoY% or MoM% for multiple stocks (last 13 months).
    """
    _ensure_font()
    title_map = {"yoy_pct": "月營收年增率（YoY%）比較", "mom_pct": "月營收月增率（MoM%）比較"}
    try:
        fig, ax = plt.subplots(figsize=(11, 4))

        for i, s in enumerate(stocks):
            df = s.get("revenue_df")
            if df is None or df.empty or metric not in df.columns:
                continue
            df13 = df.tail(13).copy()
            labels = [d.strftime("%Y-%m") for d in df13["date"]]
            vals = df13[metric].fillna(0).values
            color = COLORS[i % len(COLORS)]
            ax.plot(range(len(df13)), vals, color=color, linewidth=1.6,
                    marker="o", markersize=4, label=s["name"])

        ax.axhline(0, color="black", linewidth=0.8, linestyle="--")
        ax.set_title(title_map.get(metric, metric), fontsize=11, pad=8)
        ax.set_ylabel("%", fontsize=8)
        ax.set_xticks(range(len(labels)))
        ax.set_xticklabels(labels, rotation=40, ha="right", fontsize=7)
        ax.tick_params(axis="y", labelsize=7)
        ax.grid(axis="y", linestyle="--", alpha=0.35)
        ax.legend(fontsize=8, loc="upper left")
        ax.yaxis.set_major_formatter(mticker.FuncFormatter(lambda x, _: f"{x:+.0f}%"))

        plt.tight_layout()
        buf = io.BytesIO()
        fig.savefig(buf, format="png", dpi=130, bbox_inches="tight")
        plt.close(fig)
        buf.seek(0)
        return buf
    except Exception as e:
        logger.error(f"Revenue comparison chart error: {e}")
        plt.close("all")
        return None


def make_revenue_comparison_table(
    stocks: list[dict],   # [{"name": str, "revenue_df": DataFrame}, ...]
    months: int = 13,
) -> pd.DataFrame:
    """
    Wide table: 月份 | 股票A_MoM% | 股票A_YoY% | 股票B_MoM% | ...
    """
    # Collect all month labels (union, sorted desc)
    all_months = set()
    for s in stocks:
        df = s.get("revenue_df")
        if df is not None and not df.empty:
            for d in df.tail(months)["date"]:
                all_months.add(d.strftime("%Y-%m"))
    if not all_months:
        return pd.DataFrame()

    month_list = sorted(all_months, reverse=True)
    result = pd.DataFrame({"月份": month_list})

    for s in stocks:
        df = s.get("revenue_df")
        name = s["name"]
        if df is None or df.empty:
            result[f"{name} MoM%"] = "-"
            result[f"{name} YoY%"] = "-"
            continue
        df_idx = df.tail(months).copy()
        df_idx["月份"] = df_idx["date"].dt.strftime("%Y-%m")
        df_idx = df_idx.set_index("月份")

        def fmt(row, col):
            if col not in df_idx.columns or row not in df_idx.index:
                return "-"
            v = df_idx.loc[row, col]
            return f"{v:+.1f}%" if pd.notna(v) else "-"

        result[f"{name} MoM%"] = result["月份"].apply(lambda m: fmt(m, "mom_pct"))
        result[f"{name} YoY%"] = result["月份"].apply(lambda m: fmt(m, "yoy_pct"))

    return result
