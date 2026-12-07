"""The "Hot & New" ranking engine (PLAN 7.4): one score per user per item, with reasons.

    score = w.recency * recency           half-life 5 days (14 for regulations)
          + w.relevance * relevance       topics followed or recently read, role, facility type, state
          + w.impact * impact             High 1.0, Medium 0.6, Low 0.2
          + w.authority * authority       source authority 1-5, scaled to 0-1
          + w.peer_popularity * peers     opens by people in the same role, last 14 days
          + w.deadline_urgency * urgency  1 if a deadline falls in the next 30 days
    then penalties: already read, a topic the user thumbed down, items from another state.

Weights and windows live in config/ranking.json, so they can be tuned without code.
Every score comes with the reasons a person would recognise ("You follow Finance",
"Comment deadline in 12 days"), shown as "Why am I seeing this?".
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import Any

from app.repositories.base import Store
from app.schema import activity as A
from app.schema import content as C

from .library import Snapshot, aware, split_ids

DEFAULTS: dict[str, Any] = {
    "weights": {"recency": 0.30, "relevance": 0.25, "impact": 0.20, "authority": 0.10,
                "peer_popularity": 0.10, "deadline_urgency": 0.05},
    "recency_half_life_days": {"default": 5, "policy": 14},
    "impact_values": {"High": 1.0, "Medium": 0.6, "Low": 0.2},
    "deadline_window_days": 30,
    "interest_lookback_days": 60,
    "peer_lookback_days": 14,
    "penalties": {"already_read": 0.5, "thumbs_down_topic": 0.3, "same_story_cluster": 0.4},
    "other_state_factor": 0.2,
}
READ_EVENTS = {"resource_open", "resource_read_complete", "resource_outbound_click"}
STATE_NAMES = {
    "AL": "Alabama", "AK": "Alaska", "AZ": "Arizona", "AR": "Arkansas", "CA": "California",
    "CO": "Colorado", "CT": "Connecticut", "DE": "Delaware", "DC": "the District of Columbia",
    "FL": "Florida", "GA": "Georgia", "HI": "Hawaii", "ID": "Idaho", "IL": "Illinois",
    "IN": "Indiana", "IA": "Iowa", "KS": "Kansas", "KY": "Kentucky", "LA": "Louisiana",
    "ME": "Maine", "MD": "Maryland", "MA": "Massachusetts", "MI": "Michigan", "MN": "Minnesota",
    "MS": "Mississippi", "MO": "Missouri", "MT": "Montana", "NE": "Nebraska", "NV": "Nevada",
    "NH": "New Hampshire", "NJ": "New Jersey", "NM": "New Mexico", "NY": "New York",
    "NC": "North Carolina", "ND": "North Dakota", "OH": "Ohio", "OK": "Oklahoma", "OR": "Oregon",
    "PA": "Pennsylvania", "PR": "Puerto Rico", "RI": "Rhode Island", "SC": "South Carolina",
    "SD": "South Dakota", "TN": "Tennessee", "TX": "Texas", "UT": "Utah", "VT": "Vermont",
    "VA": "Virginia", "WA": "Washington", "WV": "West Virginia", "WI": "Wisconsin", "WY": "Wyoming",
}


def state_name(j: str | None) -> str:
    code = (j or "").removeprefix("US-")
    return STATE_NAMES.get(code, code)


def merged_config(cfg: dict[str, Any] | None) -> dict[str, Any]:
    out = {k: (dict(v) if isinstance(v, dict) else v) for k, v in DEFAULTS.items()}
    for k, v in (cfg or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k].update(v)
        else:
            out[k] = v
    return out


@dataclass
class Scored:
    resource: C.Resource
    score: float
    parts: dict[str, float]
    reasons: list[str] = field(default_factory=list)
    next_deadline: date | None = None

    def why(self) -> dict[str, Any]:
        top = sorted(self.parts.items(), key=lambda kv: -kv[1])
        return {"score": round(self.score, 3), "reasons": self.reasons,
                "parts": {k: round(v, 3) for k, v in top}}


class Ranker:
    """Built once per request for one user; scores any number of items."""

    def __init__(self, snap: Snapshot, activity: Store, user: A.User, *, now: datetime,
                 config: dict[str, Any] | None = None, since: datetime | None = None):
        self.snap = snap
        self.user = user
        self.now = now
        self.today = now.date()
        self.since = since
        self.cfg = merged_config(config)
        self.w = self.cfg["weights"]
        org = activity.repo(A.Organization).get(user.org_id) if user.org_id else None
        self.facility = org.facility_type_id if org else None
        states = [user.state, *(split_ids(user.followed_states)), org.state if org else None]
        self.states = {s for s in states if s}
        self.role = user.role_id
        self.role_name = snap.roles[user.role_id].name if user.role_id in snap.roles else None

        # topics the user follows (a level-1 topic covers its sub-topics)
        self.followed = set(split_ids(user.preferred_topics))

        # what they read recently -> interest by topic; everything they ever opened
        events = activity.repo(A.ActivityEvent).list({"user_id": user.user_id})
        look = now - timedelta(days=self.cfg["interest_lookback_days"])
        self.read: set[str] = set()
        interest: Counter = Counter()
        for e in events:
            if e.event_type in READ_EVENTS and e.object_type == "resource" and e.object_id:
                self.read.add(e.object_id)
                if aware(e.timestamp) and aware(e.timestamp) >= look:
                    for t in snap.res_topics.get(e.object_id, ()):
                        interest[snap.level1(t)] += 1
        top = max(interest.values(), default=0)
        self.interest = {t: n / top for t, n in interest.items()} if top else {}

        # topics of items they thumbed down
        down = Counter()
        for f in activity.repo(A.Feedback).list({"user_id": user.user_id, "rating": "down",
                                                 "object_type": "resource"}):
            for t in snap.res_topics.get(f.object_id or "", ()):
                down[snap.level1(t)] += 1
        self.down_topics = {t for t, n in down.items() if n >= 1}

        # opens by other people in the same role (or everyone, if the role is unknown)
        peer_start = now - timedelta(days=self.cfg["peer_lookback_days"])
        peers = {u.user_id for u in activity.repo(A.User).list()
                 if u.user_id != user.user_id and (not self.role or u.role_id == self.role)}
        pc: Counter = Counter()
        seen_pairs = set()
        for e in activity.repo(A.ActivityEvent).list({"event_type": "resource_open"}):
            if e.user_id in peers and aware(e.timestamp) and aware(e.timestamp) >= peer_start:
                if (e.user_id, e.object_id) not in seen_pairs:   # one vote per person
                    seen_pairs.add((e.user_id, e.object_id))
                    pc[e.object_id] += 1
        self.peer_counts = pc
        self.peer_max = max(pc.values(), default=0)

        # nearest upcoming deadline per resource
        window_end = self.today + timedelta(days=self.cfg["deadline_window_days"])
        self.deadline: dict[str, date] = {}
        self.deadline_kind: dict[str, str] = {}

        def note(rid: str | None, d: date | datetime | None, kind: str) -> None:
            if not rid or d is None:
                return
            d = d.date() if isinstance(d, datetime) else d
            if self.today <= d and (rid not in self.deadline or d < self.deadline[rid]):
                self.deadline[rid] = d
                self.deadline_kind[rid] = kind

        for d in snap.deadlines:
            note(d.resource_id, d.due_date, d.deadline_type or "deadline")
        for p in snap.policies:
            note(p.resource_id, p.comment_deadline, "comment")
            note(p.resource_id, p.effective_date, "effective")
            note(p.resource_id, p.compliance_date, "compliance")
        self.window_end = window_end

    # ---- one item --------------------------------------------------------------------
    def is_policy(self, r: C.Resource) -> bool:
        t = self.snap.types.get(r.resource_type_id or "")
        return r.resource_id in self.snap.policy_by_res or bool(t and t.group == "Regulation")

    def score(self, r: C.Resource) -> Scored:
        snap, cfg, rid = self.snap, self.cfg, r.resource_id
        reasons: list[str] = []

        # recency
        half = cfg["recency_half_life_days"]["policy" if self.is_policy(r) else "default"]
        age = max(0.0, (self.now - snap.published(r)).total_seconds() / 86400)
        recency = 0.5 ** (age / half)
        if self.since and snap.appeared(r) > self.since:
            reasons.append("New since your last visit")

        # relevance: topics, interest, role, facility type
        topics = snap.res_topics.get(rid, [])
        level1 = {snap.level1(t) for t in topics}
        followed_hit = [t for t in topics if t in self.followed] or \
                       [t for t in level1 if t in self.followed]
        topic_score = 1.0 if followed_hit else 0.0
        if followed_hit:
            reasons.append(f"You follow {snap.topics[followed_hit[0]].name}"
                           if followed_hit[0] in snap.topics else "Matches a topic you follow")
        interest = max((self.interest.get(t, 0.0) for t in level1), default=0.0)
        if interest >= 0.5 and not followed_hit:
            t = max(level1, key=lambda t: self.interest.get(t, 0.0))
            reasons.append(f"You've been reading about {snap.topics[t].name}" if t in snap.topics
                           else "Similar to what you've been reading")
        roles = snap.res_roles.get(rid, [])
        role_score = 1.0 if self.role and self.role in roles else 0.0
        if role_score and self.role_name:
            reasons.append(f"Relevant to your role ({self.role_name})")
        facs = snap.res_facilities.get(rid, [])
        if not facs or not self.facility:
            fac_score = 0.5
        else:
            fac_score = 1.0 if self.facility in facs else 0.0
            if fac_score:
                reasons.append(f"Affects {snap.facilities[self.facility].name.lower()}s"
                               if self.facility in snap.facilities else "Affects your type of facility")
        relevance = 0.40 * topic_score + 0.20 * interest + 0.25 * role_score + 0.15 * fac_score

        # impact, authority, peers, deadlines
        impact = cfg["impact_values"].get(r.impact or "", 0.2)
        if r.impact == "High":
            reasons.append("High impact" + (f": {r.impact_reason}" if r.impact_reason else ""))
        src = snap.sources.get(r.source_id or "")
        authority = ((src.authority_score or 3) if src else 3) / 5
        peers = self.peer_counts.get(rid, 0) / self.peer_max if self.peer_max else 0.0
        if self.peer_counts.get(rid, 0) >= 2:
            who = f"other members in your role ({self.role_name})" if self.role_name else "other members"
            reasons.append(f"Read by {self.peer_counts[rid]} {who} in the last two weeks")
        nd = self.deadline.get(rid)
        urgency = 1.0 if nd and nd <= self.window_end else 0.0
        if urgency:
            days = (nd - self.today).days
            kind = self.deadline_kind.get(rid, "deadline")
            when = "today" if days == 0 else "tomorrow" if days == 1 else f"in {days} days"
            reasons.append(f"{kind.capitalize()} {'deadline' if kind == 'comment' else 'date'} {when}"
                           if kind in ("comment", "effective", "compliance") else f"Deadline {when}")

        w = self.w
        parts = {"recency": w["recency"] * recency, "relevance": w["relevance"] * relevance,
                 "impact": w["impact"] * impact, "authority": w["authority"] * authority,
                 "peer_popularity": w["peer_popularity"] * peers,
                 "deadline_urgency": w["deadline_urgency"] * urgency}
        score = sum(parts.values())

        # penalties
        pen = cfg["penalties"]
        if rid in self.read:
            score *= 1 - pen["already_read"]
            reasons.append("You've opened this before")
        if level1 & self.down_topics:
            score *= 1 - pen["thumbs_down_topic"]
        j = r.jurisdiction or ""
        if j.startswith("US-") and j != "US-Federal":
            if j in self.states:
                reasons.append(f"Applies in {state_name(j)}")
            else:
                score *= cfg["other_state_factor"]
        return Scored(r, score, parts, reasons, nd)

    def rank(self, items: list[C.Resource], *, collapse_clusters: bool = True) -> list[Scored]:
        """Highest first. Other copies of a story already listed are dropped (briefing) or
        pushed down by the `same_story_cluster` penalty (full lists)."""
        scored = sorted((self.score(r) for r in items), key=lambda s: -s.score)
        seen: set[str] = set()
        out: list[Scored] = []
        for s in scored:
            c = s.resource.story_cluster_id
            if c and c in seen:
                if collapse_clusters:
                    continue
                s.score *= 1 - self.cfg["penalties"]["same_story_cluster"]
            elif c:
                seen.add(c)
            out.append(s)
        if not collapse_clusters:
            out.sort(key=lambda s: -s.score)
        return out
