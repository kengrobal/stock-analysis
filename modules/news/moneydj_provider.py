"""
MoneyDJ news provider.
Scrapes the MoneyDJ news search page. Falls back gracefully on block/errors.
"""

import logging
import requests
from bs4 import BeautifulSoup
from .base_provider import BaseNewsProvider, NewsItem
from config import VERIFY_SSL, HEADERS, REQUEST_TIMEOUT, MAX_NEWS_PER_SOURCE

logger = logging.getLogger(__name__)

MONEYDJ_SEARCH = "https://www.moneydj.com/KMDJ/Search/SearchRealNews.aspx"
MONEYDJ_HEADERS = {
    **HEADERS,
    "Referer": "https://www.moneydj.com/",
}


class MoneyDJProvider(BaseNewsProvider):
    name = "MoneyDJ"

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
            if len(results) >= 3:
                break

        return results[:MAX_NEWS_PER_SOURCE]

    def _fetch_keyword(self, keyword: str) -> list[NewsItem]:
        try:
            resp = requests.get(
                MONEYDJ_SEARCH,
                params={"key": keyword},
                headers=MONEYDJ_HEADERS,
                timeout=REQUEST_TIMEOUT,
            )
            if resp.status_code in (403, 429):
                logger.debug(f"MoneyDJ blocked ({resp.status_code}) for '{keyword}'")
                return []
            if resp.status_code != 200:
                return []

            resp.encoding = "utf-8"
            soup = BeautifulSoup(resp.text, "lxml")

            results = []
            # MoneyDJ news list rows
            news_list = soup.select("ul.search-result li") or soup.select("div.news-list li")
            if not news_list:
                # Try generic table structure
                news_list = soup.select("table tr")[1:]  # skip header

            for row in news_list[:MAX_NEWS_PER_SOURCE]:
                try:
                    a_tag = row.find("a")
                    if not a_tag:
                        continue
                    title = a_tag.get_text(strip=True)
                    href = a_tag.get("href", "")
                    if href and not href.startswith("http"):
                        href = "https://www.moneydj.com" + href

                    # Date
                    date_tag = row.find(class_=lambda c: c and "date" in c.lower()) or row.find("span")
                    date_str = date_tag.get_text(strip=True) if date_tag else ""
                    # Normalize date
                    import re
                    date_match = re.search(r"\d{4}[/-]\d{1,2}[/-]\d{1,2}", date_str)
                    if date_match:
                        date_str = date_match.group(0).replace("/", "-")

                    if title:
                        results.append(NewsItem(
                            title=title,
                            publish_date=date_str,
                            source=self.name,
                            url=href,
                            snippet="",
                            matched_keyword=keyword,
                        ))
                except Exception:
                    continue
            return results
        except Exception as e:
            logger.warning(f"MoneyDJ fetch error for '{keyword}': {e}")
            return []
