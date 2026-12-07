"""Admin console (PLAN 7.3 "Admin console", 5A source approval, 10 analytics). Administrators only.

Reads come from the app's snapshots; changes to the library go through ContentEditor
(briefly writes content.xlsx), changes to people through the activity store.
"""

from __future__ import annotations

import io
import secrets
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta, timezone
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel, Field

from app.schema import activity as A
from app.schema import content as C
from app.schema.lookups import LOOKUPS
from app.services.activity import now
from app.services.content_editor import ContentBusy, SeedFile
from app.services.library import aware, split_ids

from .deps import Ctx, Services, admin_user, svc
from .serialize import resource_card

router = APIRouter(prefix="/api/admin", tags=["admin"])


def _edit(s: Services, fn):
    try:
        return s.editor.edit(fn)
    except ContentBusy as e:
        raise HTTPException(409, str(e)) from None


def _seed(s: Services) -> SeedFile:
    return SeedFile(s.cfg.root / "config" / "sources_seed.csv")


def _iso(d: Any) -> Any:
    return aware(d) if isinstance(d, datetime) else d


# ---- overview -------------------------------------------------------------------------------------
@router.get("/overview")
def overview(ctx: Ctx = Depends(admin_user), s: Services = Depends(svc)):
    snap = s.snap
    t = now()
    users = s.activity.repo(A.User).list()
    sessions = s.activity.repo(A.Session).list()
    week = {x.user_id for x in sessions if x.started_at and aware(x.started_at) >= t - timedelta(days=7)}
    collectable = [x for x in snap.sources.values() if x.active or x.check_status == "page_only"]
    runs = snap.extra.get("runs", [])
    month = [r for r in runs if r.started_at and aware(r.started_at).strftime("%Y-%m") == t.strftime("%Y-%m")]
    research = [r for r in s.activity.repo(A.LLMSearchRequest).list()
                if r.timestamp and aware(r.timestamp).strftime("%Y-%m") == t.strftime("%Y-%m")]
    last = runs[0] if runs else None
    return {
        "members": sum(1 for u in users if (u.status or "active") == "active"),
        "active_last_7_days": len(week),
        "library_items": len(snap.visible),
        "review_queue": sum(1 for r in snap.resources.values() if r.needs_review and (r.review_status or "pending") == "pending"),
        "pending_candidates": sum(1 for c in snap.extra.get("candidates", []) if c.status == "pending"),
        "failing_sources": sum(1 for x in collectable if (x.consecutive_failures or 0) >= 3),
        "stale_sources": sum(1 for x in collectable if x.last_item_at and aware(x.last_item_at) < t - timedelta(days=30)),
        "open_analysis_requests": s.activity.repo(A.AnalysisRequest).count(
            {"status": ("Received", "In review", "In progress")}),
        "last_run": ({"run_id": last.run_id, "type": last.run_type, "status": last.status,
                      "finished_at": _iso(last.finished_at), "items_new": last.items_new} if last else None),
        "llm_cost_this_month": {"library": round(sum(r.llm_cost_usd or 0 for r in month), 2),
                                "research": round(sum(r.cost_usd or 0 for r in research), 2)},
        "rows_to_fix": [{"workbook": "content", "sheet": b.sheet, "row": b.excel_row, "error": b.error}
                        for b in snap.extra.get("invalid_rows", [])]
                       + [{"workbook": "activity", "sheet": b.sheet, "row": b.excel_row, "error": b.error}
                          for b in getattr(s.activity, "invalid_rows", lambda: [])()],
    }


# ---- review queue and content editor ----------------------------------------------------------------
def _why_flagged(r: C.Resource) -> list[str]:
    out = []
    if (r.synopsis_model or "").startswith("rules"):
        out.append("Summary is the publisher's own text (no AI summary)")
    if r.collection_method == "llm_user_search":
        out.append("Saved by a member from a research answer")
    if r.collection_method == "llm_discovery":
        out.append("Found by the daily web search")
    if r.impact == "High":
        out.append("High impact: always checked")
    if r.quality_score is not None and r.quality_score < 0.6:
        out.append(f"Low confidence ({r.quality_score:.0%})")
    return out or ["Flagged for review"]


@router.get("/review")
def review_queue(status: str = "pending", ctx: Ctx = Depends(admin_user), s: Services = Depends(svc)):
    snap = s.snap
    rows = [r for r in snap.resources.values() if r.needs_review and (r.review_status or "pending") == status]
    rows.sort(key=lambda r: ({"High": 0, "Medium": 1}.get(r.impact or "", 2), -snap.published(r).timestamp()))
    out = []
    for r in rows[:500]:
        c = resource_card(snap, r)
        c.update(why_flagged=_why_flagged(r), impact_reason=r.impact_reason, is_active=r.is_active is not False,
                 review_status=r.review_status)
        out.append(c)
    return {"total": len(rows), "items": out}


class ReviewBody(BaseModel):
    action: Literal["approve", "reject", "reopen"]


@router.post("/resources/{resource_id}/review")
def review(resource_id: str, body: ReviewBody, ctx: Ctx = Depends(admin_user), s: Services = Depends(svc)):
    if resource_id not in s.snap.resources:
        raise HTTPException(404, "Item not found.")
    changes = {"approve": dict(review_status="approved", needs_review=False),
               "reject": dict(review_status="rejected", needs_review=False, is_active=False),
               "reopen": dict(review_status="pending", needs_review=True)}[body.action]
    _edit(s, lambda st: st.repo(C.Resource).update(resource_id, **changes))
    return {"ok": True, "resource_id": resource_id, **changes}


class BulkReviewBody(BaseModel):
    ids: list[str] = Field(min_length=1, max_length=500)
    action: Literal["approve", "reject"]


@router.post("/review/bulk")
def review_bulk(body: BulkReviewBody, ctx: Ctx = Depends(admin_user), s: Services = Depends(svc)):
    """Several items in one save (each save rewrites the workbook, so batches are much faster)."""
    known = [i for i in dict.fromkeys(body.ids) if i in s.snap.resources]
    changes = {"approve": dict(review_status="approved", needs_review=False),
               "reject": dict(review_status="rejected", needs_review=False, is_active=False)}[body.action]
    _edit(s, lambda st: [st.repo(C.Resource).update(i, **changes) for i in known])
    return {"ok": True, "updated": len(known)}


@router.get("/resources")
def find_resources(q: str = "", include_hidden: bool = True, limit: int = Query(50, le=200),
                   ctx: Ctx = Depends(admin_user), s: Services = Depends(svc)):
    """Find any item, hidden ones included, to edit it."""
    snap = s.snap
    words = q.lower().split()
    rows = [r for r in snap.resources.values() if (include_hidden or r.is_active is not False)
            and all(w in (r.title + " " + (r.resource_id or "")).lower() for w in words)]
    rows.sort(key=snap.published, reverse=True)
    return [{**resource_card(snap, r), "is_active": r.is_active is not False, "review_status": r.review_status}
            for r in rows[:limit]]


EDITABLE = ("title", "synopsis", "key_points", "what_to_do", "impact", "impact_reason", "status",
            "jurisdiction", "featured", "is_active")


@router.get("/resources/{resource_id}")
def get_for_edit(resource_id: str, ctx: Ctx = Depends(admin_user), s: Services = Depends(svc)):
    snap = s.snap
    r = snap.resources.get(resource_id)
    if r is None:
        raise HTTPException(404, "Item not found.")
    return {**{k: getattr(r, k) for k in EDITABLE}, "resource_id": r.resource_id, "url": r.url,
            "topic_ids": snap.res_topics.get(resource_id, []), "role_ids": snap.res_roles.get(resource_id, []),
            "facility_type_ids": snap.res_facilities.get(resource_id, []), "review_status": r.review_status,
            "needs_review": bool(r.needs_review), "why_flagged": _why_flagged(r),
            "synopsis_model": r.synopsis_model, "source": snap.sources[r.source_id].name if r.source_id in snap.sources else None,
            "published_at": aware(r.published_at), "collection_method": r.collection_method}


class ResourceEdit(BaseModel):
    title: str | None = Field(None, min_length=3, max_length=500)
    synopsis: str | None = Field(None, max_length=1200)
    key_points: str | None = Field(None, max_length=2000)
    what_to_do: str | None = Field(None, max_length=600)
    impact: str | None = None
    impact_reason: str | None = Field(None, max_length=600)
    status: str | None = None
    jurisdiction: str | None = None
    featured: bool | None = None
    is_active: bool | None = None
    topic_ids: list[str] | None = None
    role_ids: list[str] | None = None
    facility_type_ids: list[str] | None = None
    approve: bool = True     # editing also clears it from the review queue


@router.put("/resources/{resource_id}")
def edit_resource(resource_id: str, body: ResourceEdit, ctx: Ctx = Depends(admin_user), s: Services = Depends(svc)):
    snap = s.snap
    if resource_id not in snap.resources:
        raise HTTPException(404, "Item not found.")
    sent = body.model_dump(exclude_unset=True)
    for field, lookup in (("impact", "impact"), ("status", "policy_status"), ("jurisdiction", "jurisdiction")):
        if sent.get(field) and sent[field] not in LOOKUPS[lookup]:
            raise HTTPException(422, f"{field} must be one of the listed values.")
    for field, known in (("topic_ids", snap.topics), ("role_ids", snap.roles), ("facility_type_ids", snap.facilities)):
        bad = set(sent.get(field) or []) - set(known)
        if bad:
            raise HTTPException(422, f"Unknown {field}: {sorted(bad)}")

    def apply(st):
        repo = st.repo(C.Resource)
        old = repo.require(resource_id)
        t = now()
        changes = {k: v for k, v in sent.items() if k in EDITABLE and getattr(old, k) != v}
        for k, v in changes.items():      # the item's history keeps every editor change
            st.repo(C.ItemChange).add({"resource_id": resource_id, "detected_at": t, "field_changed": k,
                                       "old_value": str(getattr(old, k))[:2000] if getattr(old, k) is not None else None,
                                       "new_value": str(v)[:2000] if v is not None else None})
        edited = sorted(changes)
        if "synopsis" in changes:
            changes.update(synopsis_model=f"editor:{ctx.user.email}", synopsis_created_at=t)
        if body.approve:
            changes.update(review_status="edited" if changes else "approved", needs_review=False)
        if changes:
            repo.update(resource_id, **changes)
        for field, model, key in (("topic_ids", C.ResourceTopic, "topic_id"), ("role_ids", C.ResourceRole, "role_id"),
                                  ("facility_type_ids", C.ResourceFacilityType, "facility_type_id")):
            if field not in sent:
                continue
            links = st.repo(model)
            current = {getattr(x, key) for x in links.list({"resource_id": resource_id})}
            wanted = set(sent[field] or [])
            for gone in current - wanted:
                links.delete((resource_id, gone))
            for new in wanted - current:
                links.add({"resource_id": resource_id, key: new, "assigned_by": "editor"})
            if current != wanted:
                st.repo(C.ItemChange).add({"resource_id": resource_id, "detected_at": t, "field_changed": field,
                                           "old_value": ";".join(sorted(current)), "new_value": ";".join(sorted(wanted))})
                edited.append(field)
        return edited

    changed = _edit(s, apply)
    return {"ok": True, "changed": changed}


# ---- sources ---------------------------------------------------------------------------------------
@router.get("/sources")
def sources(ctx: Ctx = Depends(admin_user), s: Services = Depends(svc)):
    snap = s.snap
    t = now()
    per_source_items = Counter(r.source_id for r in snap.visible)
    res_source = {r.resource_id: r.source_id for r in snap.resources.values()}
    reads = Counter(res_source.get(e.object_id) for e in s.activity.repo(A.ActivityEvent).list({"event_type": "resource_open"}))
    out = []
    for x in sorted(snap.sources.values(), key=lambda x: x.name.lower()):
        last_item = aware(x.last_item_at)
        health = ("off" if not (x.active or x.check_status == "page_only")
                  else "failing" if (x.consecutive_failures or 0) >= 3
                  else "stale" if last_item and last_item < t - timedelta(days=30) else "ok")
        out.append({"source_id": x.source_id, "name": x.name, "homepage_url": x.homepage_url, "feed_url": x.feed_url,
                    "method": x.collection_method, "frequency": x.frequency, "publisher_type": x.publisher_type,
                    "authority_score": x.authority_score, "active": bool(x.active), "check_status": x.check_status,
                    "check_detail": x.check_detail, "health": health, "last_success_at": aware(x.last_success_at),
                    "last_item_at": last_item, "consecutive_failures": x.consecutive_failures or 0,
                    "items_in_library": per_source_items.get(x.source_id, 0), "reads": reads.get(x.source_id, 0),
                    "topics_hint": x.topics_hint, "notes": x.notes})
    return out


class SourceBody(BaseModel):
    name: str = Field(min_length=2, max_length=200)
    homepage_url: str = Field(pattern=r"^https?://", max_length=500)
    feed_url: str | None = Field(None, max_length=500)
    publisher_type: str = "other"
    authority_score: int = Field(3, ge=1, le=5)
    frequency: str = "daily"
    topics_hint: str | None = Field(None, max_length=200)
    notes: str | None = Field(None, max_length=1000)


class SourceUpdate(BaseModel):
    active: bool | None = None
    frequency: str | None = None
    authority_score: int | None = Field(None, ge=1, le=5)
    feed_url: str | None = Field(None, max_length=500)
    topics_hint: str | None = Field(None, max_length=200)
    notes: str | None = Field(None, max_length=1000)


def _check_lookups(publisher_type: str | None = None, frequency: str | None = None) -> None:
    if publisher_type and publisher_type not in LOOKUPS["publisher_type"]:
        raise HTTPException(422, f"publisher_type must be one of {LOOKUPS['publisher_type']}")
    if frequency and frequency not in LOOKUPS["frequency"]:
        raise HTTPException(422, f"frequency must be one of {LOOKUPS['frequency']}")


def _add_source(s: Services, body: SourceBody, ctx: Ctx, extra_note: str = "") -> str:
    _check_lookups(body.publisher_type, body.frequency)
    if any(x.name.lower() == body.name.lower() for x in s.snap.sources.values()):
        raise HTTPException(409, "A source with this name already exists.")
    note = " ".join(filter(None, [body.notes, extra_note, f"Added by {ctx.user.email} on {now():%Y-%m-%d}."]))
    _seed(s).upsert(body.name, homepage_url=body.homepage_url, feed_urls=body.feed_url or "",
                    publisher_type=body.publisher_type, authority_score=body.authority_score, access="free",
                    topics_hint=body.topics_hint or "", frequency=body.frequency, method_hint="auto", notes=note)
    feed = body.feed_url

    def apply(st):
        row = st.repo(C.Source).add({
            "name": body.name, "homepage_url": body.homepage_url, "feed_url": feed,
            "collection_method": "rss" if feed else "page", "frequency": body.frequency,
            "publisher_type": body.publisher_type, "authority_score": body.authority_score, "access": "free",
            "topics_hint": body.topics_hint, "active": True, "check_status": "ok" if feed else "page_only",
            "check_detail": "Added in the admin console; use Check now to confirm how it can be collected.",
            "notes": note})
        return row.source_id
    return _edit(s, apply)


@router.post("/sources", status_code=201)
def add_source(body: SourceBody, ctx: Ctx = Depends(admin_user), s: Services = Depends(svc)):
    return {"source_id": _add_source(s, body, ctx)}


@router.put("/sources/{source_id}")
def update_source(source_id: str, body: SourceUpdate, ctx: Ctx = Depends(admin_user), s: Services = Depends(svc)):
    src = s.snap.sources.get(source_id)
    if src is None:
        raise HTTPException(404, "Source not found.")
    sent = body.model_dump(exclude_unset=True)
    _check_lookups(frequency=sent.get("frequency"))
    seed_fields: dict[str, Any] = {}
    if "frequency" in sent:
        seed_fields["frequency"] = sent["frequency"]
    if "authority_score" in sent:
        seed_fields["authority_score"] = sent["authority_score"]
    if "feed_url" in sent:
        seed_fields["feed_urls"] = sent["feed_url"] or ""
    if "topics_hint" in sent:
        seed_fields["topics_hint"] = sent["topics_hint"] or ""
    if "notes" in sent:
        seed_fields["notes"] = sent["notes"] or ""
    if "active" in sent:   # the master list remembers it, so the next source check keeps it
        seed_fields["method_hint"] = "auto" if sent["active"] else "manual"
    if seed_fields and source_id != "SRC-WEB":
        _seed(s).upsert(src.name, **seed_fields)

    def apply(st):
        changes = dict(sent)
        if sent.get("active") is True and src.check_status in ("manual", None):
            changes["check_status"] = "ok" if (sent.get("feed_url") or src.feed_url) else "page_only"
        if sent.get("active") is False:   # page-only sources are collected unless marked manual
            changes.update(check_status="manual", check_detail=f"Switched off by {ctx.user.email} on {now():%Y-%m-%d}.")
        st.repo(C.Source).update(source_id, **changes)
    _edit(s, apply)
    return {"ok": True}


@router.post("/sources/{source_id}/check")
def check_source(source_id: str, ctx: Ctx = Depends(admin_user), s: Services = Depends(svc)):
    """Find out now how the source can be collected (feed, API, sitemap or page). Takes a few seconds."""
    from ingest.http import PoliteClient
    from ingest.source_check import SeedSource, SourceChecker
    from ingest.source_registry import save_results

    src = s.snap.sources.get(source_id)
    if src is None or not src.homepage_url:
        raise HTTPException(404, "Source not found or it has no home page.")
    seed = SeedSource(name=src.name, homepage_url=src.homepage_url, feed_urls=[src.feed_url] if src.feed_url else [],
                      api_endpoint=src.api_endpoint, api_date_path=src.api_date_path,
                      publisher_type=src.publisher_type or "other", authority_score=src.authority_score or 3,
                      access=src.access or "free", topics_hint=src.topics_hint or "", frequency=src.frequency or "daily",
                      method_hint="auto", notes=src.notes or "")
    ing = s.cfg.settings.get("ingest", {})
    client = PoliteClient(ing.get("user_agent", "LeaderLinkHubBot/0.1"), ing.get("per_domain_delay_seconds", 3))
    try:
        result = SourceChecker(client).check(seed)
    finally:
        client.close()
    _edit(s, lambda st: save_results([result], st.repo(C.Source)))
    return {"status": result.status, "method": result.method, "feed_url": result.feed_url, "detail": result.detail,
            "items_per_week": result.items_per_week}


# ---- source candidates (from discovery and research) --------------------------------------------------
@router.get("/candidates")
def candidates(status: str = "pending", ctx: Ctx = Depends(admin_user), s: Services = Depends(svc)):
    snap = s.snap
    rows = [c for c in snap.extra.get("candidates", []) if (c.status or "pending") == status]
    rows.sort(key=lambda c: (-(c.times_seen or 0), -(c.authority_guess or 0)))
    return [{"candidate_id": c.candidate_id, "url": c.url, "name": c.name, "times_seen": c.times_seen or 1,
             "authority_guess": c.authority_guess, "found_by": c.found_by, "status": c.status,
             "suggested_topics": [{"id": t, "name": snap.topics[t].name} for t in split_ids(c.suggested_topics)
                                  if t in snap.topics], "first_seen": aware(c.created_at)} for c in rows]


class CandidateDecision(BaseModel):
    action: Literal["approve", "reject"]
    name: str | None = Field(None, max_length=200)
    publisher_type: str = "other"
    authority_score: int | None = Field(None, ge=1, le=5)
    frequency: str = "daily"


@router.post("/candidates/{candidate_id}")
def decide_candidate(candidate_id: str, body: CandidateDecision, ctx: Ctx = Depends(admin_user),
                     s: Services = Depends(svc)):
    cand = next((c for c in s.snap.extra.get("candidates", []) if c.candidate_id == candidate_id), None)
    if cand is None:
        raise HTTPException(404, "Candidate not found.")
    source_id = None
    if body.action == "approve":
        source_id = _add_source(s, SourceBody(
            name=body.name or cand.name or cand.url, homepage_url=cand.url, publisher_type=body.publisher_type,
            authority_score=body.authority_score or cand.authority_guess or 3, frequency=body.frequency,
            topics_hint=cand.suggested_topics), ctx, extra_note=f"Approved from candidate {candidate_id}.")
    _edit(s, lambda st: st.repo(C.SourceCandidate).update(
        candidate_id, status="approved" if body.action == "approve" else "rejected", reviewed_by=ctx.user.user_id))
    return {"ok": True, "source_id": source_id}


# ---- people and organizations ---------------------------------------------------------------------------
@router.get("/users")
def users(ctx: Ctx = Depends(admin_user), s: Services = Depends(svc)):
    snap = s.snap
    orgs = {o.org_id: o.name for o in s.activity.repo(A.Organization).list()}
    logins = Counter(x.user_id for x in s.activity.repo(A.Login).list({"success": True}))
    return [{"user_id": u.user_id, "name": " ".join(filter(None, [u.first_name, u.last_name])) or "(deleted)",
             "email": u.email, "job_title": u.job_title, "role": snap.roles[u.role_id].name if u.role_id in snap.roles else None,
             "role_id": u.role_id, "organization": orgs.get(u.org_id), "org_id": u.org_id, "state": u.state,
             "status": u.status or "active", "is_admin": bool(u.is_admin), "consent_tracking": bool(u.consent_tracking),
             "last_visit": aware(u.last_login_at), "logins": logins.get(u.user_id, 0), "joined": aware(u.created_at)}
            for u in s.activity.repo(A.User).list(order_by="created_at", descending=True)]


class UserUpdate(BaseModel):
    status: Literal["active", "suspended"] | None = None
    is_admin: bool | None = None
    role_id: str | None = None
    org_id: str | None = None


@router.put("/users/{user_id}")
def update_user(user_id: str, body: UserUpdate, ctx: Ctx = Depends(admin_user), s: Services = Depends(svc)):
    repo = s.activity.repo(A.User)
    u = repo.get(user_id)
    if u is None or u.status == "deleted":
        raise HTTPException(404, "Member not found.")
    sent = body.model_dump(exclude_unset=True)
    if user_id == ctx.user.user_id and (sent.get("is_admin") is False or sent.get("status") == "suspended"):
        raise HTTPException(422, "You can't remove your own administrator access or suspend yourself.")
    if sent.get("role_id") and sent["role_id"] not in s.snap.roles:
        raise HTTPException(422, "Unknown role.")
    if sent.get("org_id") and s.activity.repo(A.Organization).get(sent["org_id"]) is None:
        raise HTTPException(422, "Unknown organization.")
    repo.update(user_id, **sent)
    if sent.get("status") == "suspended":
        s.auth.revoke_all(user_id)          # signed out everywhere at once
    return {"ok": True}


class NewMember(BaseModel):
    email: str = Field(max_length=200)
    first_name: str = Field(min_length=1, max_length=80)
    last_name: str = Field(min_length=1, max_length=80)
    job_title: str | None = Field(None, max_length=120)
    role_id: str | None = None
    org_id: str | None = None
    is_admin: bool = False


@router.post("/users", status_code=201)
def add_member(body: NewMember, ctx: Ctx = Depends(admin_user), s: Services = Depends(svc)):
    """Invitation-only sign-up: an administrator creates the account and passes on a one-off password."""
    from .auth import EMAIL

    email = body.email.strip().lower()
    if not EMAIL.match(email):
        raise HTTPException(422, "Enter a valid email address.")
    users = s.activity.repo(A.User)
    if s.auth.email_taken(email) or users.first({"email": email}):
        raise HTTPException(409, "There is already an account with this email.")
    if body.role_id and body.role_id not in s.snap.roles:
        raise HTTPException(422, "Unknown role.")
    org = s.activity.repo(A.Organization).get(body.org_id) if body.org_id else None
    if body.org_id and org is None:
        raise HTTPException(422, "Unknown organization.")
    role = s.snap.roles.get(body.role_id) if body.role_id else None
    u = users.add({"email": email, "first_name": body.first_name.strip(), "last_name": body.last_name.strip(),
                   "job_title": body.job_title, "role_id": body.role_id, "org_id": body.org_id,
                   "state": org.state if org else None,
                   "preferred_topics": role.default_topics if role else None, "email_digest": "weekly",
                   "alert_channels": "in_app", "timezone": "America/Chicago", "onboarding_state": "new",
                   "consent_tracking": False, "is_admin": body.is_admin, "status": "active"})
    temp = "-".join(secrets.token_urlsafe(4) for _ in range(3))
    s.auth.set_password(u.user_id, email, temp)
    return {"user_id": u.user_id, "temporary_password": temp,
            "note": "Shown once. Send it to the member privately; they should change it in Account > Password "
                    "and choose whether to allow activity tracking there."}


@router.post("/users/{user_id}/reset-password")
def reset_password(user_id: str, ctx: Ctx = Depends(admin_user), s: Services = Depends(svc)):
    """Sets a one-off password to pass to the member; they should change it in Account."""
    u = s.activity.repo(A.User).get(user_id)
    if u is None or not u.email:
        raise HTTPException(404, "Member not found.")
    temp = "-".join(secrets.token_urlsafe(4) for _ in range(3))
    s.auth.set_password(user_id, u.email, temp)
    s.auth.revoke_all(user_id)
    return {"temporary_password": temp,
            "note": "Shown once. Give it to the member privately; they should change it in Account > Password."}


@router.get("/organizations")
def organizations(ctx: Ctx = Depends(admin_user), s: Services = Depends(svc)):
    members = Counter(u.org_id for u in s.activity.repo(A.User).list() if (u.status or "active") != "deleted")
    snap = s.snap
    return [{"org_id": o.org_id, "name": o.name, "facility_type_id": o.facility_type_id,
             "facility_type": snap.facilities[o.facility_type_id].name if o.facility_type_id in snap.facilities else None,
             "bed_size_band": o.bed_size_band, "ownership": o.ownership, "state": o.state, "city": o.city,
             "system_affiliation": o.system_affiliation, "membership_status": o.membership_status, "ccn": o.ccn,
             "members": members.get(o.org_id, 0), "joined_at": aware(o.joined_at)}
            for o in s.activity.repo(A.Organization).list(order_by="name")]


class OrgBody(BaseModel):
    name: str | None = Field(None, min_length=2, max_length=200)
    facility_type_id: str | None = None
    bed_size_band: str | None = None
    ownership: str | None = None
    state: str | None = None
    city: str | None = Field(None, max_length=100)
    system_affiliation: str | None = Field(None, max_length=200)
    ccn: str | None = Field(None, max_length=10)
    membership_status: str | None = None


def _check_org(s: Services, sent: dict) -> None:
    if sent.get("ccn"):
        from .benchmarks import data

        sent["ccn"] = sent["ccn"].strip()
        known = data(s).by_ccn
        if known and sent["ccn"] not in known:
            raise HTTPException(422, "That CMS number has no full-year cost report in the current benchmark data.")
    for k, lookup in (("bed_size_band", "bed_size_band"), ("ownership", "ownership"),
                      ("membership_status", "membership_status"), ("state", "jurisdiction")):
        if sent.get(k) and sent[k] not in LOOKUPS[lookup]:
            raise HTTPException(422, f"{k} must be one of {LOOKUPS[lookup]}")
    if sent.get("facility_type_id") and sent["facility_type_id"] not in s.snap.facilities:
        raise HTTPException(422, "Unknown facility type.")


@router.post("/organizations", status_code=201)
def add_org(body: OrgBody, ctx: Ctx = Depends(admin_user), s: Services = Depends(svc)):
    sent = body.model_dump(exclude_none=True)
    if not sent.get("name"):
        raise HTTPException(422, "Name is required.")
    _check_org(s, sent)
    o = s.activity.repo(A.Organization).add({**sent, "joined_at": now(), "membership_status": sent.get("membership_status", "trial")})
    return {"org_id": o.org_id}


@router.put("/organizations/{org_id}")
def update_org(org_id: str, body: OrgBody, ctx: Ctx = Depends(admin_user), s: Services = Depends(svc)):
    if s.activity.repo(A.Organization).get(org_id) is None:
        raise HTTPException(404, "Organization not found.")
    sent = body.model_dump(exclude_unset=True)
    _check_org(s, sent)
    s.activity.repo(A.Organization).update(org_id, **sent)
    return {"ok": True}


# ---- custom analysis requests ----------------------------------------------------------------------
@router.get("/analysis-requests")
def analysis_requests(ctx: Ctx = Depends(admin_user), s: Services = Depends(svc)):
    users_by_id = {u.user_id: u for u in s.activity.repo(A.User).list()}
    orgs = {o.org_id: o.name for o in s.activity.repo(A.Organization).list()}
    out = []
    for r in s.activity.repo(A.AnalysisRequest).list(order_by="created_at", descending=True):
        u = users_by_id.get(r.user_id)
        out.append({"request_id": r.request_id, "question": r.question, "category": r.category, "status": r.status,
                    "assigned_to": r.assigned_to, "deliverable_url": r.deliverable_url,
                    "requested_by": " ".join(filter(None, [u.first_name, u.last_name])) if u else None,
                    "email": u.email if u else None, "organization": orgs.get(r.org_id),
                    "created_at": aware(r.created_at), "delivered_at": aware(r.delivered_at)})
    return out


class AnalysisUpdate(BaseModel):
    status: str | None = None
    assigned_to: str | None = Field(None, max_length=120)
    deliverable_url: str | None = Field(None, max_length=500)


@router.put("/analysis-requests/{request_id}")
def update_analysis(request_id: str, body: AnalysisUpdate, ctx: Ctx = Depends(admin_user), s: Services = Depends(svc)):
    repo = s.activity.repo(A.AnalysisRequest)
    r = repo.get(request_id)
    if r is None:
        raise HTTPException(404, "Request not found.")
    sent = body.model_dump(exclude_unset=True)
    if sent.get("status") and sent["status"] not in LOOKUPS["analysis_status"]:
        raise HTTPException(422, f"status must be one of {LOOKUPS['analysis_status']}")
    if sent.get("status") == "Delivered" and r.status != "Delivered":
        sent["delivered_at"] = now()
        s.activity.repo(A.Notification).add({
            "user_id": r.user_id, "type": "reply", "object_type": "report", "object_id": request_id,
            "message": f"Your analysis request {request_id} has been answered.", "channel": "in_app"})
    repo.update(request_id, **sent)
    return {"ok": True}


# ---- emails waiting in the outbox ---------------------------------------------------------------------
@router.get("/outbox")
def outbox(limit: int = Query(100, le=500), ctx: Ctx = Depends(admin_user), s: Services = Depends(svc)):
    """Emails written for review (iteration 1 doesn't send them)."""
    from email import policy
    from email.parser import BytesParser

    base = s.cfg.root / "outbox" / "emails"
    files = sorted(base.glob("*/*.eml"), key=lambda p: p.name, reverse=True)
    files.sort(key=lambda p: p.parent.name, reverse=True)
    out = []
    for p in files[:limit]:
        with open(p, "rb") as f:
            msg = BytesParser(policy=policy.default).parse(f, headersonly=True)
        out.append({"id": f"{p.parent.name}/{p.name}", "to": msg["To"], "subject": msg["Subject"],
                    "kind": msg["X-LLH-Kind"], "date": msg["Date"]})
    return out


@router.get("/outbox/{day}/{name}")
def outbox_email(day: str, name: str, ctx: Ctx = Depends(admin_user), s: Services = Depends(svc)):
    from email import policy
    from email.parser import BytesParser

    from fastapi.responses import HTMLResponse

    base = (s.cfg.root / "outbox" / "emails").resolve()
    p = (base / day / name).resolve()
    if base not in p.parents or p.suffix != ".eml" or not p.exists():
        raise HTTPException(404, "Email not found.")
    with open(p, "rb") as f:
        msg = BytesParser(policy=policy.default).parse(f)
    part = msg.get_body(preferencelist=("html", "plain"))
    body = part.get_content() if part else ""
    if part is not None and part.get_content_type() == "text/plain":
        import html as _html
        body = f"<pre>{_html.escape(body)}</pre>"
    # shown inside a sandboxed frame; no scripts, no outside requests
    return HTMLResponse(body, headers={"Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; img-src * data:", "X-Frame-Options": "SAMEORIGIN"})


# ---- daily runs ---------------------------------------------------------------------------------------
@router.get("/runs")
def runs(ctx: Ctx = Depends(admin_user), s: Services = Depends(svc)):
    return [{"run_id": r.run_id, "type": r.run_type, "status": r.status, "started_at": aware(r.started_at),
             "finished_at": aware(r.finished_at), "steps": r.steps_completed, "sources_run": r.sources_run,
             "sources_failed": r.sources_failed, "items_found": r.items_found, "items_new": r.items_new,
             "items_updated": r.items_updated, "llm_cost_usd": r.llm_cost_usd, "errors": r.errors,
             "report_path": r.report_path} for r in s.snap.extra.get("runs", [])]


@router.get("/runs/{run_id}/report")
def run_report(run_id: str, ctx: Ctx = Depends(admin_user), s: Services = Depends(svc)):
    r = next((x for x in s.snap.extra.get("runs", []) if x.run_id == run_id), None)
    if r is None or not r.report_path:
        raise HTTPException(404, "No report for this run.")
    path = (s.cfg.root / r.report_path).resolve()
    reports = (s.cfg.root / "reports").resolve()
    if reports not in path.parents or not path.exists():
        raise HTTPException(404, "Report file not found.")
    text = path.read_text(encoding="utf-8")
    part = next((p for p in text.split("## Run ") if p.startswith(run_id)), None)
    return {"run_id": run_id, "markdown": ("## Run " + part) if part else text}


# ---- analytics (PLAN 10) ---------------------------------------------------------------------------
def _analytics(s: Services, days: int) -> dict[str, Any]:
    snap = s.snap
    t = now()
    start = t - timedelta(days=days)
    act = s.activity
    users = {u.user_id: u for u in act.repo(A.User).list()}
    orgs = {o.org_id: o for o in act.repo(A.Organization).list()}

    def recent(rows, attr="timestamp"):
        return [x for x in rows if getattr(x, attr) and aware(getattr(x, attr)) >= start]

    sessions = recent(act.repo(A.Session).list(), "started_at")
    events = recent(act.repo(A.ActivityEvent).list())
    queries = recent(act.repo(A.Query).list())
    research = recent(act.repo(A.LLMSearchRequest).list())
    logins = recent(act.repo(A.Login).list())

    # activity over time
    by_day: dict[date, set] = defaultdict(set)
    for x in sessions:
        by_day[aware(x.started_at).date()].add(x.user_id)
    daily = [{"date": (start + timedelta(days=i)).date(), "active_users": len(by_day.get((start + timedelta(days=i)).date(), ()))}
             for i in range(1, days + 1)]
    wau = len({x.user_id for x in sessions if aware(x.started_at) >= t - timedelta(days=7)})
    visits_per_user = Counter(x.user_id for x in sessions)
    returning = sum(1 for n in visits_per_user.values() if n > 1)
    lengths = [x.duration_sec for x in sessions if x.duration_sec]

    # reading
    opens = [e for e in events if e.event_type == "resource_open" and e.object_id]
    completes = [e for e in events if e.event_type == "resource_read_complete"]
    top = Counter(e.object_id for e in opens).most_common(15)
    topic_by_role: dict[str, Counter] = defaultdict(Counter)
    topic_by_fac: dict[str, Counter] = defaultdict(Counter)
    for e in opens:
        u = users.get(e.user_id)
        role = snap.roles[u.role_id].name if u and u.role_id in snap.roles else "No role"
        org = orgs.get(u.org_id) if u else None
        fac = snap.facilities[org.facility_type_id].name if org and org.facility_type_id in snap.facilities else "Unknown"
        for tid in {snap.level1(x) for x in snap.res_topics.get(e.object_id, [])}:
            name = snap.topics[tid].name if tid in snap.topics else tid
            topic_by_role[role][name] += 1
            topic_by_fac[fac][name] += 1
    entry = Counter(e.referrer_component or "direct" for e in opens)
    briefing_views = sum(1 for e in events if e.event_type == "briefing_view")

    # searching
    top_q = Counter((q.query_text or "").strip().lower() for q in queries if q.query_text).most_common(15)
    zero = Counter((q.query_text or "").strip().lower() for q in queries if q.zero_results and q.query_text).most_common(15)
    escalated = sum(1 for q in queries if q.escalated_to_llm)
    cost_by_user = Counter()
    for r in research:
        cost_by_user[r.user_id] += r.cost_usd or 0

    # sources
    res_source = {r.resource_id: r.source_id for r in snap.resources.values()}
    by_source = Counter(res_source.get(e.object_id) for e in opens)
    return {
        "days": days,
        "activity": {"daily": daily, "weekly_active_users": wau,
                     "logins": sum(1 for x in logins if x.success), "failed_logins": sum(1 for x in logins if not x.success),
                     "visits": len(sessions), "avg_visit_minutes": round(sum(lengths) / len(lengths) / 60, 1) if lengths else 0,
                     "returning_user_rate": round(returning / len(visits_per_user), 2) if visits_per_user else 0,
                     "members_with_tracking": sum(1 for u in users.values() if u.consent_tracking)},
        "reading": {"opens": len(opens),
                    "read_completion_rate": round(len(completes) / len(opens), 2) if opens else 0,
                    "top_items": [{"id": rid, "title": snap.resources[rid].title if rid in snap.resources else rid,
                                   "opens": n} for rid, n in top],
                    "topics_by_role": {k: v.most_common(6) for k, v in topic_by_role.items()},
                    "topics_by_facility": {k: v.most_common(6) for k, v in topic_by_fac.items()},
                    "entry_points": entry.most_common(),
                    "briefing_click_through": round(entry.get("briefing", 0) / briefing_views, 2) if briefing_views else 0},
        "searching": {"searches": len(queries), "top_queries": top_q, "zero_result_queries": zero,
                      "zero_result_rate": round(sum(1 for q in queries if q.zero_results) / len(queries), 2) if queries else 0,
                      "escalation_rate": round(escalated / len(queries), 2) if queries else 0,
                      "research_questions": len(research), "research_cost": round(sum(cost_by_user.values()), 2),
                      "research_cost_per_user": round(sum(cost_by_user.values()) / len(cost_by_user), 2) if cost_by_user else 0},
        "sources": {"reads_by_source": [{"name": snap.sources[sid].name if sid in snap.sources else (sid or "?"), "reads": n}
                                        for sid, n in by_source.most_common(20)]},
    }


@router.get("/analytics")
def analytics(days: int = Query(30, ge=7, le=365), ctx: Ctx = Depends(admin_user), s: Services = Depends(svc)):
    return _analytics(s, days)


@router.get("/analytics.xlsx")
def analytics_export(days: int = Query(30, ge=7, le=365), ctx: Ctx = Depends(admin_user), s: Services = Depends(svc)):
    """The same numbers as an Excel file (PLAN 10, reports/analytics.xlsx)."""
    from openpyxl import Workbook
    from openpyxl.styles import Font

    a = _analytics(s, days)
    wb = Workbook()
    ws = wb.active
    ws.title = "Summary"
    rows = [("Period (days)", days)] + [(k.replace("_", " ").capitalize(), v) for k, v in a["activity"].items() if k != "daily"]
    rows += [("Opens", a["reading"]["opens"]), ("Read completion rate", a["reading"]["read_completion_rate"]),
             ("Briefing click-through", a["reading"]["briefing_click_through"]),
             ("Searches", a["searching"]["searches"]), ("Zero-result rate", a["searching"]["zero_result_rate"]),
             ("Research questions", a["searching"]["research_questions"]), ("Research cost (USD)", a["searching"]["research_cost"])]
    for r in [("Measure", "Value"), *rows]:
        ws.append(list(r))

    def sheet(title, header, data):
        w = wb.create_sheet(title)
        w.append(header)
        for row in data:
            w.append(list(row))
        for c in w[1]:
            c.font = Font(bold=True)

    sheet("Daily active", ["Date", "Active users"], [(d["date"], d["active_users"]) for d in a["activity"]["daily"]])
    sheet("Top items", ["Item ID", "Title", "Opens"], [(x["id"], x["title"], x["opens"]) for x in a["reading"]["top_items"]])
    sheet("Topics by role", ["Role", "Topic", "Opens"],
          [(role, t, n) for role, pairs in a["reading"]["topics_by_role"].items() for t, n in pairs])
    sheet("Searches", ["Query", "Times"], a["searching"]["top_queries"])
    sheet("Zero results", ["Query", "Times"], a["searching"]["zero_result_queries"])
    sheet("Reads by source", ["Source", "Reads"], [(x["name"], x["reads"]) for x in a["sources"]["reads_by_source"]])
    for c in ws[1]:
        c.font = Font(bold=True)
    buf = io.BytesIO()
    wb.save(buf)
    return Response(buf.getvalue(), media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": f'attachment; filename="analytics_{now():%Y-%m-%d}.xlsx"'})
