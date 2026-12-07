"""Ranking engine and briefing (build step 7). Uses the temporary library from test_api."""

from __future__ import annotations

from datetime import timedelta

from app.schema import activity as A
from app.schema import content as C
from app.services.activity import now
from app.services.ranking import Ranker, merged_config

from test_api import NOW, PW, client, root, signup  # noqa: F401  (fixtures)


def ranker(c, email="pat@hospital.test") -> Ranker:
    svc = c.app.state.svc
    user = svc.activity.repo(A.User).first({"email": email})
    return Ranker(svc.snap, svc.activity, user, now=now(), config=svc.cfg.ranking,
                  since=NOW - timedelta(days=14))


def test_config_merge_keeps_defaults():
    cfg = merged_config({"weights": {"impact": 0.5}, "deadline_window_days": 10})
    assert cfg["weights"]["impact"] == 0.5 and cfg["weights"]["recency"] == 0.30
    assert cfg["deadline_window_days"] == 10 and cfg["penalties"]["already_read"] == 0.5


def test_briefing_puts_the_right_item_first(client):
    signup(client)          # CFO in Texas, acute care hospital; follows T03, T10, T01
    b = client.get("/api/briefing").json()
    top = b["headlines"][0]
    assert top["id"] == "RES-000001"
    reasons = " | ".join(top["why"]["reasons"])
    for expected in ("You follow", "Relevant to your role (CFO)", "High impact", "Comment deadline in 20 days",
                     "New since your last visit"):
        assert expected in reasons, reasons
    ids = [h["id"] for h in b["headlines"]]
    assert "RES-000002" not in ids                  # same story as the top item: shown once
    assert top["also_reported_by"] == 1
    assert b["stats"]["new_since_last_visit"] == 2 and b["stats"]["deadlines_next_30_days"] == 1
    assert b["policy_watch"] == []                   # the only rule is already the top headline
    assert b["upcoming"]["deadlines"][0]["type"] == "comment"
    assert b["for_your_role"] == [] or b["for_your_role"][0]["id"] != "RES-000001"   # not repeated
    assert b["first_visit"] is True and "14 days" in b["first_visit_note"]
    steps = {s["key"]: s["done"] for s in b["onboarding"]["steps"]}
    assert steps == {"topics": True, "emails": False, "save": False, "calendar": False}
    assert b["week_of"] <= now().date().isoformat()
    kinds = [e.event_type for e in client.app.state.svc.activity.repo(A.ActivityEvent).list()]
    assert "briefing_view" in kinds


def test_other_states_are_pushed_down(client):
    signup(client)
    rk = ranker(client)
    base = dict(title="Staffing law", published_at=NOW, published_to_app_at=NOW, impact="High",
                is_active=True)
    tx = rk.score(C.Resource(resource_id="X-1", jurisdiction="US-TX", **base))
    ca = rk.score(C.Resource(resource_id="X-2", jurisdiction="US-CA", **base))
    fed = rk.score(C.Resource(resource_id="X-3", jurisdiction="US-Federal", **base))
    assert ca.score < 0.3 * tx.score and fed.score == tx.score
    assert "Applies in Texas" in tx.reasons


def test_already_read_and_thumbs_down(client):
    signup(client)
    before = ranker(client).score(client.app.state.svc.snap.resources["RES-000003"]).score
    d = client.get("/api/resources/RES-000003").json()
    assert "You've opened this before" not in d["why"]["reasons"]      # not on the first open
    again = client.get("/api/resources/RES-000003").json()
    assert "You've opened this before" in again["why"]["reasons"]
    after = ranker(client).score(client.app.state.svc.snap.resources["RES-000003"]).score
    assert abs(after - before * 0.5) < 0.05     # interest in the topic adds a little back
    client.post("/api/me/feedback", json={"object_type": "resource", "object_id": "RES-000003",
                                          "rating": "down", "reason": "not_relevant"})
    assert ranker(client).score(client.app.state.svc.snap.resources["RES-000003"]).score < after


def test_trending_with_peers(client):
    for i in (1, 2):
        signup(client, email=f"cfo{i}@x.test")
        client.get("/api/resources/RES-000003", params={"ref": "library"})
        client.post("/api/auth/logout")
    signup(client, email="me@x.test")
    b = client.get("/api/briefing").json()
    trend = b["trending_with_peers"] or [x for x in b["hot_this_week"] + b["headlines"]
                                         if x["id"] == "RES-000003"]
    ids = [x["id"] for sec in ("headlines", "hot_this_week", "trending_with_peers") for x in b[sec]]
    assert "RES-000003" in ids
    why = client.get("/api/resources/RES-000003/why").json()
    assert "Read by 2 other members in your role (CFO) in the last two weeks" in why["reasons"]
    assert why["parts"]["peer_popularity"] > 0
    assert trend


def test_for_you_sort_and_why(client):
    signup(client)
    r = client.get("/api/resources", params={"sort": "for_you"}).json()
    assert r["sort"] == "for_you" and r["items"][0]["id"] == "RES-000001"
    assert all("why" in x for x in r["items"])
    # the duplicate copy is kept in the full list but ranked lower
    order = [x["id"] for x in r["items"]]
    assert order.index("RES-000002") > order.index("RES-000001")


def test_onboarding_progress_and_dismiss(client):
    signup(client)
    client.post("/api/me/saved", json={"object_type": "resource", "object_id": "RES-000001"})
    client.put("/api/me/preferences", json={"onboarding_state": "emails_chosen"})
    steps = {s["key"]: s["done"] for s in client.get("/api/briefing").json()["onboarding"]["steps"]}
    assert steps["save"] and steps["emails"]
    client.put("/api/me/preferences", json={"onboarding_state": "dismissed"})
    assert client.get("/api/briefing").json()["onboarding"] is None


def test_long_absence_groups_new_items_by_topic(client, monkeypatch):
    import app.api.briefing as B

    signup(client)
    monkeypatch.setattr(B, "LONG_ABSENCE_NEW_ITEMS", 1)
    groups = client.get("/api/briefing").json()["new_by_topic"]
    assert groups and groups[0]["id"] == "T01" and groups[0]["count"] == 2
