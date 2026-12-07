"""Ask the research assistant (PLAN 7.6)."""

from __future__ import annotations

import json
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app.schema import activity as A
from app.services.research import ResearchRefused

from .deps import Ctx, Services, current_user, svc

router = APIRouter(prefix="/api/research", tags=["research"])


class Scope(BaseModel):
    jurisdiction: str | None = Field(None, max_length=40)
    topics: list[str] = []
    since: str | None = Field(None, max_length=20)


class AskBody(BaseModel):
    question: str = Field(max_length=2000)
    scope: Scope = Scope()
    query_id: str | None = None


class SaveBody(BaseModel):
    citations: list[int] = Field(min_length=1, max_length=20)


class RateBody(BaseModel):
    rating: Literal["up", "down"]


def _service(s: Services):
    if s.research is None or not s.cfg.features.get("llm_research", True):
        raise HTTPException(403, "The research assistant is switched off.")
    return s.research


def _row(r: A.LLMSearchRequest) -> dict:
    return {"request_id": r.request_id, "question": r.question, "status": r.status, "asked_at": r.timestamp,
            "sources_found": r.sources_found, "sources_saved": r.sources_saved, "rating": r.user_rating,
            "answer_preview": r.answer_summary if r.status == "done" else None}


@router.get("/limits")
def limits(ctx: Ctx = Depends(current_user), s: Services = Depends(svc)):
    rs = _service(s)
    return {"daily_limit": rs.cfg.daily_limit, "asked_today": rs.asked_today(ctx.user.user_id),
            "available": rs.spent_this_month() < rs.cfg.monthly_cap_usd}


@router.post("", status_code=202)
def ask(body: AskBody, ctx: Ctx = Depends(current_user), s: Services = Depends(svc)):
    rs = _service(s)
    snap = s.snap
    topics = [snap.topics[t].name for t in body.scope.topics if t in snap.topics]
    scope = {k: v for k, v in {"jurisdiction": body.scope.jurisdiction, "topics": topics,
                               "since": body.scope.since}.items() if v}
    try:
        req = rs.ask(ctx.user, body.question, scope, body.query_id)
    except ResearchRefused as e:
        raise HTTPException(e.status, str(e)) from None
    s.log.event(ctx.user, ctx.session_id, "llm_search_request", object_type="query", object_id=req.request_id)
    return _row(req)


@router.get("")
def my_requests(ctx: Ctx = Depends(current_user), s: Services = Depends(svc)):
    rows = s.activity.repo(A.LLMSearchRequest).list({"user_id": ctx.user.user_id}, order_by="timestamp",
                                                     descending=True, limit=50)
    return [_row(r) for r in rows]


def _mine(s: Services, ctx: Ctx, request_id: str) -> A.LLMSearchRequest:
    r = s.activity.repo(A.LLMSearchRequest).get(request_id)
    if r is None or r.user_id != ctx.user.user_id:
        raise HTTPException(404, "Research request not found.")
    return r


@router.get("/{request_id}")
def get_request(request_id: str, ctx: Ctx = Depends(current_user), s: Services = Depends(svc)):
    rs = _service(s)
    r = _mine(s, ctx, request_id)
    out = _row(r)
    out["scope"] = json.loads(r.scope) if r.scope else {}
    if r.status == "done":
        data = rs.result(request_id) or {}
        cites = data.get("citations", [])
        known = rs.in_library([c["url"] for c in cites])
        for c in cites:
            c["in_library"] = known.get(c["url"])
        out.update({k: data.get(k) for k in ("answer", "key_takeaways", "what_to_do", "caveats", "disclaimer")})
        out["citations"] = cites
    return out


@router.post("/{request_id}/save")
def save(request_id: str, body: SaveBody, ctx: Ctx = Depends(current_user), s: Services = Depends(svc)):
    rs = _service(s)
    _mine(s, ctx, request_id)
    try:
        out = rs.save(ctx.user, request_id, body.citations)
    except ResearchRefused as e:
        raise HTTPException(e.status, str(e)) from None
    for rid in (out.get("resource_ids") or {}).values():
        s.log.event(ctx.user, ctx.session_id, "save_item", object_type="resource", object_id=rid,
                    referrer="search", metadata={"from_research": request_id})
    return out


@router.post("/{request_id}/rate")
def rate(request_id: str, body: RateBody, ctx: Ctx = Depends(current_user), s: Services = Depends(svc)):
    _mine(s, ctx, request_id)
    s.activity.repo(A.LLMSearchRequest).update(request_id, user_rating=body.rating)
    s.log.event(ctx.user, ctx.session_id, "feedback", object_type="query", object_id=request_id,
                metadata={"rating": body.rating, "research": True})
    return {"ok": True}
