"""The daily automatic update (build step 5a). Fake sources and a fake Claude: no network, no cost.

Plan check (PLAN 13, 5a): a manual run followed by a second run adds no duplicates; a
missed day is caught up; a user sees the right "New since your last visit".
"""

from __future__ import annotations

import json
import shutil
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

import ingest.collect as collect_mod
from app.config import AppConfig
from app.main import create_app
from app.schema import ACTIVITY_MODELS, CONTENT_MODELS
from app.schema import activity as A
from app.schema import content as C
from app.storage import ExcelStore
from ingest.collectors.base import CollectError
from ingest.discover import Discoverer
from ingest.raw_store import RawStore
from ingest.run_daily import DailyRun, is_due
from scripts import build_workbooks
from test_process import news, proposed_rule

ROOT = Path(__file__).resolve().parents[2]
NOW = datetime.now(timezone.utc).replace(microsecond=0)


class FakeCollectors:
    """Stands in for every collector: returns the items set per source, records `since`."""

    def __init__(self):
        self.items: dict[str, list] = {}
        self.fail: dict[str, int] = {}       # source_id -> how many more calls fail
        self.calls: list[tuple[str, datetime]] = []

    def for_source(self, src):
        fake = self

        class One:
            def collect(self, s, since, client, state):
                fake.calls.append((s.source_id, since))
                if fake.fail.get(s.source_id, 0) != 0:
                    fake.fail[s.source_id] -= 1
                    raise CollectError("HTTP 503")
                return list(fake.items.get(s.source_id, []))

        return One()


@pytest.fixture
def env(tmp_path, monkeypatch):
    from test_api import copy_config
    copy_config(tmp_path / "config")
    (tmp_path / "data").mkdir()
    build_workbooks.main(["--out-dir", str(tmp_path / "data"), "--docs", str(tmp_path / "dd.md")])
    s = ExcelStore(tmp_path / "data" / "content.xlsx", CONTENT_MODELS, autoflush_seconds=None)
    src = s.repo(C.Source)
    src.add({"source_id": "SRC-0001", "name": "Federal Register - CMS documents", "publisher_type": "gov",
             "authority_score": 5, "access": "free", "active": True, "collection_method": "api",
             "frequency": "daily", "homepage_url": "https://www.federalregister.gov"})
    src.add({"source_id": "SRC-0002", "name": "Healthcare Dive", "publisher_type": "trade", "authority_score": 3,
             "access": "free", "active": True, "collection_method": "rss", "frequency": "daily",
             "homepage_url": "https://www.healthcaredive.com"})
    src.add({"source_id": "SRC-0003", "name": "Monthly Journal", "publisher_type": "research", "authority_score": 4,
             "access": "free", "active": True, "collection_method": "rss", "frequency": "monthly",
             "last_success_at": NOW - timedelta(days=3)})
    s.close()
    fakes = FakeCollectors()
    monkeypatch.setattr(collect_mod, "collector_for", fakes.for_source)
    fakes.items = {"SRC-0001": [proposed_rule()],
                   "SRC-0002": [news(), news(url="https://dive.test/b", title="CFOs brace for site-neutral payment cuts in 2027 budgets")]}
    return tmp_path, fakes


def runner(root: Path, **kw) -> DailyRun:
    sleeps: list[float] = []
    r = DailyRun(root, client=object(), progress=lambda m: None, sleep=sleeps.append, **kw)
    r.sleeps = sleeps
    return r


def rows(root: Path, model, workbook="content"):
    models = CONTENT_MODELS if workbook == "content" else ACTIVITY_MODELS
    s = ExcelStore(root / "data" / f"{workbook}.xlsx", models, readonly=True)
    try:
        return s.repo(model).list()
    finally:
        s.close()


def test_is_due():
    src = lambda **k: C.Source(source_id="S", name="x", **k)  # noqa: E731
    monday = datetime(2026, 11, 30, 6, tzinfo=timezone.utc)      # a Monday
    tuesday = monday + timedelta(days=1)
    assert is_due(src(frequency="daily", last_success_at=monday), tuesday)
    assert not is_due(src(frequency="manual"), tuesday)
    assert is_due(src(frequency="weekly", last_success_at=tuesday - timedelta(days=2)), monday + timedelta(days=7))
    assert not is_due(src(frequency="weekly", last_success_at=tuesday - timedelta(days=2)), tuesday)
    assert is_due(src(frequency="weekly", last_success_at=tuesday - timedelta(days=8)), tuesday)   # missed its day
    assert not is_due(src(frequency="monthly", last_success_at=tuesday - timedelta(days=3)), tuesday)
    assert is_due(src(frequency="monthly"), tuesday)


def test_second_run_adds_no_duplicates(env):
    root, fakes = env
    first = runner(root).run(discover=False)
    assert first.status == "success" and first.process.new == 3, first.errors
    assert first.sources_due == 2 and first.sources_not_due == 1          # the monthly source waited
    second = runner(root).run(discover=False)
    assert second.status == "success"
    assert second.process.new == 0 and second.collect.items_new == 0
    assert len(rows(root, C.Resource)) == 3
    runs = [r for r in rows(root, C.IngestRun) if r.run_type == "daily"]
    assert [r.status for r in runs] == ["success", "success"]
    assert runs[0].steps_completed == "backup;collect;enrich;publish;notify;report"
    assert runs[0].items_new == 3 and runs[0].report_path.startswith("reports/daily/")
    report = (root / runs[0].report_path).read_text(encoding="utf-8")
    assert report.count("## Run ") == 2 and "**3 added**" in report
    assert len(list((root / "data" / "backups" / "daily").glob("*_content.xlsx"))) == 2


def test_password_store_is_backed_up(env):
    import sqlite3

    from ingest.run_daily import backup_sqlite
    root, _ = env
    db = root / "data" / "auth.sqlite"
    with sqlite3.connect(db) as c:
        c.execute("create table t (x)")
        c.execute("insert into t values (42)")
    runner(root).run(discover=False)
    copies = list((root / "data" / "backups" / "daily").glob("*_auth.sqlite"))
    assert len(copies) == 1
    with sqlite3.connect(copies[0]) as c:
        assert c.execute("select x from t").fetchone() == (42,)
    assert backup_sqlite(root / "data" / "missing.sqlite", root / "x", NOW) is None


def test_missed_day_is_caught_up(env):
    root, fakes = env
    runner(root).run(discover=False)
    first_since = dict(fakes.calls)
    assert first_since["SRC-0001"] < NOW - timedelta(days=6)               # first time: 7-day look-back
    ran_at = {s.source_id: s.last_success_at for s in rows(root, C.Source)}
    fakes.calls.clear()
    # three days later (the PC was off): each source collects from its own last success
    runner(root, now=NOW + timedelta(days=3)).run(discover=False)
    since = dict(fakes.calls)
    for sid in ("SRC-0001", "SRC-0002"):
        expected = ran_at[sid] if ran_at[sid].tzinfo else ran_at[sid].replace(tzinfo=timezone.utc)
        assert since[sid] == expected


def test_failing_source_is_retried_and_counted_once(env):
    root, fakes = env
    fakes.fail = {"SRC-0002": 1}                       # fails once, then works
    r = runner(root)
    res = r.run(discover=False)
    assert res.status == "success" and r.sleeps == [30]
    fakes.fail = {"SRC-0002": -1}                      # fails every time
    r = runner(root)
    res = r.run(discover=False)
    assert res.status == "partial" and r.sleeps == [30, 120]
    src = {s.source_id: s for s in rows(root, C.Source)}
    assert src["SRC-0002"].consecutive_failures == 1   # one bad night = one failed day
    assert "after 3 tries" in res.collect.failures[0]
    assert list((root / "outbox").glob("*daily-partial*.eml"))   # the admin is told


def test_only_one_run_at_a_time(env):
    root, _ = env
    from app.storage.locks import FileLock

    lock = FileLock(root / "data" / "daily_run")
    lock.acquire()
    try:
        res = runner(root).run(discover=False)
        assert res.status == "failed" and "another daily run" in res.errors[0]
    finally:
        lock.release()


def make_user(root: Path, **kw) -> str:
    s = ExcelStore(root / "data" / "activity.xlsx", ACTIVITY_MODELS, autoflush_seconds=None)
    u = s.repo(A.User).add({"email": "cfo@x.test", "first_name": "Pat", "role_id": "R-CFO", "status": "active",
                            "preferred_topics": "T01;T03", "alert_channels": "in_app; email",
                            "last_login_at": NOW - timedelta(hours=6), **kw})
    s.repo(A.SavedSearch).add({"user_id": u.user_id, "name": "Ransomware", "query_text": "ransomware",
                               "alert_frequency": "daily"})
    s.close()
    return u.user_id


def test_alerts_delivered_when_the_app_is_not_running(env):
    root, _ = env
    uid = make_user(root)
    res = runner(root).run(discover=False)
    assert res.notify is not None and res.notify.saved_search == 1 and res.notify.policy_alert == 1
    notes = rows(root, A.Notification, "activity")
    kinds = sorted(n.type for n in notes)
    assert kinds == ["policy_alert", "saved_search"] and all(n.user_id == uid for n in notes)
    assert any("Ransomware" in (n.message or "") for n in notes)
    assert not list((root / "data" / "notify_queue").glob("*.json"))          # moved to done/
    # a second run announces nothing again
    runner(root).run(discover=False)
    assert len(rows(root, A.Notification, "activity")) == 2


def test_running_app_delivers_alerts_and_shows_new_items(env):
    root, _ = env
    uid = make_user(root)
    cfg = AppConfig.load(root=root, content_reload_seconds=0, ip_hash_salt="t")
    with TestClient(create_app(cfg)) as c:
        svc = c.app.state.svc
        res = runner(root).run(discover=False)                                 # the app holds activity.xlsx
        assert res.notify is None and "web app is running" in res.notify_note
        assert svc.library.reload_if_changed()                                 # what the 30 s watcher does
        notes = svc.activity.repo(A.Notification).list({"user_id": uid})
        assert sorted(n.type for n in notes) == ["policy_alert", "saved_search"]
        # the person signs in the next morning: everything published since their last visit is new
        svc.auth.set_password(uid, "cfo@x.test", "correct horse battery")
        r = c.post("/api/auth/login", json={"email": "cfo@x.test", "password": "correct horse battery"})
        c.headers["X-CSRF-Token"] = r.json()["csrf_token"]
        me = c.get("/api/auth/me").json()
        assert me["first_visit"] is False and me["new_since_last_visit"] == 3
        assert me["unread_notifications"] == 2
        assert me["library"]["last_run_new_items"] == 3


# ---- discovery -----------------------------------------------------------------------------

class FakeAnthropic:
    def __init__(self, items):
        self.items = items
        self.calls = []
        self.messages = SimpleNamespace(create=self.create)

    def create(self, **kw):
        self.calls.append(kw)
        usage = SimpleNamespace(input_tokens=10_000, output_tokens=500, cache_creation_input_tokens=0,
                                cache_read_input_tokens=0, server_tool_use=SimpleNamespace(web_search_requests=2))
        call = SimpleNamespace(type="tool_use", name="record_findings", input={"items": self.items}, id="t1")
        return SimpleNamespace(content=[call], stop_reason="tool_use", usage=usage, model="claude-opus-5-5")


def finding(url, **kw):
    base = {"url": url, "title": "CMS finalizes hospital price transparency enforcement update",
            "publisher": "CMS", "published_date": NOW.date().isoformat(),
            "summary": "CMS tightened enforcement of hospital price transparency rules.", "kind": "final_rule",
            "event_start": None, "event_location": None}
    base.update(kw)
    return base


def test_discovery_keeps_known_sites_and_queues_new_ones(env):
    root, _ = env
    s = ExcelStore(root / "data" / "content.xlsx", CONTENT_MODELS, autoflush_seconds=None)
    from app.storage.factory import Stores

    stores = Stores(s, s)
    raw = RawStore(root / "data" / "raw")
    fake = FakeAnthropic([
        finding("https://www.federalregister.gov/d/2026-99999"),                       # known source
        finding("https://newsite.example.org/story/1", publisher="New Site"),         # unknown site
        finding("https://www.healthcaredive.com/news/old/1", published_date="2025-01-01"),  # too old
        finding("https://www.healthcaredive.com/"),                                    # a home page
    ])
    d = Discoverer(stores, raw, model="claude-opus-5-5", prices={"claude-opus-5-5": [4.0, 20.0]},
                   client=fake, max_queries=3, progress=lambda m: None)
    out = d.run("RUN-000001", now=NOW)
    assert out.queries == 3 and out.searches == 6
    assert out.saved == 1 and out.candidates_new == 1 and out.candidates_seen_again == 2
    assert round(out.cost_usd, 2) == round(3 * (10_000 * 4 + 500 * 20) / 1e6 + 6 * 0.01, 2)
    saved = [json.loads(p.read_text()) for p in (root / "data" / "raw").glob("*/SRC-0001/*.json")]
    assert saved[0]["collection_method"] == "llm_discovery" and saved[0]["type_hint"] == "Regulation - final rule"
    cand = s.repo(C.SourceCandidate).list()
    assert len(cand) == 1 and cand[0].url == "https://newsite.example.org/" and cand[0].times_seen == 3
    assert cand[0].status == "pending" and cand[0].authority_guess == 3
    tools = fake.calls[0]["tools"]
    assert tools[0]["type"] == "web_search_20250305" and tools[1]["name"] == "record_findings"
    first_q = fake.calls[0]["messages"][0]["content"]
    assert first_q.startswith(f"Today is {NOW:%A}") and "conferences" in first_q
    s.close()


def test_discovery_keeps_only_upcoming_events(env):
    root, _ = env
    s = ExcelStore(root / "data" / "content.xlsx", CONTENT_MODELS, autoflush_seconds=None)
    from app.storage.factory import Stores

    soon = (NOW + timedelta(days=30)).date().isoformat()
    fake = FakeAnthropic([
        finding("https://www.healthcaredive.com/events/cfo-summit", kind="event", event_start=soon,
                published_date="2026-06-01", event_location="Chicago, IL"),               # old announcement: fine
        finding("https://www.healthcaredive.com/events/past", kind="event", event_start="2026-01-10"),
        finding("https://www.healthcaredive.com/events/nodate", kind="event", event_start=None),
    ])
    out = Discoverer(Stores(s, s), RawStore(root / "data" / "raw"), model="claude-opus-5-5", client=fake,
                     max_queries=1, progress=lambda m: None).run("RUN-000001", now=NOW)
    assert out.saved == 1
    item = json.loads(next((root / "data" / "raw").glob("*/SRC-0002/*.json")).read_text())
    assert item["type_hint"] == "Webinar / event" and item["extra"]["event_start"] == soon
    assert item["extra"]["event_location"] == "Chicago, IL"
    s.close()


def test_discovery_respects_budget_and_rotates_topics(env):
    root, _ = env
    s = ExcelStore(root / "data" / "content.xlsx", CONTENT_MODELS, autoflush_seconds=None)
    from app.storage.factory import Stores

    stores = Stores(s, s)
    d = Discoverer(stores, RawStore(root / "data" / "raw"), model="claude-opus-5-5",
                   prices={"claude-opus-5-5": [4.0, 20.0]}, client=FakeAnthropic([]), max_queries=4,
                   budget_usd=0.01, progress=lambda m: None)
    q1 = [label for label, _ in d.queries(NOW)]
    q2 = [label for label, _ in d.queries(NOW + timedelta(days=1))]
    assert q1[0] == "events" and len(q1) == 4 and q1[1:] != q2[1:]      # different topics each day
    out = d.run("RUN-000001", now=NOW)
    assert out.queries == 1 and "budget" in out.notes[0]
    s.close()
