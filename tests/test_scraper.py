import httpx
import pytest

from src import scraper
from src.scraper import Article, ScrapeError, fetch_articles


def raw_article(number):
    return {
        "id": number,
        "title": f"Article {number}",
        "html_url": f"https://support.example.com/hc/en-us/articles/{number}-Article-{number}",
        "body": f"<p>Body {number}</p>",
    }


def page(numbers, next_cursor=None):
    return httpx.Response(
        200,
        json={
            "articles": [raw_article(n) for n in numbers],
            "meta": {"has_more": next_cursor is not None, "after_cursor": next_cursor},
        },
    )


def client_replying(*replies):
    """Return a client that serves the replies in order, and the requests it received."""
    queue = list(replies)
    requests = []

    def handler(request):
        requests.append(request)
        reply = queue.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply

    return httpx.Client(transport=httpx.MockTransport(handler)), requests


@pytest.fixture(autouse=True)
def waits(monkeypatch):
    recorded = []
    monkeypatch.setattr(scraper.time, "sleep", recorded.append)
    return recorded


def test_reads_article_fields():
    client, _ = client_replying(page(range(30)))

    assert fetch_articles(client)[7] == Article(
        id=7,
        title="Article 7",
        url="https://support.example.com/hc/en-us/articles/7-Article-7",
        html="<p>Body 7</p>",
    )


def test_a_new_timestamp_alone_does_not_change_the_article():
    before = raw_article(1) | {"updated_at": "2026-12-01T00:00:00Z"}
    after = raw_article(1) | {"updated_at": "2026-12-18T19:33:22Z"}

    assert scraper._parse_article(before) == scraper._parse_article(after)


def test_follows_the_cursor_until_the_last_page():
    client, requests = client_replying(page(range(100), "abc"), page(range(100, 140)))

    articles = fetch_articles(client)

    assert [a.id for a in articles] == list(range(140))
    assert "page[after]" not in requests[0].url.params
    assert requests[1].url.params["page[after]"] == "abc"


def test_article_without_a_body_becomes_empty_html():
    raw = raw_article(1) | {"body": None}
    reply = httpx.Response(
        200,
        json={
            "articles": [raw, *(raw_article(n) for n in range(2, 40))],
            "meta": {"has_more": False},
        },
    )
    client, _ = client_replying(reply)

    assert fetch_articles(client)[0].html == ""


@pytest.mark.parametrize(
    "failure",
    [
        httpx.Response(429),
        httpx.Response(503),
        httpx.ConnectError("down"),
        httpx.ReadTimeout("slow"),
    ],
)
def test_retries_temporary_failures_with_growing_waits(failure, waits):
    client, requests = client_replying(failure, failure, page(range(30)))

    assert len(fetch_articles(client)) == 30
    assert len(requests) == 3
    assert waits[0] < waits[1]


def test_waits_as_long_as_the_server_asks(waits):
    client, _ = client_replying(httpx.Response(429, headers={"Retry-After": "17"}), page(range(30)))

    fetch_articles(client)

    assert waits == [17]


def test_gives_up_after_repeated_failures():
    client, requests = client_replying(*[httpx.Response(503)] * 20)

    with pytest.raises(ScrapeError):
        fetch_articles(client)
    assert len(requests) == scraper.MAX_ATTEMPTS


def test_does_not_retry_a_permanent_error():
    client, requests = client_replying(httpx.Response(404), page(range(30)))

    with pytest.raises(ScrapeError):
        fetch_articles(client)
    assert len(requests) == 1


def test_failure_on_a_later_page_fails_the_whole_scrape():
    client, _ = client_replying(page(range(100), "abc"), httpx.Response(404))

    with pytest.raises(ScrapeError):
        fetch_articles(client)


def test_too_few_articles_is_an_incomplete_scrape():
    client, _ = client_replying(page(range(29)))

    with pytest.raises(ScrapeError, match="29"):
        fetch_articles(client)


@pytest.mark.parametrize(
    ("url", "slug"),
    [
        ("https://x.com/hc/en-us/articles/12-How-to-Use-It", "12-How-to-Use-It"),
        ("https://x.com/hc/en-us/articles/12-%2E%2E%2Fevil.sh", "12--2E-2E-2Fevil-sh"),
    ],
)
def test_slug_is_a_safe_file_name(url, slug):
    assert Article(id=12, title="t", url=url, html="").slug == slug
