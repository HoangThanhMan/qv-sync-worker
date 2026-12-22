from collections import Counter
from threading import Event
from types import SimpleNamespace

import pytest
from google.genai import errors, types

from src import store
from src.store import StoredDocument, build_document, count_chunks, plan_sync, sync

URL = "https://x.com/articles/1-Guide"


def document(number, text="Hello"):
    return build_document(str(number), f"{number}-Guide", URL, f"# Guide {number}\n\n{text}\n")


def stored(doc, name="old", is_ready=True, content_hash=None):
    return StoredDocument(name, doc.article_id, content_hash or doc.content_hash, is_ready)


# Building the uploaded text


def paragraphs(count, words=50):
    return "\n\n".join(f"p{i} " + "word " * (words - 1) for i in range(count))


def test_long_text_repeats_the_url_so_that_most_chunks_can_cite_it():
    text = document(1, paragraphs(40)).text

    words = text.split(" ")
    chunks = [" ".join(words[i : i + store.CHUNK_WORDS]) for i in range(0, len(words), 250)]
    assert all(f"Article URL: {URL}" in chunk for chunk in chunks[:-1])


def test_short_text_is_uploaded_unchanged():
    assert document(1, "Short.").text == "# Guide 1\n\nShort.\n"


def test_url_is_never_inserted_inside_a_code_block():
    code = "```\n" + paragraphs(10) + "\n```"

    assert code in document(1, f"{paragraphs(2)}\n\n{code}\n\nEnd").text


def test_hash_changes_with_the_text_and_with_the_chunk_settings(monkeypatch):
    original = document(1).content_hash
    assert document(1).content_hash == original
    assert document(1, "Changed").content_hash != original

    monkeypatch.setattr(store, "CHUNK_WORDS", 200)
    assert document(1).content_hash != original


@pytest.mark.parametrize(("words", "chunks"), [(1, 1), (300, 1), (301, 2), (550, 2), (551, 3)])
def test_chunk_estimate_follows_size_and_overlap(words, chunks):
    assert count_chunks("word " * words) == chunks


# Planning


def test_unknown_article_is_added():
    doc = document(1)

    assert plan_sync([doc], [], {"1"}).add == [doc]


def test_changed_article_is_updated_and_its_old_version_is_kept_for_now():
    doc = document(1)
    plan = plan_sync([doc], [stored(doc, content_hash="other")], {"1"})

    assert plan.update == [doc]
    assert plan.outdated == []


def test_unchanged_article_is_skipped():
    doc = document(1)
    plan = plan_sync([doc], [stored(doc)], {"1"})

    assert plan.skip == [doc]
    assert (plan.add, plan.update, plan.outdated, plan.removed) == ([], [], [], [])


def test_article_that_never_finished_indexing_is_added_again():
    doc = document(1)

    assert plan_sync([doc], [stored(doc, is_ready=False)], {"1"}).add == [doc]


def test_extra_versions_of_a_good_article_are_outdated():
    doc = document(1)
    old = stored(doc, "old", content_hash="other")
    good, copy = stored(doc, "good"), stored(doc, "copy")
    broken = stored(doc, "broken", is_ready=False)

    plan = plan_sync([doc], [old, broken, good, copy], {"1"})

    assert plan.skip == [doc]
    assert plan.outdated == [old, broken, copy]


def test_article_gone_from_the_source_is_removed():
    gone = stored(document(2))

    assert plan_sync([document(1)], [gone], {"1"}).removed == [gone]


def test_article_that_failed_to_convert_is_not_removed():
    entry = stored(document(2))

    assert plan_sync([document(1)], [entry], {"1", "2"}).removed == []


# Syncing against a fake Gemini client


class FakeGemini:
    """In-memory stand-in for the parts of the Gemini client that the store uses."""

    def __init__(self):
        self.file_search_stores = self
        self.documents = SimpleNamespace(list=self.list_documents, delete=self.delete)
        self.operations = SimpleNamespace(get=self.finish)
        self.stores = []
        self.entries = {}
        self.events = []
        self.versions = Counter()
        self.upload_errors = {}
        self.index_errors = set()
        self.delete_errors = set()

    def list(self, config=None):
        return list(self.stores)

    def create(self, config):
        created = types.FileSearchStore(name="fileSearchStores/s1", **config)
        self.stores.append(created)
        return created

    def list_documents(self, parent, config):
        assert parent == "fileSearchStores/s1"
        return list(self.entries.values())

    def upload_to_file_search_store(self, file_search_store_name, file, config):
        config = types.UploadToFileSearchStoreConfig(**config)
        article_id = next(m.string_value for m in config.custom_metadata if m.key == "article_id")
        self.events.append(f"upload {article_id}")
        if article_id in self.upload_errors:
            Event().wait(0.01)  # a real request takes time, which lets the caller react
            raise self.upload_errors[article_id]
        self.versions[article_id] += 1
        name = f"doc-{article_id}-v{self.versions[article_id]}"
        failed = article_id in self.index_errors
        self.entries[name] = types.Document(
            name=name,
            state="STATE_FAILED" if failed else "STATE_ACTIVE",
            custom_metadata=config.custom_metadata,
        )
        return types.UploadToFileSearchStoreOperation(name=name, done=False)

    def finish(self, operation):
        failed = self.entries[operation.name].state == types.DocumentState.STATE_FAILED
        error = {"message": "indexing failed"} if failed else None
        return types.UploadToFileSearchStoreOperation(name=operation.name, done=True, error=error)

    def delete(self, name, config):
        assert config == {"force": True}
        if name in self.delete_errors:
            raise errors.ServerError(500, {"error": {"message": "no"}})
        self.events.append(f"delete {name}")
        del self.entries[name]


@pytest.fixture
def gemini(monkeypatch):
    monkeypatch.setattr(store.time, "sleep", lambda seconds: None)
    return FakeGemini()


def run(gemini, *documents, source_ids=None):
    return sync(gemini, list(documents), source_ids or {d.article_id for d in documents})


def counts(result):
    return result.added, result.updated, result.skipped, result.removed, result.failed


def test_first_run_creates_the_store_and_adds_everything(gemini):
    result = run(gemini, document(1), document(2, "word " * 400))

    assert counts(result) == (2, 0, 0, 0, 0)
    assert result.chunks == 1 + 2
    assert [s.display_name for s in gemini.stores] == [store.STORE_NAME]


def test_second_run_uploads_nothing_and_reuses_the_store(gemini):
    run(gemini, document(1), document(2))
    gemini.events.clear()

    result = run(gemini, document(1), document(2))

    assert counts(result) == (0, 0, 2, 0, 0)
    assert result.chunks == 0
    assert gemini.events == []
    assert len(gemini.stores) == 1


def test_other_stores_are_ignored(gemini):
    gemini.stores.append(types.FileSearchStore(name="fileSearchStores/x", display_name="other"))

    run(gemini, document(1))

    assert len(gemini.stores) == 2


def test_update_uploads_the_new_version_before_deleting_the_old(gemini):
    run(gemini, document(1), document(2))
    gemini.events.clear()

    result = run(gemini, document(1, "Changed"), document(2))

    assert counts(result) == (0, 1, 1, 0, 0)
    assert gemini.events == ["upload 1", "delete doc-1-v1"]
    assert len(gemini.entries) == 2


def test_deleted_article_is_removed_from_the_store(gemini):
    run(gemini, document(1), document(2))

    assert counts(run(gemini, document(1))) == (0, 0, 1, 1, 0)
    assert len(gemini.entries) == 1


def test_one_failed_upload_does_not_stop_the_others(gemini, caplog):
    gemini.upload_errors["1"] = errors.ClientError(400, {"error": {"message": "bad file"}})

    assert counts(run(gemini, document(1), document(2))) == (1, 0, 0, 0, 1)
    assert "article 1" in caplog.text


def test_failed_indexing_counts_as_failed_and_keeps_the_old_version(gemini):
    run(gemini, document(1))
    gemini.index_errors.add("1")

    assert counts(run(gemini, document(1, "Changed"))) == (0, 0, 0, 0, 1)
    assert "doc-1-v1" in gemini.entries


def test_next_run_repairs_a_failed_article(gemini):
    gemini.index_errors.add("1")
    run(gemini, document(1))
    gemini.index_errors.clear()

    assert counts(run(gemini, document(1))) == (1, 0, 0, 0, 0)
    assert len(gemini.entries) == 1


def test_used_up_quota_stops_the_remaining_uploads(gemini):
    quota = errors.ClientError(429, {"error": {"message": "quota"}})
    documents = [document(n) for n in range(100)]
    gemini.upload_errors = {d.article_id: quota for d in documents}

    result = run(gemini, *documents)

    assert result.failed == 100
    assert len(gemini.events) < 50


def test_failed_deletion_is_reported_and_retried_next_time(gemini, caplog):
    run(gemini, document(1), document(2))
    gemini.delete_errors.add("doc-2-v1")

    assert counts(run(gemini, document(1))) == (0, 0, 1, 0, 1)
    assert "doc-2-v1" in caplog.text

    gemini.delete_errors.clear()
    assert counts(run(gemini, document(1))) == (0, 0, 1, 1, 0)


def test_indexing_that_never_finishes_times_out(gemini, monkeypatch):
    clock = iter(range(0, 10**6, 60))
    monkeypatch.setattr(store.time, "monotonic", lambda: next(clock))
    pending = types.UploadToFileSearchStoreOperation(name="x", done=False)
    gemini.operations.get = lambda operation: pending
    gemini.index_errors.add("1")

    assert counts(run(gemini, document(1))) == (0, 0, 0, 0, 1)
