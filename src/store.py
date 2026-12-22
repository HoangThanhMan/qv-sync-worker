"""Keep a Gemini File Search store in step with the help center, uploading only changes."""

import hashlib
import io
import logging
import math
import time
from collections import defaultdict
from collections.abc import Iterable
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass

from google import genai
from google.genai import errors, types

logger = logging.getLogger(__name__)

STORE_NAME = "qv-help-center"
EMBEDDING_MODEL = "models/gemini-embedding-2"

# Gemini measures chunks in words split by whitespace, with a maximum of 512.
CHUNK_WORDS = 300
CHUNK_OVERLAP_WORDS = 50
WORDS_BETWEEN_CITATIONS = CHUNK_WORDS // 2

PARALLEL_UPLOADS = 8
REQUEST_TIMEOUT_MS = 60_000
INDEXING_TIMEOUT_SECONDS = 300
POLL_SECONDS = 2
LIST_PAGE_SIZE = 20  # the API maximum
RETRY = types.HttpRetryOptions(attempts=6, initial_delay=2, max_delay=60)


@dataclass(frozen=True)
class Document:
    """An article as it is uploaded."""

    article_id: str
    slug: str
    url: str
    text: str
    content_hash: str


@dataclass(frozen=True)
class StoredDocument:
    """One version of an article that is already in the store."""

    name: str
    article_id: str
    content_hash: str
    is_ready: bool


@dataclass(frozen=True)
class SyncPlan:
    add: list[Document]
    update: list[Document]
    skip: list[Document]
    outdated: list[StoredDocument]  # extra versions of skipped articles
    removed: list[StoredDocument]  # articles that no longer exist at the source


@dataclass(frozen=True)
class SyncResult:
    added: int
    updated: int
    skipped: int
    removed: int
    failed: int
    chunks: int  # estimated, because the API does not report it


def create_client(api_key: str) -> genai.Client:
    options = types.HttpOptions(timeout=REQUEST_TIMEOUT_MS, retry_options=RETRY)
    return genai.Client(api_key=api_key, http_options=options)


def build_document(article_id: str, slug: str, url: str, markdown: str) -> Document:
    text = _repeat_citation(markdown, url)
    # Chunk settings are part of the hash so that changing them re-uploads every article.
    fingerprint = f"{CHUNK_WORDS}/{CHUNK_OVERLAP_WORDS}\n{text}"
    content_hash = hashlib.sha256(fingerprint.encode()).hexdigest()
    return Document(article_id, slug, url, text, content_hash)


def _repeat_citation(markdown: str, url: str) -> str:
    """Repeat the URL between paragraphs, so that chunks from deep in an article can cite it."""
    blocks: list[str] = []
    words = 0
    in_code = False
    for block in markdown.split("\n\n"):
        if words >= WORDS_BETWEEN_CITATIONS and not in_code:
            blocks.append(f"Article URL: {url}")
            words = 0
        blocks.append(block)
        words += len(block.split())
        if block.count("```") % 2:
            in_code = not in_code
    return "\n\n".join(blocks)


def count_chunks(text: str) -> int:
    """Estimate how many chunks Gemini creates for a text."""
    extra_words = max(0, len(text.split()) - CHUNK_WORDS)
    return 1 + math.ceil(extra_words / (CHUNK_WORDS - CHUNK_OVERLAP_WORDS))


def plan_sync(
    documents: Iterable[Document], stored: Iterable[StoredDocument], source_ids: set[str]
) -> SyncPlan:
    """Compare the articles with the store. Makes no network calls."""
    versions: dict[str, list[StoredDocument]] = defaultdict(list)
    for entry in stored:
        versions[entry.article_id].append(entry)

    plan = SyncPlan(add=[], update=[], skip=[], outdated=[], removed=[])
    for document in documents:
        existing = versions[document.article_id]
        ready = [entry for entry in existing if entry.is_ready]
        current = next((e for e in ready if e.content_hash == document.content_hash), None)
        if current:
            plan.skip.append(document)
            plan.outdated.extend(entry for entry in existing if entry is not current)
        elif ready:
            plan.update.append(document)
        else:
            plan.add.append(document)

    for article_id, entries in versions.items():
        if article_id not in source_ids:
            plan.removed.extend(entries)
    return plan


def sync(client: genai.Client, documents: list[Document], source_ids: set[str]) -> SyncResult:
    """Upload new and changed articles, then delete what they replace.

    source_ids holds every article at the source, including any that failed to convert, so that
    a conversion problem never looks like a deleted article.
    """
    store_name = _find_or_create_store(client)
    before = plan_sync(documents, _list_documents(client, store_name), source_ids)
    pending = before.add + before.update
    logger.info("Uploading %d articles, %d unchanged", len(pending), len(before.skip))

    after = before
    if pending:
        _upload_all(client, store_name, pending)
        # Trust the store, not the upload calls: only what it reports as ready counts as done.
        after = plan_sync(documents, _list_documents(client, store_name), source_ids)

    ready_ids = {document.article_id for document in after.skip}
    added = [d for d in before.add if d.article_id in ready_ids]
    updated = [d for d in before.update if d.article_id in ready_ids]

    failed_outdated = _delete_all(client, after.outdated)
    failed_removed = _delete_all(client, after.removed)
    removed_ids = {e.article_id for e in after.removed} - {e.article_id for e in failed_removed}

    return SyncResult(
        added=len(added),
        updated=len(updated),
        skipped=len(before.skip),
        removed=len(removed_ids),
        failed=len(pending)
        - len(added)
        - len(updated)
        + len(failed_outdated)
        + len(failed_removed),
        chunks=sum(count_chunks(document.text) for document in added + updated),
    )


def _find_or_create_store(client: genai.Client) -> str:
    for store in client.file_search_stores.list():
        if store.display_name == STORE_NAME:
            logger.info("Using store %s", store.name)
            return store.name
    store = client.file_search_stores.create(
        config={"display_name": STORE_NAME, "embedding_model": EMBEDDING_MODEL}
    )
    logger.info("Created store %s", store.name)
    return store.name


def _list_documents(client: genai.Client, store_name: str) -> list[StoredDocument]:
    entries = client.file_search_stores.documents.list(
        parent=store_name, config={"page_size": LIST_PAGE_SIZE}
    )
    return [_parse_stored(entry) for entry in entries]


def _parse_stored(entry: types.Document) -> StoredDocument:
    metadata = {item.key: item.string_value or "" for item in entry.custom_metadata or []}
    return StoredDocument(
        name=entry.name,
        article_id=metadata.get("article_id", ""),
        content_hash=metadata.get("content_hash", ""),
        is_ready=entry.state == types.DocumentState.STATE_ACTIVE,
    )


def _upload_all(client: genai.Client, store_name: str, documents: list[Document]) -> None:
    with ThreadPoolExecutor(max_workers=PARALLEL_UPLOADS) as pool:
        uploads = {pool.submit(_upload, client, store_name, d): d for d in documents}
        for done, upload in enumerate(as_completed(uploads), start=1):
            error = upload.exception()
            if error:
                logger.error("Could not upload article %s: %s", uploads[upload].article_id, error)
                if isinstance(error, errors.APIError) and error.code == 429:
                    logger.error("Quota is used up; the next run continues from here")
                    pool.shutdown(wait=False, cancel_futures=True)
                    break  # as_completed would wait forever for the cancelled uploads
            elif done % 50 == 0:
                logger.info("Uploaded %d/%d", done, len(documents))


def _upload(client: genai.Client, store_name: str, document: Document) -> None:
    metadata = {
        "article_id": document.article_id,
        "content_hash": document.content_hash,
        "url": document.url,
    }
    operation = client.file_search_stores.upload_to_file_search_store(
        file_search_store_name=store_name,
        file=io.BytesIO(document.text.encode()),
        config={
            "display_name": document.slug,
            "mime_type": "text/markdown",
            "custom_metadata": [{"key": k, "string_value": v} for k, v in metadata.items()],
            "chunking_config": {
                "white_space_config": {
                    "max_tokens_per_chunk": CHUNK_WORDS,
                    "max_overlap_tokens": CHUNK_OVERLAP_WORDS,
                }
            },
        },
    )
    deadline = time.monotonic() + INDEXING_TIMEOUT_SECONDS
    while not operation.done:
        if time.monotonic() > deadline:
            raise TimeoutError(f"indexing took longer than {INDEXING_TIMEOUT_SECONDS} seconds")
        time.sleep(POLL_SECONDS)
        operation = client.operations.get(operation)
    if operation.error:
        raise RuntimeError(f"indexing failed: {operation.error}")


def _delete_all(client: genai.Client, entries: list[StoredDocument]) -> list[StoredDocument]:
    """Delete the entries and return those that could not be deleted."""
    failed = []
    for entry in entries:
        try:
            # Without force, the API refuses to delete a document that still has chunks.
            client.file_search_stores.documents.delete(name=entry.name, config={"force": True})
        except Exception as error:
            logger.error("Could not delete %s: %s", entry.name, error)
            failed.append(entry)
    return failed
