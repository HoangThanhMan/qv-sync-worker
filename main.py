"""Run one sync: scrape the help center, save it as Markdown, and upload what changed."""

import logging
import os
import sys
from pathlib import Path

import httpx

from src.converter import to_markdown
from src.scraper import Article, ScrapeError, fetch_articles
from src.store import Document, SyncResult, build_document, create_client, sync

logger = logging.getLogger("main")

OUTPUT_DIR = Path("output")
HTTP_TIMEOUT_SECONDS = 30


def main() -> int:
    """Return the process exit code: 0 only when everything succeeded."""
    api_key = os.environ.get("API_KEY", "").strip()
    if not api_key:
        logger.error("Set the API_KEY environment variable to a Gemini API key")
        return 1

    try:
        with httpx.Client(timeout=HTTP_TIMEOUT_SECONDS) as client:
            articles = fetch_articles(client)
    except ScrapeError as error:
        logger.error("Scrape failed, the store is unchanged: %s", error)
        return 1

    documents = convert_articles(articles, OUTPUT_DIR)
    source_ids = {str(article.id) for article in articles}
    try:
        result = sync(create_client(api_key), documents, source_ids)
    except Exception:
        logger.exception("Sync failed")
        return 1

    failed = result.failed + len(articles) - len(documents)
    log_summary(len(articles), result, failed)
    return 1 if failed else 0


def configure_logging() -> None:
    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s", stream=sys.stdout
    )
    # These log every request, including upload session URLs that do not belong in public logs.
    for name in ("httpx", "httpx2"):
        logging.getLogger(name).setLevel(logging.WARNING)


def convert_articles(articles: list[Article], directory: Path) -> list[Document]:
    """Write one <slug>.md per article and return the articles that converted."""
    directory.mkdir(parents=True, exist_ok=True)
    documents = []
    for article in articles:
        try:
            markdown = to_markdown(article.title, article.url, article.html)
            (directory / f"{article.slug}.md").write_text(markdown, encoding="utf-8")
            documents.append(build_document(str(article.id), article.slug, article.url, markdown))
        except Exception:
            # One malformed article must not block the others; the exit code still reports it.
            logger.exception("Could not convert article %s", article.id)
    return documents


def log_summary(scraped: int, result: SyncResult, failed: int) -> None:
    logger.info(
        "Summary: scraped=%d added=%d updated=%d skipped=%d removed=%d failed=%d "
        "files_embedded=%d chunks_embedded=%d (estimated)",
        scraped,
        result.added,
        result.updated,
        result.skipped,
        result.removed,
        failed,
        result.added + result.updated,
        result.chunks,
    )


if __name__ == "__main__":
    configure_logging()
    sys.exit(main())
