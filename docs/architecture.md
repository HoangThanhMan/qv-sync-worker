# Architecture

How the sync job is built and why. It covers the requirements in
[requirements.md](requirements.md) and follows the steps in
[implementation-plan.md](implementation-plan.md).

**Status: approved.** Vendor behavior was checked against the official docs on 2026-12-21.

## 1. System architecture

One Python script that runs once and exits. There is no server, database or queue.

```text
GitHub Actions (daily cron) -> docker run -e API_KEY
                                     |
Zendesk API ---> scraper ---> converter ---> store <---> Gemini File Search store
                                  |            |         (content + sync state)
                             <slug>.md    summary log
```

The File Search store is this project's vector store. It holds both the documents and the only record of what has been uploaded,
so the container needs nothing except `API_KEY`.

## 2. Component responsibilities

| Component | Does | Does not |
|---|---|---|
| `main.py` | Reads config, runs the steps in order, logs the summary, sets the exit code | Contain business logic |
| `src/scraper.py` | Fetches every article, with pagination and retries | Touch HTML |
| `src/converter.py` | Turns HTML into Markdown with pure functions | Use the network or write files |
| `src/store.py` | Finds or creates the store, works out the delta, uploads and deletes | Know about Zendesk |
| `daily.yml` | Holds the schedule and secret, keeps logs and artefacts | Contain sync logic |

## 3. Data flow

1. **Scrape** every page. If a page fails or fewer than 30 articles come back, stop without touching the store.
2. **Convert** each article, write `<slug>.md`, and compute its hash.
3. **Read state** by listing the store's files, which carry `article_id`, `content_hash` and `url` as custom metadata.
4. **Compare** the two sides:

   | Situation | Action |
   |---|---|
   | Article is not in the store | Add |
   | Hash differs | Update |
   | Hash matches and indexing completed | Skip |
   | In the store, but gone from the source | Remove |
   | Duplicate, failed or unfinished entry | Delete the extra entry; upload again if no good copy remains |

5. **Upload** new and changed files, a few at a time, and wait for each to finish indexing.
6. **Read the state again** and delete old versions only where the store reports the new one as ready.
7. **Log** one summary line and exit.

If a run dies halfway, the next one repairs the store through the last row of the table.

## 4. Folder structure

```text
main.py
src/
  scraper.py
  converter.py
  store.py
prompts/
  system_prompt.txt       verbatim from the test
tests/
  fixtures/               HTML from real articles
  test_scraper.py
  test_converter.py
  test_store.py
.github/workflows/
  daily.yml
docs/
Dockerfile
requirements.txt
.env.sample
.gitignore
README.md
```

## 5. Data models

Small frozen dataclasses. Pydantic or an ORM would add nothing here.

| Model | Fields | Created by |
|---|---|---|
| `Article` | `id`, `title`, `url`, `html` | Scraper |
| `Document` | `article_id`, `slug`, `url`, `text`, `content_hash` | Store, from the converted Markdown |
| `StoredDocument` | `name`, `article_id`, `content_hash`, `is_ready` | Store listing |
| `SyncPlan` | `add`, `update`, `skip`, `outdated`, `removed` | Delta function |

- The delta function takes `Document` and `StoredDocument` lists and returns a `SyncPlan`.
  It makes no network calls, so the most important logic is easy to test.
- `content_hash` is the SHA-256 of the uploaded text plus the chunk settings. A change to
  the article, the converter or the chunk settings therefore triggers a new upload.

## 6. Error handling

| Failure | Response | Exit code |
|---|---|---|
| `API_KEY` is missing | Log a clear message and stop | Non-zero |
| 429, 5xx or connection error | Retry a limited number of times with backoff | Depends on the final result |
| Incomplete scrape | Stop and leave the store unchanged | Non-zero |
| One article fails to convert or index | Log its ID, continue, keep its old version | Non-zero |
| 429 after all retries | Stop uploading; the next run continues with the remaining articles | Non-zero |
| Deleting an old version fails | Log it; the next run cleans up | Non-zero |
| Everything succeeds | Log the summary | 0 |

- An article that fails to convert still exists at the source, so it must not count as removed.
- Deleting a document needs `force=True`. Without it, the API refuses while the document still has chunks.

## 7. Testing strategy

| Area | What is tested | Network |
|---|---|---|
| Converter | Callouts, tables, code, anchors, embeds, empty headings | None |
| Delta | Every row of the comparison table, plus a timestamp-only change | None |
| Scraper | Pagination, retries, incomplete scrape | Mocked |
| Upload | New version goes up before the old one is deleted; one bad file does not block the rest | Fake client |
| Manual | Two Docker runs, where the second uploads 0 files; the YouTube question in AI Studio | Real |

No automated test calls the real Gemini API. That would be slow, use up quota and need a key.

## 8. Trade-offs

| Decision | Gain | Cost |
|---|---|---|
| **State in the vector store**, not SQLite or a file | No volume to manage, and state cannot drift from the content | Each run lists every document (about 20 requests) |
| **Content hash**, not `updated_at` | No needless uploads: since 2026-12-14, 79 articles have a new `updated_at` but only 4 a new `edited_at` | All 399 articles are fetched and converted daily, though fetching takes only 4 requests |
| **A few parallel uploads**, not one at a time | The first run of 399 files finishes sooner | Must stay within the rate limits and retry on 429 |
| **Explicit chunks (300 words, 50 overlap)**, not the defaults | The chunk count can be calculated locally, and no tokenizer is needed | The count is an estimate; the API does not document a real one |
| **Find the store by name**, not by a second variable | Only `API_KEY` is needed | The name must be unique, and runs must not overlap |
| **Threads for uploads**, not async | Easier to read and debug | Less throughput, which only matters on the first run |
| **GitHub Actions**, not Railway or DigitalOcean | Logs next to the code, no extra account | Runs can be late or dropped, and the schedule stops after 60 days without repo activity |

### Chunking and citations

Gemini counts chunk size in words split by whitespace, with a maximum of 512.

A long article's URL normally appears only in its first chunk, so the assistant may have
nothing to cite. A local simulation on all 399 articles, with 300-word chunks and 50 overlap:

| `Article URL:` line | Chunks that contain it |
|---|---|
| Once, at the top | 26% |
| About every 150 words, between paragraphs | 97% |

The extra lines go only into the uploaded text, never inside a code block. The saved `.md`
stays clean.

## 9. Step 1 results

Tested on 2026-12-21 with 3 articles in a temporary store.

| Question | Result |
|---|---|
| Can articles be uploaded by API with an ID, hash and URL? | Yes. All 3 were indexed, and the metadata could be read back |
| Can AI Studio use the store? | Not in the Playground, whose Tools list has no File Search. A small app made in AI Studio's Build mode can query it |
| Is the test question answered correctly, with citations? | Yes. The answer matched the source article, with 5 bullets and 2 `Article URL:` lines |
| Which model follows the prompt best? | `gemini-helium` wrote `Article URL:` lines in 2 of 2 API runs; `gemini-3.5-flash-lite` in 1 of 7, otherwise using inline links |
| Can 399 articles be uploaded in one run? | Yes. All 399 were indexed: 24 in a run that was stopped on purpose, 375 in the next |

Limits shown in the project's AI Studio dashboard on 2026-12-21:

| Model | RPM | TPM | RPD |
|---|---|---|---|
| Gemini Embedding 2 | 100 | 30K | 1K |
| Gemini Helium | 5 | 250K | 20 |

Indexing does not seem to count against the Embedding 2 quota. The first full upload embedded
about 1,350 chunks in one 7-minute run, above the 1K daily limit, without a single 429.

The Build app is only for the sanity check and the screenshot. It is not part of this repo,
and the README must say why the Playground was not used.

The Gemini SDK retried silently and hung for nearly 2 minutes while a model was overloaded.
Set timeouts and retry limits explicitly, and log each retry.

## References

- [Gemini File Search guide](https://ai.google.dev/gemini-api/docs/file-search)
- [File Search stores API](https://ai.google.dev/api/file-search/file-search-stores)
- [File Search documents API](https://ai.google.dev/api/file-search/documents)
- [Gemini rate limits](https://ai.google.dev/gemini-api/docs/rate-limits)
- [Zendesk articles API](https://developer.zendesk.com/api-reference/help_center/help-center-api/articles/)
- [GitHub Actions `schedule` event](https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows#schedule)
