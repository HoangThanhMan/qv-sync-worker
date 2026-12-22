# Acceptance criteria

Pass/fail checks for every requirement in [requirements.md](requirements.md).
Tick a box only after running its check.

## Scrape and clean (25 points)

- [x] **F1: Articles pulled.** One run follows pagination and saves every public article
      (399 on 2026-12-21, never fewer than 30).
- [x] **F2: Clean Markdown.**
  - [x] No layout HTML, `&nbsp;` or empty headings remain.
  - [x] No site navigation, footer or ads appear.
  - [x] NOTE/TIP boxes are blockquotes, and multi-column tables are still tables.
  - [x] Embedded videos appear as links.
- [x] **F3: Files.** There is one `<slug>.md` per article, and names are unique and the same on every run.
- [x] **F4: Structure preserved.**
  - [x] Heading levels match the source.
  - [x] Code blocks are fenced and keep their line breaks.
  - [x] Link targets match the source, and in-page anchors resolve unless they were already broken there.

## Assistant and vector store (20 points)

- [ ] **F5: System prompt.** The prompt in the repo matches the PDF text, and the same text is used in the platform UI.
- [x] **F6: API upload.** Starting from an empty store, the script alone uploads every file, and all of them finish indexing with no failures.
- [x] **F7: Embedding log.** The log shows the number of files and chunks, and says whether the chunk count is estimated.
- [x] **F8: Sanity check.** "How do I add a YouTube video?" asked in the platform UI returns an answer that:
  - [x] matches the steps in the source article
  - [x] has at most 5 bullet points
  - [x] has 1 to 3 `Article URL:` lines, and each URL opens the right article
  - [x] is captured in a readable screenshot

## Daily job (15 points)

- [x] **F9: Delta only.**
  - [x] A second run with no source changes uploads 0 files.
  - [x] Changing one article gives `updated=1`, and the store holds only its new version.
  - [x] A new `updated_at` with unchanged content counts as skipped.
- [x] **F10: Counts.** The log shows added, updated and skipped, and on a successful run they add up to the articles scraped.
- [x] **F11: Schedule.**
  - [x] A once-per-day schedule is active on the chosen host.
  - [x] At least one cloud run has succeeded.
  - [x] The log or artefact link works for someone outside the project.
- [x] **N1: Docker.** With `API_KEY` as the only variable, `docker run -e API_KEY=... main.py` runs once and exits 0. A failed scrape or upload exits non-zero.

## Code and README (10 points)

- [ ] **N2: Secrets.** `.env.sample` exists, `.env` is ignored, and no key appears in the git history.
- [x] **N3: Repo name.** "optisigns" is not in the repo name or description.
- [ ] **N4: Commits.** Each commit does one thing and has a clear one-line message.
- [x] **N5: README.** It fits on one page, covers setup, local run, log link, screenshot and chunking strategy, and its steps work from a fresh clone.
- [ ] **N6: Scope.** Anything cut is listed in the submission.

## Bonus tests (+5 points)

- [x] Markdown conversion is tested on callouts, tables, code, anchors, embeds and empty headings.
- [x] Delta logic is tested for added, updated, skipped and removed articles.
- [x] Tests pass without network access or an API key.
