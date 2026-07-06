"""
Fetch Taiwan stock price data via yfinance and generate matplotlib charts.
Returns chart images as BytesIO for PDF embedding.
"""

import io
import logging
import numpy as np
import pandas as pd
import matplotlib
import matplotlib.pyplot as plt
import matplotlib.dates as mdates
from matplotlib.patches import FancyArrowPatch

matplotlib.use("Agg")

logger = logging.getLogger(__name__)

PERIODS = {
    "3個月": "3mo",
    "6個月": "6mo",
    "1年": "1y",
}


def _setup_chinese_matplotlib():
    """Configure matplotlib to use a font that supports Chinese."""
    import matplotlib.font_manager as fm
    import os

    candidates = [
        "Microsoft JhengHei",
        "Microsoft YaHei",
        "SimHei",
        "Noto Sans CJK TC",
        "PingFang TC",
        "Arial Unicode MS",
    ]
    available = {f.name for f in fm.fontManager.ttflist}
    for font in candidates:
        if font in available:
            matplotlib.rcParams["font.family"] = font
            matplotlib.rcParams["axes.unicode_minus"] = False
            return font

    # Try project fonts directory
    from config import FONTS_DIR
    for ttf in FONTS_DIR.glob("*.otf"):
        try:
            fm.fontManager.addfont(str(ttf))
            prop = fm.FontProperties(fname=str(ttf))
            matplotlib.rcParams["font.family"] = prop.get_name()
            matplotlib.rcParams["axes.unicode_minus"] = False
            return prop.get_name()
        except Exception:
            pass

    logger.warning("No Chinese font found for matplotlib; labels may be garbled.")
    matplotlib.rcParams["axes.unicode_minus"] = False
    return None


_FONT_CONFIGURED = False


def _ensure_font():
    global _FONT_CONFIGURED
    if not _FONT_CONFIGURED:
        from modules.chart_font import setup
        setup()
        _FONT_CONFIGURED = True


def fetch_price(ticker: str) -> pd.DataFrame:
    """
    Fetch up to 1-year daily OHLCV data for a Taiwan stock.
    ticker should be like '2330.TW' or '2330.TWO'.
    Returns empty DataFrame on failure.
    """
    import yfinance as yf
    try:
        # Build a curl-cffi session with SSL verification disabled (Windows workaround)
        session = None
        try:
            from curl_cffi import requests as cffi_requests
            session = cffi_requests.Session(verify=False, impersonate="chrome110")
        except Exception:
            pass

        kwargs = dict(period="1y", progress=False, auto_adjust=True)
        if session:
            kwargs["session"] = session

        df = yf.download(ticker, **kwargs)
        if df.empty and ticker.endswith(".TW"):
            df = yf.download(ticker.replace(".TW", ".TWO"), **kwargs)
        if isinstance(df.columns, pd.MultiIndex):
            df.columns = df.columns.get_level_values(0)
        df.index = pd.to_datetime(df.index)
        return df
    except Exception as e:
        logger.error(f"yfinance fetch failed for {ticker}: {e}")
        return pd.DataFrame()


def _annotate_high_low(ax, series: pd.Series):
    """Mark the highest and lowest closing price on the chart."""
    if series.empty:
        return
    hi_idx = series.idxmax()
    lo_idx = series.idxmin()
    hi_val = series[hi_idx]
    lo_val = series[lo_idx]

    ax.annotate(
        f"高 {hi_val:.1f}",
        xy=(hi_idx, hi_val),
        xytext=(10, 10),
        textcoords="offset points",
        fontsize=7,
        color="red",
        arrowprops=dict(arrowstyle="-", color="red", lw=0.8),
    )
    ax.annotate(
        f"低 {lo_val:.1f}",
        xy=(lo_idx, lo_val),
        xytext=(10, -16),
        textcoords="offset points",
        fontsize=7,
        color="green",
        arrowprops=dict(arrowstyle="-", color="green", lw=0.8),
    )


def make_price_chart(df: pd.DataFrame, label: str, company_name: str) -> io.BytesIO | None:
    """
    Generate a price + volume chart for the given DataFrame slice.
    Returns BytesIO PNG image or None on error.
    """
    _ensure_font()
    if df is None or df.empty:
        return None

    try:
        close = df["Close"].dropna()
        if close.empty:
            return None

        has_volume = "Volume" in df.columns and df["Volume"].sum() > 0

        fig, axes = plt.subplots(
            2 if has_volume else 1,
            1,
            figsize=(10, 5.5 if has_volume else 3.8),
            gridspec_kw={"height_ratios": [3, 1]} if has_volume else {},
        )

        ax_price = axes[0] if has_volume else axes

        # Price line
        ax_price.plot(close.index, close.values, color="#1565C0", linewidth=1.4, label="收盤價")
        ax_price.fill_between(close.index, close.values, close.min(), alpha=0.08, color="#1565C0")
        _annotate_high_low(ax_price, close)

        ax_price.set_title(f"{company_name} 股價走勢 — 近{label}", fontsize=11, pad=8)
        ax_price.set_ylabel("收盤價 (元)", fontsize=8)
        ax_price.xaxis.set_major_formatter(mdates.DateFormatter("%Y-%m"))
        ax_price.xaxis.set_major_locator(mdates.MonthLocator())
        plt.setp(ax_price.xaxis.get_majorticklabels(), rotation=30, ha="right", fontsize=7)
        ax_price.tick_params(axis="y", labelsize=7)
        ax_price.grid(axis="y", linestyle="--", alpha=0.4)
        ax_price.legend(fontsize=7)

        if has_volume:
            volume = df["Volume"].fillna(0)
            ax_vol = axes[1]
            colors = [
                "#EF5350" if c >= o else "#26A69A"
                for c, o in zip(df["Close"].values, df["Open"].values)
            ]
            ax_vol.bar(df.index, volume.values, color=colors, width=0.8, alpha=0.7)
            ax_vol.set_ylabel("成交量", fontsize=7)
            ax_vol.xaxis.set_major_formatter(mdates.DateFormatter("%Y-%m"))
            ax_vol.xaxis.set_major_locator(mdates.MonthLocator())
            plt.setp(ax_vol.xaxis.get_majorticklabels(), rotation=30, ha="right", fontsize=7)
            ax_vol.tick_params(axis="y", labelsize=6)
            ax_vol.yaxis.set_major_formatter(
                matplotlib.ticker.FuncFormatter(lambda x, _: f"{x/1e6:.0f}M" if x >= 1e6 else f"{x:.0f}")
            )

        plt.tight_layout()
        buf = io.BytesIO()
        fig.savefig(buf, format="png", dpi=130, bbox_inches="tight")
        plt.close(fig)
        buf.seek(0)
        return buf
    except Exception as e:
        logger.error(f"Price chart generation failed: {e}")
        plt.close("all")
        return None


def get_price_charts(ticker: str, company_name: str) -> dict:
    """
    Fetch price data once and return {period_label: BytesIO} charts.
    Also returns summary stats dict.
    """
    df_full = fetch_price(ticker)
    charts = {}
    stats = {}

    if df_full.empty:
        logger.warning(f"No price data for {ticker}")
        return {"charts": charts, "stats": stats, "error": "無法取得股價資料"}

    now = df_full.index[-1]
    offsets = {
        "3個月": pd.DateOffset(months=3),
        "6個月": pd.DateOffset(months=6),
        "1年": pd.DateOffset(months=12),
    }

    for label, offset in offsets.items():
        start = now - offset
        slice_df = df_full[df_full.index >= start]
        if not slice_df.empty:
            charts[label] = make_price_chart(slice_df, label, company_name)

    # Summary stats from full 1-year data
    close = df_full["Close"].dropna()
    if not close.empty:
        stats = {
            "latest_price": float(close.iloc[-1]),
            "latest_date": close.index[-1].strftime("%Y-%m-%d"),
            "high_1y": float(close.max()),
            "low_1y": float(close.min()),
            "change_1y_pct": float((close.iloc[-1] / close.iloc[0] - 1) * 100),
        }

    return {"charts": charts, "stats": stats}
