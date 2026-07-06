"""
Fetch quarterly and annual EPS data for Taiwan stocks.
Primary: FinMind TaiwanStockFinancialStatements
Fallback: MOPS scraping
"""

import io
import logging
import requests
import pandas as pd
import matplotlib
import matplotlib.pyplot as plt

matplotlib.use("Agg")

from config import VERIFY_SSL, HEADERS, REQUEST_TIMEOUT, FINMIND_API

logger = logging.getLogger(__name__)


def _fetch_finmind_eps(stock_id: str) -> pd.DataFrame:
    try:
        resp = requests.get(
            FINMIND_API,
            params={
                "dataset": "TaiwanStockFinancialStatements",
                "data_id": stock_id,
                "start_date": "2020-01-01",
            },
            headers=HEADERS,
            timeout=REQUEST_TIMEOUT,
            verify=VERIFY_SSL,
        )
        data = resp.json()
        if data.get("status") == 200 and data.get("data"):
            df = pd.DataFrame(data["data"])
            # Filter for EPS
            eps_df = df[df["type"].str.contains("EPS|每股稅後盈餘|每股盈餘", na=False, case=False)].copy()
            if eps_df.empty:
                # Try to find the right column name
                type_vals = df["type"].unique()
                logger.debug(f"Available FinMind financial statement types: {type_vals[:20]}")
                eps_candidates = [t for t in type_vals if "eps" in t.lower() or "每股" in t]
                if eps_candidates:
                    eps_df = df[df["type"] == eps_candidates[0]].copy()
            if not eps_df.empty:
                eps_df["date"] = pd.to_datetime(eps_df["date"])
                eps_df = eps_df.sort_values("date").reset_index(drop=True)
                eps_df.rename(columns={"value": "eps"}, inplace=True)
                eps_df["eps"] = pd.to_numeric(eps_df["eps"], errors="coerce")
                return eps_df[["date", "eps"]].dropna()
    except Exception as e:
        logger.warning(f"FinMind EPS fetch failed for {stock_id}: {e}")
    return pd.DataFrame()


def _fetch_mops_eps(stock_id: str, market_type: str = "sii") -> pd.DataFrame:
    """Scrape quarterly EPS from MOPS."""
    typek = "otc" if "上櫃" in market_type else "sii"
    url = "https://mops.twse.com.tw/mops/web/ajax_t163sb04"
    payload = {
        "encodeURIComponent": "1",
        "step": "1",
        "firstin": "1",
        "off": "1",
        "keyword4": "",
        "code1": "",
        "TYPEK": typek,
        "co_id": stock_id,
    }
    try:
        resp = requests.post(url, data=payload, headers=HEADERS, timeout=REQUEST_TIMEOUT, verify=VERIFY_SSL)
        resp.encoding = "utf-8"
        tables = pd.read_html(resp.text, flavor="lxml")
        for tbl in tables:
            col_str = " ".join(str(c) for c in tbl.columns)
            if "每股盈餘" in col_str or "EPS" in col_str:
                return _parse_mops_eps_table(tbl)
    except Exception as e:
        logger.warning(f"MOPS EPS fetch failed for {stock_id}: {e}")
    return pd.DataFrame()


def _parse_mops_eps_table(tbl: pd.DataFrame) -> pd.DataFrame:
    rows = []
    try:
        for _, row in tbl.iterrows():
            year_col = None
            quarter_col = None
            eps_col = None
            for c in tbl.columns:
                cs = str(c)
                if "年度" in cs:
                    year_col = c
                if "季" in cs and "別" in cs:
                    quarter_col = c
                if "每股" in cs and "盈餘" in cs:
                    eps_col = c
                if not eps_col and "EPS" in cs.upper():
                    eps_col = c
            if year_col and quarter_col and eps_col:
                y = str(row[year_col]).strip()
                q = str(row[quarter_col]).strip()
                e = str(row[eps_col]).replace(",", "").strip()
                if y.isdigit() and q.isdigit() and e.replace(".", "").replace("-", "").isdigit():
                    year = int(y) + 1911 if int(y) < 200 else int(y)
                    quarter = int(q)
                    month = quarter * 3
                    date = pd.Timestamp(year=year, month=month, day=1)
                    rows.append({"date": date, "eps": float(e)})
    except Exception as e:
        logger.warning(f"MOPS EPS table parse error: {e}")
    if rows:
        return pd.DataFrame(rows).sort_values("date").reset_index(drop=True)
    return pd.DataFrame()


def fetch_eps(stock_id: str, market_type: str = "上市") -> dict:
    """
    Returns dict with:
      - quarterly: DataFrame (date, eps) — last 8 quarters
      - annual: DataFrame (year, eps) — aggregated
    """
    df = _fetch_finmind_eps(stock_id)
    if df.empty:
        df = _fetch_mops_eps(stock_id, market_type)

    if df.empty:
        return {"quarterly": pd.DataFrame(), "annual": pd.DataFrame()}

    df = df.sort_values("date").drop_duplicates("date").reset_index(drop=True)
    quarterly = df.tail(8).copy()

    # Annual aggregation
    df["year"] = df["date"].dt.year
    annual = df.groupby("year")["eps"].sum().reset_index()
    annual.columns = ["year", "eps"]
    annual = annual.tail(5)

    return {"quarterly": quarterly, "annual": annual}


def _ensure_font():
    import matplotlib.font_manager as fm
    candidates = ["Microsoft JhengHei", "Microsoft YaHei", "SimHei", "Noto Sans CJK TC"]
    available = {f.name for f in fm.fontManager.ttflist}
    for font in candidates:
        if font in available:
            matplotlib.rcParams["font.family"] = font
            break
    matplotlib.rcParams["axes.unicode_minus"] = False


def make_eps_chart(eps_data: dict, company_name: str) -> io.BytesIO | None:
    _ensure_font()
    quarterly = eps_data.get("quarterly", pd.DataFrame())
    annual = eps_data.get("annual", pd.DataFrame())

    if quarterly.empty and annual.empty:
        return None

    try:
        has_annual = not annual.empty and len(annual) > 1
        fig, axes = plt.subplots(1, 2 if has_annual else 1, figsize=(10, 3.8))

        if not has_annual:
            axes = [axes]

        # Quarterly EPS
        ax1 = axes[0]
        if not quarterly.empty:
            def quarter_label(d):
                q = (d.month - 1) // 3 + 1
                return f"{d.year}Q{q}"
            labels = [quarter_label(d) for d in quarterly["date"]]

            colors = ["#EF5350" if v >= 0 else "#26A69A" for v in quarterly["eps"]]
            ax1.bar(range(len(quarterly)), quarterly["eps"], color=colors, alpha=0.85, width=0.6)
            ax1.axhline(0, color="black", linewidth=0.8, linestyle="--")
            ax1.set_title(f"{company_name} 季度 EPS", fontsize=10, pad=6)
            ax1.set_ylabel("EPS (元)", fontsize=8)
            ax1.set_xticks(range(len(labels)))
            ax1.set_xticklabels(labels, rotation=40, ha="right", fontsize=7)
            ax1.tick_params(axis="y", labelsize=7)
            ax1.grid(axis="y", linestyle="--", alpha=0.4)

            # Annotate values
            for i, val in enumerate(quarterly["eps"]):
                ax1.text(i, val + (0.05 if val >= 0 else -0.15), f"{val:.2f}",
                         ha="center", va="bottom" if val >= 0 else "top", fontsize=6.5)

        # Annual EPS
        if has_annual:
            ax2 = axes[1]
            colors2 = ["#EF5350" if v >= 0 else "#26A69A" for v in annual["eps"]]
            ax2.bar(annual["year"].astype(str), annual["eps"], color=colors2, alpha=0.85, width=0.6)
            ax2.axhline(0, color="black", linewidth=0.8, linestyle="--")
            ax2.set_title(f"{company_name} 年度 EPS", fontsize=10, pad=6)
            ax2.set_ylabel("EPS (元)", fontsize=8)
            ax2.tick_params(axis="x", labelsize=7)
            ax2.tick_params(axis="y", labelsize=7)
            ax2.grid(axis="y", linestyle="--", alpha=0.4)
            for i, (_, row) in enumerate(annual.iterrows()):
                ax2.text(i, row["eps"] + (0.05 if row["eps"] >= 0 else -0.15), f"{row['eps']:.2f}",
                         ha="center", va="bottom" if row["eps"] >= 0 else "top", fontsize=6.5)

        plt.tight_layout()
        buf = io.BytesIO()
        fig.savefig(buf, format="png", dpi=130, bbox_inches="tight")
        plt.close(fig)
        buf.seek(0)
        return buf
    except Exception as e:
        logger.error(f"EPS chart error: {e}")
        plt.close("all")
        return None


def eps_trend_text(eps_data: dict) -> str:
    """Rule-based EPS trend summary."""
    quarterly = eps_data.get("quarterly", pd.DataFrame())
    if quarterly is None or quarterly.empty:
        return "無法取得 EPS 資料，無法進行趨勢分析。"

    q = quarterly.copy()
    latest_eps = q.iloc[-1]["eps"]
    latest_label = q.iloc[-1]["date"]
    qnum = (latest_label.month - 1) // 3 + 1
    label_str = f"{latest_label.year}年第{qnum}季"

    lines = [f"最新季度（{label_str}）EPS 為 {latest_eps:.2f} 元。"]

    if len(q) >= 4:
        recent4 = q.tail(4)["eps"]
        if recent4.is_monotonic_increasing:
            lines.append("近四季 EPS 呈逐季成長趨勢。")
        elif recent4.is_monotonic_decreasing:
            lines.append("近四季 EPS 呈逐季下滑趨勢。")
        else:
            avg4 = recent4.mean()
            lines.append(f"近四季 EPS 走勢震盪，平均約 {avg4:.2f} 元。")

    # 年度比較：以當年已公告季數，對比去年同期相同季數，避免一季比全年
    all_q = eps_data.get("quarterly", pd.DataFrame())
    if all_q is not None and not all_q.empty:
        all_q = all_q.copy()
        all_q["year"] = all_q["date"].dt.year
        all_q["qnum"] = (all_q["date"].dt.month - 1) // 3 + 1
        latest_year = int(all_q.iloc[-1]["year"])
        curr_q = all_q[all_q["year"] == latest_year].sort_values("qnum")
        n = len(curr_q)
        curr_ytd = curr_q["eps"].sum()
        prev_q = all_q[all_q["year"] == latest_year - 1].sort_values("qnum").head(n)
        if len(prev_q) == n:
            prev_ytd = prev_q["eps"].sum()
            diff = curr_ytd - prev_ytd
            direction = "成長" if diff >= 0 else "下滑"
            period = f"前{n}季" if n < 4 else "全年"
            lines.append(
                f"{latest_year} 年度{period} EPS 累計 {curr_ytd:.2f} 元，"
                f"較去年同期（{latest_year-1}年{period} {prev_ytd:.2f} 元）{direction} {abs(diff):.2f} 元。"
            )

    return " ".join(lines)
