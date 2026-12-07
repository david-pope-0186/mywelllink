"""Reading the library: resources, search, Policy Watch, deadlines, events, reports, catalogue."""

from __future__ import annotations

from collections import Counter
from datetime import date, datetime, timedelta, timezone
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Response

from app.schema import activity as A
from app.schema import content as C
from app.services.activity import now
from app.services.library import FACETS, IMPACT_RANK, Snapshot, aware, facet_counts

from . import ics
from .deps import Ctx, Services, current_user, optional_user, svc
from .serialize import (
    as_date, deadline_row, event_row, policy_row, report_row, resource_card, resource_detail,
)

router = APIRouter(prefix="/api", tags=["library"])
SORTS = ("relevance", "newest", "impact", "for_you")


# ---- public ---------------------------------------------------------------------------------
@router.get("/health")
def health(s: Services = Depends(svc)):
    snap = s.snap
    return {"ok": True, "library_items": len(snap.visible), "library_loaded_at": snap.loaded_at,
            "activity_saved_at": getattr(s.activity, "last_saved_at", None),
            "activity_save_problem": getattr(s.activity, "last_flush_error", None)}


@router.get("/meta")
def meta(s: Services = Depends(svc), ctx: Ctx | None = Depends(optional_user)):
    """Brand, feature flags and headline numbers for the landing page and the app shell."""
    snap = s.snap
    today = now()
    upcoming = sorted((e for e in snap.events if e.start_at and aware(e.start_at) >= today),
                      key=lambda e: aware(e.start_at))[:5]
    return {
        "brand": s.cfg.brand, "features": s.cfg.features, "signed_in": ctx is not None,
        "library": {"items": len(snap.visible), "updated_at": snap.library_updated_at,
                    "sources": sum(1 for x in snap.sources.values() if x.active)},
        "upcoming_events": [{"title": e.title, "start_at": aware(e.start_at), "format": e.format,
                             "organizer": e.organizer} for e in upcoming],
    }


# ---- taxonomy ---------------------------------------------------------------------------------
@router.get("/taxonomy")
def taxonomy(ctx: Ctx = Depends(current_user), s: Services = Depends(svc)):
    from app.schema.lookups import LOOKUPS

    snap = s.snap
    topics = sorted(snap.topics.values(), key=lambda t: (t.display_order or 999, t.topic_id))
    tree = [{"id": t.topic_id, "name": t.name, "description": t.description,
             "children": [{"id": c.topic_id, "name": c.name} for c in topics
                          if c.parent_topic_id == t.topic_id and c.active is not False]}
            for t in topics if not t.parent_topic_id and t.active is not False]
    return {
        "topics": tree,
        "resource_types": [{"id": t.resource_type_id, "name": t.name, "group": t.group}
                           for t in sorted(snap.types.values(), key=lambda t: t.display_order or 999)],
        "roles": [{"id": r.role_id, "name": r.name, "description": r.description}
                  for r in snap.roles.values()],
        "facility_types": [{"id": f.facility_type_id, "name": f.name} for f in snap.facilities.values()],
        "jurisdictions": LOOKUPS["jurisdiction"],
        "impact": LOOKUPS["impact"], "policy_status": LOOKUPS["policy_status"],
        "seniority": LOOKUPS["seniority"], "email_digest": LOOKUPS["email_digest"],
        "alert_frequency": LOOKUPS["alert_frequency"], "report_category": LOOKUPS["report_category"],
        "feedback_reason": [x for x in LOOKUPS["feedback_reason"] if x],
    }


@router.get("/glossary")
def glossary(ctx: Ctx = Depends(current_user), s: Services = Depends(svc)):
    return [{"term": g.term, "acronym": g.acronym, "definition": g.definition,
             "source_url": g.source_url} for g in s.snap.glossary]


# ---- resources and search -----------------------------------------------------------------------
def filter_resources(snap: Snapshot, *, q: str | None, topic: list[str], type_: list[str],
                     role: list[str], facility: list[str], jurisdiction: list[str],
                     impact: list[str], source: list[str], status: list[str],
                     since: date | None, new_only: bool, featured: bool | None,
                     user_since: datetime | None) -> tuple[list[C.Resource], dict[str, float]]:
    scores: dict[str, float] = snap.index.search(q) if q and q.strip() else {}
    items = snap.visible
    if q and q.strip():
        items = [r for r in items if r.resource_id in scores]
    wanted_topics = set(topic)

    def keep(r: C.Resource) -> bool:
        rid = r.resource_id
        if wanted_topics and not snap.topic_matches(rid, wanted_topics):
            return False
        if type_ and r.resource_type_id not in type_:
            return False
        if role and not set(role) & set(snap.res_roles.get(rid, ())):
            return False
        if facility and not set(facility) & set(snap.res_facilities.get(rid, ())):
            return False
        if jurisdiction and r.jurisdiction not in jurisdiction:
            return False
        if impact and r.impact not in impact:
            return False
        if source and r.source_id not in source:
            return False
        if status and r.status not in status:
            return False
        if since and snap.published(r).date() < since:
            return False
        if new_only and user_since and snap.appeared(r) <= user_since:
            return False
        if featured is not None and bool(r.featured) != featured:
            return False
        return True

    return [r for r in items if keep(r)], scores


def relevance(snap: Snapshot, r: C.Resource, text_score: float, today: datetime) -> float:
    """Text match first, nudged by impact (up to +45%) and freshness (half-life 30 days,
    never below 70%), so a High-impact rule outranks an old poster with the same words."""
    age_days = max(0.0, (today - snap.published(r)).total_seconds() / 86400)
    impact = 1 + 0.15 * IMPACT_RANK.get(r.impact or "", 0)
    fresh = 0.7 + 0.3 * 0.5 ** (age_days / 30)
    return text_score * impact * fresh


def sort_resources(snap: Snapshot, items: list[C.Resource], sort: str, scores: dict[str, float]):
    if sort == "relevance" and scores:
        today = now()
        return sorted(items, key=lambda r: (relevance(snap, r, scores.get(r.resource_id, 0), today),
                                            snap.published(r)), reverse=True)
    if sort == "impact":
        return sorted(items, key=lambda r: (IMPACT_RANK.get(r.impact or "", 0), snap.published(r)),
                      reverse=True)
    return sorted(items, key=snap.published, reverse=True)


def _list_params(q: str | None = None, topic: list[str] = Query([]), type: list[str] = Query([]),
                 role: list[str] = Query([]), facility: list[str] = Query([]),
                 jurisdiction: list[str] = Query([]), impact: list[str] = Query([]),
                 source: list[str] = Query([]), status: list[str] = Query([]),
                 since: date | None = None, new_only: bool = False, featured: bool | None = None,
                 sort: str | None = None, page: int = Query(1, ge=1),
                 page_size: int = Query(20, ge=1, le=100)) -> dict[str, Any]:
    if sort is not None and sort not in SORTS:
        raise HTTPException(422, f"sort must be one of {SORTS}")
    return dict(q=(q or "").strip()[:300] or None, topic=topic, type_=type, role=role,
                facility=facility, jurisdiction=jurisdiction, impact=impact, source=source,
                status=status, since=since, new_only=new_only, featured=featured,
                sort=sort or ("relevance" if q else "newest"), page=page, page_size=page_size)


FACET_PARAM = {"topic": "topic", "type": "type_", "impact": "impact", "jurisdiction": "jurisdiction",
               "source": "source", "role": "role", "facility": "facility"}


def _facets(snap: Snapshot, p: dict[str, Any], ctx: Ctx, items: list[C.Resource]) -> dict[str, list]:
    """Counts for each filter group ignore that group's own selection, so picking "High"
    still shows how many Medium items there are (and lets you add them)."""
    full = facet_counts(snap, items)
    out = {}
    for name, param in FACET_PARAM.items():
        if p.get(param):
            others, _ = filter_resources(snap, user_since=ctx.since, **{**p, param: []})
            out[name] = facet_counts(snap, others)[name]
        else:
            out[name] = full[name]
    return out


def _run_list(s: Services, ctx: Ctx, p: dict[str, Any]) -> dict[str, Any]:
    snap = s.snap
    sort, page, size = p.pop("sort"), p.pop("page"), p.pop("page_size")
    items, scores = filter_resources(snap, user_since=ctx.since, **p)
    why: dict[str, dict] = {}
    if sort == "for_you":
        from app.services.ranking import Ranker   # personal order (PLAN 7.4)

        ranked = Ranker(snap, s.activity, ctx.user, now=now(), config=s.cfg.ranking,
                        since=ctx.since).rank(items, collapse_clusters=False)
        items = [x.resource for x in ranked]
        why = {x.resource.resource_id: x.why() for x in ranked}
    else:
        items = sort_resources(snap, items, sort, scores)
    page_items = []
    for r in items[(page - 1) * size: page * size]:
        c = resource_card(snap, r, ctx.since)
        if why:
            c["why"] = why[r.resource_id]
        page_items.append(c)
    out: dict[str, Any] = {
        "total": len(items), "page": page, "page_size": size, "sort": sort,
        "items": page_items,
        "facets": _facets(snap, p, ctx, items),
        "query_id": None,
    }
    if p["q"] and page == 1:
        filters = {k: v for k, v in p.items() if k != "q"}
        qrow = s.log.query(ctx.user, ctx.session_id, p["q"], filters, [r.resource_id for r in items])
        out["query_id"] = qrow.query_id
    return out


@router.get("/resources")
def list_resources(p: dict = Depends(_list_params), ctx: Ctx = Depends(current_user),
                   s: Services = Depends(svc)):
    """The Resource Library: filters, facets and paging. Add `q` to search."""
    return _run_list(s, ctx, p)


@router.get("/search")
def search(p: dict = Depends(_list_params), ctx: Ctx = Depends(current_user),
           s: Services = Depends(svc)):
    """Search everything: library items (with facets) plus matching events."""
    if not p["q"]:
        raise HTTPException(422, "Type something to search for.")
    out = _run_list(s, ctx, p)
    words = [w.lower() for w in p["q"].split() if len(w) > 1] if p["q"] else []
    snap = s.snap
    out["events"] = [event_row(snap, e) for e in snap.events
                     if words and all(w in f"{e.title} {e.description or ''} {e.organizer or ''}".lower()
                                      for w in words)][:10]
    out["ask_research_assistant"] = bool(s.cfg.features.get("llm_research")) and out["total"] < 3
    return out


@router.get("/resources/{resource_id}")
def get_resource(resource_id: str, ref: str | None = None, pos: int | None = None,
                 query_id: str | None = None, ctx: Ctx = Depends(current_user),
                 s: Services = Depends(svc)):
    snap = s.snap
    r = snap.resources.get(resource_id)
    if r is None or r.is_active is False:
        raise HTTPException(404, "Item not found.")
    from app.services.ranking import Ranker

    out = resource_detail(snap, r, ctx.since)
    saved = s.activity.repo(A.SavedItem).get((ctx.user.user_id, "resource", resource_id))
    out["saved"] = saved is not None
    # "why" first, so this very visit doesn't count as "you've opened this before"
    out["why"] = Ranker(snap, s.activity, ctx.user, now=now(), config=s.cfg.ranking,
                        since=ctx.since).score(r).why()
    s.log.event(ctx.user, ctx.session_id, "resource_open", object_type="resource",
                object_id=resource_id, referrer=ref, position=pos,
                metadata={"query_id": query_id} if query_id else None)
    if query_id:
        s.log.result_click(ctx.user, query_id, resource_id)
    return out


# ---- Policy Watch ------------------------------------------------------------------------------
@router.get("/policy")
def policy(impact: list[str] = Query([]), jurisdiction: list[str] = Query([]),
           status: list[str] = Query([]), topic: list[str] = Query([]), agency: list[str] = Query([]),
           open_for_comment: bool = False, sort: str = "newest",
           page: int = Query(1, ge=1), page_size: int = Query(25, ge=1, le=100),
           ctx: Ctx = Depends(current_user), s: Services = Depends(svc)):
    snap = s.snap
    today = now().date()
    visible = {r.resource_id for r in snap.visible}
    rows = [p for p in snap.policies if p.resource_id in visible]
    wanted = set(topic)

    def keep(p: C.PolicyItem) -> bool:
        if impact and p.impact not in impact:
            return False
        if jurisdiction and p.jurisdiction not in jurisdiction:
            return False
        if status and p.status not in status:
            return False
        if agency and (p.agency or "") not in agency:
            return False
        if wanted and not snap.topic_matches(p.resource_id or "", wanted):
            return False
        if open_for_comment and not (p.comment_deadline and as_date(p.comment_deadline) >= today):
            return False
        return True

    rows = [p for p in rows if keep(p)]
    pub = lambda p: snap.published(snap.resources[p.resource_id])  # noqa: E731
    if sort == "comment_deadline":
        rows.sort(key=lambda p: (as_date(p.comment_deadline) is None, as_date(p.comment_deadline) or today))
    elif sort == "impact":
        rows.sort(key=lambda p: (IMPACT_RANK.get(p.impact or "", 0), pub(p)), reverse=True)
    else:
        rows.sort(key=pub, reverse=True)
    facets = {name: [{"id": k, "count": n} for k, n in Counter(
        getattr(p, name) for p in rows if getattr(p, name)).most_common()]
        for name in ("agency", "status", "impact", "jurisdiction")}
    return {"total": len(rows), "page": page, "page_size": page_size, "facets": facets,
            "items": [policy_row(snap, p, ctx.since) for p in rows[(page - 1) * page_size: page * page_size]]}


# ---- deadlines ---------------------------------------------------------------------------------
def _deadlines(snap: Snapshot, start: date | None, end: date | None, type_: list[str],
               jurisdiction: list[str]) -> list[C.Deadline]:
    visible = {r.resource_id for r in snap.visible}
    out = []
    for d in snap.deadlines:
        due = as_date(d.due_date)
        if due is None or (d.resource_id and d.resource_id not in visible):
            continue
        if (start and due < start) or (end and due > end):
            continue
        if type_ and d.deadline_type not in type_:
            continue
        if jurisdiction and d.jurisdiction not in jurisdiction:
            continue
        out.append(d)
    return sorted(out, key=lambda d: as_date(d.due_date))


@router.get("/deadlines")
def deadlines(start: date | None = None, end: date | None = None, type: list[str] = Query([]),
              jurisdiction: list[str] = Query([]), ctx: Ctx = Depends(current_user),
              s: Services = Depends(svc)):
    """Deadline Calendar. Defaults to today and the next 12 months."""
    start = start or now().date()
    end = end or start + timedelta(days=365)
    rows = _deadlines(s.snap, start, end, type, jurisdiction)
    return {"start": start, "end": end, "total": len(rows),
            "items": [deadline_row(s.snap, d) for d in rows]}


@router.get("/deadlines.ics")
def deadlines_ics(ctx: Ctx = Depends(current_user), s: Services = Depends(svc)):
    snap = s.snap
    rows = _deadlines(snap, now().date() - timedelta(days=30), None, [], [])
    events = []
    for d in rows:
        r = snap.resources.get(d.resource_id or "")
        title = r.title if r else (d.description or "Deadline")
        events.append({"uid": f"{d.deadline_id}@leaderlink-hub", "day": as_date(d.due_date),
                       "summary": f"{(d.deadline_type or 'deadline').title()}: {title}"[:200],
                       "description": d.description, "url": r.url if r else None})
    s.log.event(ctx.user, ctx.session_id, "calendar_download", object_type="deadline",
                metadata={"count": len(events)})
    return Response(ics.calendar("Healthcare deadlines", events), media_type="text/calendar",
                    headers={"Content-Disposition": 'attachment; filename="deadlines.ics"'})


# ---- events ------------------------------------------------------------------------------------
@router.get("/events")
def events(kind: list[str] = Query([]), format: list[str] = Query([]), topic: list[str] = Query([]),
           include_past: bool = False, ctx: Ctx = Depends(current_user), s: Services = Depends(svc)):
    snap = s.snap
    t = now()
    mine = {x.event_id: x.status for x in s.activity.repo(A.EventRegistration).list(
        {"user_id": ctx.user.user_id})}
    wanted = set(topic)
    rows = []
    for e in snap.events:
        start = aware(e.start_at)
        if not include_past and start and (aware(e.end_at) or start) < t - timedelta(days=1):
            continue
        if kind and e.event_kind not in kind:
            continue
        if format and e.format not in format:
            continue
        if wanted and not wanted & set((e.topics or "").split(";")):
            continue
        rows.append(e)
    rows.sort(key=lambda e: aware(e.start_at) or datetime.max.replace(tzinfo=timezone.utc))
    items = []
    for e in rows:
        x = event_row(snap, e)
        x["my_registration"] = mine.get(e.event_id)
        items.append(x)
    return {"total": len(items), "items": items}


def _event(s: Services, event_id: str) -> C.Event:
    e = next((x for x in s.snap.events if x.event_id == event_id), None)
    if e is None:
        raise HTTPException(404, "Event not found.")
    return e


@router.get("/events/{event_id}.ics")
def event_ics(event_id: str, ctx: Ctx = Depends(current_user), s: Services = Depends(svc)):
    e = _event(s, event_id)
    if not e.start_at:
        raise HTTPException(409, "This event has no date yet.")
    body = ics.calendar(e.title, [{"uid": f"{e.event_id}@leaderlink-hub", "start": aware(e.start_at),
                                   "end": aware(e.end_at), "summary": e.title,
                                   "description": e.description, "location": e.location,
                                   "url": e.registration_url}])
    s.log.event(ctx.user, ctx.session_id, "calendar_download", object_type="event", object_id=event_id)
    return Response(body, media_type="text/calendar",
                    headers={"Content-Disposition": f'attachment; filename="{event_id}.ics"'})


@router.post("/events/{event_id}/register")
def register(event_id: str, ctx: Ctx = Depends(current_user), s: Services = Depends(svc)):
    """Records the user's interest; registration itself happens on the organizer's site."""
    e = _event(s, event_id)
    repo = s.activity.repo(A.EventRegistration)
    existing = repo.first({"user_id": ctx.user.user_id, "event_id": event_id})
    if existing:
        reg = repo.update(existing.registration_id, status="registered")
    else:
        reg = repo.add({"user_id": ctx.user.user_id, "event_id": event_id, "registered_at": now(),
                        "status": "registered", "calendar_sent": False})
    s.log.event(ctx.user, ctx.session_id, "event_register", object_type="event", object_id=event_id)
    return {"registration_id": reg.registration_id, "status": reg.status,
            "registration_url": e.registration_url}


@router.delete("/events/{event_id}/register")
def unregister(event_id: str, ctx: Ctx = Depends(current_user), s: Services = Depends(svc)):
    repo = s.activity.repo(A.EventRegistration)
    existing = repo.first({"user_id": ctx.user.user_id, "event_id": event_id})
    if existing:
        repo.update(existing.registration_id, status="cancelled")
    return {"ok": True}


# ---- Marketing -----------------------------------------------------------------------------------
MARKETING_TOPIC = "T12"


@router.get("/marketing")
def marketing(sub: list[str] = Query([]), type: list[str] = Query([]), sort: str = "newest",
              page: int = Query(1, ge=1), page_size: int = Query(24, ge=1, le=100),
              ctx: Ctx = Depends(current_user), s: Services = Depends(svc)):
    """The Marketing page: items in the marketing topic, counts per sub-topic, and
    upcoming marketing events. `sub` narrows to sub-topics (any of them)."""
    if sort not in ("newest", "impact"):
        raise HTTPException(422, "sort must be newest or impact")
    snap = s.snap
    root = snap.topics.get(MARKETING_TOPIC)
    if root is None:
        raise HTTPException(404, "The marketing topic is missing from the Topics sheet.")
    subs = sorted((t for t in snap.topics.values()
                   if t.parent_topic_id == MARKETING_TOPIC and t.active is not False),
                  key=lambda t: (t.display_order or 999, t.topic_id))
    wanted = [x for x in sub if x in {t.topic_id for t in subs}]
    base = dict(q=None, topic=[MARKETING_TOPIC], type_=[], role=[], facility=[], jurisdiction=[],
                impact=[], source=[], status=[], since=None, new_only=False, featured=None)
    every, _ = filter_resources(snap, user_since=ctx.since, **base)
    # counts per sub-topic, over the whole marketing topic (so every chip shows its size)
    counts = Counter(t for r in every for t in set(snap.res_topics.get(r.resource_id, ())))
    items, _ = filter_resources(snap, user_since=ctx.since, **{**base, "topic": wanted or [MARKETING_TOPIC],
                                                               "type_": type})
    items = sort_resources(snap, items, sort, {})
    t = now()
    events = [e for e in snap.events
              if MARKETING_TOPIC in {snap.level1(x) for x in (e.topics or "").split(";") if x}
              and (aware(e.end_at) or aware(e.start_at) or t) >= t - timedelta(days=1)]
    events.sort(key=lambda e: aware(e.start_at) or datetime.max.replace(tzinfo=timezone.utc))
    type_counts = Counter(r.resource_type_id for r in every if r.resource_type_id)
    return {
        "topic": {"id": root.topic_id, "name": root.name, "description": root.description},
        "subtopics": [{"id": x.topic_id, "name": x.name, "count": counts.get(x.topic_id, 0)} for x in subs],
        "types": [{"id": k, "name": snap.types[k].name if k in snap.types else k, "count": n}
                  for k, n in type_counts.most_common()],
        "total_all": len(every),
        "total": len(items), "page": page, "page_size": page_size, "sort": sort,
        "items": [resource_card(snap, r, ctx.since) for r in items[(page - 1) * page_size: page * page_size]],
        "events": [event_row(snap, e) for e in events[:8]],
    }


# ---- reports and catalogue ---------------------------------------------------------------------
@router.get("/reports")
def reports(category: list[str] = Query([]), ctx: Ctx = Depends(current_user),
            s: Services = Depends(svc)):
    rows = [x for x in s.snap.reports if not category or x.category in category]
    rows.sort(key=lambda x: aware(x.generated_at) or datetime.min.replace(tzinfo=timezone.utc), reverse=True)
    return {"total": len(rows), "items": [report_row(x) for x in rows]}


@router.get("/catalogue")
def catalogue(ctx: Ctx = Depends(current_user), s: Services = Depends(svc)):
    """Every resource type, topic, source, role and facility type with item counts (PLAN 6.3)."""
    snap = s.snap
    groups: dict[str, list] = {}
    for row in sorted(snap.catalogue, key=lambda x: -(x.item_count or 0)):
        groups.setdefault(row.dimension, []).append(
            {"id": row.key_id, "name": row.name, "items": row.item_count or 0,
             "newest": aware(row.newest_published_at)})
    return {"total_items": len(snap.visible), "dimensions": groups, "facets_available": FACETS}
