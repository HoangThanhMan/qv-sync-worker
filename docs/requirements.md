# Requirements

What the take-home test asks for, how it is graded, and what is unclear or risky.
Each ID is turned into a pass/fail check in [acceptance-criteria.md](acceptance-criteria.md).

Source data and vendor docs were checked on 2026-12-21.

## Goal

Build a small clone of OptiBot, a customer-support assistant. A daily job scrapes the
help center, converts articles to Markdown, and uploads only what changed to a vector
store. The assistant answers from those articles and cites their URLs.

## Functional requirements

| ID | Requirement |
|---|---|
| F1 | Pull at least 30 articles from support.optisigns.com |
| F2 | Convert each article to clean Markdown, without nav or ads |
| F3 | Save each article as `<slug>.md` |
| F4 | Preserve relative links, code blocks and headings |
| F5 | Set up the assistant with the given system prompt, verbatim |
| F6 | Upload the Markdown to the vector store by API, from a Python script (**mandatory**, no UI upload) |
| F7 | Log how many files and chunks were embedded |
| F8 | Ask "How do I add a YouTube video?" in the platform UI and screenshot a correct, cited answer |
| F9 | On each run, re-scrape, detect new and updated articles, and upload only the delta |
| F10 | Log the added, updated and skipped counts |
| F11 | Run once per day on a cloud or public hosting platform, with a link to the logs or last run artefact |

## Non-functional requirements

| ID | Requirement |
|---|---|
| N1 | `docker run -e API_KEY=... main.py` runs once and exits 0 |
| N2 | No hard-coded keys; provide `.env.sample` |
| N3 | The GitHub repo has a cryptic name that does not contain "optisigns" |
| N4 | Clear commits |
| N5 | README of at most one page: setup, local run, log link, screenshot, chunking strategy |
| N6 | About 8 focused hours; state anything that was cut |

## Deliverables

- GitHub repo
- `Dockerfile`, with the job wrapped in `main.py`
- README (at most one page)
- Screenshot of a correct answer with cited URLs
- Link to the daily job logs or last run artefact

## Grading

| Area | Points | Requirements |
|---|---|---|
| Scrape and clean quality | 25 | F1–F4 |
| API-based vector-store upload works | 20 | F5–F8 |
| Daily job deployment and logs | 15 | F9–F11, N1 |
| Code clarity and README | 10 | N2–N5 |
| Bonus tests | +5 | – |

The four main areas add up to 70, which is also the pass bar. Read literally, the bonus
tests are the only cushion, so this project treats them as required.

## What the source data looks like

All 399 public articles are available through the Zendesk Help Center API, in 4 requests
and without a login.

| Finding | Consequence |
|---|---|
| The main YouTube article is number 358 of 399 in API order | Taking only the first 30 would fail F8, so scrape everything |
| 79 articles have a new `updated_at` since 2026-12-14, but only 4 have a new `edited_at` | Detect changes with a content hash, not timestamps |
| 512 tables in 210 articles; 464 have a single column, and the samples checked were NOTE/TIP boxes | Turn single-column tables into blockquotes and keep the 48 real tables |
| 43 iframes in 25 articles | Turn embeds into links so the content is not lost |
| 112 code blocks in 40 articles | Keep them fenced, with line breaks intact |
| No root-relative links; 1,389 in-page anchors, 1,365 of which point to `name` attributes | "Relative links" means anchors here; plain Markdown conversion would break them |
| 12 anchors are already broken at the source | Leave them alone and do not count them as defects |

## Risks

| Risk | Mitigation |
|---|---|
| The first run uploads 399 files, and Embedding 2 is limited to 100 RPM, 30K TPM and 1K RPD | Limit parallel uploads, retry on 429, and let the next run continue where the last one stopped |
| `gemini-helium` allows only 20 requests per day | Save them for the F8 check and screenshot |
| The AI Studio Playground has no File Search tool, but F8 needs a screenshot from the platform UI | Use a small app in AI Studio's Build mode, and explain this in the README |
| Later chunks of a long article do not contain its URL, so citations go missing | Test early; repeat the URL per section in the uploaded text if needed |
| The Gemini API does not document a chunk count | Calculate it locally with the same chunk settings and label it as an estimate |
| Containers keep no state between runs | Store the article ID and content hash with each vector-store file |
| A failed update leaves an article missing | Upload the new version before deleting the old one |
| Many hosts keep job logs behind a login | Choose the host with this in mind and publish a run summary |

## Dependencies

- AI platform account and API key, possibly with billing enabled
- Trial account, to try the real OptiBot
- GitHub repo, with the API key stored as a secret on the chosen host
- Manual step: the UI screenshot

## Unclear requirements

| Question | Working assumption |
|---|---|
| Is `main.py` in the `docker run` command an image name or an argument? | Support both: tag the image `main.py` and also accept it as an argument |
| What is a "relative link" when the source has none? | In-page anchors, which must keep working |
| What happens to articles deleted at the source? | Remove them from the store, but only after a complete scrape |
| Does "≥ 30" mean a sample is enough? | Scrape all 399, for the reason given above |
