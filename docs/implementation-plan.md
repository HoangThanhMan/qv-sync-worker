# Implementation plan

How to meet the [requirements](requirements.md) within the 8-hour limit.
**Status: approved.**

## Decisions

### AI platform: Gemini

| Option | For | Against |
|---|---|---|
| **Gemini** | File Search and embeddings are free on the free tier; custom metadata can hold the article ID, hash and URL | The AI Studio Playground has no File Search, so the sanity check needs a small Build app |
| OpenAI | Upload, attributes and search worked in a test with 3 articles | Needs paid credits: model calls failed with "no credits remaining" |

Changed from OpenAI to Gemini on 2026-12-21. Step 1 passed the same day; see the results in [architecture.md](architecture.md#9-step-1-results).

### Hosting: GitHub Actions

| Option | For | Against |
|---|---|---|
| **GitHub Actions**, running the Docker image | Logs sit next to the code; no extra account | Not one of the test's named examples; schedules in public repos stop after 60 days without activity; viewing logs may need a GitHub login |
| Railway or DigitalOcean | Named in the test, so the safest literal reading | Extra account and setup, plus extra work to make logs public |

## Design

```text
Zendesk API -> HTML to Markdown -> <slug>.md -> hash -> compare with store -> upload delta -> log counts
```

- **State:** the vector store is the only record of what was uploaded. Each file carries
  its article ID and content hash, so the container needs no database or volume.
- **Change detection:** hash the final Markdown. Timestamp-only changes are skipped, and
  improvements to the converter are picked up automatically.
- **Updates:** upload the new version, wait for indexing, then delete the old one.
- **Removals:** delete articles that are gone from the source, only after a complete scrape.
- **Citations:** the uploaded text repeats an `Article URL:` line about every 150 words; the saved `.md` has it once.
- **Chunking:** 300 words with 50 overlap, and explain the choice in the README. See [architecture.md](architecture.md).

### Layout

```text
main.py            entry point: scrape, compare, upload, log
src/scraper.py     fetch articles from the Zendesk API
src/converter.py   HTML to Markdown
src/store.py       vector-store upload and delta logic
prompts/           system prompt, verbatim
tests/             converter and delta tests
Dockerfile
.env.sample
```

## Steps

Each step must pass its gate before the next one starts.

| Step | Work | Gate |
|---|---|---|
| 1. Prove the risky part | Upload 3 articles by API, including the main YouTube one, and ask the test question in the platform UI | The answer is correct and cites URLs |
| 2. Scrape and convert | Scraper, Markdown converter and their tests | F1–F4 |
| 3. Upload the delta | Uploader, change detection, logging and tests | F6, F7, F9, F10 |
| 4. Package | Dockerfile and `.env.sample` | N1, N2 |
| 5. Deploy | Daily schedule, then two manual cloud runs | F11; the second run uploads 0 files |
| 6. Finish | Screenshot, README, secret check and a fresh-clone test | F5, F8, N3–N6 |

Scrape quality is worth the most points, so any spare time goes to step 2: read a sample of
converted articles next to the originals.

## Time

| Part | Estimate |
|---|---|
| Implementation, builds, uploads and cloud runs | 30–60 minutes |
| Accounts, screenshot and code review | 2–3 hours |
| **Limit** | **8 hours** |

The rest is slack for problems with the platform UI, citations or hosting.

## If time runs short

Cut in this order, and say so in the submission:

1. Removing deleted articles
2. Repairing in-page anchors (this costs some of F4)
3. Sample Markdown files in the repo

Never cut the API upload, the delta logic, the Docker run, the daily schedule or the screenshot.

## Out of scope

Chat UI, separate database, web framework, multiple languages, and image understanding.
