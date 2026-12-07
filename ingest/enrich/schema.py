"""What enrichment produces for each item, and the taxonomy it must stay within."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator

from app.schema.lookups import LOOKUPS

SYNOPSIS_MAX_WORDS = 60


class Enrichment(BaseModel):
    """Everything we add to a raw item before it goes into the library."""

    is_relevant: bool = True
    synopsis: str
    key_points: list[str] = Field(default_factory=list)
    what_to_do: str | None = None
    resource_type: str | None = None          # a ResourceTypes name
    topic_ids: list[str] = Field(default_factory=list)
    role_ids: list[str] = Field(default_factory=list)
    facility_type_ids: list[str] = Field(default_factory=list)
    jurisdiction: str | None = None
    impact: Literal["High", "Medium", "Low"] = "Low"
    impact_reason: str | None = None
    status: str | None = None
    comment_deadline: date | None = None
    effective_date: date | None = None
    compliance_date: date | None = None
    event_start: date | None = None
    event_end: date | None = None
    event_format: str | None = None
    event_location: str | None = None
    reading_time_min: int | None = None
    confidence: float = 0.5
    # set by the enricher, not by the model
    model: str = "rules-v1"
    basis: str = "abstract_only"               # full_text / abstract_only / title_only
    tokens_in: int = 0
    tokens_out: int = 0
    cost_usd: float = 0.0

    @field_validator("synopsis")
    @classmethod
    def _limit_words(cls, v: str) -> str:
        words = v.split()
        return v if len(words) <= SYNOPSIS_MAX_WORDS else " ".join(words[:SYNOPSIS_MAX_WORDS]).rstrip(",;") + "…"

    @field_validator("key_points")
    @classmethod
    def _three_points(cls, v: list[str]) -> list[str]:
        return [p.strip() for p in v if p and p.strip()][:3]


@dataclass
class Taxonomy:
    topics: dict[str, str]                    # id -> name
    topic_parent: dict[str, str | None]       # id -> parent id
    topic_synonyms: dict[str, list[str]]
    roles: dict[str, str]                     # id -> name
    role_topics: dict[str, set[str]]          # role id -> level-1 topic ids
    facility_types: dict[str, str]
    resource_types: dict[str, str]            # name -> id
    extra: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_rows(cls, topics, roles, facility_types, resource_types) -> "Taxonomy":
        return cls(
            topics={t.topic_id: t.name for t in topics if t.active is not False},
            topic_parent={t.topic_id: t.parent_topic_id for t in topics},
            topic_synonyms={t.topic_id: [s.strip() for s in (t.synonyms or "").split(";") if s.strip()]
                            for t in topics},
            roles={r.role_id: r.name for r in roles},
            role_topics={r.role_id: {x.strip() for x in (r.default_topics or "").split(";") if x.strip()}
                         for r in roles},
            facility_types={f.facility_type_id: f.name for f in facility_types},
            resource_types={rt.name: rt.resource_type_id for rt in resource_types},
        )

    def clean(self, e: Enrichment) -> Enrichment:
        """Drop anything outside the taxonomy; add parent topics; fix lookups."""
        topics = [t for t in dict.fromkeys(e.topic_ids) if t in self.topics]
        for t in list(topics):
            parent = self.topic_parent.get(t)
            if parent and parent not in topics:
                topics.append(parent)
        e.topic_ids = topics
        e.role_ids = [r for r in dict.fromkeys(e.role_ids) if r in self.roles]
        e.facility_type_ids = [f for f in dict.fromkeys(e.facility_type_ids) if f in self.facility_types]
        if e.resource_type not in self.resource_types:
            e.resource_type = None
        if e.jurisdiction not in LOOKUPS["jurisdiction"]:
            e.jurisdiction = None
        if e.status not in LOOKUPS["policy_status"]:
            e.status = None
        if e.event_format not in LOOKUPS["event_format"]:
            e.event_format = None
        if not e.role_ids:   # default: roles whose default topics overlap
            level1 = {t for t in topics if not self.topic_parent.get(t)}
            e.role_ids = [r for r, ts in self.role_topics.items() if ts & level1]
        return e
