"""
Target price and analyst rating module.
Searches public news for mentions of target price and ratings.
No fixed API assumed — uses the same news providers with rating-specific keywords.
"""

import re
import logging
from modules.news.cnyes_provider import CnyesProvider
from modules.news.google_news_provider import GoogleNewsProvider
from modules.news.moneydj_provider import MoneyDJProvider
from modules.news.base_provider import NewsItem
from concurrent.futures import ThreadPoolExecutor, as_completed

logger = logging.getLogger(__name__)

RATING_KEYWORDS_SUFFIX = [
    "目標價", "評等", "法人", "買進", "中立", "賣出",
    "增持", "減碼", "外資", "投資建議", "上調", "下調",
]

RATING_PATTERNS = [
    r"目標價[：:\s]*(?:NT\$?|新台幣\s*)?(\d+(?:\.\d+)?)",
    r"目標[股]?價[：:\s]*(?:NT\$?|新台幣\s*)?(\d+(?:\.\d+)?)",
    r"[Tt]arget[Pp]rice[：:\s]*(?:NT\$?|TWD\s*)?(\d+(?:\.\d+)?)",
    r"TP[：:\s]*(?:NT\$?|TWD\s*)?(\d+(?:\.\d+)?)",
]

RATING_LABEL_PATTERNS = [
    (r"(買進|強烈買進|積極買進|Buy|Strong Buy)", "買進"),
    (r"(持有|中立|Neutral|Hold)", "中立"),
    (r"(賣出|減碼|Sell|Underweight|Underperform)", "賣出"),
    (r"(增持|Overweight|Outperform)", "增持"),
    (r"(優於大盤|劣於大盤|Market Perform)", "中立"),
]


def _extract_target_price(text: str) -> str | None:
    for pattern in RATING_PATTERNS:
        m = re.search(pattern, text, re.IGNORECASE)
        if m:
            return m.group(1)
    return None


def _extract_rating(text: str) -> str | None:
    for pattern, label in RATING_LABEL_PATTERNS:
        if re.search(pattern, text, re.IGNORECASE):
            return label
    return None


def _extract_broker(text: str) -> str:
    broker_patterns = [
        r"(富邦|元大|凱基|國泰|永豐金|兆豐|台新|日盛|統一|群益|第一金|玉山|中信|摩根|高盛|美林|瑞銀|花旗|摩根士丹利|JP Morgan|Goldman|UBS|Citi|BofA|Nomura|野村|大和|麥格理|瑞信|德意志|巴克萊)",
    ]
    for pattern in broker_patterns:
        m = re.search(pattern, text, re.IGNORECASE)
        if m:
            return m.group(1)
    return ""


def _build_rating_keywords(stock_info: dict) -> list[str]:
    name = stock_info.get("company_name", "")
    short = re.sub(r"(股份有限公司|有限公司|公司)$", "", name).strip()
    base = short if short else name

    keywords = []
    for suffix in RATING_KEYWORDS_SUFFIX:
        keywords.append(f"{base} {suffix}")
    return keywords


def fetch_ratings(stock_info: dict) -> dict:
    """
    Returns:
      {
        "items": [{ source, date, broker, rating, target_price, title, url, note }],
        "raw_news": [NewsItem],
        "has_data": bool,
        "note": str,
      }
    """
    keywords = _build_rating_keywords(stock_info)
    providers = [CnyesProvider(), GoogleNewsProvider(), MoneyDJProvider()]

    raw_news: list[NewsItem] = []
    seen_titles: set[str] = set()

    with ThreadPoolExecutor(max_workers=3) as executor:
        futures = {executor.submit(p.fetch, keywords[:4]): p.name for p in providers}
        for future in as_completed(futures):
            try:
                items = future.result()
                for item in items:
                    norm = item.title.strip().lower()
                    if norm not in seen_titles:
                        seen_titles.add(norm)
                        raw_news.append(item)
            except Exception as e:
                logger.warning(f"Ratings provider error: {e}")

    # Parse structured ratings from news items
    structured = []
    for item in raw_news:
        text = item.title + " " + item.snippet
        tp = _extract_target_price(text)
        rating = _extract_rating(text)
        broker = _extract_broker(text)

        if tp or rating:
            structured.append({
                "source": item.source,
                "date": item.publish_date,
                "broker": broker,
                "rating": rating or "",
                "target_price": tp or "",
                "title": item.title,
                "url": item.url,
                "note": item.snippet[:100] if item.snippet else "",
            })

    has_data = len(structured) > 0

    note = ""
    if not has_data:
        if raw_news:
            note = "查無明確目標價或評等資訊，以下列出相關新聞供參考。"
        else:
            note = "查無一致公開資料，僅整理公開可得資訊。"

    return {
        "items": structured,
        "raw_news": raw_news[:10],
        "has_data": has_data,
        "note": note,
    }
