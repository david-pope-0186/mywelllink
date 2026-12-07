"""Your Briefing (home page, PLAN 7.3 and 5A.6), built from the ranking engine."""

from __future__ import annotations

from collections import Counter
from datetime import timedelta
from typing import Any

from fastapi import APIRouter, Depends, HTTPException

from app.schema import activity as A
from app.services.activity import now
from app.services.library import aware
from app.services.ranking import Ranker, Scored

from .deps import Ctx, Services, current_user, svc
from .serialize import as_date, deadline_row, event_row, policy_fields, resource_card

router = APIRouter(prefix="/api", tags=["briefing"])
LONG_ABSENCE_NEW_ITEMS = 30   # above this, also group new items by topic


def ranker_for(s: Services, ctx: Ctx) -> Ranker:
    return Ranker(s.snap, s.activity, ctx.user, now=now(), config=s.cfg.ranking, since=ctx.since)


def card(s: Services, ctx: Ctx, x: Scored, ref: str) -> dict[str, Any]:
    out = resource_card(s.snap, x.resource, ctx.since)
    out["why"] = x.why()
    out["next_deadline"] = x.next_deadline
    out["ref"] = ref     # the UI sends this back as ?ref= when the item is opened
    return out


def onboarding(s: Services, ctx: Ctx) -> dict[str, Any] | None:
    u = ctx.user
    if u.onboarding_state in ("done", "dismissed"):
        return None
    uid = u.user_id
    act = s.activity
    steps = [
        {"key": "topics", "label": "Choose the topics you follow", "link": "/account#topics",
         "done": bool(u.preferred_topics)},
        {"key": "emails", "label": "Pick how often you get the email digest", "link": "/account#emails",
         "done": u.onboarding_state not in (None, "new")},
        {"key": "save", "label": "Save an item to read later", "link": "/library",
         "done": act.repo(A.SavedItem).count({"user_id": uid}) > 0},
        {"key": "calendar", "label": "Add a deadline or event to your calendar", "link": "/calendar",
         "done": act.repo(A.EventRegistration).count({"user_id": uid}) > 0
         or act.repo(A.ActivityEvent).count({"user_id": uid, "event_type": "calendar_download"}) > 0},
    ]
    done = sum(x["done"] for x in steps)
    return {"steps": steps, "done": done, "total": len(steps)}


@router.get("/briefing")
def briefing(ctx: Ctx = Depends(current_user), s: Services = Depends(svc)):
    snap = s.snap
    t = now()
    today = t.date()
    rk = ranker_for(s, ctx)
    cfg = rk.cfg
    n_head = int(s.cfg.ranking.get("briefing_headline_count", 5))

    visible = snap.visible
    new_items = [r for r in visible if snap.appeared(r) > ctx.since]
    window = timedelta(days=int(s.cfg.ranking.get("first_visit_window_days", 14)))
    recent = [r for r in visible if snap.published(r) >= t - window or snap.appeared(r) > ctx.since]
    ranked = rk.rank(recent)
    shown: set[str] = set()

    def take(pool: list[Scored], n: int, ref: str, per_topic: int | None = None) -> list[dict]:
        out, topics = [], Counter()
        for x in pool:
            rid = x.resource.resource_id
            if rid in shown:
                continue
            if per_topic:
                l1 = {snap.level1(t) for t in snap.res_topics.get(rid, [])} or {"none"}
                if any(topics[t] >= per_topic for t in l1):
                    continue
                topics.update(l1)
            shown.add(rid)
            out.append(card(s, ctx, x, ref))
            if len(out) >= n:
                break
        return out

    # 1. headlines: the 3-5 things that matter most (High/Medium impact when there are
    #    enough), at most 2 from one topic
    important = [x for x in ranked if x.resource.impact in ("High", "Medium")]
    headlines = take(important, n_head, "briefing", per_topic=2)
    if len(headlines) < 3:
        headlines += take(ranked, n_head - len(headlines), "briefing", per_topic=2)

    # 2. Policy & Compliance Watch: the best-scoring regulation items (deadlines count in the score)
    policy_pool = [x for x in rk.rank([r for r in visible if r.resource_id in snap.policy_by_res])
                   if x.resource.status != "Withdrawn"]
    policy = []
    for x in policy_pool:
        if len(policy) >= 3:
            break
        if x.resource.resource_id in shown:      # each item appears once on the page
            continue
        shown.add(x.resource.resource_id)
        c = card(s, ctx, x, "policy_watch")
        c["policy"] = policy_fields(snap.policy_by_res[x.resource.resource_id])
        policy.append(c)

    # 3. Hot this week: next best items published in the last 7 days
    week = [x for x in ranked if snap.published(x.resource) >= t - timedelta(days=7)]
    hot = take(week, 10, "briefing")

    # 4. Top resources for your role (last 30 days)
    role_items = []
    if ctx.user.role_id:
        pool = [r for r in visible if ctx.user.role_id in snap.res_roles.get(r.resource_id, [])
                and snap.published(r) >= t - timedelta(days=30)]
        role_items = take(rk.rank(pool), 5, "briefing")

    # 5. Trending with peers
    trending_pool = [x for x in rk.rank([r for r in visible if rk.peer_counts.get(r.resource_id)])
                     if rk.peer_counts.get(x.resource.resource_id, 0) >= 1]
    trending_pool.sort(key=lambda x: -rk.peer_counts.get(x.resource.resource_id, 0))
    trending = take(trending_pool, 5, "briefing")

    # 6. Upcoming deadlines (30 days) and events (60 days), in this user's states or federal
    def applies(j: str | None) -> bool:
        return not j or not j.startswith("US-") or j == "US-Federal" or j in rk.states

    end = today + timedelta(days=int(cfg["deadline_window_days"]))
    vis_ids = {r.resource_id for r in visible}
    deadlines = sorted((d for d in snap.deadlines
                        if d.due_date and today <= as_date(d.due_date) <= end and applies(d.jurisdiction)
                        and (not d.resource_id or d.resource_id in vis_ids)),
                       key=lambda d: as_date(d.due_date))
    events = sorted((e for e in snap.events if e.start_at and t <= aware(e.start_at) <= t + timedelta(days=60)),
                    key=lambda e: aware(e.start_at))

    # stat strip
    act = s.activity
    open_research = act.repo(A.LLMSearchRequest).count(
        {"user_id": ctx.user.user_id, "status": ("queued", "running")})
    open_analysis = act.repo(A.AnalysisRequest).count(
        {"user_id": ctx.user.user_id, "status": ("Received", "In review", "In progress")})
    unread = act.repo(A.Notification).count({"user_id": ctx.user.user_id, "read_at": None})

    # long absence: group what's new by topic ("38 new in Finance")
    by_topic = None
    if len(new_items) > LONG_ABSENCE_NEW_ITEMS:
        cnt = Counter(snap.level1(tp) for r in new_items for tp in
                      {snap.level1(x) for x in snap.res_topics.get(r.resource_id, [])})
        by_topic = [{"id": k, "name": snap.topics[k].name if k in snap.topics else k, "count": n}
                    for k, n in cnt.most_common()]

    sponsored = None
    if s.cfg.features.get("partner_offers"):
        live = [o for o in snap.extra.get("offers", []) if o.featured
                and (not o.active_from or as_date(o.active_from) <= today)
                and (not o.active_to or as_date(o.active_to) >= today)]
        if live:
            o = live[0]
            sponsored = {"offer_id": o.offer_id, "partner": o.partner_name, "title": o.title,
                         "description": o.description, "label": "Sponsored"}

    run = snap.last_run
    monday = today - timedelta(days=today.weekday())
    s.log.event(ctx.user, ctx.session_id, "briefing_view", page="/briefing",
                metadata={"headlines": [h["id"] for h in headlines]})
    return {
        "week_of": monday,
        "first_visit": ctx.first_visit,
        "first_visit_note": ("First visit, so everything published in the last "
                             f"{window.days} days counts as new.") if ctx.first_visit else None,
        "library_status": {"updated_at": snap.library_updated_at,
                           "last_run_at": run.finished_at if run else None,
                           "last_run_new_items": run.items_new if run else None},
        "stats": {"new_since_last_visit": len(new_items),
                  "deadlines_next_30_days": len(deadlines),
                  "upcoming_events": len(events),
                  "unread_notifications": unread,
                  "open_requests": open_research + open_analysis},
        "onboarding": onboarding(s, ctx),
        "headlines": headlines,
        "policy_watch": policy,
        "hot_this_week": hot,
        "upcoming": {"deadlines": [deadline_row(snap, d) for d in deadlines[:5]],
                     "events": [event_row(snap, e) for e in events[:5]]},
        "for_your_role": role_items,
        "trending_with_peers": trending,
        "new_by_topic": by_topic,
        "sponsored": sponsored,
    }


@router.get("/resources/{resource_id}/why")
def why(resource_id: str, ctx: Ctx = Depends(current_user), s: Services = Depends(svc)):
    """Why am I seeing this? Reasons and the score breakdown for one item."""
    r = s.snap.resources.get(resource_id)
    if r is None or r.is_active is False:
        raise HTTPException(404, "Item not found.")
    return ranker_for(s, ctx).score(r).why()
