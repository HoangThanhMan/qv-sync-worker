"""Fetch every public help-center article from the Zendesk API."""

import logging
import re
import time
from dataclasses import dataclass
from typing import Any

import httpx

logger = logging.getLogger(__name__)

ARTICLES_URL = "https://support.optisigns.com/api/v2/help_center/en-us/articles.json"
PAGE_SIZE = 100
MIN_ARTICLES = 30
MAX_ATTEMPTS = 5
MAX_WAIT_SECONDS = 60


class ScrapeError(Exception):
    """The article list could not be fetched completely."""


@dataclass(frozen=True)
class Article:
    id: int
    title: str
    url: str
    html: str

    @property
    def slug(self) -> str:
        """Last part of the URL, limited to characters that are safe in a file name."""
        return re.sub(r"[^A-Za-z0-9_-]+", "-", self.url.rsplit("/", 1)[-1])


def fetch_articles(client: httpx.Client) -> list[Article]:
    """Return all articles, or raise ScrapeError if any page is missing."""
    articles: list[Article] = []
    params: dict[str, str | int] = {"page[size]": PAGE_SIZE}
    while True:
        page = _get_json(client, params)
        articles.extend(_parse_article(raw) for raw in page["articles"])
        if not page["meta"]["has_more"]:
            break
        params["page[after]"] = page["meta"]["after_cursor"]

    if len(articles) < MIN_ARTICLES:
        raise ScrapeError(f"Expected at least {MIN_ARTICLES} articles, got {len(articles)}")
    return articles


def _parse_article(raw: dict[str, Any]) -> Article:
    return Article(id=raw["id"], title=raw["title"], url=raw["html_url"], html=raw["body"] or "")


def _get_json(client: httpx.Client, params: dict[str, str | int]) -> dict[str, Any]:
    for attempt in range(1, MAX_ATTEMPTS + 1):
        wait = 2.0 ** (attempt - 1)
        try:
            response = client.get(ARTICLES_URL, params=params)
        except httpx.TransportError as error:
            reason = repr(error)
        else:
            if response.is_success:
                return response.json()
            reason = f"HTTP {response.status_code}"
            if response.status_code != 429 and response.status_code < 500:
                raise ScrapeError(f"Zendesk request failed: {reason}")
            retry_after = response.headers.get("Retry-After", "")
            if retry_after.isdigit():
                wait = min(int(retry_after), MAX_WAIT_SECONDS)

        logger.warning("Zendesk request failed (%s), attempt %d/%d", reason, attempt, MAX_ATTEMPTS)
        if attempt < MAX_ATTEMPTS:
            time.sleep(wait)
    raise ScrapeError(f"Zendesk request failed after {MAX_ATTEMPTS} attempts: {reason}")
