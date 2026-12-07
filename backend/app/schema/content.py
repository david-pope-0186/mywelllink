"""Content database (data/content.xlsx): sources, resources and everything users read."""

from __future__ import annotations

from datetime import date, datetime

from .base import SheetModel, col


class Source(SheetModel):
    SHEET = "Sources"
    WORKBOOK = "content"
    DESCRIPTION = "Every website, feed or API we collect from, and how."
    ID_FIELD = "source_id"
    ID_PREFIX = "SRC-"
    ID_WIDTH = 4

    source_id: str = col("Stable ID.", required=True, example="SRC-0001")
    name: str = col("Source name.", required=True, example="Federal Register")
    homepage_url: str | None = col("Home page.")
    feed_url: str | None = col("RSS/Atom feed, if any.")
    api_endpoint: str | None = col("API endpoint, if any. {NAME} is replaced by the API key NAME from .env.")
    api_date_path: str | None = col("Where the newest date sits in the API reply (dotted path).",
                                    example="results.0.publication_date")
    collection_method: str | None = col("How items are collected.", lookup="source_collection_method")
    frequency: str | None = col("How often to check.", lookup="frequency")
    publisher_type: str | None = col("Kind of publisher.", lookup="publisher_type")
    authority_score: int | None = col("1 (blog) to 5 (government/standards).", example=5)
    access: str | None = col("Free, registration or paywall.", lookup="access")
    licence: str | None = col("Licence/terms note; says whether full text may be stored.")
    robots_ok: bool | None = col("robots.txt allows collection.")
    topics_hint: str | None = col("Topic IDs this source usually feeds (semicolon list).")
    active: bool | None = col("Collected by the daily run.")
    check_status: str | None = col("Result of the last source check.", lookup="check_status")
    check_detail: str | None = col("What the last check found (feed used, HTTP status, problem).")
    items_per_week: float | None = col("Average new items per week seen in the feed/API.")
    last_checked_at: datetime | None = col("Last fetch attempt.")
    last_success_at: datetime | None = col("Last successful fetch (daily run collects since this).")
    last_item_at: datetime | None = col("Publish date of newest item seen.")
    consecutive_failures: int | None = col("Failed days in a row; 3+ flags the source.")
    items_total: int | None = col("Items collected so far.")
    notes: str | None = col("Free notes.")


class Resource(SheetModel):
    SHEET = "Resources"
    WORKBOOK = "content"
    DESCRIPTION = "One row per article, rule, report, template, alert or other item, with its synopsis and full provenance."
    ID_FIELD = "resource_id"
    ID_PREFIX = "RES-"

    resource_id: str = col("Stable ID.", required=True, example="RES-000001")
    title: str = col("Title as published.", required=True)
    url: str | None = col("Original link.")
    canonical_url: str | None = col("Normalized link used for de-duplication.")
    resource_type_id: str | None = col("Type (see ResourceTypes).", example="RT-01")
    # provenance
    source_id: str | None = col("Source it was collected from (see Sources).")
    publisher: str | None = col("Organization that published it (may differ from the source).")
    collection_method: str | None = col("How it was collected.", lookup="item_collection_method")
    fetch_id: str | None = col("Exact fetch (see FetchLog).")
    ingest_run_id: str | None = col("Run that added it (see IngestRuns).")
    retrieved_at: datetime | None = col("When we collected it.")
    published_at: datetime | None = col("Publish date given by the publisher.")
    raw_path: str | None = col("Saved raw copy (data/raw/...; S3 later).")
    content_hash: str | None = col("Fingerprint of the content; a change means the source updated it.")
    last_seen_at: datetime | None = col("Last time the item was seen in its source.")
    last_changed_at: datetime | None = col("Last time its content changed.")
    supersedes_resource_id: str | None = col("Earlier version this replaces (e.g. proposed -> final rule).")
    story_cluster_id: str | None = col("Groups syndicated copies of the same story.")
    access: str | None = col("Free, registration or paywall.", lookup="access")
    full_text_stored: bool | None = col("Full text stored (only when licence allows).")
    author: str | None = col("Author(s).")
    language: str | None = col("Language code.", example="en")
    # synopsis and enrichment
    synopsis: str | None = col("2-3 sentences, at most 60 words, in our own words.")
    synopsis_model: str | None = col("Model or editor that wrote the synopsis.")
    synopsis_basis: str | None = col("What the synopsis was written from.", lookup="synopsis_basis")
    synopsis_created_at: datetime | None = col("When the synopsis was written.")
    key_points: str | None = col("Up to 3 bullets, one per line.")
    what_to_do: str | None = col("One action line, if there is an action.")
    jurisdiction: str | None = col("Where it applies.", lookup="jurisdiction")
    impact: str | None = col("High, Medium or Low.", lookup="impact")
    impact_reason: str | None = col("Why that impact level.")
    status: str | None = col("Policy status, for regulations.", lookup="policy_status")
    reading_time_min: int | None = col("Estimated reading time in minutes.")
    # display and ranking
    is_new: bool | None = col("New since the last daily publish; drives the New badge.")
    published_to_app_at: datetime | None = col("When it became visible in the app.")
    featured: bool | None = col("Shown as Featured.")
    needs_review: bool | None = col("Low-confidence tags or impact; in the review queue.")
    review_status: str | None = col("Editor review state.", lookup="review_status")
    quality_score: float | None = col("0-1 editor/LLM quality estimate.")
    popularity_score: float | None = col("0-1 based on reads.")
    hot_score: float | None = col("Last general hot score (per-user score is computed live).")
    is_active: bool | None = col("Visible in the app.")


class ResourceType(SheetModel):
    SHEET = "ResourceTypes"
    WORKBOOK = "content"
    DESCRIPTION = "Kinds of resource (article, final rule, template...)."
    ID_FIELD = "resource_type_id"

    resource_type_id: str = col("Stable ID.", required=True, example="RT-01")
    name: str = col("Display name.", required=True)
    group: str | None = col("Broad group used for filters.", lookup="resource_group")
    icon: str | None = col("Icon name for the UI.")
    description: str | None = col("What belongs in this type.")
    display_order: int | None = col("Sort order.")


class Topic(SheetModel):
    SHEET = "Topics"
    WORKBOOK = "content"
    DESCRIPTION = "Two-level topic taxonomy; editable without code changes."
    ID_FIELD = "topic_id"

    topic_id: str = col("Stable ID (T01, T01-03...).", required=True)
    name: str = col("Display name.", required=True)
    parent_topic_id: str | None = col("Parent topic for level 2.")
    level: int | None = col("1 or 2.")
    description: str | None = col("What the topic covers.")
    synonyms: str | None = col("Extra search words, semicolon separated.")
    display_order: int | None = col("Sort order.")
    active: bool | None = col("Shown in the app.")


class ResourceTopic(SheetModel):
    SHEET = "ResourceTopics"
    WORKBOOK = "content"
    DESCRIPTION = "Links resources to topics (many to many)."

    resource_id: str = col("Resource.", required=True)
    topic_id: str = col("Topic.", required=True)
    relevance: str | None = col("Primary or secondary.", lookup="relevance")
    assigned_by: str | None = col("Who tagged it.", lookup="assigned_by")


class Role(SheetModel):
    SHEET = "Roles"
    WORKBOOK = "content"
    DESCRIPTION = "Audience roles (CEO, CFO...)."
    ID_FIELD = "role_id"

    role_id: str = col("Stable ID.", required=True, example="R-CEO")
    name: str = col("Display name.", required=True)
    description: str | None = col("Who this is.")
    default_topics: str | None = col("Topic IDs followed by default, semicolon separated.")


class ResourceRole(SheetModel):
    SHEET = "ResourceRoles"
    WORKBOOK = "content"
    DESCRIPTION = "Links resources to the roles they matter to."

    resource_id: str = col("Resource.", required=True)
    role_id: str = col("Role.", required=True)
    assigned_by: str | None = col("Who tagged it.", lookup="assigned_by")


class FacilityType(SheetModel):
    SHEET = "FacilityTypes"
    WORKBOOK = "content"
    DESCRIPTION = "Kinds of healthcare organization."
    ID_FIELD = "facility_type_id"

    facility_type_id: str = col("Stable ID.", required=True, example="F-ACUTE")
    name: str = col("Display name.", required=True)
    description: str | None = col("What it covers.")


class ResourceFacilityType(SheetModel):
    SHEET = "ResourceFacilityTypes"
    WORKBOOK = "content"
    DESCRIPTION = "Links resources to the facility types they affect."

    resource_id: str = col("Resource.", required=True)
    facility_type_id: str = col("Facility type.", required=True)
    assigned_by: str | None = col("Who tagged it.", lookup="assigned_by")


class Tag(SheetModel):
    SHEET = "Tags"
    WORKBOOK = "content"
    DESCRIPTION = "Free tags such as 340B or TEAM model."
    ID_FIELD = "tag_id"

    tag_id: str = col("Stable ID.", required=True)
    name: str = col("Tag text.", required=True)


class ResourceTag(SheetModel):
    SHEET = "ResourceTags"
    WORKBOOK = "content"
    DESCRIPTION = "Links resources to tags."

    resource_id: str = col("Resource.", required=True)
    tag_id: str = col("Tag.", required=True)


class PolicyItem(SheetModel):
    SHEET = "PolicyItems"
    WORKBOOK = "content"
    DESCRIPTION = "Regulations and guidance tracked on Policy Watch."
    ID_FIELD = "policy_id"
    ID_PREFIX = "POL-"

    policy_id: str = col("Stable ID.", required=True)
    resource_id: str | None = col("The resource row with synopsis and provenance.")
    agency: str | None = col("Issuing agency.", example="CMS")
    docket_id: str | None = col("Docket or RIN.")
    rule_stage: str | None = col("Proposed, final, guidance...", lookup="rule_stage")
    status: str | None = col("Current status.", lookup="policy_status")
    comment_deadline: date | None = col("Last day to comment.")
    effective_date: date | None = col("Date it takes effect.")
    compliance_date: date | None = col("Date compliance is required.")
    citation: str | None = col("CFR or statute citation.")
    what_to_do: str | None = col("Action line shown on Policy Watch.")
    affected_facility_types: str | None = col("Facility type IDs, semicolon separated.")
    jurisdiction: str | None = col("Where it applies.", lookup="jurisdiction")
    impact: str | None = col("High, Medium or Low.", lookup="impact")


class Deadline(SheetModel):
    SHEET = "Deadlines"
    WORKBOOK = "content"
    DESCRIPTION = "Dates on the Deadline Calendar."
    ID_FIELD = "deadline_id"
    ID_PREFIX = "DL-"

    deadline_id: str = col("Stable ID.", required=True)
    resource_id: str | None = col("Related resource.")
    policy_id: str | None = col("Related policy item.")
    deadline_type: str | None = col("Kind of deadline.", lookup="deadline_type")
    due_date: date | None = col("The date.")
    description: str | None = col("What is due.")
    jurisdiction: str | None = col("Where it applies.", lookup="jurisdiction")


class Event(SheetModel):
    SHEET = "Events"
    WORKBOOK = "content"
    DESCRIPTION = "Conferences, webinars and workshops."
    ID_FIELD = "event_id"
    ID_PREFIX = "EVT-"

    event_id: str = col("Stable ID.", required=True)
    resource_id: str | None = col("Announcement resource (provenance).")
    title: str = col("Event name.", required=True)
    organizer: str | None = col("Who runs it.")
    event_kind: str | None = col("Webinar, workshop, conference...", lookup="event_kind")
    format: str | None = col("Online, in person or hybrid.", lookup="event_format")
    start_at: datetime | None = col("Start.")
    end_at: datetime | None = col("End.")
    timezone: str | None = col("IANA time zone.", example="America/New_York")
    location: str | None = col("City or 'Online'.")
    registration_url: str | None = col("Where to register.")
    cost: str | None = col("Free, paid or members only.", lookup="cost")
    topics: str | None = col("Topic IDs, semicolon separated.")
    description: str | None = col("Short description.")


class Report(SheetModel):
    SHEET = "Reports"
    WORKBOOK = "content"
    DESCRIPTION = "Benchmark reports in the report library."
    ID_FIELD = "report_id"
    ID_PREFIX = "RPT-"

    report_id: str = col("Stable ID.", required=True)
    title: str = col("Report title.", required=True)
    category: str | None = col("Financial, quality...", lookup="report_category")
    description: str | None = col("What it shows.")
    cohort_definition: str | None = col("How peers are grouped.")
    cohort_size: int | None = col("Organizations in the cohort; small cohorts are flagged.")
    data_source: str | None = col("Where the numbers come from.")
    period: str | None = col("Period covered.", example="2026-Q3")
    generated_at: datetime | None = col("When it was produced.")
    file_path: str | None = col("File or page location.")
    premium: bool | None = col("Premium content.")


class Benchmark(SheetModel):
    SHEET = "Benchmarks"
    WORKBOOK = "content"
    DESCRIPTION = "Peer quartiles by cohort for each metric."
    ID_FIELD = "benchmark_id"

    benchmark_id: str = col("Stable ID.", required=True)
    metric_id: str = col("Metric code.", required=True, example="operating_margin")
    metric_name: str | None = col("Display name.")
    unit: str | None = col("Unit.", example="%")
    cohort_key: str | None = col("Bed-size band x ownership x region.")
    cohort_size: int | None = col("Organizations in the cohort.")
    p25: float | None = col("25th percentile.")
    median: float | None = col("Median.")
    p75: float | None = col("75th percentile.")
    period: str | None = col("Period covered.")
    source: str | None = col("Data source.", example="CMS Hospital Cost Reports")


class GlossaryTerm(SheetModel):
    SHEET = "Glossary"
    WORKBOOK = "content"
    DESCRIPTION = "Acronyms and terms explained on hover."
    ID_FIELD = "term_id"

    term_id: str = col("Stable ID.", required=True)
    term: str = col("Full term.", required=True)
    acronym: str | None = col("Acronym.")
    definition: str | None = col("Plain-language definition.")
    related_topic_id: str | None = col("Topic.")
    source_url: str | None = col("Authoritative definition.")


class PartnerOffer(SheetModel):
    SHEET = "PartnerOffers"
    WORKBOOK = "content"
    DESCRIPTION = "Optional sponsor offers (feature flag partner_offers)."
    ID_FIELD = "offer_id"
    ID_PREFIX = "OFR-"

    offer_id: str = col("Stable ID.", required=True)
    partner_name: str = col("Partner.", required=True)
    title: str | None = col("Offer title.")
    description: str | None = col("Offer text.")
    featured: bool | None = col("Featured partner.")
    active_from: date | None = col("Start date.")
    active_to: date | None = col("End date.")
    contact_route: str | None = col("Where quote requests go.")


class IngestRun(SheetModel):
    SHEET = "IngestRuns"
    WORKBOOK = "content"
    DESCRIPTION = "One row per collection run (daily, priority, backfill, manual)."
    ID_FIELD = "run_id"
    ID_PREFIX = "RUN-"

    run_id: str = col("Stable ID.", required=True)
    run_type: str | None = col("Kind of run.", lookup="run_type")
    started_at: datetime | None = col("Start.")
    finished_at: datetime | None = col("End.")
    steps_completed: str | None = col("Steps done, semicolon separated.")
    status: str | None = col("Outcome.", lookup="run_status")
    sources_run: int | None = col("Sources attempted.")
    sources_failed: int | None = col("Sources that failed.")
    items_found: int | None = col("Items seen.")
    items_new: int | None = col("New items added.")
    items_updated: int | None = col("Existing items that changed.")
    items_dup: int | None = col("Duplicates skipped.")
    discovery_searches: int | None = col("LLM discovery searches made.")
    errors: str | None = col("Error summary.")
    llm_tokens: int | None = col("Tokens used.")
    llm_cost_usd: float | None = col("LLM cost.")
    report_path: str | None = col("Daily report file.")


class FetchLog(SheetModel):
    SHEET = "FetchLog"
    WORKBOOK = "content"
    DESCRIPTION = "Every individual fetch of a source, for tracing items back."
    ID_FIELD = "fetch_id"
    ID_PREFIX = "FET-"

    fetch_id: str = col("Stable ID.", required=True)
    ingest_run_id: str | None = col("Run.")
    source_id: str | None = col("Source.")
    url_requested: str | None = col("URL fetched.")
    started_at: datetime | None = col("When.")
    http_status: int | None = col("HTTP status code.")
    items_found: int | None = col("Items in the response.")
    items_new: int | None = col("New items from this fetch.")
    bytes: int | None = col("Response size.")
    error_message: str | None = col("Error, if any.")


class SourceCandidate(SheetModel):
    SHEET = "SourceCandidates"
    WORKBOOK = "content"
    DESCRIPTION = "Websites found by discovery searches, waiting for admin approval."
    ID_FIELD = "candidate_id"
    ID_PREFIX = "CAN-"

    candidate_id: str = col("Stable ID.", required=True)
    url: str = col("Site URL.", required=True)
    name: str | None = col("Site name.")
    found_by: str | None = col("Search or run that found it.")
    times_seen: int | None = col("How often it has appeared.")
    suggested_topics: str | None = col("Topic IDs, semicolon separated.")
    authority_guess: int | None = col("1-5.")
    status: str | None = col("Review state.", lookup="candidate_status")
    reviewed_by: str | None = col("Admin user ID.")


class ItemChange(SheetModel):
    SHEET = "ItemChanges"
    WORKBOOK = "content"
    DESCRIPTION = "History of changes to items (status, dates, content)."
    ID_FIELD = "change_id"
    ID_PREFIX = "CHG-"

    change_id: str = col("Stable ID.", required=True)
    resource_id: str = col("Resource that changed.", required=True)
    detected_at: datetime | None = col("When the change was found.")
    field_changed: str | None = col("Column that changed.")
    old_value: str | None = col("Before.")
    new_value: str | None = col("After.")


class CatalogueRow(SheetModel):
    SHEET = "Catalogue"
    WORKBOOK = "content"
    DESCRIPTION = "Counts of resources by type, topic, source, role and facility type; regenerated each run."

    dimension: str = col("What is counted.", required=True, lookup="catalogue_dimension")
    key_id: str = col("Type/topic/source ID.", required=True)
    name: str | None = col("Display name.")
    item_count: int | None = col("Number of active resources.")
    newest_published_at: datetime | None = col("Newest item date.")


CONTENT_MODELS: list[type[SheetModel]] = [
    Source, Resource, ResourceType, Topic, ResourceTopic, Role, ResourceRole,
    FacilityType, ResourceFacilityType, Tag, ResourceTag, PolicyItem, Deadline, Event,
    Report, Benchmark, GlossaryTerm, PartnerOffer, IngestRun, FetchLog,
    SourceCandidate, ItemChange, CatalogueRow,
]
