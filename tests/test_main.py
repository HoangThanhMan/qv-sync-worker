import logging

import pytest

import main
from src.scraper import Article, ScrapeError
from src.store import SyncResult


def article(number, html="<p>Hello</p>"):
    return Article(
        id=number, title=f"Guide {number}", url=f"https://x.com/{number}-Guide", html=html
    )


@pytest.fixture
def scrape(monkeypatch, tmp_path):
    """Run the job on the given articles, writing into a temporary folder."""
    monkeypatch.setattr(main, "OUTPUT_DIR", tmp_path / "output")
    monkeypatch.setenv("API_KEY", "test-key")
    monkeypatch.setattr(main, "create_client", lambda api_key: f"client for {api_key}")
    synced = []
    monkeypatch.setattr(main, "sync", lambda *args: synced.append(args) or run.sync_result)

    def run(result):
        def fake_fetch(client):
            if isinstance(result, Exception):
                raise result
            return result

        monkeypatch.setattr(main, "fetch_articles", fake_fetch)
        return main.main()

    run.synced = synced
    run.sync_result = SyncResult(added=1, updated=2, skipped=3, removed=4, failed=0, chunks=9)
    return run


def test_saves_one_markdown_file_per_article(scrape, tmp_path):
    assert scrape([article(1), article(2)]) == 0

    files = {path.name: path.read_text() for path in (tmp_path / "output").iterdir()}
    assert files == {
        "1-Guide.md": "# Guide 1\n\nArticle URL: https://x.com/1-Guide\n\nHello\n",
        "2-Guide.md": "# Guide 2\n\nArticle URL: https://x.com/2-Guide\n\nHello\n",
    }


def test_one_bad_article_does_not_stop_the_rest_but_fails_the_run(scrape, tmp_path, caplog):
    assert scrape([article(1, html=None), article(2)]) == 1

    assert [path.name for path in (tmp_path / "output").iterdir()] == ["2-Guide.md"]
    assert "article 1" in caplog.text


def test_failed_scrape_fails_the_run(scrape, tmp_path):
    assert scrape(ScrapeError("page 2 missing")) == 1

    assert not (tmp_path / "output").exists()


def test_syncs_the_converted_articles_with_every_source_id(scrape):
    scrape([article(1, html=None), article(2)])

    [(client, documents, source_ids)] = scrape.synced
    assert client == "client for test-key"
    assert [document.article_id for document in documents] == ["2"]
    assert source_ids == {"1", "2"}, "an article that failed to convert still exists"


def test_ends_with_a_summary_line(scrape, caplog):
    caplog.set_level("INFO")
    scrape([article(1), article(2)])

    assert caplog.messages[-1] == (
        "Summary: scraped=2 added=1 updated=2 skipped=3 removed=4 failed=0 "
        "files_embedded=3 chunks_embedded=9 (estimated)"
    )


def test_failed_upload_fails_the_run(scrape):
    scrape.sync_result = SyncResult(added=0, updated=0, skipped=0, removed=0, failed=1, chunks=0)

    assert scrape([article(1)]) == 1


def test_store_error_fails_the_run(scrape, monkeypatch, caplog):
    def broken(*args):
        raise RuntimeError("store is down")

    monkeypatch.setattr(main, "sync", broken)

    assert scrape([article(1)]) == 1
    assert "store is down" in caplog.text


@pytest.mark.parametrize("name", ["httpx", "httpx2"])
def test_request_urls_stay_out_of_the_logs(name):
    main.configure_logging()

    assert not logging.getLogger(name).isEnabledFor(logging.INFO)


@pytest.mark.parametrize("key", [None, "", "  "])
def test_missing_key_stops_before_scraping(scrape, monkeypatch, tmp_path, caplog, key):
    monkeypatch.delenv("API_KEY") if key is None else monkeypatch.setenv("API_KEY", key)

    assert scrape([article(1)]) == 1
    assert "API_KEY" in caplog.text
    assert not (tmp_path / "output").exists()
