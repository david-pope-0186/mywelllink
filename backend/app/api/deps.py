"""Shared request plumbing: the services container, the signed-in user and CSRF checks."""

from __future__ import annotations

import threading
import time
from collections import defaultdict, deque
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any

from fastapi import Depends, HTTPException, Request

from app.config import AppConfig
from app.repositories.base import Store
from app.schema import activity as A
from app.services.activity import ActivityLog, now
from app.services.auth_store import AuthStore, TokenInfo
from app.services.library import Library, Snapshot

SESSION_COOKIE = "llh_session"
CSRF_COOKIE = "llh_csrf"
CSRF_HEADER = "X-CSRF-Token"
SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}


@dataclass
class Services:
    cfg: AppConfig
    activity: Store
    library: Library
    auth: AuthStore
    log: ActivityLog
    limiter: "RateLimiter"
    research: Any = None      # ResearchService (None when switched off)
    editor: Any = None        # ContentEditor: safe writes to content.xlsx

    @property
    def snap(self) -> Snapshot:
        return self.library.snap


@dataclass
class Ctx:
    """Who is calling, for this request."""
    user: A.User
    token: str
    info: TokenInfo
    session_id: str | None
    since: datetime          # items that appeared after this are "new since your last visit"
    first_visit: bool


class RateLimiter:
    """At most `limit` attempts per key in `window` seconds (sign-in and sign-up by IP)."""

    def __init__(self, limit: int = 20, window: float = 600):
        self.limit, self.window = limit, window
        self._hits: dict[str, deque] = defaultdict(deque)
        self._lock = threading.Lock()

    def allow(self, key: str) -> bool:
        t = time.monotonic()
        with self._lock:
            q = self._hits[key]
            while q and t - q[0] > self.window:
                q.popleft()
            if len(q) >= self.limit:
                return False
            q.append(t)
            return True


def svc(request: Request) -> Services:
    return request.app.state.svc


def client_ip(request: Request) -> str | None:
    return request.client.host if request.client else None


def begin_visit(s: Services, user: A.User, token: str, *, login_id: str | None,
                user_agent: str) -> tuple[str, datetime | None]:
    """Start a new visit (Sessions row) and remember when the previous one began."""
    prev = user.last_login_at
    visit = s.log.start_visit(user, login_id=login_id, user_agent=user_agent)
    s.activity.repo(A.User).update(user.user_id, last_login_at=visit.started_at)
    s.auth.touch(token, visit_id=visit.session_id, visit_started_at=visit.started_at,
                 prev_visit_at=prev, new_visit=True)
    return visit.session_id, prev


def _aware(dt: datetime | None) -> datetime | None:
    return dt if dt is None or dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def optional_user(request: Request, s: Services = Depends(svc)) -> Ctx | None:
    token = request.cookies.get(SESSION_COOKIE)
    if not token:
        return None
    info = s.auth.lookup(token)
    if info is None:
        return None
    user = s.activity.repo(A.User).get(info.user_id)
    if user is None or (user.status or "active") != "active":
        return None

    gap = timedelta(minutes=s.cfg.auth.get("visit_gap_minutes", 30))
    t = now()
    if info.visit_id is None or t - info.last_seen_at > gap:
        session_id, prev = begin_visit(s, user, token, login_id=None,
                                       user_agent=request.headers.get("user-agent", ""))
        info.prev_visit_at = prev
        user = s.activity.repo(A.User).require(user.user_id)
    else:
        session_id = info.visit_id
        s.auth.touch(token)
        s.log.touch_visit(session_id)

    first = info.prev_visit_at is None
    since = _aware(info.prev_visit_at) or t - timedelta(days=s.cfg.auth.get("first_visit_new_days", 14))
    ctx = Ctx(user, token, info, session_id, since, first)

    if request.method not in SAFE_METHODS:
        sent = request.headers.get(CSRF_HEADER)
        if not sent or sent != info.csrf:
            raise HTTPException(403, "Missing or wrong CSRF token; reload the page and try again.")
    return ctx


def current_user(ctx: Ctx | None = Depends(optional_user)) -> Ctx:
    if ctx is None:
        raise HTTPException(401, "Please sign in.")
    return ctx


def admin_user(ctx: Ctx = Depends(current_user)) -> Ctx:
    if not ctx.user.is_admin:
        raise HTTPException(403, "Administrators only.")
    return ctx
