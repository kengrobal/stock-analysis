"""
Stock info lookup: resolve stock code or name to a standardized info dict.
Sources (in order): FinMind TaiwanStockInfo → TWSE ISIN page → yfinance fallback.
"""

import re
import logging
import requests
import pandas as pd
from functools import lru_cache
from config import VERIFY_SSL, HEADERS, REQUEST_TIMEOUT, FINMIND_API

logger = logging.getLogger(__name__)

_COMPANY_CACHE: dict = {}  # { stock_id: info_dict }
_NAME_INDEX: dict = {}      # { normalized_name: stock_id }


def _normalize(text: str) -> str:
    return re.sub(r"[\s\-（）()　]+", "", text).lower()


def _load_twse_list() -> list[dict]:
    """Fetch TWSE and OTC listed company lists from ISIN page."""
    results = []
    urls = [
        ("https://isin.twse.com.tw/isin/C_public.jsp?strMode=2", "上市"),
        ("https://isin.twse.com.tw/isin/C_public.jsp?strMode=4", "上櫃"),
    ]
    for url, market in urls:
        try:
            resp = requests.get(url, headers=HEADERS, timeout=REQUEST_TIMEOUT, verify=VERIFY_SSL)
            resp.encoding = "big5"
            from bs4 import BeautifulSoup
            soup = BeautifulSoup(resp.text, "lxml")
            table = soup.find("table", {"class": "h4"})
            if not table:
                continue
            for tr in table.find_all("tr")[1:]:
                tds = tr.find_all("td")
                if len(tds) < 5:
                    continue
                code_name = tds[0].get_text(strip=True)
                if "　" not in code_name and "　" not in code_name:
                    continue
                parts = code_name.replace("　", "　").split("　")
                if len(parts) < 2:
                    continue
                stock_id = parts[0].strip()
                company_name = parts[1].strip()
                if not re.match(r"^\d{4,6}$", stock_id):
                    continue
                industry = tds[4].get_text(strip=True) if len(tds) > 4 else ""
                results.append({
                    "stock_id": stock_id,
                    "company_name": company_name,
                    "industry": industry,
                    "market_type": market,
                })
        except Exception as e:
            logger.warning(f"TWSE ISIN fetch failed ({market}): {e}")
    return results


def _load_finmind_info(stock_id: str) -> dict | None:
    try:
        resp = requests.get(
            FINMIND_API,
            params={"dataset": "TaiwanStockInfo", "data_id": stock_id},
            headers=HEADERS,
            timeout=REQUEST_TIMEOUT,
            verify=VERIFY_SSL,
        )
        data = resp.json()
        if data.get("status") == 200 and data.get("data"):
            row = data["data"][-1]
            market = "上市" if row.get("type", "") == "twse" else "上櫃"
            return {
                "stock_id": row.get("stock_id", stock_id),
                "company_name": row.get("stock_name", ""),
                "industry": row.get("industry_category", ""),
                "market_type": market,
            }
    except Exception as e:
        logger.warning(f"FinMind stock info failed for {stock_id}: {e}")
    return None


def _build_cache():
    if _COMPANY_CACHE:
        return
    rows = _load_twse_list()
    for r in rows:
        sid = r["stock_id"]
        _COMPANY_CACHE[sid] = r
        _NAME_INDEX[_normalize(r["company_name"])] = sid


def _is_us_ticker(query: str) -> bool:
    """判斷是否為美股 Ticker（純英文字母，1~5碼，如 AAPL、NVDA、BRK-B）"""
    return bool(re.match(r'^[A-Za-z]{1,5}(-[A-Za-z])?$', query))


def _lookup_us_stock(ticker_str: str) -> dict | None:
    """Use yfinance to look up US stock info."""
    try:
        import yfinance as yf
        try:
            from curl_cffi import requests as cffi_requests
            session = cffi_requests.Session(verify=False, impersonate="chrome110")
            t = yf.Ticker(ticker_str.upper(), session=session)
        except Exception:
            t = yf.Ticker(ticker_str.upper())
        info = t.info
        name = info.get("longName") or info.get("shortName") or ticker_str.upper()
        industry = info.get("industry") or info.get("sector") or ""
        exchange = info.get("exchange", "")
        return {
            "stock_id": ticker_str.upper(),
            "company_name": name,
            "industry": industry,
            "market_type": "US",
            "market": "US",
            "ticker": ticker_str.upper(),
            "exchange": exchange,
            "currency": info.get("currency", "USD"),
        }
    except Exception as e:
        logger.warning(f"yfinance US lookup failed for {ticker_str}: {e}")
    return None


def _yfinance_fallback(query: str) -> dict | None:
    """Use yfinance to get basic info."""
    try:
        import yfinance as yf
        suffix = ".TW"
        ticker_str = query if query.endswith((".TW", ".TWO")) else query + suffix
        t = yf.Ticker(ticker_str)
        info = t.info
        if not info.get("shortName") and not info.get("longName"):
            ticker_str = query + ".TWO"
            t = yf.Ticker(ticker_str)
            info = t.info
        name = info.get("longName") or info.get("shortName") or query
        industry = info.get("industry") or info.get("sector") or ""
        return {
            "stock_id": query,
            "company_name": name,
            "industry": industry,
            "market_type": "上市/上櫃",
            "market": "TW",
            "ticker": ticker_str,
        }
    except Exception as e:
        logger.warning(f"yfinance fallback failed for {query}: {e}")
    return None


def lookup(query: str) -> dict:
    """
    Resolve a stock code or company name to a standardized info dict.
    Returns a dict with keys: stock_id, company_name, industry, market_type, aliases, ticker, market.
    market field: "US" for US stocks, "TW" for Taiwan stocks.
    """
    query = query.strip()

    # 美股：純英文字母 Ticker（如 AAPL、NVDA、MSFT）
    if _is_us_ticker(query):
        info = _lookup_us_stock(query)
        if info:
            return _enrich(info)

    # Determine if it's a numeric code
    is_code = bool(re.match(r"^\d{4,6}$", query))

    # 1. Try FinMind (fastest, most reliable for code lookup)
    if is_code:
        info = _load_finmind_info(query)
        if info and info["company_name"]:
            info = _enrich(info)
            return info

    # 2. Try cached TWSE list
    _build_cache()
    if is_code and query in _COMPANY_CACHE:
        return _enrich(_COMPANY_CACHE[query].copy())

    # 3. Name search in cache
    if not is_code:
        norm = _normalize(query)
        # Exact match
        if norm in _NAME_INDEX:
            sid = _NAME_INDEX[norm]
            return _enrich(_COMPANY_CACHE[sid].copy())
        # Partial match
        for cached_norm, sid in _NAME_INDEX.items():
            if norm in cached_norm or cached_norm in norm:
                return _enrich(_COMPANY_CACHE[sid].copy())
        # Try FinMind search by name (not supported directly) — use code-based approach later

    # 4. yfinance fallback
    fallback = _yfinance_fallback(query)
    if fallback:
        return _enrich(fallback)

    # 5. Return minimal structure
    return _enrich({
        "stock_id": query if is_code else "N/A",
        "company_name": query if not is_code else query,
        "industry": "未知",
        "market_type": "未知",
    })


def _enrich(info: dict) -> dict:
    """Add aliases, ticker, and market fields."""
    info.setdefault("aliases", [])
    info.setdefault("market", "TW")  # default Taiwan
    name = info.get("company_name", "")
    sid = info.get("stock_id", "")

    # Build common aliases
    aliases = [name, sid]
    # Remove common suffixes for shorter alias
    short = re.sub(r"(股份有限公司|有限公司|公司)$", "", name).strip()
    if short and short != name:
        aliases.append(short)

    info["aliases"] = list(dict.fromkeys(a for a in aliases if a))

    # Build ticker
    if not info.get("ticker") and re.match(r"^\d{4,6}$", sid):
        market = info.get("market_type", "")
        suffix = ".TWO" if "上櫃" in market else ".TW"
        info["ticker"] = sid + suffix

    # Build news keywords
    info["news_keywords"] = _build_news_keywords(info)
    return info


def _build_news_keywords(info: dict) -> list[str]:
    name = info.get("company_name", "")
    sid = info.get("stock_id", "")
    industry = info.get("industry", "")

    short = re.sub(r"(股份有限公司|有限公司|公司)$", "", name).strip()

    keywords = []
    if name:
        keywords.append(name)
    if short and short != name:
        keywords.append(short)
    if name and sid:
        keywords.append(f"{name} {sid}")
    if industry and name:
        keywords.append(f"{industry} {name}")
    if industry:
        keywords.append(industry)  # fallback
    return keywords
