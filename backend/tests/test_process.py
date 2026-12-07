"""Enrichment (rules and Claude with a fake client) and the publish pipeline. No network."""

from __future__ import annotations

import json
from datetime import date, datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from app.schema import CONTENT_MODELS
from app.schema.content import (
    CatalogueRow, Deadline, IngestRun, ItemChange, PolicyItem, Resource, ResourceRole,
    ResourceTopic, Source,
)
from app.storage import ExcelStore
from app.storage.factory import Stores
from ingest.collectors.base import RawItem
from ingest.enrich.claude import ClaudeEnricher, EnricherUnavailable, build_schema
from ingest.enrich.rules import RuleEnricher
from ingest.process import Processor, load_taxonomy, title_key
from ingest.raw_store import RawStore
from scripts import build_workbooks

TODAY = datetime.now(timezone.utc).date()
SOON = (TODAY + timedelta(days=40)).isoformat()


@pytest.fixture
def env(tmp_path):
    build_workbooks.main(["--out-dir", str(tmp_path), "--docs", str(tmp_path / "dd.md")])
    store = ExcelStore(tmp_path / "content.xlsx", CONTENT_MODELS, autoflush_seconds=None)
    stores = Stores(store, store)
    srcs = stores.repo(Source)
    srcs.add({"source_id": "SRC-0001", "name": "Federal Register - CMS documents", "publisher_type": "gov",
              "authority_score": 5, "topics_hint": "T01;T03", "access": "free"})
    srcs.add({"source_id": "SRC-0002", "name": "Healthcare Dive", "publisher_type": "trade",
              "authority_score": 3, "topics_hint": "T08", "access": "free"})
    srcs.add({"source_id": "SRC-0003", "name": "Fierce Healthcare", "publisher_type": "trade",
              "authority_score": 3, "topics_hint": "T08", "access": "free"})
    raw = RawStore(tmp_path / "raw")
    yield stores, raw, load_taxonomy(stores)
    store.close()


def proposed_rule(**kw) -> RawItem:
    base = dict(source_id="SRC-0001", title="Medicare Program; CY 2027 Hospital Outpatient Payment Proposals",
                url="https://www.federalregister.gov/d/2026-12345", collection_method="api",
                published_at=datetime(2026, 11, 20, tzinfo=timezone.utc),
                summary="CMS proposes updates to outpatient payment rates and site-neutral payment.",
                type_hint="Regulation - proposed rule",
                extra={"document_type": "Proposed Rule", "docket_ids": ["CMS-2026-0001"],
                       "rin": ["0938-AV00"], "agencies": ["Centers for Medicare & Medicaid Services"],
                       "comment_deadline": SOON})
    base.update(kw)
    return RawItem(**base)


def news(source_id="SRC-0002", url="https://dive.test/a", title="Ransomware attack disrupts three hospital systems",
         summary="Hackers encrypted EHR systems at three hospitals.", **kw) -> RawItem:
    return RawItem(source_id=source_id, title=title, url=url, collection_method="rss",
                   published_at=datetime(2026, 11, 24, tzinfo=timezone.utc), summary=summary, **kw)


# ---- rules --------------------------------------------------------------------------------

def test_rules_for_a_proposed_rule(env):
    stores, _, tax = env
    src = stores.repo(Source).require("SRC-0001")
    e = RuleEnricher(tax).enrich(proposed_rule().to_json(), src)
    assert (e.status, e.impact, e.resource_type) == ("Comment period open", "High", "Regulation - proposed rule")
    assert "CMS-2026-0001" in e.what_to_do and e.comment_deadline == date.fromisoformat(SOON)
    assert "T01" in e.topic_ids and e.jurisdiction == "US-Federal"
    assert e.model == "rules-v1" and e.basis == "abstract_only"
    assert e.role_ids   # roles inferred from the topics


def test_rules_topics_noise_and_kev(env):
    stores, _, tax = env
    rules = RuleEnricher(tax)
    e = rules.enrich(news().to_json(), stores.repo(Source).require("SRC-0002"))
    assert e.topic_ids[0] == "T05" and e.impact == "High"
    notice = proposed_rule(title="Agency Information Collection Activities: Submission for OMB Review",
                           type_hint=None, extra={}).to_json()
    n = rules.enrich(notice, stores.repo(Source).require("SRC-0001"))
    assert not n.is_relevant and n.impact == "Low"
    kev = news(title="Actively exploited: CVE-2026-1 in Acme PACS",
               extra={"cve": "CVE-2026-1", "vendor": "Acme", "product": "PACS",
                      "federal_due_date": "2026-12-11"}, type_hint="Advisory / alert").to_json()
    assert "patch" in rules.enrich(kev, None).what_to_do


def test_rules_fixes_from_live_review(env):
    stores, _, tax = env
    rules = RuleEnricher(tax)
    gov = stores.repo(Source).require("SRC-0001")
    # "(d)" in "HHS 405(d) practices" must not become a one-letter keyword
    plain = rules.enrich(news(title="Hospital board approves new strategic plan for the region",
                              extra={}).to_json(), None)
    assert "T05-02" not in plain.topic_ids
    # a comment period with no provider angle is Medium, not High; "Docket No." is not repeated
    petition = proposed_rule(title="VIAVI Solutions; Filing of Color Additive Petition",
                             summary="A company petitions to list a color additive.",
                             extra={"document_type": "Proposed Rule", "comment_deadline": SOON,
                                    "docket_ids": ["Docket No. FDA-2026-C-1"]}).to_json()
    p = rules.enrich(petition, gov)
    assert p.impact == "Medium" and "docket FDA-2026-C-1)" in p.what_to_do
    # exploited software: Medium unless ransomware use is known
    kev = news(title="Actively exploited: CVE-2026-2 in Drupal Core", type_hint="Advisory / alert",
               summary="Remote code execution.", extra={"cve": "CVE-2026-2", "vendor": "Drupal",
                                                         "product": "Core"}).to_json()
    assert rules.enrich(kev, None).impact == "Medium"


# ---- Claude (fake client) ---------------------------------------------------------------------------

class FakeClaude:
    def __init__(self, reply=None, stop_reason="end_turn", raise_exc=None):
        self.calls = []
        self.reply, self.stop_reason, self.raise_exc = reply, stop_reason, raise_exc
        self.beta = SimpleNamespace(messages=SimpleNamespace(create=self.create))

    def create(self, **kw):
        self.calls.append(kw)
        if self.raise_exc:
            raise self.raise_exc
        return SimpleNamespace(
            model=kw["model"], stop_reason=self.stop_reason,
            content=[SimpleNamespace(type="text", text=json.dumps(self.reply))],
            usage=SimpleNamespace(input_tokens=200, output_tokens=300, cache_creation_input_tokens=0,
                                  cache_read_input_tokens=3000))


def good_reply(**kw):
    reply = {"is_relevant": True,
             "synopsis": "CMS proposes 2027 outpatient payment changes, expanding site-neutral cuts. "
                         "Hospitals with off-campus departments face lower payments.",
             "key_points": ["2.6% update", "Site-neutral expansion", "Comments due in 60 days", "extra"],
             "what_to_do": "Model the revenue effect and comment by the deadline.",
             "resource_type": "Regulation - proposed rule",
             "topic_ids": ["T01-01", "T99"], "role_ids": ["R-CFO", "R-CEO"], "facility_type_ids": ["F-ACUTE"],
             "jurisdiction": "US-Federal", "impact": "High", "impact_reason": "Cuts payment.",
             "status": "Comment period open", "comment_deadline": SOON, "effective_date": None,
             "compliance_date": None, "event_start": None, "event_end": None, "event_format": None,
             "event_location": None, "reading_time_min": 12, "confidence": 0.9}
    reply.update(kw)
    return reply


def claude(tax, fake, **kw):
    return ClaudeEnricher(tax, model="claude-opus-5-5", prices={"claude-opus-5-5": [4.0, 20.0]},
                          client=fake, **kw)


def test_claude_request_shape_and_cleaning(env):
    stores, _, tax = env
    fake = FakeClaude(good_reply())
    e = claude(tax, fake).enrich(proposed_rule().to_json(), stores.repo(Source).require("SRC-0001"))
    call = fake.calls[0]
    assert call["model"] == "claude-opus-5-5" and call["fallbacks"] == "default"
    assert call["betas"] == ["server-side-fallback-2026-07-01"]
    assert call["output_config"]["effort"] == "medium"          # government source -> policy effort
    assert call["output_config"]["format"]["type"] == "json_schema"
    assert call["system"][0]["cache_control"] == {"type": "ephemeral"}
    assert "temperature" not in call and "thinking" not in call
    assert "<item>" in call["messages"][0]["content"]
    assert e.topic_ids == ["T01-01", "T01"]                     # unknown dropped, parent added
    assert len(e.key_points) == 3 and e.model == "claude-opus-5-5"
    # 200 uncached input at $4/M + 3000 cache reads at 10% + 300 output at $20/M
    assert e.tokens_in == 3200 and e.cost_usd == pytest.approx(200 * 4e-6 + 3000 * 0.4e-6 + 300 * 20e-6)


def test_schema_is_strict(env):
    _, _, tax = env
    schema = build_schema(tax)
    assert schema["additionalProperties"] is False and set(schema["required"]) == set(schema["properties"])
    assert "T01-01" in schema["properties"]["topic_ids"]["items"]["enum"]


def test_claude_refusal_falls_back_and_unavailable_stops(env):
    stores, _, tax = env
    src = stores.repo(Source).require("SRC-0002")
    e = claude(tax, FakeClaude(good_reply(), stop_reason="refusal")).enrich(news().to_json(), src)
    assert e.model == "rules-v1" and e.cost_usd > 0          # refused call still billed
    with pytest.raises(EnricherUnavailable):
        claude(tax, FakeClaude(raise_exc=TypeError("no auth"))).enrich(news().to_json(), src)
    broke = claude(tax, FakeClaude(good_reply()), budget_usd=0.0)
    with pytest.raises(EnricherUnavailable, match="budget"):
        broke.enrich(news().to_json(), src)


# ---- pipeline --------------------------------------------------------------------------------

def test_pipeline_publishes_links_policy_deadlines_catalogue(env):
    stores, raw, tax = env
    repeat = news(url="https://dive.test/a?utm_source=x")              # same URL, collected next day
    repeat.retrieved_at += timedelta(days=1)
    for item in (proposed_rule(), news(),
                 news(source_id="SRC-0003", url="https://fierce.test/b"),        # same story, other site
                 repeat):
        raw.save(item)
    s = Processor(stores, raw, RuleEnricher(tax), taxonomy=tax, progress=lambda m: None).run()
    assert (s.new, s.duplicates, s.clustered) == (3, 1, 1)
    res = stores.repo(Resource)
    rule = res.first({"source_id": "SRC-0001"})
    assert rule.is_new and rule.raw_path.endswith(".json") and rule.content_hash and rule.synopsis
    assert rule.publisher == "Centers for Medicare & Medicaid Services" and rule.needs_review
    pol = stores.repo(PolicyItem).first({"resource_id": rule.resource_id})
    assert pol.docket_id == "CMS-2026-0001" and pol.rule_stage == "proposed" and pol.status == "Comment period open"
    [dl] = stores.repo(Deadline).list({"resource_id": rule.resource_id})
    assert dl.deadline_type == "comment" and dl.policy_id == pol.policy_id
    assert stores.repo(ResourceTopic).count({"resource_id": rule.resource_id}) >= 1
    a, b = res.list({"source_id": ["SRC-0002", "SRC-0003"]})
    assert a.story_cluster_id == b.story_cluster_id == a.resource_id
    assert stores.repo(CatalogueRow).count({"dimension": "source"}) == 3
    assert stores.repo(Source).require("SRC-0002").items_total == 1
    run = stores.repo(IngestRun).require(s.run_id)
    assert run.status == "success" and run.items_new == 3

    again = Processor(stores, raw, RuleEnricher(tax), taxonomy=tax, progress=lambda m: None).run()
    assert again.raw_seen == 0                                  # everything already processed


def test_changed_item_is_recorded(env):
    stores, raw, tax = env
    raw.save(news())
    Processor(stores, raw, RuleEnricher(tax), taxonomy=tax, progress=lambda m: None).run()
    changed = news(title="Ransomware attack disrupts four hospital systems")
    changed.retrieved_at = changed.retrieved_at + timedelta(days=1)   # next day's folder
    raw.save(changed)
    s = Processor(stores, raw, RuleEnricher(tax), taxonomy=tax, progress=lambda m: None).run()
    assert s.updated == 1
    r = stores.repo(Resource).first({"source_id": "SRC-0002"})
    assert r.title.endswith("four hospital systems") and r.last_changed_at
    assert stores.repo(ItemChange).count({"resource_id": r.resource_id, "field_changed": "title"}) == 1


def test_routine_notice_is_hidden_and_badges_expire(env):
    stores, raw, tax = env
    raw.save(proposed_rule(title="Privacy Act of 1974; System of Records", url="https://fr.test/sorn",
                           type_hint=None, extra={}))
    p = Processor(stores, raw, RuleEnricher(tax), taxonomy=tax, progress=lambda m: None)
    s = p.run()
    assert s.hidden == 1 and not stores.repo(Resource).first({}).is_active
    old = stores.repo(Resource).first({})
    stores.repo(Resource).update(old.resource_id, published_to_app_at=p.now - timedelta(days=8))
    Processor(stores, raw, RuleEnricher(tax), taxonomy=tax, progress=lambda m: None).run()
    assert stores.repo(Resource).require(old.resource_id).is_new is False


def test_claude_unavailable_midway_uses_rules_and_re_enrich_upgrades(env):
    stores, raw, tax = env
    raw.save(proposed_rule())
    raw.save(news())
    dead = claude(tax, FakeClaude(raise_exc=TypeError("no credentials")))
    s = Processor(stores, raw, dead, taxonomy=tax, progress=lambda m: None).run()
    assert s.by_model["rules-v1"] == 2 and "unavailable" in s.notes[0]

    good = claude(tax, FakeClaude(good_reply()))
    r = Processor(stores, raw, good, taxonomy=tax, progress=lambda m: None).re_enrich()
    assert r.re_enriched == 2
    rule = stores.repo(Resource).first({"source_id": "SRC-0001"})
    assert rule.synopsis_model == "claude-opus-5-5" and rule.what_to_do.startswith("Model the revenue")
    links = stores.repo(ResourceTopic).list({"resource_id": rule.resource_id})
    assert {l.topic_id for l in links} == {"T01-01", "T01"} and all(l.assigned_by == "llm" for l in links)
    assert stores.repo(ResourceRole).count({"resource_id": rule.resource_id}) == 2
    assert stores.repo(PolicyItem).count({"resource_id": rule.resource_id}) == 1   # replaced, not duplicated


def test_title_key():
    assert title_key("The CMS proposes a rule on site-neutral payment") == "cms proposes rule site neutral payment"
    assert title_key("News") is None
