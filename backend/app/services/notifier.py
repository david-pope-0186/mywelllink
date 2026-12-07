"""In-app notifications after each publish (PLAN 5A.2 step 7 "Notify").

The daily run writes a small queue file per run (`data/notify_queue/<run_id>.json`: the
items it added and the items that changed). Whoever holds the activity workbook turns it
into Notifications rows:
* the web app, when it reloads the library (it holds the workbook while running), or
* the daily run itself, when the web app is not running.
Processed files move to `data/notify_queue/done/`, so nothing is announced twice.

What gets announced:
* **Saved searches** whose words and filters match new items ("3 new items match '340B'").
* **High-impact items** in a topic the person follows or tagged for their role, in their
  states or federal (at most 5 per person per run).
* **Changes** to High-impact items the person saved.
Emails (daily/weekly digests, instant alerts) arrive in build step 12.
"""

from __future__ import annotations

import json
import logging
import os
import shutil
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from app.repositories.base import Store
from app.schema import activity as A

from .library import Snapshot, split_ids

log = logging.getLogger(__name__)
MAX_POLICY_ALERTS_PER_USER = 5


@dataclass
class NotifySummary:
    files: int = 0
    saved_search: int = 0
    policy_alert: int = 0
    item_changed: int = 0
    errors: list[str] = field(default_factory=list)

    @property
    def total(self) -> int:
        return self.saved_search + self.policy_alert + self.item_changed


def write_manifest(queue_dir: Path, run_id: str, new_ids: list[str], changed_ids: list[str]) -> Path | None:
    if not new_ids and not changed_ids:
        return None
    queue_dir.mkdir(parents=True, exist_ok=True)
    path = queue_dir / f"{run_id}.json"
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps({"run_id": run_id, "new_ids": new_ids, "changed_ids": changed_ids}), encoding="utf-8")
    os.replace(tmp, path)
    return path


def pending(queue_dir: Path) -> list[Path]:
    return sorted(queue_dir.glob("*.json")) if queue_dir.exists() else []


def process_pending(queue_dir: Path, snap: Snapshot, activity: Store) -> NotifySummary:
    total = NotifySummary()
    for path in pending(queue_dir):
        try:
            m = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as e:
            total.errors.append(f"{path.name}: {e}")
            continue
        s = notify(snap, activity, m.get("new_ids") or [], m.get("changed_ids") or [])
        total.files += 1
        total.saved_search += s.saved_search
        total.policy_alert += s.policy_alert
        total.item_changed += s.item_changed
        done = queue_dir / "done"
        done.mkdir(exist_ok=True)
        shutil.move(str(path), done / path.name)
    if total.files:
        log.info("Notifications: %d from %d run(s)", total.total, total.files)
    return total


def notify(snap: Snapshot, activity: Store, new_ids: list[str], changed_ids: list[str]) -> NotifySummary:
    from app.api.library import filter_resources   # same matching as the Library page

    out = NotifySummary()
    users = {u.user_id: u for u in activity.repo(A.User).list()
             if (u.status or "active") == "active" and "in_app" in (u.alert_channels or "in_app")}
    notes = activity.repo(A.Notification)
    already = {(n.user_id, n.type, n.object_id) for n in notes.list()}
    visible = {r.resource_id: r for r in snap.visible}
    new = [visible[i] for i in new_ids if i in visible]
    new_set = {r.resource_id for r in new}

    def add(user_id: str, kind: str, object_type: str, object_id: str, message: str) -> None:
        notes.add({"user_id": user_id, "type": kind, "object_type": object_type, "object_id": object_id,
                   "message": message[:300], "channel": "in_app"})

    # 1. saved searches
    if new:
        for ss in activity.repo(A.SavedSearch).list():
            if ss.user_id not in users or (ss.alert_frequency or "weekly") == "off":
                continue
            f = json.loads(ss.filters_json) if ss.filters_json else {}
            items, _ = filter_resources(
                snap, q=ss.query_text, topic=f.get("topic", []), type_=f.get("type", []), role=f.get("role", []),
                facility=f.get("facility", []), jurisdiction=f.get("jurisdiction", []),
                impact=f.get("impact", []), source=f.get("source", []), status=f.get("status", []),
                since=None, new_only=False, featured=None, user_since=None)
            hits = [r for r in items if r.resource_id in new_set
                    and (not f.get("policy_only") or r.resource_id in snap.policy_by_res)]
            if hits:
                # always linked to the saved search, so emails can follow its alert frequency
                name = ss.name or ss.query_text or "your saved search"
                msg = (f"New for “{name}”: {hits[0].title}" if len(hits) == 1
                       else f"{len(hits)} new items match “{name}”")
                add(ss.user_id, "saved_search", "query", ss.saved_search_id, msg)
                out.saved_search += 1

    # 2. High-impact items for the people they concern
    high = [r for r in new if r.impact == "High"]
    for u in users.values():
        if not high:
            break
        followed = set(split_ids(u.preferred_topics))
        states = {u.state, *split_ids(u.followed_states)} - {None}
        sent = 0
        for r in high:
            if sent >= MAX_POLICY_ALERTS_PER_USER:
                break
            j = r.jurisdiction or ""
            if j.startswith("US-") and j != "US-Federal" and j not in states:
                continue
            topics = snap.res_topics.get(r.resource_id, [])
            mine = any(t in followed or snap.level1(t) in followed for t in topics) or \
                (u.role_id and u.role_id in snap.res_roles.get(r.resource_id, []))
            if not mine or (u.user_id, "policy_alert", r.resource_id) in already:
                continue
            add(u.user_id, "policy_alert", "resource", r.resource_id, f"High impact: {r.title}")
            already.add((u.user_id, "policy_alert", r.resource_id))
            out.policy_alert += 1
            sent += 1

    # 3. changes to High-impact items people saved
    changed = [visible[i] for i in changed_ids if i in visible and visible[i].impact == "High"]
    if changed:
        savers: dict[str, list[str]] = {}
        for s in activity.repo(A.SavedItem).list({"object_type": "resource"}):
            savers.setdefault(s.object_id, []).append(s.user_id)
        for r in changed:
            for uid in savers.get(r.resource_id, []):
                if uid in users:
                    add(uid, "item_changed", "resource", r.resource_id, f"Updated since you saved it: {r.title}")
                    out.item_changed += 1
    return out
