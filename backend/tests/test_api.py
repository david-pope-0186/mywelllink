"""Web API (build step 6): sign-in, library, search, Policy Watch, personal lists, activity log.

Runs against temporary workbooks; no network, no real data touched.
"""

from __future__ import annotations

import re
import shutil
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.config import AppConfig
from app.main import create_app
from app.schema import ACTIVITY_MODELS, CONTENT_MODELS
from app.schema import activity as A
from app.schema import content as C
from app.services.auth_store import hash_password, verify_password
from app.services.search import Doc, SearchIndex
from app.storage import ExcelStore
from scripts import build_workbooks

ROOT = Path(__file__).resolve().parents[2]
NOW = datetime.now(timezone.utc).replace(microsecond=0)
PW = "correct horse battery"


def seed_content(path: Path) -> None:
    s = ExcelStore(path, CONTENT_MODELS, autoflush_seconds=None)
    sub = next(t for t in s.repo(C.Topic).list() if t.parent_topic_id == "T01")
    s.repo(C.Source).add({"source_id": "SRC-0001", "name": "Federal Register - CMS", "active": True,
                          "authority_score": 5})
    s.repo(C.Source).add({"source_id": "SRC-0002", "name": "Healthcare Dive", "active": True,
                          "authority_score": 3})
    res = s.repo(C.Resource)
    rule = res.add({"title": "Medicare Program; FY 2028 Inpatient Prospective Payment System Proposed Rule",
                    "url": "https://fr.test/ipps", "source_id": "SRC-0001", "resource_type_id": "RT-01",
                    "published_at": NOW - timedelta(days=2), "published_to_app_at": NOW - timedelta(days=1),
                    "synopsis": "CMS proposes inpatient payment updates for hospitals.",
                    "key_points": "Rates rise 2.4%\nComments due soon",
                    "what_to_do": "Have finance model the impact and comment.", "impact": "High",
                    "jurisdiction": "US-Federal", "status": "Comment period open", "is_active": True,
                    "is_new": True, "story_cluster_id": "CL-1"})
    copy = res.add({"title": "CMS proposes IPPS update", "url": "https://dive.test/ipps",
                    "source_id": "SRC-0002", "resource_type_id": "RT-02",
                    "published_at": NOW - timedelta(days=2), "published_to_app_at": NOW - timedelta(days=1),
                    "synopsis": "Trade coverage of the inpatient rule.", "impact": "Medium",
                    "is_active": True, "story_cluster_id": "CL-1"})
    ransom = res.add({"title": "Ransomware attack disrupts hospital EHRs", "url": "https://dive.test/r",
                      "source_id": "SRC-0002", "resource_type_id": "RT-02",
                      "published_at": NOW - timedelta(days=30), "published_to_app_at": NOW - timedelta(days=30),
                      "synopsis": "Three hospitals diverted ambulances.", "impact": "Medium", "is_active": True})
    res.add({"title": "Foreign policy bill", "url": "https://x.test/f", "source_id": "SRC-0001",
             "published_at": NOW, "published_to_app_at": NOW, "impact": "Low", "is_active": False})
    s.repo(C.ResourceTopic).add({"resource_id": rule.resource_id, "topic_id": sub.topic_id})
    s.repo(C.ResourceTopic).add({"resource_id": copy.resource_id, "topic_id": "T01"})
    s.repo(C.ResourceTopic).add({"resource_id": ransom.resource_id, "topic_id": "T05"})
    s.repo(C.ResourceRole).add({"resource_id": rule.resource_id, "role_id": "R-CFO"})
    pol = s.repo(C.PolicyItem).add({"resource_id": rule.resource_id, "agency": "CMS", "status": "Comment period open",
                                    "comment_deadline": (NOW + timedelta(days=20)).date(), "impact": "High",
                                    "jurisdiction": "US-Federal"})
    s.repo(C.Deadline).add({"resource_id": rule.resource_id, "policy_id": pol.policy_id, "deadline_type": "comment",
                            "due_date": (NOW + timedelta(days=20)).date(), "description": "Comments on IPPS",
                            "jurisdiction": "US-Federal"})
    s.repo(C.Event).add({"title": "Rural Health Summit", "start_at": NOW + timedelta(days=40),
                         "end_at": NOW + timedelta(days=41), "format": "in_person", "event_kind": "conference",
                         "location": "Denver, CO", "registration_url": "https://events.test/rural",
                         "topics": "T08"})
    s.repo(C.IngestRun).add({"run_type": "daily", "status": "success", "started_at": NOW - timedelta(days=1),
                             "finished_at": NOW - timedelta(days=1), "items_new": 3})
    s.close()


def copy_config(dest: Path) -> None:
    """The project's config, but with self-sign-up on whatever the live setting is."""
    shutil.copytree(ROOT / "config", dest)
    p = dest / "settings.toml"
    p.write_text(re.sub(r"(?m)^allow_signup\s*=.*$", "allow_signup = true", p.read_text(encoding="utf-8")),
                 encoding="utf-8")


@pytest.fixture
def root(tmp_path):
    copy_config(tmp_path / "config")
    (tmp_path / "data").mkdir()
    build_workbooks.main(["--out-dir", str(tmp_path / "data"), "--docs", str(tmp_path / "dd.md")])
    seed_content(tmp_path / "data" / "content.xlsx")
    return tmp_path


@pytest.fixture
def client(root):
    cfg = AppConfig.load(root=root, content_reload_seconds=0, ip_hash_salt="test-salt")
    with TestClient(create_app(cfg)) as c:
        yield c


def signup(c: TestClient, email="pat@hospital.test", consent=True, **kw) -> dict:
    body = {"email": email, "password": PW, "first_name": "Pat", "last_name": "Lee",
            "job_title": "CFO", "role_id": "R-CFO", "organization": "Valley Hospital",
            "facility_type_id": "F-ACUTE", "state": "TX", "consent_tracking": consent, **kw}
    r = c.post("/api/auth/signup", json=body)
    assert r.status_code == 201, r.text
    c.headers["X-CSRF-Token"] = r.json()["csrf_token"]
    return r.json()


def activity_rows(c: TestClient, model):
    svc = c.app.state.svc
    return svc.activity.repo(model).list()


# ---- passwords and sign-in ----------------------------------------------------------------------

def test_password_hashing():
    h = hash_password("s3cret-enough")
    assert h.startswith("scrypt$") and "s3cret" not in h
    assert verify_password("s3cret-enough", h) and not verify_password("wrong", h)
    assert hash_password("same") != hash_password("same")   # salted


def test_signup_signin_signout(client, root):
    out = signup(client)
    assert out["first_visit"] is True and out["user"]["role"]["name"] == "CFO"
    assert out["user"]["state"] == "US-TX" and out["user"]["organization"]["name"] == "Valley Hospital"
    assert out["user"]["preferred_topics"] == ["T03", "T10", "T01"]   # CFO defaults
    me = client.get("/api/auth/me").json()
    assert me["library"]["items"] == 3 and me["first_visit"] is True
    assert me["new_since_last_visit"] == 2          # first visit counts the last 14 days

    assert client.post("/api/auth/logout").json()["ok"]
    assert client.get("/api/auth/me").status_code == 401

    # passwords are never in the workbook; the auth file holds only hashes
    raw = (root / "data" / "auth.sqlite").read_bytes()
    assert PW.encode() not in raw
    user = activity_rows(client, A.User)[0]
    assert PW not in str(user.model_dump())

    r = client.post("/api/auth/login", json={"email": "PAT@hospital.test", "password": PW})
    assert r.status_code == 200 and r.json()["first_visit"] is False
    logins = activity_rows(client, A.Login)
    assert [x.success for x in logins] == [True, True]
    assert all(x.ip_hash and "testclient" not in x.ip_hash for x in logins)


def test_bad_logins_lock_the_account(client):
    signup(client)
    client.post("/api/auth/logout")
    for _ in range(4):
        assert client.post("/api/auth/login", json={"email": "pat@hospital.test", "password": "nope"}).status_code == 401
    assert client.post("/api/auth/login", json={"email": "pat@hospital.test", "password": "nope"}).status_code == 423
    # even the right password is refused while locked
    assert client.post("/api/auth/login", json={"email": "pat@hospital.test", "password": PW}).status_code == 423
    assert client.post("/api/auth/login", json={"email": "who@x.test", "password": PW}).status_code == 401
    reasons = [x.failure_reason for x in activity_rows(client, A.Login) if not x.success]
    assert reasons.count("bad_password") == 4 and "locked" in reasons and "unknown_user" in reasons


def test_signup_validation(client):
    bad = {"email": "x@y.test", "password": "short", "first_name": "A", "last_name": "B"}
    assert client.post("/api/auth/signup", json=bad).status_code == 422
    assert client.post("/api/auth/signup", json={**bad, "password": PW, "email": "nope"}).status_code == 422
    assert client.post("/api/auth/signup", json={**bad, "password": PW, "role_id": "R-XYZ"}).status_code == 422
    signup(client, email="dup@y.test")
    r = client.post("/api/auth/signup", json={**bad, "password": PW, "email": "DUP@y.test"})
    assert r.status_code == 409


def test_csrf_required_for_changes(client):
    signup(client)
    token = client.headers.pop("X-CSRF-Token")
    r = client.post("/api/me/saved", json={"object_type": "resource", "object_id": "RES-000001"})
    assert r.status_code == 403
    client.headers["X-CSRF-Token"] = token
    assert client.post("/api/me/saved", json={"object_type": "resource", "object_id": "RES-000001"}).status_code == 201


def test_everything_needs_sign_in(client):
    for path in ("/api/resources", "/api/resources/RES-000001", "/api/policy", "/api/deadlines",
                 "/api/events", "/api/me/saved", "/api/taxonomy", "/api/catalogue"):
        assert client.get(path).status_code == 401, path
    assert client.get("/api/health").status_code == 200
    meta = client.get("/api/meta").json()
    assert meta["signed_in"] is False and meta["upcoming_events"][0]["title"] == "Rural Health Summit"


# ---- library, search, detail ---------------------------------------------------------------------

def test_library_filters_and_facets(client):
    signup(client)
    r = client.get("/api/resources").json()
    assert r["total"] == 3                                    # hidden item not shown
    assert r["items"][0]["published_at"] >= r["items"][-1]["published_at"]
    assert {f["id"] for f in r["facets"]["topic"]} == {"T01", "T05"}   # sub-topics roll up
    assert client.get("/api/resources", params={"topic": "T01"}).json()["total"] == 2
    assert client.get("/api/resources", params={"impact": ["High", "Low"]}).json()["total"] == 1
    assert client.get("/api/resources", params={"role": "R-CFO"}).json()["total"] == 1
    assert client.get("/api/resources", params={"sort": "impact"}).json()["items"][0]["impact"] == "High"
    assert client.get("/api/resources", params={"new_only": True}).json()["total"] == 2
    page2 = client.get("/api/resources", params={"page": 2, "page_size": 2}).json()
    assert len(page2["items"]) == 1
    assert client.get("/api/resources", params={"sort": "bogus"}).status_code == 422


def test_search_uses_acronyms_and_logs_queries(client):
    signup(client)
    r = client.get("/api/search", params={"q": "IPPS"}).json()
    ids = [x["id"] for x in r["items"]]
    assert ids[0] == "RES-000001" and "RES-000002" in ids     # acronym found the long title too
    assert r["query_id"]
    r2 = client.get("/api/search", params={"q": "inpatient prospective payment system"}).json()
    assert {x["id"] for x in r2["items"]} >= {"RES-000001", "RES-000002"}
    assert client.get("/api/search", params={"q": "ransomw"}).json()["total"] == 1   # prefix
    empty = client.get("/api/search", params={"q": "zebra migration"}).json()
    assert empty["total"] == 0 and empty["ask_research_assistant"] is True

    # opening a result from search records the click on the query
    client.get("/api/resources/RES-000001", params={"ref": "search", "pos": 1, "query_id": r["query_id"]})
    queries = {q.query_id: q for q in activity_rows(client, A.Query)}
    assert queries[r["query_id"]].clicked_result_ids == "RES-000001"
    assert any(q.zero_results for q in queries.values())
    opens = [e for e in activity_rows(client, A.ActivityEvent) if e.event_type == "resource_open"]
    assert opens[0].referrer_component == "search" and opens[0].position_in_list == 1


def test_search_index_unit():
    idx = SearchIndex([Doc("a", "Price transparency enforcement", "CMS fines hospitals"),
                       Doc("b", "Hospital staffing ratios", "Nurse unions")],
                      [["Price transparency", "PT"]])
    assert set(idx.search("PT")) == {"a"}
    assert set(idx.search("hospitals")) == {"a", "b"}            # stemming
    assert idx.search('nurse" OR 1=1') == {}                      # odd input is harmless
    assert idx.search("") == {}


def test_resource_detail(client):
    signup(client)
    d = client.get("/api/resources/RES-000001").json()
    assert d["key_points"] == ["Rates rise 2.4%", "Comments due soon"]
    assert d["policy"]["agency"] == "CMS" and d["deadlines"][0]["type"] == "comment"
    assert d["related"][0]["id"] == "RES-000002" and d["also_reported_by"] == 1
    assert d["provenance"]["collected_at"] is None or "T" in d["provenance"]["collected_at"]
    assert d["saved"] is False
    assert client.get("/api/resources/RES-000004").status_code == 404   # hidden
    assert client.get("/api/resources/RES-999999").status_code == 404


def test_policy_deadlines_events(client):
    signup(client)
    p = client.get("/api/policy", params={"open_for_comment": True}).json()
    assert p["total"] == 1 and p["items"][0]["resource"]["title"].startswith("Medicare")
    assert p["facets"]["agency"] == [{"id": "CMS", "count": 1}]
    d = client.get("/api/deadlines").json()
    assert d["total"] == 1 and d["items"][0]["resource"]["impact"] == "High"
    cal = client.get("/api/deadlines.ics")
    assert cal.headers["content-type"].startswith("text/calendar") and "BEGIN:VEVENT" in cal.text
    ev = client.get("/api/events").json()
    eid = ev["items"][0]["event_id"]
    reg = client.post(f"/api/events/{eid}/register").json()
    assert reg["registration_url"] == "https://events.test/rural"
    assert client.get("/api/events").json()["items"][0]["my_registration"] == "registered"
    assert "DTSTART:" in client.get(f"/api/events/{eid}.ics").text


def test_marketing_page(client):
    assert client.get("/api/marketing").status_code == 401
    signup(client)
    r = client.get("/api/marketing").json()
    assert r["topic"]["id"] == "T12"
    names = {s["name"] for s in r["subtopics"]}
    assert {"Success stories & case studies", "Marketing ROI & profitable growth"} <= names
    assert all(set(x) >= {"id", "name", "count"} for x in r["subtopics"])
    assert r["total"] <= r["total_all"] and isinstance(r["events"], list)
    assert client.get("/api/marketing", params={"sub": "T12-09"}).json()["total"] <= r["total_all"]
    assert client.get("/api/marketing", params={"sort": "nope"}).status_code == 422


# ---- personal lists ---------------------------------------------------------------------------

def test_saved_items_and_collections(client):
    signup(client)
    col = client.post("/api/me/collections", json={"name": "Board packet"}).json()
    r = client.post("/api/me/saved", json={"object_type": "resource", "object_id": "RES-000001",
                                           "collection_id": col["collection_id"], "note": "for Tuesday"})
    assert r.status_code == 201 and r.json()["item"]["title"].startswith("Medicare")
    assert client.post("/api/me/saved", json={"object_type": "resource", "object_id": "RES-000004"}).status_code == 404
    assert client.get("/api/me/collections").json()[0]["items"] == 1
    assert client.get("/api/resources/RES-000001").json()["saved"] is True
    client.delete(f"/api/me/collections/{col['collection_id']}")
    left = client.get("/api/me/saved").json()
    assert left["total"] == 1 and left["items"][0]["collection_id"] is None
    client.delete("/api/me/saved/resource/RES-000001")
    assert client.get("/api/me/saved").json()["total"] == 0
    kinds = [e.event_type for e in activity_rows(client, A.ActivityEvent)]
    assert "save_item" in kinds and "unsave_item" in kinds


def test_other_users_cannot_touch_my_lists(client):
    signup(client, email="a@x.test")
    col = client.post("/api/me/collections", json={"name": "Mine"}).json()["collection_id"]
    client.post("/api/auth/logout")
    signup(client, email="b@x.test")
    assert client.delete(f"/api/me/collections/{col}").status_code == 404
    assert client.post("/api/me/saved", json={"object_type": "resource", "object_id": "RES-000001",
                                              "collection_id": col}).status_code == 404


def test_preferences_saved_searches_feedback_analysis(client):
    signup(client)
    p = client.put("/api/me/preferences", json={"preferred_topics": ["T05", "T01"],
                                                 "followed_states": ["CA", "US-NY"], "email_digest": "daily"}).json()
    assert p["preferred_topics"] == ["T05", "T01"] and p["followed_states"] == ["US-CA", "US-NY"]
    assert client.put("/api/me/preferences", json={"preferred_topics": ["T99"]}).status_code == 422
    assert client.post("/api/me/saved-searches", json={"query_text": "340B", "alert_frequency": "daily"}).status_code == 201
    assert client.get("/api/me/saved-searches").json()[0]["query_text"] == "340B"
    assert client.post("/api/me/feedback", json={"object_type": "resource", "object_id": "RES-000001",
                                                 "rating": "down", "reason": "outdated"}).status_code == 201
    a = client.post("/api/me/analysis-requests", json={"question": "How do our denials compare to peers?",
                                                       "category": "financial"}).json()
    assert a["status"] == "Received" and a["request_id"].startswith("AR-")


def test_browser_activity_and_visits(client):
    signup(client)
    client.post("/api/me/activity", json={"event_type": "page_view", "page": "/briefing"})
    client.post("/api/me/activity", json={"event_type": "page_view", "page": "/library"})
    client.post("/api/me/activity", json={"event_type": "resource_outbound_click", "object_type": "resource",
                                          "object_id": "RES-000001", "referrer_component": "briefing"})
    assert client.post("/api/me/activity", json={"event_type": "login"}).status_code == 422  # server-only
    visit = activity_rows(client, A.Session)[0]
    assert visit.pages_viewed == 2 and visit.entry_page == "/briefing" and visit.login_id
    kinds = [e.event_type for e in activity_rows(client, A.ActivityEvent)]
    assert kinds.count("page_view") == 2 and "resource_outbound_click" in kinds and kinds[0] == "login"


def test_no_consent_means_no_clickstream(client):
    signup(client, consent=False)
    client.get("/api/resources/RES-000001")
    client.get("/api/search", params={"q": "ransomware"})
    client.post("/api/me/activity", json={"event_type": "page_view", "page": "/"})
    assert activity_rows(client, A.ActivityEvent) == []
    q = activity_rows(client, A.Query)[0]
    assert q.user_id is None and q.query_text == "ransomware"     # kept anonymously
    assert len(activity_rows(client, A.Login)) == 1               # sign-ins are always logged


def test_my_data_and_delete_account(client):
    signup(client)
    client.post("/api/me/saved", json={"object_type": "resource", "object_id": "RES-000001"})
    data = client.get("/api/me/data").json()
    assert data["profile"]["email"] == "pat@hospital.test" and len(data["SavedItems"]) == 1
    assert client.post("/api/me/delete-account", json={"confirm": "DELETE"}).json()["ok"]
    user = activity_rows(client, A.User)[0]
    assert user.email is None and user.status == "deleted"
    assert activity_rows(client, A.SavedItem) == []
    assert client.post("/api/auth/login", json={"email": "pat@hospital.test", "password": PW}).status_code == 401


def test_new_since_last_visit_uses_previous_visit(client):
    signup(client)
    client.post("/api/auth/logout")
    svc = client.app.state.svc
    uid = activity_rows(client, A.User)[0].user_id
    # pretend the last visit started 3 days ago: only items published since then are new
    svc.activity.repo(A.User).update(uid, last_login_at=NOW - timedelta(hours=12))
    client.post("/api/auth/login", json={"email": "pat@hospital.test", "password": PW})
    me = client.get("/api/auth/me").json()
    assert me["first_visit"] is False and me["new_since_last_visit"] == 0
    svc.activity.repo(A.User).update(uid, last_login_at=NOW - timedelta(days=3))
    client.post("/api/auth/login", json={"email": "pat@hospital.test", "password": PW})
    assert client.get("/api/auth/me").json()["new_since_last_visit"] == 2


def test_activity_rows_reach_the_workbook(root):
    cfg = AppConfig.load(root=root, content_reload_seconds=0, ip_hash_salt="t")
    with TestClient(create_app(cfg)) as c:
        signup(c)
    store = ExcelStore(root / "data" / "activity.xlsx", ACTIVITY_MODELS, readonly=True)
    try:
        assert store.repo(A.User).count() == 1 and store.repo(A.Login).count() == 1
        assert store.repo(A.Session).count() == 1
    finally:
        store.close()
    assert not (root / "data" / ".activity.xlsx.lock").exists()   # lock released on shutdown


def test_filter_counts_ignore_their_own_group(client):
    signup(client)
    r = client.get("/api/resources", params={"impact": "High"}).json()
    assert r["total"] == 1
    # the Impact group still offers Medium (with its count) so it can be added
    assert {f["id"]: f["count"] for f in r["facets"]["impact"]} == {"High": 1, "Medium": 2}
    # other groups count only what matches the chosen impact
    assert [f["id"] for f in r["facets"]["source"]] == ["SRC-0001"]


def test_change_saved_search_frequency(client):
    signup(client)
    sid = client.post("/api/me/saved-searches", json={"query_text": "340B"}).json()["saved_search_id"]
    assert client.put(f"/api/me/saved-searches/{sid}", json={"alert_frequency": "daily"}).json()["ok"]
    assert client.get("/api/me/saved-searches").json()[0]["alert_frequency"] == "daily"
    assert client.put(f"/api/me/saved-searches/{sid}", json={"alert_frequency": "hourly"}).status_code == 422


def test_signup_options_are_public(client):
    o = client.get("/api/auth/signup-options").json()
    assert {"id": "R-CFO", "name": "CFO"} in o["roles"] and "TX" in o["states"]
    assert o["allow_signup"] is True and o["min_password_length"] == 10


def test_built_web_app_is_served(tmp_path):
    from fastapi import FastAPI

    from app.main import mount_ui

    dist = tmp_path / "dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text("<html>app</html>")
    (dist / "assets" / "a.js").write_text("console.log(1)")
    (dist / "logo.svg").write_text("<svg/>")
    app = FastAPI()
    mount_ui(app, dist)
    c = TestClient(app)
    assert c.get("/briefing").text == "<html>app</html>"          # browser routes get the app
    assert c.get("/assets/a.js").text == "console.log(1)"
    assert c.get("/logo.svg").text == "<svg/>"
    assert c.get("/api/nope").status_code == 404                  # unknown API paths stay 404
    assert c.get("/../secret").text == "<html>app</html>"         # no escaping the folder


def test_library_reloads_when_content_changes(root):
    cfg = AppConfig.load(root=root, content_reload_seconds=0, ip_hash_salt="t")
    with TestClient(create_app(cfg)) as c:
        signup(c)
        assert c.get("/api/resources").json()["total"] == 3
        s = ExcelStore(root / "data" / "content.xlsx", CONTENT_MODELS, autoflush_seconds=None)
        s.repo(C.Resource).add({"title": "Brand new item about 340B", "is_active": True,
                                "published_to_app_at": NOW, "published_at": NOW})
        s.close()
        assert c.app.state.svc.library.reload_if_changed()
        assert c.get("/api/resources").json()["total"] == 4
        assert c.get("/api/search", params={"q": "340B"}).json()["total"] == 1
