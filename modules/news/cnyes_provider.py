"""
鉅亨網 (cnyes.com) news provider.
Uses the public cnyes media API — no authentication required.
"""

import logging
import requests
from datetime import datetime
from .base_provider import BaseNewsProvider, NewsItem
from config import VERIFY_SSL, HEADERS, REQUEST_TIMEOUT, MAX_NEWS_PER_SOURCE

logger = logging.getLogger(__name__)

CNYES_API = "https://api.cnyes.com/media/api/v1/newslist/category/tw_stock"
CNYES_HEADERS = {
    **HEADERS,
    "Origin": "https://news.cnyes.com",
    "Referer": "https://news.cnyes.com/",
}


class CnyesProvider(BaseNewsProvider):
    name = "鉅亨網"

    def fetch(self, keywords: list[str]) -> list[NewsItem]:
        results: list[NewsItem] = []
        seen_urls: set[str] = set()

        for kw in keywords:
            if len(results) >= MAX_NEWS_PER_SOURCE:
                break
            items = self._fetch_keyword(kw)
            for item in items:
                if item.url not in seen_urls:
                    seen_urls.add(item.url)
                    results.append(item)
            if results:
                break  # enough from first successful keyword

        return results[:MAX_NEWS_PER_SOURCE]

    def _fetch_keyword(self, keyword: str) -> list[NewsItem]:
        try:
            resp = requests.get(
                CNYES_API,
                params={"limit": MAX_NEWS_PER_SOURCE, "page": 1, "search": keyword},
                headers=CNYES_HEADERS,
                timeout=REQUEST_TIMEOUT,
            )
            if resp.status_code != 200:
                logger.debug(f"cnyes API {resp.status_code} for '{keyword}'")
                return []
            data = resp.json()
            items_data = (
                data.get("data", {}).get("items", [])
                if isinstance(data.get("data"), dict)
                else data.get("data", [])
            )
            results = []
            for item in items_data:
                title = item.get("title", "").strip()
                if not title:
                    continue
                # Date: publishAt is unix timestamp
                ts = item.get("publishAt") or item.get("publish_at") or 0
                try:
                    date_str = datetime.fromtimestamp(int(ts)).strftime("%Y-%m-%d")
                except Exception:
                    date_str = ""
                # URL
                news_id = item.get("newsId") or item.get("id") or ""
                url = f"https://news.cnyes.com/news/id/{news_id}" if news_id else ""
                snippet = item.get("summary") or item.get("content", "")[:120]
                results.append(NewsItem(
                    title=title,
                    publish_date=date_str,
                    source=self.name,
                    url=url,
                    snippet=snippet,
                    matched_keyword=keyword,
                ))
            return results
        except Exception as e:
            logger.warning(f"cnyes fetch error for '{keyword}': {e}")
            return []
