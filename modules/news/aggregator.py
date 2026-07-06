"""
News aggregator: runs all providers, deduplicates, applies 3-layer fallback.
"""

import logging
from concurrent.futures import ThreadPoolExecutor, as_completed
from .base_provider import NewsItem
from .cnyes_provider import CnyesProvider
from .google_news_provider import GoogleNewsProvider
from .moneydj_provider import MoneyDJProvider

logger = logging.getLogger(__name__)

ALL_PROVIDERS = [CnyesProvider, GoogleNewsProvider, MoneyDJProvider]


def fetch_news(stock_info: dict, min_results: int = 5) -> dict:
    """
    Fetch news for a stock using all providers and keyword strategies.
    Returns:
      {
        "items": [NewsItem, ...],
        "errors": { provider_name: error_msg },
        "used_fallback": bool,
      }
    """
    keywords = stock_info.get("news_keywords", [])
    company_name = stock_info.get("company_name", "")
    industry = stock_info.get("industry", "")

    if not keywords:
        keywords = [company_name] if company_name else []

    all_items: list[NewsItem] = []
    errors: dict[str, str] = {}
    seen_titles: set[str] = set()

    # Layer 1: run all providers in parallel with primary keywords
    primary_kws = [k for k in keywords if industry not in k][:4]
    if not primary_kws:
        primary_kws = keywords[:3]

    provider_instances = [P() for P in ALL_PROVIDERS]

    with ThreadPoolExecutor(max_workers=len(provider_instances)) as executor:
        future_map = {
            executor.submit(_run_provider, p, primary_kws): p.name
            for p in provider_instances
        }
        for future in as_completed(future_map):
            name = future_map[future]
            try:
                items = future.result()
                for item in items:
                    norm = item.title.strip().lower()
                    if norm not in seen_titles:
                        seen_titles.add(norm)
                        all_items.append(item)
            except Exception as e:
                errors[name] = str(e)

    used_fallback = False

    # Layer 2: if still too few, try more keyword combos
    if len(all_items) < min_results and len(keywords) > len(primary_kws):
        extra_kws = keywords[len(primary_kws):]
        for provider in provider_instances:
            if len(all_items) >= min_results:
                break
            try:
                items = provider.fetch(extra_kws)
                for item in items:
                    norm = item.title.strip().lower()
                    if norm not in seen_titles:
                        seen_titles.add(norm)
                        all_items.append(item)
                        used_fallback = True
            except Exception as e:
                errors[provider.name] = str(e)

    # Layer 3: industry-level fallback
    if len(all_items) < min_results and industry:
        used_fallback = True
        industry_kws = [f"{industry} 台股", f"{industry} 股票", industry]
        for provider in provider_instances:
            if len(all_items) >= min_results:
                break
            try:
                items = provider.fetch(industry_kws)
                for item in items:
                    norm = item.title.strip().lower()
                    if norm not in seen_titles:
                        seen_titles.add(norm)
                        item.matched_keyword = f"[產業] {item.matched_keyword}"
                        all_items.append(item)
            except Exception as e:
                pass  # already recorded

    # Sort by date descending (best effort)
    def sort_key(x: NewsItem):
        return x.publish_date or "0"

    all_items.sort(key=sort_key, reverse=True)

    return {
        "items": all_items,
        "errors": errors,
        "used_fallback": used_fallback,
    }


def _run_provider(provider, keywords: list[str]) -> list[NewsItem]:
    try:
        return provider.fetch(keywords)
    except Exception as e:
        logger.warning(f"Provider {provider.name} crashed: {e}")
        return []


def group_news(items: list[NewsItem]) -> dict:
    """
    Group news items into three buckets for the report:
      - industry_trends: items matching industry keywords
      - stock_analysis: items that look like analysis/research
      - recent_news: remaining general news
    """
    analysis_keywords = ["分析", "看法", "目標價", "評等", "買進", "賣出", "中立", "增持", "減碼",
                         "外資", "法人", "研究報告", "展望", "預估", "預期"]
    industry_keywords = ["產業", "市場", "供應鏈", "景氣", "半導體", "電子", "趨勢", "展望",
                         "需求", "出貨", "AI", "伺服器"]

    industry_trends = []
    stock_analysis = []
    recent_news = []

    for item in items:
        text = item.title + " " + item.snippet
        is_analysis = any(kw in text for kw in analysis_keywords)
        is_industry = any(kw in text for kw in industry_keywords) and not is_analysis

        if is_analysis:
            stock_analysis.append(item)
        elif is_industry:
            industry_trends.append(item)
        else:
            recent_news.append(item)

    return {
        "industry_trends": industry_trends[:5],
        "stock_analysis": stock_analysis[:5],
        "recent_news": recent_news[:5],
    }
