"""
Google News RSS provider — most reliable fallback, no auth needed.
"""

import logging
import urllib.parse
import requests
from bs4 import BeautifulSoup
from .base_provider import BaseNewsProvider, NewsItem
from config import VERIFY_SSL, HEADERS, REQUEST_TIMEOUT, MAX_NEWS_PER_SOURCE

logger = logging.getLogger(__name__)

GNEWS_RSS = "https://news.google.com/rss/search"


class GoogleNewsProvider(BaseNewsProvider):
    name = "Google新聞"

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
            params = {
                "q": keyword,
                "hl": "zh-TW",
                "gl": "TW",
                "ceid": "TW:zh-Hant",
            }
            url = GNEWS_RSS + "?" + urllib.parse.urlencode(params)
            resp = requests.get(url, headers=HEADERS, timeout=REQUEST_TIMEOUT, verify=VERIFY_SSL)
            if resp.status_code != 200:
                return []

            soup = BeautifulSoup(resp.content, "xml")
            items = soup.find_all("item")
            results = []
            for item in items[:MAX_NEWS_PER_SOURCE]:
                title = item.find("title")
                title = title.get_text(strip=True) if title else ""
                # Strip source suffix like " - 工商時報"
                if " - " in title:
                    title_clean, source_clean = title.rsplit(" - ", 1)
                else:
                    title_clean = title
                    source_clean = self.name

                link = item.find("link")
                link_text = link.get_text(strip=True) if link else ""
                # Google News links are redirect URLs; use as-is
                if not link_text:
                    link_tag = item.find("guid")
                    link_text = link_tag.get_text(strip=True) if link_tag else ""

                pub_date = item.find("pubDate")
                date_str = ""
                if pub_date:
                    from email.utils import parsedate_to_datetime
                    try:
                        dt = parsedate_to_datetime(pub_date.get_text(strip=True))
                        date_str = dt.strftime("%Y-%m-%d")
                    except Exception:
                        date_str = pub_date.get_text(strip=True)[:10]

                snippet = item.find("description")
                snippet_text = ""
                if snippet:
                    snip_soup = BeautifulSoup(snippet.get_text(), "html.parser")
                    snippet_text = snip_soup.get_text(strip=True)[:150]

                results.append(NewsItem(
                    title=title_clean.strip(),
                    publish_date=date_str,
                    source=source_clean.strip() or self.name,
                    url=link_text,
                    snippet=snippet_text,
                    matched_keyword=keyword,
                ))
            return results
        except Exception as e:
            logger.warning(f"Google News RSS error for '{keyword}': {e}")
            return []
