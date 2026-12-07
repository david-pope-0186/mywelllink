"""Writes the user-activity database: Logins, Sessions (visits), ActivityEvents, Queries.

Rules (PLAN 9.4):
* Sign-in attempts are always recorded (a security log), never with a password.
* Everything else is linked to a person only if they agreed to activity tracking
  (`Users.consent_tracking`). Without consent, clicks and page views are not recorded
  and searches are kept without the user ID (so empty searches still show content gaps).
* IP addresses are stored only as salted hashes.
"""

from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime, timezone
from typing import Any

from app.repositories.base import Store
from app.schema import activity as A
from app.schema.lookups import LOOKUPS

# Events the browser may report; the rest are recorded by the server itself.
CLIENT_EVENTS = {
    "page_view", "briefing_view", "resource_outbound_click", "resource_read_complete",
    "search_result_click", "filter_change", "share_item", "calendar_download",
    "notification_open", "onboarding_step_complete", "llm_result_open", "export_brief",
}


def now() -> datetime:
    return datetime.now(timezone.utc).replace(microsecond=0)


def device_type(user_agent: str) -> str:
    ua = user_agent or ""
    if re.search(r"iPad|Tablet", ua):
        return "tablet"
    if re.search(r"Mobi|Android|iPhone", ua):
        return "mobile"
    return "desktop" if ua else "other"


def browser_family(user_agent: str) -> str:
    ua = user_agent or ""
    for token, name in (("Edg/", "Edge"), ("OPR/", "Opera"), ("Firefox/", "Firefox"),
                        ("Chrome/", "Chrome"), ("Safari/", "Safari")):
        if token in ua:
            return name
    return "Other"


class ActivityLog:
    def __init__(self, store: Store, salt: str, *, require_consent: bool = True):
        self.store = store
        self.salt = salt
        self.require_consent = require_consent

    def ip_hash(self, ip: str | None) -> str | None:
        if not ip:
            return None
        return hashlib.sha256(f"{self.salt}|{ip}".encode()).hexdigest()[:20]

    def tracked(self, user: A.User | None) -> bool:
        return user is not None and (not self.require_consent or bool(user.consent_tracking))

    # ---- sign-ins and visits ------------------------------------------------------------
    def login(self, *, user_id: str | None, success: bool, reason: str | None, ip: str | None,
              user_agent: str, method: str = "password") -> A.Login:
        return self.store.repo(A.Login).add({
            "user_id": user_id, "timestamp": now(), "method": method, "success": success,
            "failure_reason": reason if not success else None, "ip_hash": self.ip_hash(ip),
            "user_agent_family": browser_family(user_agent), "device_type": device_type(user_agent),
        })

    def start_visit(self, user: A.User, *, login_id: str | None, user_agent: str) -> A.Session:
        t = now()
        return self.store.repo(A.Session).add({
            "user_id": user.user_id, "login_id": login_id, "started_at": t, "ended_at": t,
            "duration_sec": 0, "pages_viewed": 0, "device_type": device_type(user_agent),
        })

    def touch_visit(self, session_id: str | None, *, page: str | None = None) -> None:
        if not session_id:
            return
        repo = self.store.repo(A.Session)
        s = repo.get(session_id)
        if s is None:
            return
        t = now()
        started = s.started_at or t
        started = started if started.tzinfo else started.replace(tzinfo=timezone.utc)
        changes: dict[str, Any] = {"ended_at": t, "duration_sec": int((t - started).total_seconds())}
        if page is not None:
            changes["pages_viewed"] = (s.pages_viewed or 0) + 1
            if not s.entry_page:
                changes["entry_page"] = page[:200]
        repo.update(session_id, **changes)

    # ---- clickstream ---------------------------------------------------------------------
    def event(self, user: A.User | None, session_id: str | None, event_type: str, *,
              object_type: str | None = None, object_id: str | None = None, page: str | None = None,
              referrer: str | None = None, position: int | None = None, dwell_sec: int | None = None,
              scroll_depth_pct: int | None = None, metadata: dict | None = None) -> A.ActivityEvent | None:
        if not self.tracked(user):
            return None
        if referrer not in LOOKUPS["referrer_component"]:
            referrer = None
        if object_type not in LOOKUPS["object_type"]:
            object_type = None
        return self.store.repo(A.ActivityEvent).add({
            "user_id": user.user_id, "session_id": session_id, "timestamp": now(),
            "event_type": event_type, "object_type": object_type, "object_id": object_id,
            "page": (page or "")[:200] or None, "referrer_component": referrer,
            "position_in_list": position, "dwell_sec": dwell_sec, "scroll_depth_pct": scroll_depth_pct,
            "metadata_json": json.dumps(metadata, default=str)[:2000] if metadata else None,
        })

    def query(self, user: A.User | None, session_id: str | None, text: str, filters: dict,
              result_ids: list[str]) -> A.Query:
        tracked = self.tracked(user)
        q = self.store.repo(A.Query).add({
            "user_id": user.user_id if tracked else None,
            "session_id": session_id if tracked else None,
            "timestamp": now(), "query_text": text[:500],
            "filters_json": json.dumps({k: v for k, v in filters.items() if v}) or None,
            "result_count": len(result_ids), "top_result_ids": ";".join(result_ids[:10]) or None,
            "zero_results": not result_ids, "escalated_to_llm": False,
        })
        if tracked:
            self.event(user, session_id, "search", object_type="query", object_id=q.query_id,
                       metadata={"results": len(result_ids)})
        return q

    def result_click(self, user: A.User, query_id: str, resource_id: str) -> None:
        repo = self.store.repo(A.Query)
        q = repo.get(query_id)
        if q is None or q.user_id != user.user_id:
            return
        clicked = [x for x in (q.clicked_result_ids or "").split(";") if x]
        if resource_id not in clicked:
            repo.update(query_id, clicked_result_ids=";".join(clicked + [resource_id]))
