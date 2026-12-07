"""Digest and alert emails, and the one-page brief (build step 12)."""

from __future__ import annotations

import io
from datetime import datetime, timedelta, timezone
from email import policy
from email.parser import BytesParser

from docx import Document

from app.schema import activity as A
from app.services.emails import EmailConfig, Emailer, digest_due, html_to_text
from test_api import NOW, client, root, signup  # noqa: F401  (fixtures)


def monday_after(t: datetime) -> datetime:
    d = t + timedelta(days=(7 - t.weekday()) % 7 or 7)
    return d.replace(hour=12, minute=0, second=0)


def user(**kw) -> A.User:
    return A.User(user_id="u1", email="a@x.test", timezone="America/Chicago", **kw)


def test_digest_schedule():
    mon = datetime(2026, 11, 30, 12, tzinfo=timezone.utc)      # Monday, 6 a.m. in Chicago
    tue, sat = mon + timedelta(days=1), mon + timedelta(days=5)
    assert digest_due(user(email_digest="weekly"), mon, None)
    assert not digest_due(user(email_digest="weekly"), tue, None)
    assert digest_due(user(email_digest="weekly"), tue, mon - timedelta(days=8))      # a Monday was missed
    assert not digest_due(user(email_digest="weekly"), mon, mon - timedelta(hours=2))  # already sent today
    assert digest_due(user(email_digest="daily"), tue, mon)
    assert not digest_due(user(email_digest="daily"), sat, mon)                       # weekdays only
    assert not digest_due(user(email_digest="off"), mon, None)
    assert not digest_due(A.User(user_id="u2", email=None, email_digest="weekly"), mon, None)


def test_html_to_text():
    t = html_to_text('<p>Hello <a href="http://x/y">there</a></p><ul><li>One</li></ul>')
    assert "there (http://x/y)" in t and "One" in t and "<" not in t


def read(path):
    with open(path, "rb") as f:
        return BytesParser(policy=policy.default).parse(f)


def emailer(c, now):
    svc = c.app.state.svc
    return Emailer(svc.cfg.root, svc.snap, svc.activity, EmailConfig.from_settings(svc.cfg.settings, svc.cfg.brand),
                   ranking=svc.cfg.ranking, now=now)


def test_weekly_digest_written_once(client, root):
    from app.schema import content as C

    signup(client)
    svc = client.app.state.svc
    uid = svc.activity.repo(A.User).first({"email": "pat@hospital.test"}).user_id
    svc.activity.repo(A.User).update(uid, email_digest="off")
    mon = monday_after(NOW)
    # (an edit reloads the library, and the running app then sends any digest due right now)
    svc.editor.edit(lambda st: [st.repo(C.Resource).update(r, published_to_app_at=mon - timedelta(days=1))
                                for r in ("RES-000001", "RES-000002")])   # new since last week
    svc.activity.repo(A.User).update(uid, email_digest="weekly", timezone="America/Chicago")
    ss = svc.activity.repo(A.SavedSearch).add({"user_id": uid, "name": "Ransomware", "query_text": "ransomware",
                                               "alert_frequency": "weekly"})
    svc.activity.repo(A.Notification).add({"user_id": uid, "type": "saved_search", "object_type": "query",
                                           "object_id": ss.saved_search_id, "message": "2 new items match “Ransomware”",
                                           "channel": "in_app"})
    out = emailer(client, mon).run()
    assert out.digests == 1 and out.alerts == 0
    msg = read(out.files[0])
    assert msg["To"] == "pat@hospital.test" and msg["X-LLH-Kind"] == "digest" and "Your week" in msg["Subject"]
    html = msg.get_body(("html",)).get_content()
    text = msg.get_body(("plain",)).get_content()
    assert "Medicare Program; FY 2028 Inpatient" in html and "What to do" in html
    assert "Deadlines in the next two weeks" not in html or "Comment" in html
    assert "2 new items match" in html                       # weekly saved search goes in the digest
    assert "Open your briefing" in text and "/account#emails" in text
    assert emailer(client, mon + timedelta(hours=3)).run().digests == 0   # once per day
    assert (root / "data" / "email_state.json").exists()


def test_alert_emails_follow_choices(client):
    signup(client)
    svc = client.app.state.svc
    users = svc.activity.repo(A.User)
    uid = users.first({"email": "pat@hospital.test"}).user_id
    users.update(uid, email_digest="off", alert_channels="in_app; email")
    searches = svc.activity.repo(A.SavedSearch)
    fast = searches.add({"user_id": uid, "name": "340B", "query_text": "340B", "alert_frequency": "instant"})
    slow = searches.add({"user_id": uid, "name": "Staffing", "query_text": "staffing", "alert_frequency": "weekly"})
    notes = svc.activity.repo(A.Notification)
    notes.add({"user_id": uid, "type": "policy_alert", "object_type": "resource", "object_id": "RES-000001",
               "message": "High impact: IPPS proposed rule", "channel": "in_app"})
    notes.add({"user_id": uid, "type": "saved_search", "object_type": "query", "object_id": fast.saved_search_id,
               "message": "New for “340B”: A 340B story", "channel": "in_app"})
    notes.add({"user_id": uid, "type": "saved_search", "object_type": "query", "object_id": slow.saved_search_id,
               "message": "New for “Staffing”: weekly-only", "channel": "in_app"})
    out = emailer(client, datetime.now(timezone.utc) + timedelta(minutes=1)).run()
    assert out.alerts == 1 and out.digests == 0
    html = read(out.files[0]).get_body(("html",)).get_content()
    assert "IPPS proposed rule" in html and "A 340B story" in html and "weekly-only" not in html
    assert "/item/RES-000001?ref=alert" in html
    assert emailer(client, datetime.now(timezone.utc) + timedelta(minutes=2)).run().alerts == 0   # nothing new
    users.update(uid, alert_channels="in_app")
    notes.add({"user_id": uid, "type": "policy_alert", "object_type": "resource", "object_id": "RES-000003",
               "message": "High impact: another", "channel": "in_app"})
    assert emailer(client, datetime.now(timezone.utc) + timedelta(minutes=3)).run().alerts == 0   # email alerts off


def test_email_preview_and_admin_outbox(client):
    signup(client)
    r = client.get("/api/me/email-preview")
    assert r.status_code == 200 and "Medicare Program" in r.text
    assert "default-src 'none'" in r.headers["content-security-policy"]
    svc = client.app.state.svc
    uid = svc.activity.repo(A.User).first({"email": "pat@hospital.test"}).user_id
    svc.activity.repo(A.User).update(uid, is_admin=True, email_digest="weekly")
    emailer(client, monday_after(NOW)).run()
    box = client.get("/api/admin/outbox").json()
    assert box[0]["kind"] == "digest" and box[0]["to"] == "pat@hospital.test"
    page = client.get(f"/api/admin/outbox/{box[0]['id']}")
    assert page.status_code == 200 and "Open your briefing" in page.text
    assert client.get("/api/admin/outbox/2026-01-01/..%2F..%2Fdata%2Fauth.sqlite").status_code == 404


def test_brief_from_items_and_collection(client):
    signup(client)
    b = client.get("/api/me/brief", params={"ids": ["RES-000003", "RES-000001"]}).json()
    assert [x["id"] for x in b["items"]] == ["RES-000001", "RES-000003"]          # High impact first
    assert b["prepared_for"] == "Valley Hospital" and b["fits_one_page"] is True
    assert b["items"][0]["dates"][0]["label"] == "Comments due"
    col = client.post("/api/me/collections", json={"name": "Board packet March"}).json()["collection_id"]
    client.post("/api/me/saved", json={"object_type": "resource", "object_id": "RES-000001", "collection_id": col})
    b2 = client.get("/api/me/brief", params={"collection_id": col}).json()
    assert b2["title"] == "Board packet March" and len(b2["items"]) == 1
    r = client.get("/api/me/brief.docx", params={"collection_id": col})
    assert r.status_code == 200 and "Board-packet-March" in r.headers["content-disposition"]
    doc = Document(io.BytesIO(r.content))
    text = "\n".join(p.text for p in doc.paragraphs)
    assert "Board packet March" in text and "Medicare Program; FY 2028" in text and "What to do:" in text
    assert "Comments due" in text and "for Valley Hospital" in text
    assert "https://fr.test/ipps" in [rel.target_ref for rel in doc.part.rels.values() if rel.is_external]
    kinds = [e.event_type for e in client.app.state.svc.activity.repo(A.ActivityEvent).list()]
    assert "export_brief" in kinds
    other = client.post("/api/me/collections", json={"name": "Empty"}).json()["collection_id"]
    assert client.get("/api/me/brief", params={"collection_id": other}).status_code == 422
