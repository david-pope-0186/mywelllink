"""Repository layer: Excel store CRUD, queries, persistence, locking, the background
writer, concurrency, invalid-row preservation and schema migration."""

from __future__ import annotations

import json
import os
import threading
import time
from datetime import datetime, timedelta, timezone

import pytest
from openpyxl import load_workbook
from pydantic import ValidationError

from app.repositories import DuplicateKey, NotFound, ReadOnlyStore
from app.schema import ACTIVITY_MODELS, CONTENT_MODELS
from app.schema.activity import ActivityEvent, User
from app.schema.content import Resource, ResourceTopic, Source, Topic
from app.storage import (
    ExcelStore, SchemaMismatch, StoreLocked, UnsavedChanges, WorkbookOpenInExcel, open_stores,
)
from app.storage.excel_io import lock_file_for
from scripts import build_workbooks, migrate_workbooks


@pytest.fixture
def data_dir(tmp_path):
    assert build_workbooks.main(["--out-dir", str(tmp_path), "--docs", str(tmp_path / "dd.md")]) == 0
    return tmp_path


@pytest.fixture
def content(data_dir):
    store = ExcelStore(data_dir / "content.xlsx", CONTENT_MODELS, autoflush_seconds=None)
    yield store
    store.close()


def reopen(path, models=CONTENT_MODELS, **kw):
    return ExcelStore(path, models, autoflush_seconds=None, **kw)


# ---- CRUD -------------------------------------------------------------------------

def test_add_generates_ids_and_timestamps(content):
    repo = content.repo(Resource)
    a = repo.add({"title": "Final rule A", "impact": "High"})
    b = repo.add(Resource(resource_id="", title="Article B"))
    assert (a.resource_id, b.resource_id) == ("RES-000001", "RES-000002")
    assert a.created_at and a.updated_at and a.created_at.tzinfo is not None
    assert content.repo(Source).add({"name": "Federal Register"}).source_id == "SRC-0001"


def test_ids_continue_after_reopen(data_dir, content):
    content.repo(Resource).add({"title": "one"})
    content.repo(Resource).add({"resource_id": "RES-000041", "title": "imported"})
    content.close()
    with reopen(data_dir / "content.xlsx") as again:
        assert again.repo(Resource).add({"title": "next"}).resource_id == "RES-000042"


def test_uuid_ids_for_users(data_dir):
    with reopen(data_dir / "activity.xlsx", ACTIVITY_MODELS) as act:
        u = act.repo(User).add({"email": "a@example.com", "state": "US-TX"})
        assert len(u.user_id) == 36


def test_round_trip_types_survive_save(data_dir, content):
    when = datetime(2026, 11, 12, 14, 30, tzinfo=timezone.utc)
    content.repo(Resource).add({"title": "Rule", "published_at": when, "is_new": True,
                                "reading_time_min": 4, "quality_score": 0.75,
                                "jurisdiction": "US-Federal"})
    content.close()
    ws = load_workbook(data_dir / "content.xlsx")["Resources"]
    cols = [c.value for c in ws[1]]
    row = {c: ws.cell(row=2, column=i + 1).value for i, c in enumerate(cols)}
    assert row["published_at"] == "2026-11-12T14:30:00Z" and row["is_new"] == "Y"
    with reopen(data_dir / "content.xlsx", readonly=True) as again:
        r = again.repo(Resource).require("RES-000001")
        assert (r.published_at, r.is_new, r.reading_time_min, r.quality_score) == (when, True, 4, 0.75)


def test_dropdown_values_are_enforced(content):
    with pytest.raises(ValidationError):
        content.repo(Resource).add({"title": "x", "impact": "Huge"})
    with pytest.raises(ValidationError):
        content.repo(Resource).add({"title": "x", "no_such_column": 1})


def test_update_and_errors(content):
    repo = content.repo(Resource)
    r = repo.add({"title": "Proposed rule", "status": "Proposed"})
    time.sleep(1.1)
    r2 = repo.update(r.resource_id, status="Final")
    assert r2.status == "Final" and r2.updated_at > r.updated_at and r2.created_at == r.created_at
    with pytest.raises(ValueError):
        repo.update(r.resource_id, resource_id="RES-999999")
    with pytest.raises(NotFound):
        repo.update("RES-424242", title="x")
    with pytest.raises(ValidationError):
        repo.update(r.resource_id, impact="Huge")
    assert repo.require(r.resource_id).status == "Final"  # failed update changed nothing


def test_returned_rows_are_copies(content):
    repo = content.repo(Resource)
    r = repo.add({"title": "original"})
    r.title = "changed outside the repository"
    assert repo.require(r.resource_id).title == "original"
    assert not content.pending_changes or repo.require(r.resource_id).title == "original"


def test_list_filters_ordering_paging(content):
    repo = content.repo(Resource)
    repo.add_many([
        {"title": "A", "impact": "High", "published_at": datetime(2026, 11, 1, tzinfo=timezone.utc)},
        {"title": "B", "impact": "Low", "published_at": datetime(2026, 11, 3, tzinfo=timezone.utc)},
        {"title": "C", "impact": "Medium"},
        {"title": "D", "impact": "High", "published_at": datetime(2026, 11, 2, tzinfo=timezone.utc)},
    ])
    assert [r.title for r in repo.list({"impact": "High"})] == ["A", "D"]
    assert [r.title for r in repo.list({"impact": ["High", "Medium"]})] == ["A", "C", "D"]
    newest = repo.list(order_by="published_at", descending=True)
    assert [r.title for r in newest] == ["B", "D", "A", "C"]  # blank dates last
    assert [r.title for r in repo.list(order_by="title", limit=2, offset=1)] == ["B", "C"]
    assert repo.count(filter=lambda r: r.title in "AB") == 2
    assert repo.count({"published_at": lambda d: d is not None}) == 3
    assert repo.first({"impact": "Low"}).title == "B"
    with pytest.raises(ValueError):
        repo.list({"impcat": "High"})


def test_link_table_composite_key(content):
    links = content.repo(ResourceTopic)
    links.add({"resource_id": "RES-000001", "topic_id": "T01", "relevance": "primary"})
    with pytest.raises(DuplicateKey):
        links.add({"resource_id": "RES-000001", "topic_id": "T01"})
    assert links.get(("RES-000001", "T01")).relevance == "primary"
    assert links.delete(("RES-000001", "T01")) is True
    assert links.get(("RES-000001", "T01")) is None


def test_upsert_and_delete(content):
    repo = content.repo(Source)
    s, created = repo.upsert({"source_id": "SRC-0007", "name": "CMS Newsroom"})
    assert created
    s2, created = repo.upsert({"source_id": "SRC-0007", "name": "CMS Newsroom", "active": True})
    assert not created and s2.active and s2.created_at == s.created_at
    assert repo.delete("SRC-0007") and not repo.delete("SRC-0007")


def test_seeded_rows_load(content):
    topics = content.repo(Topic)
    assert topics.count({"level": 1}) == 13
    assert topics.require("T03").name == "Finance & Revenue Cycle"


# ---- safety ------------------------------------------------------------------------

def test_editor_rows_that_fail_validation_are_kept(data_dir):
    path = data_dir / "content.xlsx"
    wb = load_workbook(path)
    ws = wb["Sources"]
    ws.cell(row=2, column=1, value="SRC-0001")
    ws.cell(row=2, column=2, value="Typed by an editor")
    col = [c.value for c in ws[1]].index("authority_score") + 1
    ws.cell(row=2, column=col, value="very high")  # authority_score must be a number
    wb.save(path)
    with reopen(path) as store:
        bad = store.invalid_rows()
        assert len(bad) == 1 and bad[0].excel_row == 2 and "authority_score" in bad[0].error
        store.repo(Source).add({"name": "New source"})
    ws = load_workbook(path)["Sources"]
    names = [ws.cell(row=r, column=2).value for r in range(2, ws.max_row + 1)]
    assert "Typed by an editor" in names and "New source" in names


def test_renamed_column_is_refused(data_dir):
    path = data_dir / "content.xlsx"
    wb = load_workbook(path)
    wb["Resources"].cell(row=1, column=2, value="Title (renamed)")
    wb.save(path)
    with pytest.raises(SchemaMismatch, match="column 2"):
        reopen(path)
    assert not (data_dir / ".content.xlsx.lock").exists()  # lock released on failure


def test_old_schema_version_is_refused(data_dir):
    with pytest.raises(SchemaMismatch, match="migrate"):
        reopen(data_dir / "content.xlsx", expected_version="9.9.9")


def test_only_one_writer(data_dir, content):
    with pytest.raises(StoreLocked):
        reopen(data_dir / "content.xlsx")
    with reopen(data_dir / "content.xlsx", readonly=True) as ro:  # readers are fine
        with pytest.raises(ReadOnlyStore):
            ro.repo(Resource).add({"title": "x"})
    content.close()
    reopen(data_dir / "content.xlsx").close()


def test_stale_lock_is_broken(data_dir):
    lock = data_dir / ".content.xlsx.lock"
    lock.write_text(json.dumps({"pid": 1, "host": "old", "since": time.time() - 13 * 3600}))
    reopen(data_dir / "content.xlsx").close()


def test_waits_while_open_in_excel(data_dir, content):
    content.repo(Resource).add({"title": "x"})
    owner = lock_file_for(data_dir / "content.xlsx")
    owner.write_text("excel")
    with pytest.raises(WorkbookOpenInExcel):
        content.flush()
    assert content.pending_changes
    owner.unlink()
    content.flush()
    assert not content.pending_changes


def test_close_reports_unsaved_changes(data_dir):
    store = reopen(data_dir / "content.xlsx")
    store.repo(Resource).add({"title": "x"})
    owner = lock_file_for(data_dir / "content.xlsx")
    owner.write_text("excel")
    with pytest.raises(UnsavedChanges):
        store.close()
    owner.unlink()
    assert not (data_dir / ".content.xlsx.lock").exists()


def test_background_writer_saves(data_dir):
    path = data_dir / "content.xlsx"
    before = path.stat().st_mtime_ns
    store = ExcelStore(path, CONTENT_MODELS, autoflush_seconds=0.2)
    try:
        store.repo(Resource).add({"title": "saved by the writer thread"})
        deadline = time.time() + 10
        while store.pending_changes and time.time() < deadline:
            time.sleep(0.1)
        assert not store.pending_changes and path.stat().st_mtime_ns != before
    finally:
        store.close()
    assert not any(p.name.endswith(".saving.xlsx") for p in data_dir.iterdir())


def test_concurrent_writers_get_unique_ids(data_dir):
    path = data_dir / "activity.xlsx"
    store = ExcelStore(path, ACTIVITY_MODELS, autoflush_seconds=0.05)
    repo = store.repo(ActivityEvent)

    def worker(n):
        for i in range(25):
            repo.add({"event_type": "page_view", "user_id": f"u{n}", "page": f"/p{i}"})

    threads = [threading.Thread(target=worker, args=(n,)) for n in range(20)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    store.close()
    with reopen(path, ACTIVITY_MODELS, readonly=True) as again:
        ids = [e.event_id for e in again.repo(ActivityEvent).list()]
        assert len(ids) == 500 == len(set(ids))


# ---- factory and migration ----------------------------------------------------------------

def test_open_stores_routes_models(data_dir, tmp_path):
    settings = tmp_path / "settings.toml"
    settings.write_text(
        '[storage]\nbackend = "excel"\n'
        f'content_workbook = "{(data_dir / "content.xlsx").as_posix()}"\n'
        f'activity_workbook = "{(data_dir / "activity.xlsx").as_posix()}"\n')
    with open_stores(settings, autoflush_seconds=None) as stores:
        stores.repo(Resource).add({"title": "x"})
        stores.repo(ActivityEvent).add({"event_type": "login"})
    with open_stores(settings, readonly=True) as stores:
        assert stores.repo(Resource).count() == 1 and stores.repo(ActivityEvent).count() == 1


def test_migration_keeps_rows(data_dir, content):
    path = data_dir / "content.xlsx"
    content.repo(Resource).add({"title": "Keep me", "impact": "High", "synopsis": "Short."})
    content.repo(Topic).update("T01", name="Policy (renamed by editor)")
    content.close()

    # Simulate an older workbook: no 'synopsis' column, an extra legacy column,
    # a missing sheet and an old version number.
    wb = load_workbook(path)
    ws = wb["Resources"]
    syn = [c.value for c in ws[1]].index("synopsis") + 1
    ws.delete_cols(syn)
    ws.cell(row=1, column=ws.max_column + 1, value="legacy_col")
    del wb["ItemChanges"]
    wb["_About"]["A3"] = "Schema version 0.9.0 - old"
    wb.save(path)

    report = "\n".join(migrate_workbooks.migrate("content", path, data_dir / "backups", dry_run=False))
    assert "REMOVED columns ['legacy_col']" in report and "new columns ['synopsis']" in report
    assert "+ new sheet ItemChanges" in report
    with reopen(path) as store:
        r = store.repo(Resource).require("RES-000001")
        assert (r.title, r.impact, r.synopsis) == ("Keep me", "High", None)
        assert store.repo(Topic).require("T01").name == "Policy (renamed by editor)"
        assert store.repo(Topic).count() > 13
    assert list((data_dir / "backups").glob("content_*_pre-migrate.xlsx"))
