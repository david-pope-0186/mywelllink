"""Turn sheet rows into the JSON the UI uses. One place, so every page shows items alike."""

from __future__ import annotations

from datetime import date, datetime
from typing import Any

from app.schema import activity as A
from app.schema import content as C
from app.services.library import IMPACT_RANK, Snapshot, aware, split_ids


def user_profile(s, user: A.User) -> dict[str, Any]:
    snap: Snapshot = s.snap
    org = s.activity.repo(A.Organization).get(user.org_id) if user.org_id else None
    role = snap.roles.get(user.role_id) if user.role_id else None
    return {
        "user_id": user.user_id, "email": user.email,
        "first_name": user.first_name, "last_name": user.last_name, "job_title": user.job_title,
        "role": {"id": role.role_id, "name": role.name} if role else None,
        "seniority": user.seniority, "state": user.state,
        "organization": ({"id": org.org_id, "name": org.name, "facility_type_id": org.facility_type_id,
                          "state": org.state} if org else None),
        "preferred_topics": split_ids(user.preferred_topics),
        "preferred_types": split_ids(user.preferred_types),
        "followed_states": split_ids(user.followed_states),
        "email_digest": user.email_digest, "alert_channels": split_ids(user.alert_channels),
        "timezone": user.timezone, "onboarding_state": user.onboarding_state,
        "consent_tracking": bool(user.consent_tracking), "is_admin": bool(user.is_admin),
        "member_since": user.created_at,
    }


def _ref(d: dict, key: str, name_attr: str = "name") -> dict | None:
    x = d.get(key) if key else None
    return {"id": key, "name": getattr(x, name_attr)} if x is not None else None


def resource_card(snap: Snapshot, r: C.Resource, since: datetime | None = None) -> dict[str, Any]:
    rid = r.resource_id
    src = snap.sources.get(r.source_id) if r.source_id else None
    rtype = snap.types.get(r.resource_type_id) if r.resource_type_id else None
    cluster = snap.clusters.get(r.story_cluster_id or "", [])
    return {
        "id": rid, "title": r.title, "url": r.url,
        "publisher": r.publisher or (src.name if src else None),
        "source": {"id": src.source_id, "name": src.name} if src else None,
        "type": ({"id": rtype.resource_type_id, "name": rtype.name, "group": rtype.group}
                 if rtype else None),
        "published_at": aware(r.published_at),
        "synopsis": r.synopsis, "what_to_do": r.what_to_do,
        "impact": r.impact, "jurisdiction": r.jurisdiction, "status": r.status,
        "topics": [{"id": t, "name": snap.topics[t].name} for t in snap.res_topics.get(rid, [])
                   if t in snap.topics],
        "access": r.access, "reading_time_min": r.reading_time_min,
        "featured": bool(r.featured), "is_new": bool(r.is_new),
        "new_for_you": bool(since and snap.appeared(r) > since),
        "also_reported_by": max(0, len(cluster) - 1),
        "needs_review": bool(r.needs_review),
    }


def resource_detail(snap: Snapshot, r: C.Resource, since: datetime | None = None) -> dict[str, Any]:
    rid = r.resource_id
    out = resource_card(snap, r, since)
    pol = snap.policy_by_res.get(rid)
    out.update({
        "key_points": [x.strip("-• ").strip() for x in (r.key_points or "").splitlines() if x.strip()],
        "impact_reason": r.impact_reason,
        "roles": [_ref(snap.roles, x) for x in snap.res_roles.get(rid, []) if x in snap.roles],
        "facility_types": [_ref(snap.facilities, x) for x in snap.res_facilities.get(rid, [])
                           if x in snap.facilities],
        "author": r.author,
        "policy": policy_fields(pol) if pol else None,
        "deadlines": [deadline_row(snap, d) for d in snap.deadlines if d.resource_id == rid],
        "provenance": {
            "collected_at": aware(r.retrieved_at), "collection_method": r.collection_method,
            "summary_by": r.synopsis_model, "summary_from": r.synopsis_basis,
            "summary_written_at": aware(r.synopsis_created_at),
            "appeared_in_library_at": aware(r.published_to_app_at),
            "last_changed_at": aware(r.last_changed_at),
        },
        "related": [resource_card(snap, x, since) for x in related(snap, r)],
    })
    return out


def related(snap: Snapshot, r: C.Resource, n: int = 5) -> list[C.Resource]:
    """Same story first, then the rule it replaces, then items sharing the most topics."""
    rid = r.resource_id
    seen = {rid}
    out: list[C.Resource] = []
    visible = {x.resource_id: x for x in snap.visible}
    for other in snap.clusters.get(r.story_cluster_id or "", []):
        if other not in seen and other in visible:
            out.append(visible[other])
            seen.add(other)
    for x in snap.visible:
        if x.resource_id not in seen and (x.supersedes_resource_id == rid or r.supersedes_resource_id == x.resource_id):
            out.append(x)
            seen.add(x.resource_id)
    mine = set(snap.res_topics.get(rid, []))
    if mine and len(out) < n:
        scored = []
        for x in snap.visible:
            if x.resource_id in seen:
                continue
            shared = len(mine & set(snap.res_topics.get(x.resource_id, [])))
            if shared:
                scored.append((shared, IMPACT_RANK.get(x.impact or "", 0), snap.published(x), x))
        scored.sort(key=lambda t: t[:3], reverse=True)
        out += [t[3] for t in scored[: n - len(out)]]
    return out[:n]


def policy_fields(p: C.PolicyItem) -> dict[str, Any]:
    return {
        "policy_id": p.policy_id, "agency": p.agency, "docket_id": p.docket_id,
        "rule_stage": p.rule_stage, "status": p.status, "comment_deadline": p.comment_deadline,
        "effective_date": p.effective_date, "compliance_date": p.compliance_date,
        "citation": p.citation, "what_to_do": p.what_to_do, "jurisdiction": p.jurisdiction,
        "impact": p.impact, "affected_facility_types": split_ids(p.affected_facility_types),
    }


def policy_row(snap: Snapshot, p: C.PolicyItem, since: datetime | None = None) -> dict[str, Any]:
    r = snap.resources.get(p.resource_id or "")
    out = policy_fields(p)
    out["resource"] = resource_card(snap, r, since) if r else None
    return out


def deadline_row(snap: Snapshot, d: C.Deadline) -> dict[str, Any]:
    r = snap.resources.get(d.resource_id or "")
    return {
        "deadline_id": d.deadline_id, "type": d.deadline_type, "due_date": d.due_date,
        "description": d.description, "jurisdiction": d.jurisdiction, "policy_id": d.policy_id,
        "resource": ({"id": r.resource_id, "title": r.title, "impact": r.impact, "url": r.url}
                     if r else None),
    }


def event_row(snap: Snapshot, e: C.Event) -> dict[str, Any]:
    return {
        "event_id": e.event_id, "title": e.title, "organizer": e.organizer, "kind": e.event_kind,
        "format": e.format, "start_at": aware(e.start_at), "end_at": aware(e.end_at),
        "timezone": e.timezone, "location": e.location, "registration_url": e.registration_url,
        "cost": e.cost, "description": e.description,
        "topics": [{"id": t, "name": snap.topics[t].name} for t in split_ids(e.topics) if t in snap.topics],
        "resource_id": e.resource_id,
    }


def report_row(x: C.Report) -> dict[str, Any]:
    return {
        "report_id": x.report_id, "title": x.title, "category": x.category,
        "description": x.description, "cohort_definition": x.cohort_definition,
        "cohort_size": x.cohort_size, "small_cohort": bool(x.cohort_size and x.cohort_size < 10),
        "data_source": x.data_source, "period": x.period, "generated_at": aware(x.generated_at),
        "premium": bool(x.premium), "downloadable": bool(x.file_path),
    }


def as_date(v: date | datetime | None) -> date | None:
    if v is None:
        return None
    return v.date() if isinstance(v, datetime) else v
