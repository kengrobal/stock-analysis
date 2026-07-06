"""Abstract base class for news providers."""

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Optional


@dataclass
class NewsItem:
    title: str
    publish_date: str
    source: str
    url: str
    snippet: str = ""
    matched_keyword: str = ""

    def to_dict(self) -> dict:
        return {
            "title": self.title,
            "publish_date": self.publish_date,
            "source": self.source,
            "url": self.url,
            "snippet": self.snippet,
            "matched_keyword": self.matched_keyword,
        }


class BaseNewsProvider(ABC):
    name: str = "base"
    max_results: int = 10

    @abstractmethod
    def fetch(self, keywords: list[str]) -> list[NewsItem]:
        """
        Try to fetch news for any of the given keywords.
        Must not raise — return [] on any failure.
        """
        ...
