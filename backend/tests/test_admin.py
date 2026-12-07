"""Admin console API (build step 11), on the temporary library from test_api."""

from __future__ import annotations

import csv
import io

from fastapi.testclient import TestClient
from openpyxl import load_workbook

from app.config import AppConfig
from app.main import create_app
from app.schema import CONTENT_MODELS
from app.schema import activity as A
from app.schema import content as C
from app.storage import ExcelStore
from test_api import NOW, PW, client, root, signup  # noqa: F401  (fixtures)


def make_admin(c: TestClient, email="admin@hospital.test") -> str:
    signup(c, email=email)
    svc = c.app.state.svc
    u = svc.activity.repo(A.User).first({"email": email})
    svc.activity.repo(A.User).update(u.user_id, is_admin=True)
    return u.user_id


def content(root, model):
    s = ExcelStore(root / "data" / "content.xlsx", CONTENT_MODELS, readonly=True)
    try:
        return s.repo(model).list()
    finally:
        s.close()


def seed_rows(root):
    with open(root / "config" / "sources_seed.csv", newline="", encoding="utf-8-sig") as f:
        return {r["name"]: r for r in csv.DictReader(f)}


def test_admins_only(client):
    signup(client)
    for path in ("/api/admin/overview", "/api/admin/review", "/api/admin/sources", "/api/admin/users",
                 "/api/admin/analytics", "/api/admin/runs", "/api/admin/candidates"):
        assert client.get(path).status_code == 403, path


def test_overview(client):
    make_admin(client)
    o = client.get("/api/admin/overview").json()
    assert o["members"] == 1 and o["library_items"] == 3 and o["last_run"]["type"] == "daily"
    assert o["rows_to_fix"] == []


def test_review_queue_approve_and_reject(client, root):
    make_admin(client)
    client.app.state.svc.editor.edit(lambda st: [st.repo(C.Resource).update(r, needs_review=True, review_status="pending")
                                                 for r in ("RES-000001", "RES-000003")])
    q = client.get("/api/admin/review").json()
    assert q["total"] == 2 and q["items"][0]["id"] == "RES-000001"            # High impact first
    assert "High impact: always checked" in q["items"][0]["why_flagged"]
    assert client.post("/api/admin/resources/RES-000001/review", json={"action": "approve"}).json()["ok"]
    client.post("/api/admin/resources/RES-000003/review", json={"action": "reject"})
    assert client.get("/api/admin/review").json()["total"] == 0
    assert client.get("/api/resources/RES-000003").status_code == 404        # rejected = hidden
    res = {r.resource_id: r for r in content(root, C.Resource)}
    assert res["RES-000001"].review_status == "approved" and res["RES-000003"].is_active is False


def test_bulk_review(client, root):
    make_admin(client)
    client.app.state.svc.editor.edit(lambda st: [st.repo(C.Resource).update(r, needs_review=True, review_status="pending")
                                                 for r in ("RES-000001", "RES-000002", "RES-000003")])
    r = client.post("/api/admin/review/bulk", json={"ids": ["RES-000001", "RES-000002", "RES-999"], "action": "approve"})
    assert r.json()["updated"] == 2
    assert [x["id"] for x in client.get("/api/admin/review").json()["items"]] == ["RES-000003"]


def test_edit_resource_keeps_history(client, root):
    make_admin(client)
    r = client.put("/api/admin/resources/RES-000003", json={
        "synopsis": "Three hospitals diverted ambulances after ransomware hit their EHRs.",
        "impact": "High", "featured": True, "topic_ids": ["T05", "T02"]})
    assert r.status_code == 200 and set(r.json()["changed"]) == {"synopsis", "impact", "featured", "topic_ids"}
    d = client.get("/api/resources/RES-000003").json()
    assert d["synopsis"].startswith("Three hospitals diverted") and d["impact"] == "High" and d["featured"]
    assert {t["id"] for t in d["topics"]} == {"T05", "T02"}
    changes = [c for c in content(root, C.ItemChange) if c.resource_id == "RES-000003"]
    assert {c.field_changed for c in changes} == {"synopsis", "impact", "featured", "topic_ids"}
    res = {x.resource_id: x for x in content(root, C.Resource)}["RES-000003"]
    assert res.synopsis_model == "editor:admin@hospital.test" and res.review_status == "edited"
    links = [l for l in content(root, C.ResourceTopic) if l.resource_id == "RES-000003"]
    assert {l.assigned_by for l in links if l.topic_id == "T02"} == {"editor"}
    assert client.put("/api/admin/resources/RES-000003", json={"impact": "Huge"}).status_code == 422


def test_edits_wait_while_the_daily_run_writes(client, root):
    from app.storage.locks import FileLock

    make_admin(client)
    lock = FileLock(root / "data" / "content.xlsx")
    lock.acquire()
    try:
        r = client.post("/api/admin/resources/RES-000001/review", json={"action": "approve"})
        assert r.status_code == 409 and "daily library update" in r.json()["detail"]
    finally:
        lock.release()


def test_sources_add_disable_and_master_list(client, root):
    make_admin(client)
    r = client.post("/api/admin/sources", json={"name": "Texas Hospital Association", "homepage_url": "https://www.tha.org",
                                                "publisher_type": "association", "authority_score": 4,
                                                "frequency": "weekly", "topics_hint": "T01;T08"})
    sid = r.json()["source_id"]
    assert r.status_code == 201
    src = {x["source_id"]: x for x in client.get("/api/admin/sources").json()}
    assert src[sid]["active"] and src[sid]["method"] == "page" and src[sid]["health"] == "ok"
    row = seed_rows(root)["Texas Hospital Association"]          # the master list knows it too
    assert row["frequency"] == "weekly" and row["method_hint"] == "auto"
    assert client.post("/api/admin/sources", json={"name": "texas hospital association",
                                                   "homepage_url": "https://x.org"}).status_code == 409
    client.put(f"/api/admin/sources/{sid}", json={"active": False})
    assert {x["source_id"]: x for x in client.get("/api/admin/sources").json()}[sid]["health"] == "off"
    assert seed_rows(root)["Texas Hospital Association"]["method_hint"] == "manual"
    assert client.put(f"/api/admin/sources/{sid}", json={"frequency": "sometimes"}).status_code == 422


def test_candidates_approve_and_reject(client, root):
    make_admin(client)
    def add(st):
        st.repo(C.SourceCandidate).add({"url": "https://newsite.example.org/", "name": "New Site", "times_seen": 4,
                                        "suggested_topics": "T05", "authority_guess": 3, "status": "pending"})
        st.repo(C.SourceCandidate).add({"url": "https://spam.example.com/", "name": "Spam", "times_seen": 1,
                                        "authority_guess": 2, "status": "pending"})
    client.app.state.svc.editor.edit(add)
    cands = client.get("/api/admin/candidates").json()
    assert [c["name"] for c in cands] == ["New Site", "Spam"]          # most often seen first
    assert cands[0]["suggested_topics"][0]["id"] == "T05"
    r = client.post(f"/api/admin/candidates/{cands[0]['candidate_id']}", json={"action": "approve", "publisher_type": "research"})
    assert r.json()["source_id"]
    client.post(f"/api/admin/candidates/{cands[1]['candidate_id']}", json={"action": "reject"})
    assert client.get("/api/admin/candidates").json() == []
    assert any(x["name"] == "New Site" for x in client.get("/api/admin/sources").json())
    assert "New Site" in seed_rows(root)


def test_users_suspend_reset_and_roles(client):
    make_admin(client)
    admin_csrf = client.headers["X-CSRF-Token"]
    other = TestClient(client.app)
    signup(other, email="member@x.test")
    member_id = client.app.state.svc.activity.repo(A.User).first({"email": "member@x.test"}).user_id
    users = {u["email"]: u for u in client.get("/api/admin/users").json()}
    assert users["member@x.test"]["logins"] == 1 and not users["member@x.test"]["is_admin"]
    me = users["admin@hospital.test"]["user_id"]
    assert client.put(f"/api/admin/users/{me}", json={"is_admin": False}).status_code == 422
    client.put(f"/api/admin/users/{member_id}", json={"status": "suspended"})
    assert other.get("/api/auth/me").status_code == 401                         # signed out at once
    r = other.post("/api/auth/login", json={"email": "member@x.test", "password": PW})
    assert r.status_code == 403 and "suspended" in r.json()["detail"]
    client.put(f"/api/admin/users/{member_id}", json={"status": "active", "role_id": "R-CEO"})
    temp = client.post(f"/api/admin/users/{member_id}/reset-password").json()["temporary_password"]
    assert other.post("/api/auth/login", json={"email": "member@x.test", "password": PW}).status_code == 401
    assert other.post("/api/auth/login", json={"email": "member@x.test", "password": temp}).status_code == 200
    assert client.headers["X-CSRF-Token"] == admin_csrf


def test_invitation_only_members(root):
    """With sign-up switched off, administrators create accounts with a one-off password."""
    from app.config import AppConfig
    from app.main import create_app

    cfg = AppConfig.load(root=root, content_reload_seconds=0, ip_hash_salt="t")
    with TestClient(create_app(cfg)) as c:
        make_admin(c)
        cfg.settings["auth"]["allow_signup"] = False
        assert c.post("/api/auth/signup", json={"email": "x@y.test", "password": PW, "first_name": "A",
                                                "last_name": "B"}).status_code == 403
        assert c.get("/api/auth/signup-options").json()["allow_signup"] is False
        org = c.get("/api/admin/organizations").json()[0]["org_id"]
        r = c.post("/api/admin/users", json={"email": "New.Member@x.test", "first_name": "Nia", "last_name": "Moss",
                                             "role_id": "R-CNO", "org_id": org})
        assert r.status_code == 201
        temp = r.json()["temporary_password"]
        assert c.post("/api/admin/users", json={"email": "new.member@x.test", "first_name": "N",
                                                "last_name": "M"}).status_code == 409
        other = TestClient(c.app)
        ok = other.post("/api/auth/login", json={"email": "new.member@x.test", "password": temp})
        assert ok.status_code == 200 and ok.json()["user"]["role"]["name"] == "CNO"
        assert ok.json()["user"]["consent_tracking"] is False            # they choose in Account


def test_organizations(client):
    make_admin(client)
    orgs = client.get("/api/admin/organizations").json()
    assert orgs[0]["name"] == "Valley Hospital" and orgs[0]["members"] == 1
    oid = orgs[0]["org_id"]
    assert client.put(f"/api/admin/organizations/{oid}", json={"bed_size_band": "100-199", "ownership": "nonprofit",
                                                               "membership_status": "active"}).json()["ok"]
    assert client.put(f"/api/admin/organizations/{oid}", json={"ownership": "co-op"}).status_code == 422
    new = client.post("/api/admin/organizations", json={"name": "Hill Country Health", "state": "US-TX"}).json()
    assert new["org_id"].startswith("ORG-")


def test_analysis_request_delivery_notifies(client):
    make_admin(client)
    rid = client.post("/api/me/analysis-requests", json={"question": "How do our denial rates compare to peers?"}).json()["request_id"]
    rows = client.get("/api/admin/analysis-requests").json()
    assert rows[0]["request_id"] == rid and rows[0]["organization"] == "Valley Hospital"
    client.put(f"/api/admin/analysis-requests/{rid}", json={"status": "Delivered", "assigned_to": "Analyst A",
                                                            "deliverable_url": "https://example.org/answer"})
    notes = client.get("/api/me/notifications").json()["items"]
    assert notes[0]["type"] == "reply" and rid in notes[0]["message"]
    assert client.get("/api/me/analysis-requests").json()[0]["status"] == "Delivered"


def test_analytics_and_export(client):
    make_admin(client)
    client.get("/api/briefing")
    client.get("/api/resources/RES-000001", params={"ref": "briefing", "pos": 1})
    client.get("/api/search", params={"q": "zebra"})
    client.get("/api/search", params={"q": "ransomware"})
    a = client.get("/api/admin/analytics", params={"days": 30}).json()
    assert a["activity"]["weekly_active_users"] == 1 and a["activity"]["daily"][-1]["active_users"] == 1
    assert a["reading"]["top_items"][0]["id"] == "RES-000001"
    assert a["reading"]["briefing_click_through"] == 1.0
    assert ["zebra", 1] in a["searching"]["zero_result_queries"] and a["searching"]["zero_result_rate"] == 0.5
    assert a["reading"]["topics_by_role"]["CFO"][0][0] == "Policy & Regulation"
    x = client.get("/api/admin/analytics.xlsx")
    wb = load_workbook(io.BytesIO(x.content))
    assert "Zero results" in wb.sheetnames and wb["Top items"]["A2"].value == "RES-000001"


def test_runs_and_report(client, root):
    make_admin(client)
    (root / "reports" / "daily").mkdir(parents=True)
    (root / "reports" / "daily" / "2026-11-30.md").write_text(
        "# Daily update\n\n## Run RUN-000001: SUCCESS\nfirst\n\n## Run RUN-000009: PARTIAL\nsecond\n", encoding="utf-8")
    client.app.state.svc.editor.edit(lambda st: st.repo(C.IngestRun).add(
        {"run_id": "RUN-000009", "run_type": "daily", "status": "partial", "started_at": NOW,
         "finished_at": NOW, "report_path": "reports/daily/2026-11-30.md"}))
    runs = client.get("/api/admin/runs").json()
    assert runs[0]["run_id"] == "RUN-000009"
    rep = client.get("/api/admin/runs/RUN-000009/report").json()["markdown"]
    assert rep.startswith("## Run RUN-000009") and "first" not in rep
