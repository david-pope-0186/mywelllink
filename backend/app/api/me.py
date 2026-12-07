"""The signed-in user's own things: preferences, saved items, collections, saved searches,
notifications, feedback, browser-reported activity, analysis requests, their data."""

from __future__ import annotations

import json
import re
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel, Field

from app.schema import activity as A
from app.schema.lookups import LOOKUPS
from app.services.activity import CLIENT_EVENTS, now

from .auth import normalize_state
from .deps import CSRF_COOKIE, SESSION_COOKIE, Ctx, Services, current_user, svc
from .serialize import event_row, policy_row, report_row, resource_card, user_profile

router = APIRouter(prefix="/api/me", tags=["me"])
SAVABLE = ("resource", "policy", "event", "report")


def _join(values: list[str] | None) -> str | None:
    return "; ".join(dict.fromkeys(v.strip() for v in values if v.strip())) if values else None


# ---- preferences ------------------------------------------------------------------------------
class Preferences(BaseModel):
    first_name: str | None = Field(None, max_length=80)
    last_name: str | None = Field(None, max_length=80)
    job_title: str | None = Field(None, max_length=120)
    role_id: str | None = None
    seniority: str | None = None
    state: str | None = None
    preferred_topics: list[str] | None = None
    preferred_types: list[str] | None = None
    followed_states: list[str] | None = None
    email_digest: str | None = None
    alert_channels: list[Literal["in_app", "email"]] | None = None
    timezone: str | None = Field(None, max_length=60)
    onboarding_state: str | None = None
    consent_tracking: bool | None = None


@router.get("/preferences")
def get_preferences(ctx: Ctx = Depends(current_user), s: Services = Depends(svc)):
    return user_profile(s, ctx.user)


@router.put("/preferences")
def put_preferences(body: Preferences, ctx: Ctx = Depends(current_user), s: Services = Depends(svc)):
    snap = s.snap
    sent = body.model_dump(exclude_unset=True)
    changes: dict[str, Any] = {}
    for k, v in sent.items():
        if k == "role_id" and v and v not in snap.roles:
            raise HTTPException(422, f"Unknown role {v!r}")
        if k == "preferred_topics" and v and set(v) - set(snap.topics):
            raise HTTPException(422, f"Unknown topic(s) {sorted(set(v) - set(snap.topics))}")
        if k == "preferred_types" and v and set(v) - set(snap.types):
            raise HTTPException(422, f"Unknown resource type(s) {sorted(set(v) - set(snap.types))}")
        if k in ("seniority", "email_digest", "onboarding_state") and v and v not in LOOKUPS[k]:
            raise HTTPException(422, f"{k} must be one of {LOOKUPS[k]}")
        if k == "state":
            v = normalize_state(v)
        if k == "followed_states":
            v = _join([normalize_state(x) for x in v or []])
        elif isinstance(v, list):
            v = _join(v)
        changes[k] = v
    if "consent_tracking" in changes and changes["consent_tracking"] != bool(ctx.user.consent_tracking):
        changes["consent_at"] = now()
    if changes:
        user = s.activity.repo(A.User).update(ctx.user.user_id, **changes)
        # log after the change so turning tracking on is itself recorded
        s.log.event(user, ctx.session_id, "preference_change",
                    metadata={"fields": sorted(k for k in sent if k != "consent_at")})
        if "onboarding_state" in changes:
            s.log.event(user, ctx.session_id, "onboarding_step_complete",
                        metadata={"state": changes["onboarding_state"]})
        return user_profile(s, user)
    return user_profile(s, ctx.user)


# ---- saved items and collections -------------------------------------------------------------
class SaveBody(BaseModel):
    object_type: Literal["resource", "policy", "event", "report"]
    object_id: str = Field(max_length=40)
    collection_id: str | None = None
    note: str | None = Field(None, max_length=1000)


def _object_exists(s: Services, kind: str, oid: str) -> bool:
    snap = s.snap
    if kind == "resource":
        r = snap.resources.get(oid)
        return r is not None and r.is_active is not False
    if kind == "policy":
        return any(p.policy_id == oid for p in snap.policies)
    if kind == "event":
        return any(e.event_id == oid for e in snap.events)
    return any(x.report_id == oid for x in snap.reports)


def _own_collection(s: Services, ctx: Ctx, collection_id: str) -> A.Collection:
    c = s.activity.repo(A.Collection).get(collection_id)
    if c is None or c.user_id != ctx.user.user_id:
        raise HTTPException(404, "Collection not found.")
    return c


def _describe(s: Services, ctx: Ctx, item: A.SavedItem) -> dict[str, Any]:
    snap = s.snap
    obj: Any = None
    if item.object_type == "resource" and item.object_id in snap.resources:
        obj = resource_card(snap, snap.resources[item.object_id], ctx.since)
    elif item.object_type == "policy":
        p = next((p for p in snap.policies if p.policy_id == item.object_id), None)
        obj = policy_row(snap, p, ctx.since) if p else None
    elif item.object_type == "event":
        e = next((e for e in snap.events if e.event_id == item.object_id), None)
        obj = event_row(snap, e) if e else None
    elif item.object_type == "report":
        x = next((x for x in snap.reports if x.report_id == item.object_id), None)
        obj = report_row(x) if x else None
    return {"object_type": item.object_type, "object_id": item.object_id,
            "collection_id": item.collection_id, "saved_at": item.saved_at, "note": item.note,
            "item": obj, "available": obj is not None}


@router.get("/saved")
def saved(collection_id: str | None = None, ctx: Ctx = Depends(current_user), s: Services = Depends(svc)):
    where: dict[str, Any] = {"user_id": ctx.user.user_id}
    if collection_id:
        _own_collection(s, ctx, collection_id)
        where["collection_id"] = collection_id
    rows = s.activity.repo(A.SavedItem).list(where, order_by="saved_at", descending=True)
    return {"total": len(rows), "items": [_describe(s, ctx, x) for x in rows]}


@router.post("/saved", status_code=201)
def save(body: SaveBody, ctx: Ctx = Depends(current_user), s: Services = Depends(svc)):
    if not _object_exists(s, body.object_type, body.object_id):
        raise HTTPException(404, "Item not found.")
    if body.collection_id:
        _own_collection(s, ctx, body.collection_id)
    row, created = s.activity.repo(A.SavedItem).upsert({
        "user_id": ctx.user.user_id, "object_type": body.object_type, "object_id": body.object_id,
        "collection_id": body.collection_id, "note": body.note, "saved_at": now()})
    if created:
        s.log.event(ctx.user, ctx.session_id, "save_item", object_type=body.object_type,
                    object_id=body.object_id)
    return _describe(s, ctx, row)


@router.delete("/saved/{object_type}/{object_id}")
def unsave(object_type: str, object_id: str, ctx: Ctx = Depends(current_user), s: Services = Depends(svc)):
    if s.activity.repo(A.SavedItem).delete((ctx.user.user_id, object_type, object_id)):
        s.log.event(ctx.user, ctx.session_id, "unsave_item", object_type=object_type, object_id=object_id)
    return {"ok": True}


class CollectionBody(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    shared_with_org: bool = False


@router.get("/collections")
def collections(ctx: Ctx = Depends(current_user), s: Services = Depends(svc)):
    saved_rows = s.activity.repo(A.SavedItem).list({"user_id": ctx.user.user_id})
    rows = s.activity.repo(A.Collection).list({"user_id": ctx.user.user_id}, order_by="created_at")
    return [{"collection_id": c.collection_id, "name": c.name, "shared_with_org": bool(c.shared_with_org),
             "items": sum(1 for x in saved_rows if x.collection_id == c.collection_id),
             "created_at": c.created_at} for c in rows]


@router.post("/collections", status_code=201)
def create_collection(body: CollectionBody, ctx: Ctx = Depends(current_user), s: Services = Depends(svc)):
    c = s.activity.repo(A.Collection).add({"user_id": ctx.user.user_id, "name": body.name.strip(),
                                           "shared_with_org": body.shared_with_org})
    return {"collection_id": c.collection_id, "name": c.name, "shared_with_org": bool(c.shared_with_org)}


@router.put("/collections/{collection_id}")
def rename_collection(collection_id: str, body: CollectionBody, ctx: Ctx = Depends(current_user),
                      s: Services = Depends(svc)):
    _own_collection(s, ctx, collection_id)
    c = s.activity.repo(A.Collection).update(collection_id, name=body.name.strip(),
                                             shared_with_org=body.shared_with_org)
    return {"collection_id": c.collection_id, "name": c.name, "shared_with_org": bool(c.shared_with_org)}


@router.delete("/collections/{collection_id}")
def delete_collection(collection_id: str, ctx: Ctx = Depends(current_user), s: Services = Depends(svc)):
    """Deletes the list; its items stay saved, just not in a list."""
    _own_collection(s, ctx, collection_id)
    repo = s.activity.repo(A.SavedItem)
    for x in repo.list({"user_id": ctx.user.user_id, "collection_id": collection_id}):
        repo.update(x.key(), collection_id=None)
    s.activity.repo(A.Collection).delete(collection_id)
    return {"ok": True}


# ---- saved searches ------------------------------------------------------------------------
class SavedSearchBody(BaseModel):
    name: str | None = Field(None, max_length=120)
    query_text: str | None = Field(None, max_length=300)
    filters: dict[str, Any] = {}
    alert_frequency: str = "weekly"


@router.get("/saved-searches")
def saved_searches(ctx: Ctx = Depends(current_user), s: Services = Depends(svc)):
    rows = s.activity.repo(A.SavedSearch).list({"user_id": ctx.user.user_id}, order_by="created_at")
    return [{"saved_search_id": x.saved_search_id, "name": x.name, "query_text": x.query_text,
             "filters": json.loads(x.filters_json) if x.filters_json else {},
             "alert_frequency": x.alert_frequency, "last_sent_at": x.last_sent_at} for x in rows]


@router.post("/saved-searches", status_code=201)
def create_saved_search(body: SavedSearchBody, ctx: Ctx = Depends(current_user), s: Services = Depends(svc)):
    if body.alert_frequency not in LOOKUPS["alert_frequency"]:
        raise HTTPException(422, f"alert_frequency must be one of {LOOKUPS['alert_frequency']}")
    if not (body.query_text or body.filters):
        raise HTTPException(422, "A saved search needs words or filters.")
    x = s.activity.repo(A.SavedSearch).add({
        "user_id": ctx.user.user_id, "name": body.name or body.query_text,
        "query_text": body.query_text, "filters_json": json.dumps(body.filters) if body.filters else None,
        "alert_frequency": body.alert_frequency})
    s.log.event(ctx.user, ctx.session_id, "alert_create", object_type="query", object_id=x.saved_search_id)
    return {"saved_search_id": x.saved_search_id}


class SavedSearchUpdate(BaseModel):
    name: str | None = Field(None, max_length=120)
    alert_frequency: str | None = None


@router.put("/saved-searches/{saved_search_id}")
def update_saved_search(saved_search_id: str, body: SavedSearchUpdate, ctx: Ctx = Depends(current_user),
                        s: Services = Depends(svc)):
    repo = s.activity.repo(A.SavedSearch)
    x = repo.get(saved_search_id)
    if x is None or x.user_id != ctx.user.user_id:
        raise HTTPException(404, "Saved search not found.")
    changes = body.model_dump(exclude_unset=True, exclude_none=True)
    if "alert_frequency" in changes and changes["alert_frequency"] not in LOOKUPS["alert_frequency"]:
        raise HTTPException(422, f"alert_frequency must be one of {LOOKUPS['alert_frequency']}")
    if changes:
        repo.update(saved_search_id, **changes)
    return {"ok": True}


@router.delete("/saved-searches/{saved_search_id}")
def delete_saved_search(saved_search_id: str, ctx: Ctx = Depends(current_user), s: Services = Depends(svc)):
    repo = s.activity.repo(A.SavedSearch)
    x = repo.get(saved_search_id)
    if x is None or x.user_id != ctx.user.user_id:
        raise HTTPException(404, "Saved search not found.")
    repo.delete(saved_search_id)
    return {"ok": True}


# ---- notifications -------------------------------------------------------------------------
@router.get("/notifications")
def notifications(unread_only: bool = False, ctx: Ctx = Depends(current_user), s: Services = Depends(svc)):
    where: dict[str, Any] = {"user_id": ctx.user.user_id, "channel": ("in_app", None)}
    if unread_only:
        where["read_at"] = None
    rows = s.activity.repo(A.Notification).list(where, order_by="created_at", descending=True, limit=100)
    return {"unread": sum(1 for x in rows if x.read_at is None),
            "items": [{"notification_id": x.notification_id, "type": x.type, "message": x.message,
                       "object_type": x.object_type, "object_id": x.object_id,
                       "created_at": x.created_at, "read_at": x.read_at} for x in rows]}


@router.post("/notifications/{notification_id}/read")
def read_notification(notification_id: str, ctx: Ctx = Depends(current_user), s: Services = Depends(svc)):
    repo = s.activity.repo(A.Notification)
    x = repo.get(notification_id)
    if x is None or x.user_id != ctx.user.user_id:
        raise HTTPException(404, "Notification not found.")
    if x.read_at is None:
        repo.update(notification_id, read_at=now())
        s.log.event(ctx.user, ctx.session_id, "notification_open", object_type="notification",
                    object_id=notification_id)
    return {"ok": True}


@router.post("/notifications/read-all")
def read_all(ctx: Ctx = Depends(current_user), s: Services = Depends(svc)):
    repo = s.activity.repo(A.Notification)
    t = now()
    rows = repo.list({"user_id": ctx.user.user_id, "read_at": None})
    for x in rows:
        repo.update(x.notification_id, read_at=t)
    return {"ok": True, "marked": len(rows)}


# ---- feedback and browser-reported activity --------------------------------------------------
class FeedbackBody(BaseModel):
    object_type: Literal["resource", "policy", "event", "report", "query"]
    object_id: str = Field(max_length=40)
    rating: Literal["up", "down"]
    reason: str | None = None
    comment: str | None = Field(None, max_length=2000)


@router.post("/feedback", status_code=201)
def feedback(body: FeedbackBody, ctx: Ctx = Depends(current_user), s: Services = Depends(svc)):
    if body.reason and body.reason not in LOOKUPS["feedback_reason"]:
        raise HTTPException(422, f"reason must be one of {[x for x in LOOKUPS['feedback_reason'] if x]}")
    s.activity.repo(A.Feedback).add({
        "user_id": ctx.user.user_id, "object_type": body.object_type, "object_id": body.object_id,
        "rating": body.rating, "reason": body.reason or None, "comment": body.comment, "timestamp": now()})
    s.log.event(ctx.user, ctx.session_id, "feedback", object_type=body.object_type,
                object_id=body.object_id, metadata={"rating": body.rating})
    return {"ok": True}


class ActivityBody(BaseModel):
    event_type: str
    object_type: str | None = None
    object_id: str | None = Field(None, max_length=40)
    page: str | None = Field(None, max_length=200)
    referrer_component: str | None = None
    position_in_list: int | None = Field(None, ge=0, le=10000)
    dwell_sec: int | None = Field(None, ge=0, le=86400)
    scroll_depth_pct: int | None = Field(None, ge=0, le=100)
    metadata: dict[str, Any] | None = None


@router.post("/activity", status_code=202)
def activity(body: ActivityBody, ctx: Ctx = Depends(current_user), s: Services = Depends(svc)):
    """Things only the browser knows: page views, outbound clicks, reading to the end..."""
    if body.event_type not in CLIENT_EVENTS:
        raise HTTPException(422, f"event_type must be one of {sorted(CLIENT_EVENTS)}")
    if body.event_type == "page_view":
        s.log.touch_visit(ctx.session_id, page=body.page or "/")
    if body.event_type == "search_result_click" and body.metadata and body.object_id:
        qid = str(body.metadata.get("query_id") or "")
        if qid:
            s.log.result_click(ctx.user, qid, body.object_id)
    s.log.event(ctx.user, ctx.session_id, body.event_type, object_type=body.object_type,
                object_id=body.object_id, page=body.page, referrer=body.referrer_component,
                position=body.position_in_list, dwell_sec=body.dwell_sec,
                scroll_depth_pct=body.scroll_depth_pct, metadata=body.metadata)
    return {"ok": True}


# ---- custom analysis requests (Reports & Benchmarks page) ------------------------------------
class AnalysisBody(BaseModel):
    question: str = Field(min_length=10, max_length=3000)
    category: str | None = None


@router.get("/analysis-requests")
def analysis_requests(ctx: Ctx = Depends(current_user), s: Services = Depends(svc)):
    rows = s.activity.repo(A.AnalysisRequest).list({"user_id": ctx.user.user_id},
                                                   order_by="created_at", descending=True)
    return [{"request_id": x.request_id, "question": x.question, "category": x.category,
             "status": x.status, "created_at": x.created_at, "delivered_at": x.delivered_at,
             "deliverable_url": x.deliverable_url} for x in rows]


@router.post("/analysis-requests", status_code=201)
def create_analysis_request(body: AnalysisBody, ctx: Ctx = Depends(current_user), s: Services = Depends(svc)):
    if body.category and body.category not in LOOKUPS["report_category"]:
        raise HTTPException(422, f"category must be one of {LOOKUPS['report_category']}")
    x = s.activity.repo(A.AnalysisRequest).add({
        "user_id": ctx.user.user_id, "org_id": ctx.user.org_id, "question": body.question.strip(),
        "category": body.category, "status": "Received"})
    s.log.event(ctx.user, ctx.session_id, "analysis_request", object_id=x.request_id)
    return {"request_id": x.request_id, "status": x.status}


# ---- one-page brief and email preview -------------------------------------------------------
def _brief_ids(s: Services, ctx: Ctx, collection_id: str | None, ids: list[str]) -> tuple[list[str], str]:
    if collection_id:
        c = _own_collection(s, ctx, collection_id)
        rows = s.activity.repo(A.SavedItem).list({"user_id": ctx.user.user_id, "collection_id": collection_id,
                                                  "object_type": "resource"}, order_by="saved_at")
        return [x.object_id for x in rows], c.name or "Brief"
    if ids:
        return list(dict.fromkeys(ids)), "Brief"
    rows = s.activity.repo(A.SavedItem).list({"user_id": ctx.user.user_id, "object_type": "resource"},
                                             order_by="saved_at", descending=True)
    return [x.object_id for x in rows], "My saved items"


def _brief(s: Services, ctx: Ctx, collection_id: str | None, ids: list[str]):
    from app.services.brief import MAX_ITEMS, brief_items

    wanted, title = _brief_ids(s, ctx, collection_id, ids)
    if not wanted:
        raise HTTPException(422, "Choose at least one item for the brief.")
    items = brief_items(s.snap, wanted)
    org = s.activity.repo(A.Organization).get(ctx.user.org_id) if ctx.user.org_id else None
    return items[:MAX_ITEMS], title, (org.name if org else None), max(0, len(items) - MAX_ITEMS)


@router.get("/brief")
def brief(collection_id: str | None = None, ids: list[str] = Query([]), ctx: Ctx = Depends(current_user),
          s: Services = Depends(svc)):
    from app.services.brief import ONE_PAGE_ITEMS, as_json

    items, title, org, left_out = _brief(s, ctx, collection_id, ids)
    return {"title": title, "prepared_for": org, "prepared_on": now().date(), "items": as_json(items),
            "fits_one_page": len(items) <= ONE_PAGE_ITEMS, "left_out": left_out}


@router.get("/brief.docx")
def brief_docx(collection_id: str | None = None, ids: list[str] = Query([]), ctx: Ctx = Depends(current_user),
               s: Services = Depends(svc)):
    from app.services.brief import to_docx

    items, title, org, _ = _brief(s, ctx, collection_id, ids)
    data = to_docx(items, title=title, prepared_for=org, brand=s.cfg.brand, today=now().date())
    s.log.event(ctx.user, ctx.session_id, "export_brief", object_type="collection" if collection_id else "resource",
                object_id=collection_id, metadata={"items": len(items), "format": "docx"})
    name = re.sub(r"[^A-Za-z0-9]+", "-", title).strip("-")[:40] or "brief"
    return Response(data, media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                    headers={"Content-Disposition": f'attachment; filename="{name}_{now():%Y-%m-%d}.docx"'})


@router.get("/email-preview")
def email_preview(ctx: Ctx = Depends(current_user), s: Services = Depends(svc)):
    """What this week's digest email would look like now (nothing is sent or remembered)."""
    from datetime import timedelta

    from fastapi.responses import HTMLResponse

    from app.services.emails import EmailConfig, Emailer

    em = Emailer(s.cfg.root, s.snap, s.activity, EmailConfig.from_settings(s.cfg.settings, s.cfg.brand),
                 ranking=s.cfg.ranking)
    built = em.build_digest(ctx.user, now() - timedelta(days=7))
    if built is None:
        return HTMLResponse("<p style='font-family:sans-serif'>Nothing new in the last week for your topics yet.</p>")
    return HTMLResponse(built[1], headers={"Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; img-src * data:", "X-Frame-Options": "SAMEORIGIN"})


# ---- my data and account deletion ---------------------------------------------------------
MY_SHEETS = (A.Login, A.Session, A.ActivityEvent, A.Query, A.LLMSearchRequest, A.SavedItem,
             A.Collection, A.SavedSearch, A.Notification, A.EventRegistration, A.AnalysisRequest,
             A.Feedback)


@router.get("/data")
def my_data(ctx: Ctx = Depends(current_user), s: Services = Depends(svc)):
    """Everything stored about the user (PLAN 9.4, 'download my data')."""
    uid = ctx.user.user_id
    out: dict[str, Any] = {"profile": ctx.user.model_dump(mode="json")}
    for model in MY_SHEETS:
        out[model.SHEET] = [x.model_dump(mode="json") for x in s.activity.repo(model).list({"user_id": uid})]
    return Response(json.dumps(out, indent=2), media_type="application/json",
                    headers={"Content-Disposition": 'attachment; filename="my-data.json"'})


class DeleteBody(BaseModel):
    confirm: Literal["DELETE"]


@router.post("/delete-account")
def delete_account(body: DeleteBody, response: Response, ctx: Ctx = Depends(current_user),
                   s: Services = Depends(svc)):
    """Removes the profile and personal lists; activity rows stay only under the anonymous ID."""
    uid = ctx.user.user_id
    for model in (A.SavedItem, A.Collection, A.SavedSearch, A.Notification):
        repo = s.activity.repo(model)
        for x in repo.list({"user_id": uid}):
            repo.delete(x.key())
    q = s.activity.repo(A.Query)
    for x in q.list({"user_id": uid}):
        q.update(x.query_id, user_id=None, session_id=None)
    s.activity.repo(A.User).update(uid, first_name=None, last_name=None, email=None, job_title=None,
                                   status="deleted", consent_tracking=False)
    s.auth.delete_user(uid)
    response.delete_cookie(SESSION_COOKIE, path="/")
    response.delete_cookie(CSRF_COOKIE, path="/")
    return {"ok": True}
