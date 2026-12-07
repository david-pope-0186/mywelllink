"""Research assistant (build step 10) with a fake Claude: no network, no cost."""

from __future__ import annotations

import time
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app.config import AppConfig
from app.main import create_app
from app.schema import CONTENT_MODELS
from app.schema import activity as A
from app.schema import content as C
from app.services.research import looks_like_phi
from app.storage import ExcelStore
from test_api import client as _unused, root, signup  # noqa: F401  (fixtures)

ANSWER = {
    "answer": "CMS proposed a 2.4% inpatient rate update [1]. Comments are due in January [1]. "
              "A new transparency study found gaps in posted prices [2].",
    "key_takeaways": ["Rates rise 2.4% [1]", "Price transparency gaps persist [2]"],
    "what_to_do": "Ask finance to model the update and comment by the deadline.",
    "caveats": None,
    "citations": [
        {"n": 1, "title": "IPPS proposed rule", "url": "https://fr.test/ipps", "publisher": "CMS", "published_date": None},
        {"n": 2, "title": "Hospital price transparency study", "url": "https://research.example.org/pt-study",
         "publisher": "Example Institute", "published_date": "2026-11-20"},
        {"n": 3, "title": "Bad link", "url": "javascript:alert(1)", "publisher": "x", "published_date": None},
    ],
}


class FakeClaude:
    def __init__(self, answer=ANSWER, fail=False):
        self.answer, self.fail, self.calls = answer, fail, []
        self.messages = SimpleNamespace(create=self.create)

    def create(self, **kw):
        self.calls.append(kw)
        if self.fail:
            raise RuntimeError("boom")
        usage = SimpleNamespace(input_tokens=20_000, output_tokens=800, cache_creation_input_tokens=0,
                                cache_read_input_tokens=0, server_tool_use=SimpleNamespace(web_search_requests=3))
        return SimpleNamespace(content=[SimpleNamespace(type="tool_use", name="record_answer", input=self.answer, id="x")],
                               stop_reason="tool_use", usage=usage)


def make_client(root, fake, **settings):
    cfg = AppConfig.load(root=root, content_reload_seconds=0, ip_hash_salt="t",
                         research_client_factory=lambda: fake,
                         research_page_fetcher=lambda url: {"title": "Price transparency gaps in US hospitals",
                                                            "description": "A study of 2,000 hospitals' posted prices.",
                                                            "published": None})
    cfg.settings["llm"].update(settings)
    return TestClient(create_app(cfg))


def wait_done(c, rid, timeout=10):
    end = time.time() + timeout
    while time.time() < end:
        r = c.get(f"/api/research/{rid}").json()
        if r["status"] in ("done", "failed"):
            return r
        time.sleep(0.1)
    raise AssertionError("research did not finish")


def test_phi_check():
    assert looks_like_phi("Patient MRN 12345 was readmitted") == "a medical record number"
    assert looks_like_phi("What is the DOB field rule") == "a date of birth"
    assert looks_like_phi("Mr. Smith was admitted twice in May") == "a named patient"
    assert looks_like_phi("SSN 123-45-6789") == "a Social Security number"
    assert looks_like_phi("What changed in the 2027 OPPS rule for hospital outpatient payment?") is None


def test_ask_answer_and_notify(root):
    fake = FakeClaude()
    with make_client(root, fake) as c:
        signup(c)
        q = c.get("/api/search", params={"q": "zebra migration"}).json()["query_id"]
        r = c.post("/api/research", json={"question": "What is changing in Medicare inpatient payment for 2028?",
                                          "scope": {"jurisdiction": "Texas", "topics": ["T01"]}, "query_id": q})
        assert r.status_code == 202 and r.json()["status"] == "queued"
        res = wait_done(c, r.json()["request_id"])
        assert res["answer"].startswith("CMS proposed") and len(res["citations"]) == 2   # bad link dropped
        assert res["citations"][0]["in_library"] == "RES-000001"                         # already in the library
        assert res["citations"][1]["in_library"] is None
        assert "AI-generated" in res["disclaimer"]
        prompt = fake.calls[0]["messages"][0]["content"]
        assert "Today is" in prompt and "Texas" in prompt and "Policy & Regulation" in prompt
        assert fake.calls[0]["tools"][0]["type"] == "web_search_20250305"
        svc = c.app.state.svc
        row = svc.activity.repo(A.LLMSearchRequest).get(res["request_id"])
        assert row.sources_found == 2 and row.cost_usd == round((20_000 * 4 + 800 * 20) / 1e6 + 0.03, 4)
        assert svc.activity.repo(A.Query).get(q).escalated_to_llm is True
        notes = c.get("/api/me/notifications").json()["items"]
        assert notes[0]["type"] == "research_done" and notes[0]["object_id"] == res["request_id"]
        assert c.get("/api/research").json()[0]["status"] == "done"
        assert c.post(f"/api/research/{res['request_id']}/rate", json={"rating": "up"}).json()["ok"]


def test_guardrails(root):
    with make_client(root, FakeClaude(), research_daily_limit_per_user=1, research_monthly_cap_usd=0.05) as c:
        signup(c)
        r = c.post("/api/research", json={"question": "Patient MRN 4471 was readmitted, what penalty applies?"})
        assert r.status_code == 422 and "patient" in r.json()["detail"].lower()
        r = c.post("/api/research", json={"question": "How do hospitals report workplace violence in 2027?"})
        wait_done(c, r.json()["request_id"])
        again = c.post("/api/research", json={"question": "Another long enough question about staffing ratios?"})
        assert again.status_code == 429
        assert c.get("/api/research/limits").json()["asked_today"] == 1
    # spending over the monthly cap stops everyone and tells the administrator
    with make_client(root, FakeClaude(), research_monthly_cap_usd=0.05) as c:
        c.post("/api/auth/login", json={"email": "pat@hospital.test", "password": "correct horse battery"})
        c.headers["X-CSRF-Token"] = c.get("/api/auth/me").json()["csrf_token"]
        r = c.post("/api/research", json={"question": "What is the 2027 physician fee schedule conversion factor?"})
        assert r.status_code == 503
    assert list((root / "outbox").glob("*research-cap.eml"))


def test_failed_research_does_not_count(root):
    with make_client(root, FakeClaude(fail=True), research_daily_limit_per_user=1) as c:
        signup(c)
        r = c.post("/api/research", json={"question": "What changed for 340B contract pharmacies this month?"})
        assert wait_done(c, r.json()["request_id"])["status"] == "failed"
        assert c.get("/api/research/limits").json()["asked_today"] == 0


def test_save_citation_to_library(root):
    with make_client(root, FakeClaude()) as c:
        signup(c)
        rid = c.post("/api/research", json={"question": "What did recent studies find on price transparency?"}).json()["request_id"]
        wait_done(c, rid)
        out = c.post(f"/api/research/{rid}/save", json={"citations": [1, 2]}).json()
        assert out["saved"] == 1 and out["already_in_library"] == 1 and out["queued"] == 0
        new_id = out["resource_ids"]["https://research.example.org/pt-study"]
        d = c.get(f"/api/resources/{new_id}").json()
        assert d["title"] == "Price transparency gaps in US hospitals"           # from the page itself
        assert d["provenance"]["collection_method"] == "llm_user_search" and d["needs_review"] is True
        assert d["source"]["id"] == "SRC-WEB"
        # visible straight away, and marked as saved from research on the answer
        assert c.get(f"/api/research/{rid}").json()["citations"][1]["in_library"] == new_id
        again = c.post(f"/api/research/{rid}/save", json={"citations": [2]}).json()
        assert again["saved"] == 0 and again["already_in_library"] == 1
    s = ExcelStore(root / "data" / "content.xlsx", CONTENT_MODELS, readonly=True)
    try:
        res = s.repo(C.Resource).get(new_id)
        assert res.review_status == "pending"
        assert {l.assigned_by for l in s.repo(C.ResourceTopic).list({"resource_id": new_id})} <= {"llm_search"}
        cand = s.repo(C.SourceCandidate).list()
        assert [x.url for x in cand] == ["https://research.example.org/"]   # new site for the admin to review
    finally:
        s.close()


def test_save_waits_when_the_daily_run_holds_the_library(root):
    from app.storage.locks import FileLock

    with make_client(root, FakeClaude()) as c:
        signup(c)
        rid = c.post("/api/research", json={"question": "What did recent studies find on price transparency?"}).json()["request_id"]
        wait_done(c, rid)
        lock = FileLock(root / "data" / "content.xlsx")
        lock.acquire()
        try:
            out = c.post(f"/api/research/{rid}/save", json={"citations": [2]}).json()
        finally:
            lock.release()
        assert out["queued"] == 1 and out["saved"] == 0
    raw = list((root / "data" / "raw").glob("*/SRC-WEB/*.json"))
    assert len(raw) == 1                      # waiting for the next daily run


def test_other_people_cannot_see_my_questions(root):
    with make_client(root, FakeClaude()) as c:
        signup(c, email="a@x.test")
        rid = c.post("/api/research", json={"question": "What is new in hospital at home waivers?"}).json()["request_id"]
        wait_done(c, rid)
        c.post("/api/auth/logout")
        signup(c, email="b@x.test")
        assert c.get(f"/api/research/{rid}").status_code == 404
        assert c.post(f"/api/research/{rid}/save", json={"citations": [2]}).status_code == 404
