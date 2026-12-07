# Data dictionary

Generated 2026-11-30T18:19:30Z from `backend/app/schema` (schema version 1.2.0). Do not edit by hand: change the models and run `python -m scripts.build_workbooks --force`.

## content.xlsx

Content database: sources, resources (with synopsis and provenance), taxonomy, policy items, deadlines, events, reports and run logs.

### Sources

Every website, feed or API we collect from, and how. ID: `source_id` (prefix `SRC-`)

| Column | Type | Req. | Dropdown | Description |
|---|---|---|---|---|
| `source_id` | text | Y |  | Stable ID. |
| `name` | text | Y |  | Source name. |
| `homepage_url` | text |  |  | Home page. |
| `feed_url` | text |  |  | RSS/Atom feed, if any. |
| `api_endpoint` | text |  |  | API endpoint, if any. {NAME} is replaced by the API key NAME from .env. |
| `api_date_path` | text |  |  | Where the newest date sits in the API reply (dotted path). |
| `collection_method` | text |  | source_collection_method | How items are collected. |
| `frequency` | text |  | frequency | How often to check. |
| `publisher_type` | text |  | publisher_type | Kind of publisher. |
| `authority_score` | integer |  |  | 1 (blog) to 5 (government/standards). |
| `access` | text |  | access | Free, registration or paywall. |
| `licence` | text |  |  | Licence/terms note; says whether full text may be stored. |
| `robots_ok` | yes/no |  | yes_no | robots.txt allows collection. |
| `topics_hint` | text |  |  | Topic IDs this source usually feeds (semicolon list). |
| `active` | yes/no |  | yes_no | Collected by the daily run. |
| `check_status` | text |  | check_status | Result of the last source check. |
| `check_detail` | text |  |  | What the last check found (feed used, HTTP status, problem). |
| `items_per_week` | number |  |  | Average new items per week seen in the feed/API. |
| `last_checked_at` | datetime |  |  | Last fetch attempt. |
| `last_success_at` | datetime |  |  | Last successful fetch (daily run collects since this). |
| `last_item_at` | datetime |  |  | Publish date of newest item seen. |
| `consecutive_failures` | integer |  |  | Failed days in a row; 3+ flags the source. |
| `items_total` | integer |  |  | Items collected so far. |
| `notes` | text |  |  | Free notes. |
| `created_at` | datetime |  |  | When the row was created (UTC, ISO 8601). |
| `updated_at` | datetime |  |  | When the row was last changed (UTC, ISO 8601). |

### Resources

One row per article, rule, report, template, alert or other item, with its synopsis and full provenance. ID: `resource_id` (prefix `RES-`)

| Column | Type | Req. | Dropdown | Description |
|---|---|---|---|---|
| `resource_id` | text | Y |  | Stable ID. |
| `title` | text | Y |  | Title as published. |
| `url` | text |  |  | Original link. |
| `canonical_url` | text |  |  | Normalized link used for de-duplication. |
| `resource_type_id` | text |  |  | Type (see ResourceTypes). |
| `source_id` | text |  |  | Source it was collected from (see Sources). |
| `publisher` | text |  |  | Organization that published it (may differ from the source). |
| `collection_method` | text |  | item_collection_method | How it was collected. |
| `fetch_id` | text |  |  | Exact fetch (see FetchLog). |
| `ingest_run_id` | text |  |  | Run that added it (see IngestRuns). |
| `retrieved_at` | datetime |  |  | When we collected it. |
| `published_at` | datetime |  |  | Publish date given by the publisher. |
| `raw_path` | text |  |  | Saved raw copy (data/raw/...; S3 later). |
| `content_hash` | text |  |  | Fingerprint of the content; a change means the source updated it. |
| `last_seen_at` | datetime |  |  | Last time the item was seen in its source. |
| `last_changed_at` | datetime |  |  | Last time its content changed. |
| `supersedes_resource_id` | text |  |  | Earlier version this replaces (e.g. proposed -> final rule). |
| `story_cluster_id` | text |  |  | Groups syndicated copies of the same story. |
| `access` | text |  | access | Free, registration or paywall. |
| `full_text_stored` | yes/no |  | yes_no | Full text stored (only when licence allows). |
| `author` | text |  |  | Author(s). |
| `language` | text |  |  | Language code. |
| `synopsis` | text |  |  | 2-3 sentences, at most 60 words, in our own words. |
| `synopsis_model` | text |  |  | Model or editor that wrote the synopsis. |
| `synopsis_basis` | text |  | synopsis_basis | What the synopsis was written from. |
| `synopsis_created_at` | datetime |  |  | When the synopsis was written. |
| `key_points` | text |  |  | Up to 3 bullets, one per line. |
| `what_to_do` | text |  |  | One action line, if there is an action. |
| `jurisdiction` | text |  | jurisdiction | Where it applies. |
| `impact` | text |  | impact | High, Medium or Low. |
| `impact_reason` | text |  |  | Why that impact level. |
| `status` | text |  | policy_status | Policy status, for regulations. |
| `reading_time_min` | integer |  |  | Estimated reading time in minutes. |
| `is_new` | yes/no |  | yes_no | New since the last daily publish; drives the New badge. |
| `published_to_app_at` | datetime |  |  | When it became visible in the app. |
| `featured` | yes/no |  | yes_no | Shown as Featured. |
| `needs_review` | yes/no |  | yes_no | Low-confidence tags or impact; in the review queue. |
| `review_status` | text |  | review_status | Editor review state. |
| `quality_score` | number |  |  | 0-1 editor/LLM quality estimate. |
| `popularity_score` | number |  |  | 0-1 based on reads. |
| `hot_score` | number |  |  | Last general hot score (per-user score is computed live). |
| `is_active` | yes/no |  | yes_no | Visible in the app. |
| `created_at` | datetime |  |  | When the row was created (UTC, ISO 8601). |
| `updated_at` | datetime |  |  | When the row was last changed (UTC, ISO 8601). |

### ResourceTypes

Kinds of resource (article, final rule, template...). ID: `resource_type_id`

| Column | Type | Req. | Dropdown | Description |
|---|---|---|---|---|
| `resource_type_id` | text | Y |  | Stable ID. |
| `name` | text | Y |  | Display name. |
| `group` | text |  | resource_group | Broad group used for filters. |
| `icon` | text |  |  | Icon name for the UI. |
| `description` | text |  |  | What belongs in this type. |
| `display_order` | integer |  |  | Sort order. |
| `created_at` | datetime |  |  | When the row was created (UTC, ISO 8601). |
| `updated_at` | datetime |  |  | When the row was last changed (UTC, ISO 8601). |

### Topics

Two-level topic taxonomy; editable without code changes. ID: `topic_id`

| Column | Type | Req. | Dropdown | Description |
|---|---|---|---|---|
| `topic_id` | text | Y |  | Stable ID (T01, T01-03...). |
| `name` | text | Y |  | Display name. |
| `parent_topic_id` | text |  |  | Parent topic for level 2. |
| `level` | integer |  |  | 1 or 2. |
| `description` | text |  |  | What the topic covers. |
| `synonyms` | text |  |  | Extra search words, semicolon separated. |
| `display_order` | integer |  |  | Sort order. |
| `active` | yes/no |  | yes_no | Shown in the app. |
| `created_at` | datetime |  |  | When the row was created (UTC, ISO 8601). |
| `updated_at` | datetime |  |  | When the row was last changed (UTC, ISO 8601). |

### ResourceTopics

Links resources to topics (many to many).

| Column | Type | Req. | Dropdown | Description |
|---|---|---|---|---|
| `resource_id` | text | Y |  | Resource. |
| `topic_id` | text | Y |  | Topic. |
| `relevance` | text |  | relevance | Primary or secondary. |
| `assigned_by` | text |  | assigned_by | Who tagged it. |
| `created_at` | datetime |  |  | When the row was created (UTC, ISO 8601). |
| `updated_at` | datetime |  |  | When the row was last changed (UTC, ISO 8601). |

### Roles

Audience roles (CEO, CFO...). ID: `role_id`

| Column | Type | Req. | Dropdown | Description |
|---|---|---|---|---|
| `role_id` | text | Y |  | Stable ID. |
| `name` | text | Y |  | Display name. |
| `description` | text |  |  | Who this is. |
| `default_topics` | text |  |  | Topic IDs followed by default, semicolon separated. |
| `created_at` | datetime |  |  | When the row was created (UTC, ISO 8601). |
| `updated_at` | datetime |  |  | When the row was last changed (UTC, ISO 8601). |

### ResourceRoles

Links resources to the roles they matter to.

| Column | Type | Req. | Dropdown | Description |
|---|---|---|---|---|
| `resource_id` | text | Y |  | Resource. |
| `role_id` | text | Y |  | Role. |
| `assigned_by` | text |  | assigned_by | Who tagged it. |
| `created_at` | datetime |  |  | When the row was created (UTC, ISO 8601). |
| `updated_at` | datetime |  |  | When the row was last changed (UTC, ISO 8601). |

### FacilityTypes

Kinds of healthcare organization. ID: `facility_type_id`

| Column | Type | Req. | Dropdown | Description |
|---|---|---|---|---|
| `facility_type_id` | text | Y |  | Stable ID. |
| `name` | text | Y |  | Display name. |
| `description` | text |  |  | What it covers. |
| `created_at` | datetime |  |  | When the row was created (UTC, ISO 8601). |
| `updated_at` | datetime |  |  | When the row was last changed (UTC, ISO 8601). |

### ResourceFacilityTypes

Links resources to the facility types they affect.

| Column | Type | Req. | Dropdown | Description |
|---|---|---|---|---|
| `resource_id` | text | Y |  | Resource. |
| `facility_type_id` | text | Y |  | Facility type. |
| `assigned_by` | text |  | assigned_by | Who tagged it. |
| `created_at` | datetime |  |  | When the row was created (UTC, ISO 8601). |
| `updated_at` | datetime |  |  | When the row was last changed (UTC, ISO 8601). |

### Tags

Free tags such as 340B or TEAM model. ID: `tag_id`

| Column | Type | Req. | Dropdown | Description |
|---|---|---|---|---|
| `tag_id` | text | Y |  | Stable ID. |
| `name` | text | Y |  | Tag text. |
| `created_at` | datetime |  |  | When the row was created (UTC, ISO 8601). |
| `updated_at` | datetime |  |  | When the row was last changed (UTC, ISO 8601). |

### ResourceTags

Links resources to tags.

| Column | Type | Req. | Dropdown | Description |
|---|---|---|---|---|
| `resource_id` | text | Y |  | Resource. |
| `tag_id` | text | Y |  | Tag. |
| `created_at` | datetime |  |  | When the row was created (UTC, ISO 8601). |
| `updated_at` | datetime |  |  | When the row was last changed (UTC, ISO 8601). |

### PolicyItems

Regulations and guidance tracked on Policy Watch. ID: `policy_id` (prefix `POL-`)

| Column | Type | Req. | Dropdown | Description |
|---|---|---|---|---|
| `policy_id` | text | Y |  | Stable ID. |
| `resource_id` | text |  |  | The resource row with synopsis and provenance. |
| `agency` | text |  |  | Issuing agency. |
| `docket_id` | text |  |  | Docket or RIN. |
| `rule_stage` | text |  | rule_stage | Proposed, final, guidance... |
| `status` | text |  | policy_status | Current status. |
| `comment_deadline` | date |  |  | Last day to comment. |
| `effective_date` | date |  |  | Date it takes effect. |
| `compliance_date` | date |  |  | Date compliance is required. |
| `citation` | text |  |  | CFR or statute citation. |
| `what_to_do` | text |  |  | Action line shown on Policy Watch. |
| `affected_facility_types` | text |  |  | Facility type IDs, semicolon separated. |
| `jurisdiction` | text |  | jurisdiction | Where it applies. |
| `impact` | text |  | impact | High, Medium or Low. |
| `created_at` | datetime |  |  | When the row was created (UTC, ISO 8601). |
| `updated_at` | datetime |  |  | When the row was last changed (UTC, ISO 8601). |

### Deadlines

Dates on the Deadline Calendar. ID: `deadline_id` (prefix `DL-`)

| Column | Type | Req. | Dropdown | Description |
|---|---|---|---|---|
| `deadline_id` | text | Y |  | Stable ID. |
| `resource_id` | text |  |  | Related resource. |
| `policy_id` | text |  |  | Related policy item. |
| `deadline_type` | text |  | deadline_type | Kind of deadline. |
| `due_date` | date |  |  | The date. |
| `description` | text |  |  | What is due. |
| `jurisdiction` | text |  | jurisdiction | Where it applies. |
| `created_at` | datetime |  |  | When the row was created (UTC, ISO 8601). |
| `updated_at` | datetime |  |  | When the row was last changed (UTC, ISO 8601). |

### Events

Conferences, webinars and workshops. ID: `event_id` (prefix `EVT-`)

| Column | Type | Req. | Dropdown | Description |
|---|---|---|---|---|
| `event_id` | text | Y |  | Stable ID. |
| `resource_id` | text |  |  | Announcement resource (provenance). |
| `title` | text | Y |  | Event name. |
| `organizer` | text |  |  | Who runs it. |
| `event_kind` | text |  | event_kind | Webinar, workshop, conference... |
| `format` | text |  | event_format | Online, in person or hybrid. |
| `start_at` | datetime |  |  | Start. |
| `end_at` | datetime |  |  | End. |
| `timezone` | text |  |  | IANA time zone. |
| `location` | text |  |  | City or 'Online'. |
| `registration_url` | text |  |  | Where to register. |
| `cost` | text |  | cost | Free, paid or members only. |
| `topics` | text |  |  | Topic IDs, semicolon separated. |
| `description` | text |  |  | Short description. |
| `created_at` | datetime |  |  | When the row was created (UTC, ISO 8601). |
| `updated_at` | datetime |  |  | When the row was last changed (UTC, ISO 8601). |

### Reports

Benchmark reports in the report library. ID: `report_id` (prefix `RPT-`)

| Column | Type | Req. | Dropdown | Description |
|---|---|---|---|---|
| `report_id` | text | Y |  | Stable ID. |
| `title` | text | Y |  | Report title. |
| `category` | text |  | report_category | Financial, quality... |
| `description` | text |  |  | What it shows. |
| `cohort_definition` | text |  |  | How peers are grouped. |
| `cohort_size` | integer |  |  | Organizations in the cohort; small cohorts are flagged. |
| `data_source` | text |  |  | Where the numbers come from. |
| `period` | text |  |  | Period covered. |
| `generated_at` | datetime |  |  | When it was produced. |
| `file_path` | text |  |  | File or page location. |
| `premium` | yes/no |  | yes_no | Premium content. |
| `created_at` | datetime |  |  | When the row was created (UTC, ISO 8601). |
| `updated_at` | datetime |  |  | When the row was last changed (UTC, ISO 8601). |

### Benchmarks

Peer quartiles by cohort for each metric. ID: `benchmark_id`

| Column | Type | Req. | Dropdown | Description |
|---|---|---|---|---|
| `benchmark_id` | text | Y |  | Stable ID. |
| `metric_id` | text | Y |  | Metric code. |
| `metric_name` | text |  |  | Display name. |
| `unit` | text |  |  | Unit. |
| `cohort_key` | text |  |  | Bed-size band x ownership x region. |
| `cohort_size` | integer |  |  | Organizations in the cohort. |
| `p25` | number |  |  | 25th percentile. |
| `median` | number |  |  | Median. |
| `p75` | number |  |  | 75th percentile. |
| `period` | text |  |  | Period covered. |
| `source` | text |  |  | Data source. |
| `created_at` | datetime |  |  | When the row was created (UTC, ISO 8601). |
| `updated_at` | datetime |  |  | When the row was last changed (UTC, ISO 8601). |

### Glossary

Acronyms and terms explained on hover. ID: `term_id`

| Column | Type | Req. | Dropdown | Description |
|---|---|---|---|---|
| `term_id` | text | Y |  | Stable ID. |
| `term` | text | Y |  | Full term. |
| `acronym` | text |  |  | Acronym. |
| `definition` | text |  |  | Plain-language definition. |
| `related_topic_id` | text |  |  | Topic. |
| `source_url` | text |  |  | Authoritative definition. |
| `created_at` | datetime |  |  | When the row was created (UTC, ISO 8601). |
| `updated_at` | datetime |  |  | When the row was last changed (UTC, ISO 8601). |

### PartnerOffers

Optional sponsor offers (feature flag partner_offers). ID: `offer_id` (prefix `OFR-`)

| Column | Type | Req. | Dropdown | Description |
|---|---|---|---|---|
| `offer_id` | text | Y |  | Stable ID. |
| `partner_name` | text | Y |  | Partner. |
| `title` | text |  |  | Offer title. |
| `description` | text |  |  | Offer text. |
| `featured` | yes/no |  | yes_no | Featured partner. |
| `active_from` | date |  |  | Start date. |
| `active_to` | date |  |  | End date. |
| `contact_route` | text |  |  | Where quote requests go. |
| `created_at` | datetime |  |  | When the row was created (UTC, ISO 8601). |
| `updated_at` | datetime |  |  | When the row was last changed (UTC, ISO 8601). |

### IngestRuns

One row per collection run (daily, priority, backfill, manual). ID: `run_id` (prefix `RUN-`)

| Column | Type | Req. | Dropdown | Description |
|---|---|---|---|---|
| `run_id` | text | Y |  | Stable ID. |
| `run_type` | text |  | run_type | Kind of run. |
| `started_at` | datetime |  |  | Start. |
| `finished_at` | datetime |  |  | End. |
| `steps_completed` | text |  |  | Steps done, semicolon separated. |
| `status` | text |  | run_status | Outcome. |
| `sources_run` | integer |  |  | Sources attempted. |
| `sources_failed` | integer |  |  | Sources that failed. |
| `items_found` | integer |  |  | Items seen. |
| `items_new` | integer |  |  | New items added. |
| `items_updated` | integer |  |  | Existing items that changed. |
| `items_dup` | integer |  |  | Duplicates skipped. |
| `discovery_searches` | integer |  |  | LLM discovery searches made. |
| `errors` | text |  |  | Error summary. |
| `llm_tokens` | integer |  |  | Tokens used. |
| `llm_cost_usd` | number |  |  | LLM cost. |
| `report_path` | text |  |  | Daily report file. |
| `created_at` | datetime |  |  | When the row was created (UTC, ISO 8601). |
| `updated_at` | datetime |  |  | When the row was last changed (UTC, ISO 8601). |

### FetchLog

Every individual fetch of a source, for tracing items back. ID: `fetch_id` (prefix `FET-`)

| Column | Type | Req. | Dropdown | Description |
|---|---|---|---|---|
| `fetch_id` | text | Y |  | Stable ID. |
| `ingest_run_id` | text |  |  | Run. |
| `source_id` | text |  |  | Source. |
| `url_requested` | text |  |  | URL fetched. |
| `started_at` | datetime |  |  | When. |
| `http_status` | integer |  |  | HTTP status code. |
| `items_found` | integer |  |  | Items in the response. |
| `items_new` | integer |  |  | New items from this fetch. |
| `bytes` | integer |  |  | Response size. |
| `error_message` | text |  |  | Error, if any. |
| `created_at` | datetime |  |  | When the row was created (UTC, ISO 8601). |
| `updated_at` | datetime |  |  | When the row was last changed (UTC, ISO 8601). |

### SourceCandidates

Websites found by discovery searches, waiting for admin approval. ID: `candidate_id` (prefix `CAN-`)

| Column | Type | Req. | Dropdown | Description |
|---|---|---|---|---|
| `candidate_id` | text | Y |  | Stable ID. |
| `url` | text | Y |  | Site URL. |
| `name` | text |  |  | Site name. |
| `found_by` | text |  |  | Search or run that found it. |
| `times_seen` | integer |  |  | How often it has appeared. |
| `suggested_topics` | text |  |  | Topic IDs, semicolon separated. |
| `authority_guess` | integer |  |  | 1-5. |
| `status` | text |  | candidate_status | Review state. |
| `reviewed_by` | text |  |  | Admin user ID. |
| `created_at` | datetime |  |  | When the row was created (UTC, ISO 8601). |
| `updated_at` | datetime |  |  | When the row was last changed (UTC, ISO 8601). |

### ItemChanges

History of changes to items (status, dates, content). ID: `change_id` (prefix `CHG-`)

| Column | Type | Req. | Dropdown | Description |
|---|---|---|---|---|
| `change_id` | text | Y |  | Stable ID. |
| `resource_id` | text | Y |  | Resource that changed. |
| `detected_at` | datetime |  |  | When the change was found. |
| `field_changed` | text |  |  | Column that changed. |
| `old_value` | text |  |  | Before. |
| `new_value` | text |  |  | After. |
| `created_at` | datetime |  |  | When the row was created (UTC, ISO 8601). |
| `updated_at` | datetime |  |  | When the row was last changed (UTC, ISO 8601). |

### Catalogue

Counts of resources by type, topic, source, role and facility type; regenerated each run.

| Column | Type | Req. | Dropdown | Description |
|---|---|---|---|---|
| `dimension` | text | Y | catalogue_dimension | What is counted. |
| `key_id` | text | Y |  | Type/topic/source ID. |
| `name` | text |  |  | Display name. |
| `item_count` | integer |  |  | Number of active resources. |
| `newest_published_at` | datetime |  |  | Newest item date. |
| `created_at` | datetime |  |  | When the row was created (UTC, ISO 8601). |
| `updated_at` | datetime |  |  | When the row was last changed (UTC, ISO 8601). |

## activity.xlsx

User and interaction database: organizations, users, sign-ins, sessions, clickstream, searches, saved items, alerts and requests. No passwords are stored here.

### Organizations

Member organizations. ID: `org_id` (prefix `ORG-`)

| Column | Type | Req. | Dropdown | Description |
|---|---|---|---|---|
| `org_id` | text | Y |  | Stable ID. |
| `name` | text | Y |  | Organization name. |
| `facility_type_id` | text |  |  | Facility type (see content FacilityTypes). |
| `bed_size_band` | text |  | bed_size_band | Bed-size band. |
| `ownership` | text |  | ownership | Ownership. |
| `state` | text |  | jurisdiction | State. |
| `city` | text |  |  | City. |
| `system_affiliation` | text |  |  | Parent health system. |
| `ccn` | text |  |  | CMS Certification Number of the hospital; links its peer benchmarks. |
| `membership_status` | text |  | membership_status | Membership. |
| `joined_at` | datetime |  |  | Joined. |
| `created_at` | datetime |  |  | When the row was created (UTC, ISO 8601). |
| `updated_at` | datetime |  |  | When the row was last changed (UTC, ISO 8601). |

### Users

One row per person. user_id is a UUID and is never reused. ID: `user_id`

| Column | Type | Req. | Dropdown | Description |
|---|---|---|---|---|
| `user_id` | text | Y |  | UUID. |
| `org_id` | text |  |  | Organization. |
| `first_name` | text |  |  | First name. |
| `last_name` | text |  |  | Last name. |
| `email` | text |  |  | Sign-in email. |
| `job_title` | text |  |  | Job title. |
| `role_id` | text |  |  | Role (see content Roles). |
| `seniority` | text |  | seniority | Seniority. |
| `state` | text |  | jurisdiction | State. |
| `preferred_topics` | text |  |  | Topic IDs followed, semicolon separated. |
| `preferred_types` | text |  |  | Resource type IDs preferred. |
| `followed_states` | text |  |  | Extra states followed, semicolon separated. |
| `email_digest` | text |  | email_digest | Digest frequency. |
| `alert_channels` | text |  |  | in_app; email. |
| `timezone` | text |  |  | IANA time zone. |
| `onboarding_state` | text |  | onboarding_state | First-steps progress. |
| `consent_tracking` | yes/no |  | yes_no | Agreed to activity tracking. |
| `consent_at` | datetime |  |  | When consent was given or changed. |
| `is_admin` | yes/no |  | yes_no | Can use the admin console. |
| `last_login_at` | datetime |  |  | Previous sign-in (drives 'New since your last visit'). |
| `status` | text |  | user_status | Account state. |
| `created_at` | datetime |  |  | When the row was created (UTC, ISO 8601). |
| `updated_at` | datetime |  |  | When the row was last changed (UTC, ISO 8601). |

### Logins

Every sign-in attempt. No passwords, ever. ID: `login_id` (prefix `LGN-`)

| Column | Type | Req. | Dropdown | Description |
|---|---|---|---|---|
| `login_id` | text | Y |  | Stable ID. |
| `user_id` | text |  |  | User (blank if unknown email). |
| `timestamp` | datetime |  |  | When. |
| `method` | text |  | login_method | Sign-in method. |
| `success` | yes/no |  | yes_no | Succeeded. |
| `failure_reason` | text |  | login_failure_reason | Why it failed. |
| `ip_hash` | text |  |  | Salted hash of the IP address. |
| `user_agent_family` | text |  |  | Browser family. |
| `device_type` | text |  | device_type | Device. |
| `region` | text |  |  | Country/region from IP. |
| `created_at` | datetime |  |  | When the row was created (UTC, ISO 8601). |
| `updated_at` | datetime |  |  | When the row was last changed (UTC, ISO 8601). |

### Sessions

One row per visit. ID: `session_id` (prefix `SES-`)

| Column | Type | Req. | Dropdown | Description |
|---|---|---|---|---|
| `session_id` | text | Y |  | Stable ID. |
| `user_id` | text |  |  | User. |
| `login_id` | text |  |  | Sign-in that started it. |
| `started_at` | datetime |  |  | Start. |
| `ended_at` | datetime |  |  | End. |
| `duration_sec` | integer |  |  | Length in seconds. |
| `pages_viewed` | integer |  |  | Pages viewed. |
| `entry_page` | text |  |  | First page. |
| `device_type` | text |  | device_type | Device. |
| `created_at` | datetime |  |  | When the row was created (UTC, ISO 8601). |
| `updated_at` | datetime |  |  | When the row was last changed (UTC, ISO 8601). |

### ActivityEvents

Clickstream: one row per user action. ID: `event_id` (prefix `ACT-`)

| Column | Type | Req. | Dropdown | Description |
|---|---|---|---|---|
| `event_id` | text | Y |  | Stable ID. |
| `user_id` | text |  |  | User. |
| `session_id` | text |  |  | Session. |
| `timestamp` | datetime |  |  | When. |
| `event_type` | text | Y | activity_event_type | What happened. |
| `object_type` | text |  | object_type | What it happened to. |
| `object_id` | text |  |  | ID of that object. |
| `page` | text |  |  | Page path. |
| `referrer_component` | text |  | referrer_component | Where the click came from. |
| `position_in_list` | integer |  |  | Rank position clicked. |
| `dwell_sec` | integer |  |  | Seconds on the item. |
| `scroll_depth_pct` | integer |  |  | How far they scrolled. |
| `metadata_json` | text |  |  | Extra details as JSON. |
| `created_at` | datetime |  |  | When the row was created (UTC, ISO 8601). |
| `updated_at` | datetime |  |  | When the row was last changed (UTC, ISO 8601). |

### Queries

Every library search. ID: `query_id` (prefix `QRY-`)

| Column | Type | Req. | Dropdown | Description |
|---|---|---|---|---|
| `query_id` | text | Y |  | Stable ID. |
| `user_id` | text |  |  | User. |
| `session_id` | text |  |  | Session. |
| `timestamp` | datetime |  |  | When. |
| `query_text` | text |  |  | What they typed. |
| `filters_json` | text |  |  | Filters as JSON. |
| `result_count` | integer |  |  | Results returned. |
| `top_result_ids` | text |  |  | First 10 result IDs. |
| `clicked_result_ids` | text |  |  | Results clicked. |
| `zero_results` | yes/no |  | yes_no | Nothing found (content gap). |
| `escalated_to_llm` | yes/no |  | yes_no | Sent to the research assistant. |
| `created_at` | datetime |  |  | When the row was created (UTC, ISO 8601). |
| `updated_at` | datetime |  |  | When the row was last changed (UTC, ISO 8601). |

### LLMSearchRequests

Questions sent to the research assistant (LLM web search). ID: `request_id` (prefix `LLM-`)

| Column | Type | Req. | Dropdown | Description |
|---|---|---|---|---|
| `request_id` | text | Y |  | Stable ID. |
| `user_id` | text |  |  | User. |
| `query_id` | text |  |  | Search it came from. |
| `timestamp` | datetime |  |  | When. |
| `question` | text |  |  | The question. |
| `scope` | text |  |  | Jurisdiction/topics/date range as JSON. |
| `status` | text |  | llm_status | Progress. |
| `model` | text |  |  | Model used. |
| `sources_found` | integer |  |  | Citations returned. |
| `sources_saved` | integer |  |  | Citations saved to the library. |
| `answer_summary` | text |  |  | Short answer. |
| `tokens_in` | integer |  |  | Input tokens. |
| `tokens_out` | integer |  |  | Output tokens. |
| `cost_usd` | number |  |  | Cost. |
| `user_rating` | text |  | feedback_rating | Thumbs up/down. |
| `created_at` | datetime |  |  | When the row was created (UTC, ISO 8601). |
| `updated_at` | datetime |  |  | When the row was last changed (UTC, ISO 8601). |

### SavedItems

Items a user saved, optionally into a collection.

| Column | Type | Req. | Dropdown | Description |
|---|---|---|---|---|
| `user_id` | text | Y |  | User. |
| `object_type` | text | Y | object_type | What was saved. |
| `object_id` | text | Y |  | Its ID. |
| `collection_id` | text |  |  | Collection. |
| `saved_at` | datetime |  |  | When. |
| `note` | text |  |  | User's note. |
| `created_at` | datetime |  |  | When the row was created (UTC, ISO 8601). |
| `updated_at` | datetime |  |  | When the row was last changed (UTC, ISO 8601). |

### Collections

Named reading lists. ID: `collection_id` (prefix `COL-`)

| Column | Type | Req. | Dropdown | Description |
|---|---|---|---|---|
| `collection_id` | text | Y |  | Stable ID. |
| `user_id` | text |  |  | Owner. |
| `name` | text |  |  | List name. |
| `shared_with_org` | yes/no |  | yes_no | Visible to colleagues. |
| `created_at` | datetime |  |  | When the row was created (UTC, ISO 8601). |
| `updated_at` | datetime |  |  | When the row was last changed (UTC, ISO 8601). |

### SavedSearches

Saved searches and alerts. ID: `saved_search_id` (prefix `SS-`)

| Column | Type | Req. | Dropdown | Description |
|---|---|---|---|---|
| `saved_search_id` | text | Y |  | Stable ID. |
| `user_id` | text |  |  | User. |
| `name` | text |  |  | Display name. |
| `query_text` | text |  |  | Search words. |
| `filters_json` | text |  |  | Filters as JSON. |
| `alert_frequency` | text |  | alert_frequency | How often to alert. |
| `last_sent_at` | datetime |  |  | Last alert sent. |
| `created_at` | datetime |  |  | When the row was created (UTC, ISO 8601). |
| `updated_at` | datetime |  |  | When the row was last changed (UTC, ISO 8601). |

### Notifications

In-app and email notifications. ID: `notification_id` (prefix `NTF-`)

| Column | Type | Req. | Dropdown | Description |
|---|---|---|---|---|
| `notification_id` | text | Y |  | Stable ID. |
| `user_id` | text |  |  | User. |
| `type` | text |  | notification_type | Kind. |
| `object_type` | text |  | object_type | Related object type. |
| `object_id` | text |  |  | Related object. |
| `message` | text |  |  | Text shown. |
| `channel` | text |  | channel | In app or email. |
| `read_at` | datetime |  |  | When read. |
| `created_at` | datetime |  |  | When the row was created (UTC, ISO 8601). |
| `updated_at` | datetime |  |  | When the row was last changed (UTC, ISO 8601). |

### EventRegistrations

Event sign-ups. ID: `registration_id` (prefix `REG-`)

| Column | Type | Req. | Dropdown | Description |
|---|---|---|---|---|
| `registration_id` | text | Y |  | Stable ID. |
| `user_id` | text |  |  | User. |
| `event_id` | text |  |  | Event (see content Events). |
| `registered_at` | datetime |  |  | When. |
| `status` | text |  | registration_status | Status. |
| `calendar_sent` | yes/no |  | yes_no | Calendar invite sent. |
| `created_at` | datetime |  |  | When the row was created (UTC, ISO 8601). |
| `updated_at` | datetime |  |  | When the row was last changed (UTC, ISO 8601). |

### AnalysisRequests

Custom analysis requests to analysts. ID: `request_id` (prefix `AR-`)

| Column | Type | Req. | Dropdown | Description |
|---|---|---|---|---|
| `request_id` | text | Y |  | Stable ID. |
| `user_id` | text |  |  | User. |
| `org_id` | text |  |  | Organization. |
| `question` | text |  |  | What they asked. |
| `category` | text |  | report_category | Category. |
| `status` | text |  | analysis_status | Progress. |
| `assigned_to` | text |  |  | Analyst. |
| `delivered_at` | datetime |  |  | When delivered. |
| `deliverable_url` | text |  |  | Link to the answer. |
| `created_at` | datetime |  |  | When the row was created (UTC, ISO 8601). |
| `updated_at` | datetime |  |  | When the row was last changed (UTC, ISO 8601). |

### Feedback

Thumbs up/down on items and answers. ID: `feedback_id` (prefix `FB-`)

| Column | Type | Req. | Dropdown | Description |
|---|---|---|---|---|
| `feedback_id` | text | Y |  | Stable ID. |
| `user_id` | text |  |  | User. |
| `object_type` | text |  | object_type | What was rated. |
| `object_id` | text |  |  | Its ID. |
| `rating` | text |  | feedback_rating | Up or down. |
| `reason` | text |  | feedback_reason | Why. |
| `comment` | text |  |  | Free text. |
| `timestamp` | datetime |  |  | When. |
| `created_at` | datetime |  |  | When the row was created (UTC, ISO 8601). |
| `updated_at` | datetime |  |  | When the row was last changed (UTC, ISO 8601). |

### QuoteRequests

Partner quote requests (feature flag partner_offers). ID: `quote_id` (prefix `QR-`)

| Column | Type | Req. | Dropdown | Description |
|---|---|---|---|---|
| `quote_id` | text | Y |  | Stable ID. |
| `user_id` | text |  |  | User. |
| `offer_id` | text |  |  | Offer (see content PartnerOffers). |
| `message` | text |  |  | User's message. |
| `routed` | yes/no |  | yes_no | Sent to the partner. |
| `routed_at` | datetime |  |  | When sent. |
| `created_at` | datetime |  |  | When the row was created (UTC, ISO 8601). |
| `updated_at` | datetime |  |  | When the row was last changed (UTC, ISO 8601). |

## Dropdown lists

| List | Values |
|---|---|
| `yes_no` | Y, N |
| `source_collection_method` | rss, api, sitemap, page, newsletter, manual |
| `frequency` | hourly, every_2_hours, daily, weekly, monthly, manual |
| `publisher_type` | gov, accreditor, association, research, trade, vendor, other |
| `access` | free, registration, paywall |
| `candidate_status` | pending, approved, rejected |
| `check_status` | ok, page_only, blocked, robots_disallow, not_found, error, manual |
| `item_collection_method` | rss, api, sitemap, page, llm_discovery, llm_user_search, manual |
| `impact` | High, Medium, Low |
| `jurisdiction` | US-Federal, International, US-AL, US-AK, US-AZ, US-AR, US-CA, US-CO, US-CT, US-DE, US-DC, US-FL, US-GA, US-HI, US-ID, US-IL, US-IN, US-IA, US-KS, US-KY, US-LA, US-ME, US-MD, US-MA, US-MI, US-MN, US-MS, US-MO, US-MT, US-NE, US-NV, US-NH, US-NJ, US-NM, US-NY, US-NC, US-ND, US-OH, US-OK, US-OR, US-PA, US-PR, US-RI, US-SC, US-SD, US-TN, US-TX, US-UT, US-VT, US-VA, US-WA, US-WV, US-WI, US-WY |
| `review_status` | pending, approved, edited, rejected |
| `synopsis_basis` | full_text, abstract_only, title_only |
| `relevance` | primary, secondary |
| `assigned_by` | rule, llm, editor, llm_search |
| `resource_group` | News, Regulation, Guidance, Report, Tool, Event, Media |
| `policy_status` | Proposed, Comment period open, Final, Effective, Withdrawn, Litigation |
| `rule_stage` | proposed, interim_final, final, guidance, notice |
| `deadline_type` | comment, effective, compliance, reporting, registration, other |
| `event_kind` | webinar, workshop, conference, forum, podcast, other |
| `event_format` | online, in_person, hybrid |
| `cost` | free, paid, members_only |
| `report_category` | financial, quality, technology, workforce, operations |
| `run_type` | daily, priority, backfill, manual |
| `run_status` | running, success, partial, failed |
| `catalogue_dimension` | resource_type, topic, source, role, facility_type |
| `bed_size_band` | <25, 25-99, 100-199, 200-399, 400+, n/a |
| `ownership` | nonprofit, for_profit, public, government, other |
| `membership_status` | prospect, trial, active, lapsed, cancelled |
| `seniority` | c_suite, vp, director, manager, board, other |
| `email_digest` | daily, weekly, off |
| `user_status` | active, suspended, deleted |
| `onboarding_state` | new, emails_chosen, event_registered, community_joined, done, dismissed |
| `login_method` | password, magic_link, sso |
| `login_failure_reason` | bad_password, unknown_user, locked, expired_link, sso_error |
| `device_type` | desktop, tablet, mobile, other |
| `activity_event_type` | login, logout, page_view, briefing_view, resource_open, resource_outbound_click, resource_read_complete, search, search_result_click, filter_change, llm_search_request, llm_result_open, save_item, unsave_item, share_item, export_brief, feedback, event_register, calendar_download, alert_create, notification_open, onboarding_step_complete, preference_change, quote_request, analysis_request |
| `object_type` | resource, policy, event, deadline, report, query, offer, collection, page, notification |
| `referrer_component` | briefing, search, alert, email, related, library, policy_watch, events, calendar, collection, direct |
| `llm_status` | queued, running, done, failed |
| `alert_frequency` | instant, daily, weekly, off |
| `notification_type` | policy_alert, deadline, event_confirmation, research_done, reply, item_changed, saved_search |
| `channel` | in_app, email |
| `registration_status` | registered, cancelled, attended, no_show |
| `analysis_status` | Received, In review, In progress, Delivered, Closed |
| `feedback_rating` | up, down |
| `feedback_reason` | great, not_relevant, outdated, wrong, too_long |
