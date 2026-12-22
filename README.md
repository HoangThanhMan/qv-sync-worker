# qv-sync-worker

A daily job that scrapes a public help center, converts every article to clean Markdown, and uploads
only what changed to a Gemini File Search store. An assistant answers from those articles and cites their URLs.
More detail: [requirements](docs/requirements.md), [architecture](docs/architecture.md), [plan](docs/implementation-plan.md).

## Setup

You need Docker and a Gemini API key from [AI Studio](https://aistudio.google.com).

```bash
git clone https://github.com/HoangThanhMan/qv-sync-worker.git
cd qv-sync-worker
cp .env.sample .env    # then put your key after API_KEY=, without quotes
```

## Run locally

```bash
docker build -t main.py .
docker run --rm --env-file .env main.py    # or: docker run --rm -e API_KEY=your-key main.py
```

It runs once and exits 0 only if everything succeeded. The first run creates the store and uploads
about 400 articles, which took about 7 minutes. Later runs upload only the changes.

To run the tests, or to keep the Markdown files in `output/`, use Python 3.13:

```bash
python3.13 -m venv .venv && . .venv/bin/activate
pip install -r requirements-dev.txt
pytest                             # no network or API key needed
API_KEY=your-key python main.py    # writes output/<slug>.md, then syncs the store
```

## Daily job

GitHub Actions runs the Docker image every day at 20:17 UTC: **[logs of every run](https://github.com/HoangThanhMan/qv-sync-worker/actions/workflows/daily.yml)**.
Open a run to see its added, updated and skipped counts. The full log needs a GitHub login.

Changes are found by hashing the final Markdown, because the source's `updated_at` often changes when the content
does not. The hash is stored with each document, so the job needs no database. A new version is indexed
before the old one is deleted, and articles are removed only after a complete scrape.

## Chunking strategy

- **300 words per chunk, 50 overlapping.** This keeps a few steps of a guide together, and the overlap
  keeps context where a chunk ends. Gemini counts words, with a maximum of 512.
- **The `Article URL:` line repeats about every 150 words** in the uploaded text. In a local simulation, 97% of
  chunks then contained their URL to cite, against 26% with one line at the top.
- **The logged chunk count is an estimate** from the same settings, because the API does not document a real one.

## Sanity check

"How do I add a YouTube video?" is asked in a small app made in AI Studio's Build mode, using
[the system prompt](prompts/system_prompt.txt). The AI Studio Playground has no File Search tool.

<a href="docs/screenshot.png"><img src="docs/screenshot.png" width="275" alt="The assistant answers with five bullet points and an Article URL line"></a>
