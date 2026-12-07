# Healthcare Leader Intelligence Hub: Build Plan (Iteration 1)

> **How to use this document:** Hand it to Claude Code one phase at a time
> ("Build Phase 2 from PLAN.md"). Each phase lists its tasks, the files it produces and
> the acceptance checks that say it is done. Phases 0–4 run on Excel workbooks and a
> local web app. Phase 6 moves everything to AWS without rewriting the app, because
> every read and write goes through one data-access layer from day one.

Working name: **LeaderLink Hub** (placeholder; rename freely. The brand name, colours
and logo live in one config file.)

---

## 1. What we are building

A members-only section of a website for hospital, health-system and other healthcare
facility leaders (CEO, CFO, COO, CNO, CMO, CIO/CISO, compliance officers,
administrators and department managers). It gathers free, trustworthy information from
across the web, organizes it by topic and by role, and puts **what changed this week and
what to do about it** in front of each leader as soon as they sign in.

### The promise to the user (the "why they come back" list)

1. **A 2-minute weekly briefing**: the 3–5 things that matter to *their* role, facility
   type and state, each with a plain-language summary and a "What to do" line.
2. **Never miss a deadline**: comment periods, compliance dates, reporting windows and
   payment-rule effective dates on one calendar, with reminders.
3. **Find anything fast**: one search box across every saved article, rule, report,
   template and event, filtered by topic, type, date, source and impact.
4. **Ask a question the library can't answer yet**: one click sends it to an LLM web
   search; the answer comes back with sources, and the useful sources are saved to the
   library for everyone.
5. **Board-ready output**: any item or set of items exports as a one-page brief
   (PDF/Word) to forward to a board, a CFO or a department head.
6. **Peer context**: how peers of similar size and ownership are doing, using free
   public data (CMS cost reports, quality ratings).

### Personas (drive personalization and test scenarios)

| Persona | Cares most about | Default topics |
|---|---|---|
| CEO, community hospital | Strategy, payment rules, M&A, workforce, board governance | Policy, Finance, Strategy, Workforce |
| CFO, health system | Reimbursement, revenue cycle, price transparency, 340B, cost | Finance, Revenue Cycle, Payer, Policy |
| CNO / CMO | Quality, patient safety, staffing, accreditation | Quality & Safety, Workforce, Accreditation |
| CIO / CISO | Cybersecurity, EHR, AI, interoperability, vendor risk | Cyber, IT/EHR, AI, Interoperability |
| Compliance officer | Regulations, HIPAA, OIG, Stark/AKS, deadlines | Compliance, Privacy, Policy |
| Administrator / manager (clinic, ASC, LTC, FQHC) | Practical how-tos, templates, staffing, local rules | Operations, Workforce, Templates |

---

## 2. Ideas taken from the reference screenshots (and what we add)

The ten screenshots show a member portal. We keep its strongest patterns:

| Pattern seen | Keep it as |
|---|---|
| "Your briefing for the week of …" with first-visit note and 3 headline items | **Briefing** home page, personalized |
| KPI strip: *new since last visit*, *upcoming events*, *unread notifications*, *open analysis requests* | **Stat strip** on Briefing; each tile clickable |
| "Three first steps" onboarding banner (choose emails, register for event, say hello) | **Onboarding checklist**, dismissible, tracked in activity DB |
| Policy & Compliance Watch with Impact (High/Medium/Low), Jurisdiction, Status (Proposed/Final), Published, Source link, "What to do" line | **Policy Watch** page + `PolicyItems` sheet |
| Events list with type chips (Webinar/Workshop/Conference), "My registrations", "Dates by month" | **Events** page + calendar export (.ics) |
| Report library with cohorts, Financial/Technology filters, "Request a custom analysis", request status (Received) | **Reports & Benchmarks** + **Analysis/Research requests** |
| Partner offers with featured partner, "Request a quote", "How a quote request works" | **Partner offers** (optional, Phase 5; sponsor revenue) |
| Member record admin view (organizations, partner leads, not routed) | **Admin console** |
| Resources with Featured, Template, Report badges and "Open resource" | **Resource Library** |
| Sortable tables, search box, "Columns" picker, rows-per-page, filter chips | Shared **DataTable** component used everywhere |
| Public landing page: headline, "What members get" list, upcoming events, Join/Sign in | **Public landing page** |
| Footer: Privacy notice, Terms, Accessibility, HIPAA notice | Same footer + cookie/tracking consent |

**Added beyond the screenshots:** Ask/Research (LLM search), Deadline Calendar, Saved
searches and alerts, Collections ("my reading lists"), one-page brief export, peer
benchmarks from public data, an acronym/glossary helper, "Why am I seeing this?"
explanations, a feedback thumb on every item, and a Source Manager for admins.

---

## 3. Content scope: what to collect

### 3.1 Topic taxonomy (Level 1 → examples of Level 2)

Stored in the `Topics` sheet so it can change without code changes.

1. **Policy & Regulation**: CMS payment rules (IPPS, OPPS, PFS, SNF, IRF, Home Health,
   ESRD), price transparency, site-neutral payment, 340B, Medicaid (DSH, directed
   payments, work requirements), No Surprises Act / IDR, interoperability & information
   blocking, state legislation, CON laws.
2. **Compliance & Legal**: HIPAA privacy/security, OIG work plan & advisory opinions,
   Stark / Anti-Kickback, False Claims Act settlements, EMTALA, CMS Conditions of
   Participation, nonprofit community-benefit (Form 990 Schedule H), antitrust/FTC on
   mergers.
3. **Finance & Revenue Cycle**: margins and benchmarks, denials, prior authorization,
   coding updates (ICD-10, CPT, HCPCS), cost reports, bond ratings, capital planning,
   supply-chain costs, payer contracting, Medicare Advantage.
4. **Quality & Patient Safety**: CMS Star ratings, HCAHPS, readmissions (HRRP), HAC,
   value-based purchasing, sentinel events, Leapfrog grades, patient-safety alerts.
5. **Cybersecurity & IT**: ransomware advisories, HHS 405(d) practices, CISA alerts,
   EHR market, interoperability (TEFCA), medical device security.
6. **AI & Innovation**: AI governance and regulation, FDA AI-enabled devices,
   ambient documentation, automation in revenue cycle, telehealth rules.
7. **Workforce**: staffing ratios, nurse/physician shortages, workplace violence,
   burnout, labour law, immigration/visas, compensation data (BLS).
8. **Strategy, M&A & Governance**: deals, affiliations, closures, rural health, board
   governance, CEO turnover, strategic planning.
9. **Operations & Supply Chain**: drug shortages, recalls, throughput, capacity,
   facilities/energy, emergency preparedness.
10. **Payers & Value-Based Care**: ACOs (MSSP), CMMI models (e.g., TEAM, AHEAD),
    Medicare Advantage audits, commercial payer policy changes.
11. **Public Health & Emergency Preparedness**: outbreaks, CDC guidance, hospital
    preparedness program, disaster declarations and waivers.
12. **Marketing, Patient Experience & Community**: patient acquisition, reputation and
    reviews, digital front door, brand, community health needs assessments (CHNA),
    healthcare advertising rules (pixel/tracking-technology guidance from HHS OCR, FTC).
13. **Leadership & Professional Development**: leadership articles, certifications
    (FACHE, CHFP), conferences, podcasts.

### 3.2 Resource types (`ResourceTypes` sheet)

Article · News release · Regulation – proposed rule · Regulation – final rule ·
Guidance / FAQ · Enforcement action / settlement · Advisory / alert (cyber, safety,
recall, shortage) · Report / white paper · Data set / benchmark · Template / toolkit ·
Checklist · Webinar / event · Podcast / video · Court decision · Legislation / bill ·
Survey results · Case study · Glossary entry.

### 3.3 Other facets on every item

- **Audience roles** (multi): CEO, CFO, COO, CNO, CMO, CIO/CISO, Compliance, HR,
  Marketing, Manager, Board.
- **Facility types** (multi): Acute hospital, Critical access hospital, Health system,
  Academic medical center, Physician group, ASC, FQHC/clinic, Post-acute/SNF, Home
  health/hospice, Behavioural health, Payer-provider.
- **Jurisdiction**: US-Federal, a state code (TX, CA…), or International.
- **Impact**: High / Medium / Low (rule-based first guess, editor or LLM can override).
- **Status** (policy items): Proposed, Comment period open, Final, Effective, Withdrawn,
  Litigation.
- **Key dates**: published, comment deadline, effective date, compliance date, event
  date.
- **Access**: Free, Free with registration, Paywalled (track paywalled items only as
  links with our own summary, never their text).

---

## 4. Phase 0: Source discovery (the "where will we keep finding this?" list)

**Goal:** a `Sources` sheet of 120+ vetted free sources, each with how to collect from
it (RSS, API, sitemap, newsletter or manual), how often, and what topics it feeds.

### 4.1 Starter list of free sources (verify URLs/feeds during Phase 0)

**Federal government (highest authority, mostly public domain, many have APIs/RSS)**

| Source | What it gives | Collection method |
|---|---|---|
| Federal Register (federalregister.gov) | All proposed/final rules, notices, comment deadlines | **Free JSON API**, filter by agency (CMS, HHS, OIG, FDA, FTC, DOL) |
| Regulations.gov | Dockets, comment counts, deadlines | Free API (key required) |
| CMS Newsroom + MLN Connects | Payment rules, fact sheets, provider news | RSS / web page |
| CMS Data (data.cms.gov) & Provider Data Catalog | Star ratings, cost reports, price transparency, quality | Free APIs / CSV |
| CMS Innovation Center (CMMI) | Payment model announcements | Web page |
| HHS Press Room | Department announcements | RSS |
| HHS OCR (HIPAA) | Breach portal, enforcement, guidance (incl. tracking tech) | Web + breach portal CSV |
| HHS OIG | Work plan, advisory opinions, enforcement, audits | RSS / web |
| HHS 405(d) & HC3 / ASPR TRACIE | Healthcare cybersecurity practices, threat briefs, preparedness | Web |
| CISA | Cyber advisories, KEV catalog | RSS / JSON |
| FDA | Recalls, drug shortages, device safety, AI-enabled devices list | openFDA API, RSS |
| CDC (HAN, MMWR) | Health alerts, public-health guidance | RSS |
| AHRQ | Patient safety, PSNet, quality tools | Web / RSS |
| ASTP/ONC (HealthIT.gov) | Interoperability, info blocking, TEFCA | Web |
| HRSA (incl. 340B OPAIS, rural health) | 340B, workforce, rural programs | Web |
| MedPAC & MACPAC | Annual reports, payment recommendations | Web (PDF reports) |
| CBO, GAO, CRS | Cost estimates, audits, policy primers | RSS / web |
| BLS | Healthcare wages and employment | Free API |
| Congress.gov | Bills and status | Free API |
| FTC, DOJ | Merger challenges, noncompete, privacy enforcement | RSS |
| State health departments & Medicaid agencies | State rules, CON, Medicaid updates | Per-state web (start with user's target states) |

**Accreditation and standards**

The Joint Commission (news, sentinel event alerts, R3 reports), DNV, NCQA, Leapfrog
Group (safety grades), NQF/Battelle, ISMP (medication safety alerts), ECRI (free
top-10 lists: hazards and patient-safety concerns).

**Associations (free sections)**

AHA News & AHA Today, America's Essential Hospitals, Federation of American Hospitals,
NRHA (rural), state hospital associations, HFMA (free articles), ACHE (Healthcare
Executive free content), AHIMA, CHIME, HIMSS (news), MGMA (free stats/articles), AAMC,
AONL (nurse leaders), NACHC (health centres), AHCA/NCAL (long-term care), H-ISAC (public
reports).

**Research, policy and analysis (free)**

KFF (KFF Health News articles are free to republish under their licence: check terms),
Commonwealth Fund, Health Affairs Forefront (blog), RAND Health, Urban Institute,
Brookings (USC-Brookings Schaeffer), Bipartisan Policy Center, Peterson-KFF Health
System Tracker, Kaufman Hall National Hospital Flash Report, Fitch / Moody's / S&P
public sector outlook press releases, Chartis (rural reports), Strata Decision
benchmarks, Vizient / Premier press releases, Deloitte / PwC / McKinsey health
insights.

**Trade news (free articles; summarize and link, do not copy)**

Becker's Hospital Review (and CFO/Health IT/Payer sections), Fierce Healthcare, Fierce
Healthcare IT, Healthcare Dive, Modern Healthcare (mostly paywalled: link only),
STAT News (partial), Healthcare IT News, Healthcare Finance News, MedCity News, Axios
Vitals (newsletter), HealthLeaders, Health Exec, Hospitalogy (newsletter).

**Events and learning**

Association event calendars (AHA, HFMA, ACHE, HIMSS, MGMA), CMS Open Door Forums,
HHS/CMS webinars, podcasts (e.g., AHA podcasts, Becker's podcasts, HFMA podcasts).

**Marketing and patient experience**

SHSMD (AHA society for marketing), Healthcare Marketing Network, Press Ganey/Qualtrics
public insights, Google/Meta healthcare advertising policy pages, HHS OCR and FTC
guidance on tracking technologies and health-data marketing.

### 4.2 Phase 0 tasks

1. Build `scripts/discover_sources.py`: for each starter source, find and test its RSS
   feed, API or sitemap; record HTTP status, last item date, items per week, robots.txt
   result and terms-of-use note.
2. Use LLM web search to propose **50+ additional sources** per topic gap (Section 3.1),
   then score each: authority (gov/standards = 5, association = 4, research = 4, trade
   = 3, blog = 2), freshness, free access, collection ease.
3. Write everything to `data/content.xlsx → Sources` (schema in 6.1).
4. Produce `reports/source_coverage.md`: sources per topic, per resource type, gaps.

**Done when:** ≥120 active sources, every Level-1 topic has ≥5 sources including ≥1
authoritative one, every source has a collection method and frequency.

---

## 5. Phase 1: Seed collection (the initial stockpile)

**Goal:** 1,500–3,000 resources covering the last 12–18 months, summarized and tagged.

### 5.1 Ingestion pipeline (`ingest/`)

```
Sources sheet ─► collectors ─► raw store ─► normalize ─► dedupe ─► enrich ─► Resources sheet
                (rss/api/     (data/raw/    (common      (URL +    (summary, topics,
                 sitemap/      YYYY-MM-DD/   fields)      title     roles, impact,
                 manual)       *.json)                    hash)     what-to-do, dates)
```

- **Collectors** (one small module per method): `rss.py`, `federal_register.py`,
  `regulations_gov.py`, `openfda.py`, `cms_data.py`, `congress.py`, `sitemap.py`,
  `manual_csv.py` (for editors pasting lists). All share one interface:
  `collect(source, since) -> list[RawItem]`.
- **Polite crawling:** obey robots.txt, identify with a generic user agent, rate-limit
  per domain, cache responses, never bypass paywalls or log-ins.
- **Copyright rule:** store title, URL, publisher, date, our own summary (≤120 words),
  tags and short facts. Store full text only for public-domain government content or
  content whose licence allows it (record licence in `Sources.licence`).
- **Deduplication:** canonical URL + normalized title hash; group syndicated copies of
  the same story into one `story_cluster_id`.
- **Enrichment with an LLM** (Claude API; use a small, cheap model for bulk tagging and
  a stronger one for policy "What to do" lines). Output must be strict JSON validated
  against a schema: summary, key_points[3], topics, roles, facility_types,
  jurisdiction, impact + reason, status, key dates, what_to_do, reading_time.
  Low-confidence results set `needs_review = TRUE` for an editor.
- **Rule-based impact first guess:** final rule from CMS/HHS affecting payment = High;
  proposed rule with open comment period = High/Medium; guidance = Medium; news = Low
  unless keywords (e.g., "ransomware", "recall", "effective January 1").

### 5.2 Phase 1 tasks

1. Implement collectors and run a 12–18 month backfill.
2. Run enrichment in batches; log cost and tokens to `data/content.xlsx → IngestRuns`.
3. Editor review queue: export `needs_review` rows to `reports/review_queue.xlsx`.
4. Build `PolicyItems`, `Events` and `Deadlines` from enriched resources.

**Done when:** ≥1,500 resources; ≥95% have summary + ≥1 topic + type; spot-check of 50
random items finds ≤5% wrong topic/impact; no duplicate URLs.

---

## 5A. Daily automatic update process (keeps the library fresh)

**Goal:** every day, without anyone touching it, the app gathers new news, regulations,
guidance, alerts, conference and webinar announcements, reports and articles; saves
each one with a short synopsis and a full record of where it came from; and shows it
to each user as "New since your last visit" the next time they sign in.

### 5A.1 Daily schedule

| When (US Eastern) | Job | What it does |
|---|---|---|
| 1:00 a.m. | `daily_collect` | Runs every active source whose `frequency` is due (daily sources every day, weekly sources on their set weekday). Federal Register, CMS, HHS, OIG, FDA, CISA and CDC run every day. |
| 2:30 a.m. | `daily_discover` | LLM web search sweep for things the feeds miss (see 5A.3): new conference and webinar announcements, state rules, major news by topic. |
| 3:30 a.m. | `daily_enrich` | Removes duplicates, writes the synopsis, tags topics/roles/facility types, sets impact and "What to do", pulls out key dates (comment deadline, effective date, event date). |
| 4:30 a.m. | `daily_publish` | Writes new items to `Resources`, `PolicyItems`, `Events`, `Deadlines`; rebuilds the search index and the `Catalogue` sheet; recomputes hot scores; creates notifications for saved-search alerts and High-impact items. |
| 5:00 a.m. | `daily_report` | Writes the run summary (`reports/daily/YYYY-MM-DD.md` and the `IngestRuns` sheet) and emails the admin if anything failed. |
| Every 2 hours, 6 a.m.–8 p.m. | `priority_check` (optional) | Re-checks only the highest-authority sources (Federal Register, CMS, CISA, FDA recalls) so urgent items appear the same day. |

Times and frequencies live in `config/schedule.json`, so they can change without code
changes.

**How it runs:**
- **Iteration 1 (this PC):** one command, `python -m ingest.run_daily`, runs all five
  steps in order. Windows Task Scheduler starts it at 1:00 a.m. (the plan includes
  `scripts/register_daily_task.ps1` to create the scheduled task). APScheduler inside the
  running app is the backup option. If the PC was off, the job runs at the next start-up
  and collects everything since the last successful run (it always uses
  `since = last_successful_run_at` per source, never "yesterday", so no day is ever
  skipped).
- **AWS (Phase 6):** EventBridge Scheduler starts the same steps as Lambda or ECS
  tasks; Step Functions chains them and retries failures.

### 5A.2 What happens to each new item

```
fetch ─► save raw copy ─► normalize ─► already have it? ─► enrich ─► publish ─► notify
 │          │                              │ yes: update "last_seen_at",
 │          │                              │ link to story cluster, stop
 │          └ data/raw/YYYY-MM-DD/<source_id>/<item>.json (+ content hash)
 └ FetchLog row: source, URL, time, HTTP status, items found
```

1. **Fetch** from the source's feed, API, sitemap or page list (Section 5.1 collectors).
2. **Save a raw copy** of what was received, with the date and time, so any item can be
   traced back to exactly what the source published.
3. **Normalize** into common fields (title, URL, date, author, type, body text or
   abstract).
4. **Check for duplicates** by canonical URL, title hash and content hash. A rule that
   was proposed and later finalized is linked (`supersedes_resource_id`) rather than
   treated as a duplicate.
5. **Enrich**: write the synopsis and tags (see 5A.4).
6. **Publish** to the database with `is_new = TRUE` and `published_to_app_at`.
7. **Notify** users whose saved searches, followed topics or role match.

### 5A.3 Finding conference announcements and other items without a feed

- **Event pages:** each association and agency event calendar in `Sources` (AHA, HFMA,
  ACHE, HIMSS, MGMA, CHIME, AONL, NRHA, state hospital associations, CMS Open Door
  Forums, HHS webinars) is checked daily; new events are read from the page's structured
  data (schema.org `Event`) when present, otherwise by the LLM from the page text.
- **Daily discovery search:** for each Level-1 topic, a short LLM web search ("new in
  the last 48 hours for US hospital executives about <topic>") plus "upcoming healthcare
  executive conferences and webinars announced this week". Results are saved only if
  the source passes the authority check; new websites that keep appearing are added to
  a `SourceCandidates` sheet for an admin to approve, so the source list grows over time.
- **Regulations:** the Federal Register API is queried daily by agency and by
  keywords (hospital, Medicare, Medicaid, HIPAA, 340B…), and Regulations.gov for new
  dockets and comment deadlines. State sources run on their own schedules.
- Budget limit for discovery searches per day is set in `config/schedule.json`.

### 5A.4 The synopsis (brief summary of each item)

Every stored item gets:
- **Synopsis:** 2–3 sentences, at most 60 words, in plain language: what it is, who it
  affects, and why it matters to a healthcare leader.
- **Key points:** up to 3 bullets.
- **What to do:** one line, when there is an action (comment, comply, register, review).
- **Key dates:** published, comment deadline, effective/compliance date, event date.

The synopsis is written in our own words from the source text. If the source text
could not be read (paywall, error), the synopsis is written from the title and the
publisher's own abstract and marked `synopsis_basis = abstract_only`.

### 5A.5 Tracking where everything came from (provenance)

Every item keeps a complete trail so anyone can answer "where did this come from and
when?":

| Field (on `Resources`) | Meaning |
|---|---|
| source_id | Which source in the `Sources` sheet it came from |
| original_url / canonical_url | Link to the original item |
| publisher | Organization that published it (may differ from the source, e.g., a press release found on a news wire) |
| collection_method | rss / api / sitemap / page / llm_discovery / llm_user_search / manual |
| fetch_id | Row in `FetchLog` for the exact fetch |
| ingest_run_id | Daily run that added it |
| retrieved_at | Date and time we collected it |
| published_at | Date the publisher gives |
| raw_path | Location of the saved raw copy (`data/raw/...`; S3 in AWS) |
| content_hash | Fingerprint of the content; a change means the source updated it |
| synopsis, synopsis_model, synopsis_basis, synopsis_created_at | The brief summary and how it was made |
| licence / access | Free, registration, paywall; whether full text may be stored |
| last_seen_at, last_changed_at | When the item was last seen in its source and last changed |
| supersedes_resource_id | Earlier version it replaces (e.g., proposed → final rule) |

New sheets in `content.xlsx`:
- **FetchLog:** fetch_id, ingest_run_id, source_id, url_requested, started_at,
  http_status, items_found, items_new, bytes, error_message.
- **SourceCandidates:** candidate_id, url, name, found_by (discovery search), times
  seen, suggested topics, authority guess, status (pending/approved/rejected),
  reviewed_by.
- **ItemChanges:** change_id, resource_id, detected_at, field_changed, old_value,
  new_value (e.g., a rule's status or an event date changed). Changes to High-impact
  items notify users who saved them.

`IngestRuns` gains: run_type (daily/priority/backfill/manual), steps_completed,
items_updated, sources_failed, discovery_searches, status (success/partial/failed).

Each item's page in the app shows a small **"Source & history"** panel: publisher,
original link, date collected, and any changes since.

### 5A.6 Showing new items at the next sign-in

- At sign-in, the app compares each item's `published_to_app_at` with the user's
  previous `last_login_at`. Those items fill the **"New since your last visit"** count
  and are ranked by the briefing engine (Section 7.4) so the most relevant appear first.
- Items keep a "New" badge until the user opens them or for 7 days.
- If a user has been away a long time, the briefing groups new items by topic ("38 new
  in Finance") instead of a long list.
- The briefing header shows "Library updated today at 4:30 a.m. — 64 new items" so users
  can trust that it is current.

### 5A.7 Reliability and quality checks

- Each source runs on its own: one failing site never stops the others. Up to 3 retries
  with back-off; a source that fails 3 days in a row is flagged on the admin dashboard.
- A source producing nothing new for 30 days (or that changed its layout) is flagged
  as stale.
- Items with low-confidence tags or impact go to the review queue; High-impact policy
  items are always queued for a quick human check but still published, marked
  "AI summary, under review".
- Daily cost and token use is logged; the run stops discovery searches if the daily
  budget is reached.
- A run lock stops two runs from writing to the workbooks at the same time; the
  workbooks are backed up before every run.

**Done when:** the scheduled task runs on 7 days in a row without help; each run's
report shows items found, new, updated and failed per source; every new item has a
synopsis and complete provenance fields; a test user signing in the next morning sees
the correct "New since your last visit" count.

---

## 6. Phase 2: The Excel databases

Two workbooks, one sheet per table, first row = column headers, every table has a
stable ID column and `created_at` / `updated_at` (ISO 8601, UTC). Multi-value fields use
**link sheets** (e.g., `ResourceTopics`), not comma lists, so the move to a relational
database is a straight copy. Data validation dropdowns come from lookup sheets.
A `_Schema` sheet in each workbook documents every column (name, type, required,
allowed values, description), and the app reads it to validate writes.

### 6.1 `data/content.xlsx` (Content database)

| Sheet | Key columns |
|---|---|
| **Sources** | source_id (SRC-0001), name, homepage_url, feed_url, api_endpoint, collection_method (rss/api/sitemap/manual/newsletter), frequency (hourly/daily/weekly), publisher_type (gov/accreditor/association/research/trade/vendor), authority_score 1–5, access (free/registration/paywall), licence, robots_ok, topics_hint, active, last_checked_at, last_item_at, items_total, notes |
| **Resources** | resource_id (RES-000001), title, url, canonical_url, source_id, publisher, collection_method, fetch_id, ingest_run_id, retrieved_at, raw_path, content_hash, last_seen_at, last_changed_at, supersedes_resource_id, is_new, published_to_app_at, resource_type_id, published_at, collected_at, author, synopsis (≤60 words), synopsis_model, synopsis_basis, synopsis_created_at, summary, key_points, what_to_do, jurisdiction, impact (H/M/L), impact_reason, status, reading_time_min, access, full_text_stored (Y/N), story_cluster_id, featured (Y/N), needs_review, review_status, quality_score, popularity_score, hot_score, language, is_active |
| **ResourceTypes** | resource_type_id, name, group (News/Regulation/Guidance/Report/Tool/Event/Media), icon, description |
| **Topics** | topic_id, name, parent_topic_id, level, description, synonyms (for search), display_order, active |
| **ResourceTopics** | resource_id, topic_id, relevance (primary/secondary), assigned_by (rule/llm/editor) |
| **Roles** / **ResourceRoles** | role_id, name · resource_id, role_id |
| **FacilityTypes** / **ResourceFacilityTypes** | facility_type_id, name · resource_id, facility_type_id |
| **Tags** / **ResourceTags** | free tags (e.g., "340B", "TEAM model") |
| **PolicyItems** | policy_id, resource_id, agency, docket_id, rule_stage (proposed/final), comment_deadline, effective_date, compliance_date, citation (CFR), status, what_to_do, affected_facility_types |
| **Deadlines** | deadline_id, resource_id, deadline_type (comment/effective/compliance/reporting/registration), due_date, description, jurisdiction |
| **Events** | event_id, title, organizer, event_type (webinar/workshop/conference/forum), format (online/in person/hybrid), start_at, end_at, timezone, location, registration_url, cost (free/paid), topics, description |
| **Reports** (benchmarks) | report_id, title, category (financial/quality/technology/workforce), cohort_definition, cohort_size, data_source, period, generated_at, file_path, premium (Y/N) |
| **Benchmarks** | metric_id, metric_name, unit, cohort_key (bed-size band × ownership × region), p25, median, p75, period, source (e.g., CMS cost reports) |
| **Glossary** | term, acronym, definition, related_topic_id, source_url |
| **PartnerOffers** (optional) | offer_id, partner_name, title, description, featured, active_from, active_to, contact_route |
| **IngestRuns** | run_id, run_type (daily/priority/backfill/manual), started_at, finished_at, steps_completed, status (success/partial/failed), sources_run, sources_failed, items_found, items_new, items_updated, items_dup, discovery_searches, errors, llm_tokens, llm_cost_usd |
| **FetchLog** | fetch_id, ingest_run_id, source_id, url_requested, started_at, http_status, items_found, items_new, bytes, error_message |
| **SourceCandidates** | candidate_id, url, name, found_by, times_seen, suggested_topics, authority_guess, status (pending/approved/rejected), reviewed_by |
| **ItemChanges** | change_id, resource_id, detected_at, field_changed, old_value, new_value |
| **_Schema**, **_Lookups** | documentation and dropdown lists |

### 6.2 `data/activity.xlsx` (User and interaction database)

| Sheet | Key columns |
|---|---|
| **Organizations** | org_id, name, org_type (facility type), bed_size_band, ownership (nonprofit/for-profit/public), state, city, system_affiliation, membership_status, joined_at |
| **Users** | user_id (UUID; never reuse), org_id, first_name, last_name, email, job_title, role_id, seniority, state, preferred_topics, preferred_types, email_digest (daily/weekly/off), alert_channels, timezone, onboarding_state, consent_tracking (Y/N), consent_at, created_at, last_login_at, status (active/suspended/deleted) |
| **Logins** (auth events) | login_id, user_id, timestamp, method (password/SSO/magic link), success (Y/N), failure_reason, ip_hash, user_agent_family, device_type, country/region. **Never store passwords here**; in iteration 1 passwords live only as hashes in the app's auth store (see 9.4) |
| **Sessions** | session_id, user_id, started_at, ended_at, duration_sec, pages_viewed, entry_page, device_type |
| **ActivityEvents** (the clickstream; one row per action) | event_id, user_id, session_id, timestamp, event_type, object_type (resource/policy/event/report/query/offer/page), object_id, page, referrer_component (briefing/search/alert/email/related), position_in_list, dwell_sec, scroll_depth_pct, metadata_json |
| **Queries** | query_id, user_id, session_id, timestamp, query_text, filters_json, result_count, top_result_ids, clicked_result_ids, zero_results (Y/N), escalated_to_llm (Y/N) |
| **LLMSearchRequests** | request_id, user_id, query_id, timestamp, question, scope (US/state/topic), status (queued/running/done/failed), model, sources_found, sources_saved, answer_summary, tokens_in, tokens_out, cost_usd, user_rating |
| **SavedItems** | user_id, object_type, object_id, collection_id, saved_at, note |
| **Collections** | collection_id, user_id, name, shared_with_org (Y/N), created_at |
| **SavedSearches** / **Alerts** | saved_search_id, user_id, query_text, filters_json, alert_frequency (instant/daily/weekly/off), last_sent_at |
| **Notifications** | notification_id, user_id, type (policy alert/deadline/event confirmation/research done/reply), object_id, created_at, read_at, channel (in-app/email) |
| **EventRegistrations** | registration_id, user_id, event_id, registered_at, status, calendar_sent (Y/N) |
| **AnalysisRequests** | request_id (AR-0001), user_id, org_id, question, category, status (Received/In review/In progress/Delivered), assigned_to, created_at, delivered_at, deliverable_url |
| **Feedback** | feedback_id, user_id, object_type, object_id, rating (up/down), reason (not relevant/outdated/wrong/great), comment, timestamp |
| **QuoteRequests** (optional) | quote_id, user_id, offer_id, message, routed (Y/N), routed_at |
| **_Schema**, **_Lookups** | documentation and dropdowns, including the **event_type catalogue** below |

**Event types to capture** (closed list in `_Lookups`, so analytics stay clean):
`login`, `logout`, `page_view`, `briefing_view`, `resource_open`, `resource_outbound_click`,
`resource_read_complete` (scroll ≥75% or dwell ≥ reading time × 0.5), `search`,
`search_result_click`, `filter_change`, `llm_search_request`, `llm_result_open`,
`save_item`, `unsave_item`, `share_item`, `export_brief`, `feedback`,
`event_register`, `calendar_download`, `alert_create`, `notification_open`,
`onboarding_step_complete`, `preference_change`, `quote_request`,
`analysis_request`.

### 6.3 The searchable catalogue

A **Catalogue** page in the app (and a `Catalogue` sheet regenerated on each ingest run)
lists every resource and resource type with counts: type, topic, source, newest date,
total items. Users and admins can sort, filter and search it; admins can download it as
Excel/CSV.

### 6.4 Excel limits and how we live with them

- Excel is a **single-writer** store: the app writes through one queue
  (`storage/excel_writer.py`) that batches writes every few seconds and saves
  atomically (write temp file, then rename). Users must not keep the workbook open in
  Excel while the app runs; editors work on a copy or via the admin UI.
- Fine for a pilot of roughly ≤50 users and ≤100k activity rows. Activity rows roll
  over to `activity_YYYY_MM.xlsx` monthly.
- Nightly backup copy to `data/backups/`.

---

## 7. Phase 3: The user interface

### 7.1 Design principles

1. **Answer first:** every page opens with what changed and what to do, not with menus.
2. **Two clicks to anything:** top navigation + one search box present on every page.
3. **Plain language:** short summaries, a "What to do" line, acronyms explained on hover
   from the Glossary.
4. **Executive-grade calm:** generous whitespace, one accent colour, no clutter, no
   autoplay, no pop-ups beyond the dismissible onboarding banner.
5. **Accessible:** WCAG 2.2 AA, full keyboard use, visible focus, 16px minimum text,
   colour never the only signal (Impact badge also has a word).
6. **Works on a phone:** leaders read on the move; every page works at 375px wide.
7. **Explainable personalization:** every recommended item has "Why am I seeing this?"
   (e.g., "Because you follow Finance and you're a CFO in Texas").

### 7.2 Visual style (from the screenshots, made into tokens)

- Colours in `ui/src/theme/tokens.ts`: deep navy text (#1F2350-ish), brand purple
  accent (#8E2A8B-ish, for primary buttons and active tab underline), soft lavender
  panels (#F4F2FA), teal for onboarding banners, amber for "Medium"/attention, soft red
  for "High impact", green dot for "Final"/"Member". Light and dark themes.
- Type: a clean sans-serif (e.g., Inter or similar), bold headlines, numbers large in
  stat tiles.
- Components: top nav with underline on active tab, stat strip, cards with badges,
  date "calendar chip" (month over day), sortable DataTable with search, Columns picker
  and rows-per-page, filter chips, right-hand side panels ("How X works", "My
  registrations").
- Brand name, logo, colours and footer links all come from `config/brand.json`.

### 7.3 Pages

| Page | What's on it |
|---|---|
| **Public landing** | Value headline, "What members get" list, upcoming public events, Join / Sign in. |
| **Sign in / Join** | Email + password or magic link; later SSO. Join form captures org, role, state, facility type (feeds personalization). |
| **Your Briefing (home)** | Onboarding checklist (first visits) → "Your briefing for the week of …" with 3–5 headline items → stat strip (*new since last visit*, *deadlines in next 30 days*, *upcoming events*, *unread notifications*, *open research requests*) → Policy & Compliance Watch (top 3) → Hot this week (ranked list) → Upcoming events & deadlines (side panel) → Top resources for your role → "Trending with peers" → Sponsored slot (clearly labelled). "Refresh briefing" button. |
| **Policy Watch** | Table: Item, Impact, Jurisdiction, Status, Published, Comment deadline, Effective date, Source. Filters: impact, jurisdiction, status, topic, agency. Row expands to summary, What to do, key dates, related items. "Add deadline to calendar". "Policy alerts by email" panel. |
| **Deadline Calendar** | Month and list views of comment, effective, compliance and reporting dates; .ics subscribe link. |
| **Resource Library** | Search + facets (topic, type, role, facility type, date, source, access). Badges: Featured, Template, Report. Each item: summary, key points, What to do, source link, save, share, feedback, related items. |
| **Search results** | Unified results across all content with facet counts, sort (relevance/newest/impact), "Save this search / alert me", and at the bottom: **"Not finding it? Ask the research assistant"**. |
| **Ask / Research** | Question box + scope (federal/state, topics, date range). Shows progress, then an answer with numbered citations, plus a list of found sources with "Save to library" checkboxes. History of my requests with status. |
| **Events** | List with type chips, filters, "My registrations", "Dates by month"; Register button opens organizer link or internal registration; .ics download. |
| **Reports & Benchmarks** | Report library (category, cohort size, generated date, premium flag); "How the cohorts are built" panel; "Request a custom analysis" form; "My analysis requests" with status. |
| **Collections / Saved** | Saved items in named lists; export a collection as a one-page brief (PDF/Word). |
| **Notifications** | Bell menu + full page; mark read. |
| **Account & Preferences** | Profile, role, topics followed, facility type, states, email digest frequency, alert channels, tracking consent, download my data, delete my account. |
| **Community** (later) | Topic groups and discussion threads; Phase 5. |
| **Partner offers** (optional) | Featured partner, offers list, "Request a quote", "How a quote request works", "My quote requests". |
| **Admin console** | Organizations and users (member record), Source Manager (add/disable sources, see last fetch and errors), Review queue (needs_review items), Content editor (edit summary/impact/What to do, feature an item), Analytics dashboard (DAU/WAU, top content, zero-result searches, LLM cost, topic interest by role), Partner leads, Analysis requests queue. |

### 7.4 "Hot & New" ranking (the briefing engine)

`services/ranking.py` computes `hot_score` per user per item:

```
score = 0.30·recency        (exponential decay, half-life 5 days; policy items 14 days)
      + 0.25·relevance      (topic/role/facility/state match to the user's profile
                             and to topics they read most in the last 60 days)
      + 0.20·impact         (High=1, Medium=0.6, Low=0.2)
      + 0.10·authority      (source authority_score / 5)
      + 0.10·peer_popularity(opens by users with the same role, last 14 days)
      + 0.05·deadline_urgency(1 if a deadline within 30 days)
      − penalties           (already read, thumbs-down topic, duplicates in same story cluster)
```

Weights live in `config/ranking.json` so they can be tuned without code changes.
"New since last visit" = items published after the user's previous login.
On first visit: everything published in the last 14 days counts (screens show this
note: "First visit, so everything published counts").

### 7.5 Search

- Iteration 1: in-memory index built from the Excel sheets at start-up and after each
  ingest run, using SQLite FTS5 (a throwaway index file, **not** the system of record)
  for fast keyword search with synonyms from `Topics.synonyms` and `Glossary`.
- Iteration 1.5: add semantic search with embeddings stored alongside (e.g., a local
  vector file), blended with keyword score.
- Every search is logged to `Queries`; zero-result searches show on the admin
  dashboard as content gaps.

### 7.6 LLM internet search ("Ask the research assistant")

- Backend endpoint `POST /api/research` creates an `LLMSearchRequests` row and runs the
  job in the background; the UI polls or receives a server-sent event.
- Uses the Claude API with its server-side web search tool (check the current tool
  name/version and model IDs with the `claude-api` skill at build time). Prompt pins
  the role: "You are a research analyst for US healthcare executives… prefer .gov,
  accreditors, associations and peer-reviewed sources; cite every claim; say when
  information is uncertain or older than 12 months."
- Optional domain allow-list (authoritative sources first) and block-list.
- Output schema: answer (≤300 words), key takeaways, what to do, citations[] (title,
  url, publisher, date). Each citation runs through the normal ingestion pipeline
  (dedupe → enrich) and is saved as a Resource with `assigned_by = llm_search` and
  `review_status = pending`, so the library grows from real questions.
- Guardrails: per-user daily limit (e.g., 10), monthly cost cap with admin alert, no
  patient data accepted (input check warns if a question looks like PHI), answers
  labelled "AI-generated summary: verify with the cited source".

### 7.7 Outbound communication

- Weekly digest email (Monday 6 a.m. user's time zone) built from the same ranking.
- Instant alerts for saved searches and High-impact policy items in followed topics.
- In iteration 1 emails are written to `outbox/` as .eml/HTML files for review; real
  sending (AWS SES) arrives in Phase 6.

---

## 8. Additional high-value content to capture (beyond articles)

- **Deadline feeds:** comment periods, effective dates, MIPS/quality reporting windows,
  cost-report due dates, HIPAA breach-reporting timelines.
- **Payment rule "cheat sheets":** for each annual CMS rule, a one-page summary of the
  update factor, key changes and estimated impact by hospital type.
- **Peer benchmarks from free public data:** CMS Hospital Cost Reports (margins, cost
  per adjusted discharge, payer mix), Care Compare star ratings, HCAHPS, price
  transparency files; cohorts by bed-size band × ownership × region (as in the
  screenshot report library). Mark small cohorts.
- **Breach and enforcement trackers:** HHS OCR breach portal, OIG and DOJ settlements,
  summarized by cause and lesson learned.
- **Cyber threat watch:** CISA KEV items affecting common healthcare vendors, HC3 /
  H-ISAC public briefs.
- **Supply and drug shortage watch:** FDA shortage list and recalls.
- **M&A and leadership moves:** deals, closures, CEO/CFO changes from press releases
  (pairs with the `find_data_sources` lead-generation skill already available).
- **Templates and toolkits:** policy templates, board-reporting templates, incident
  response playbooks, CHNA guides (AHRQ, 405(d), ASPR TRACIE publish many free).
- **Marketing suggestions:** monthly "marketing playbook" items: health observance
  calendar (e.g., awareness months), patient-acquisition tactics, reputation
  management, compliant use of tracking pixels, price-transparency as a marketing
  message, community benefit storytelling.
- **Grants and funding:** HRSA, USDA rural, FCC rural health care programme, state
  grants (Grants.gov API).
- **Leadership development:** curated podcasts, books, conference talks, certification
  deadlines.
- **Glossary of acronyms** linked from every summary.

---

## 9. Architecture (built to switch from Excel to AWS without rewrites)

### 9.1 Stack for iteration 1

- **Backend:** Python 3.12, FastAPI, Pydantic models, `openpyxl` for Excel,
  APScheduler for scheduled ingest runs.
- **Frontend:** React + TypeScript + Vite, Tailwind CSS with design tokens, TanStack
  Table for the shared DataTable, React Router.
- **LLM:** Anthropic Python SDK (Claude), wrapped in `services/llm.py` so the provider
  and model are config values (Bedrock later).
- **Tests:** pytest (backend), Vitest + Playwright (frontend, including keyboard and
  mobile-width checks), axe accessibility scan.

### 9.2 The key to flexibility: one repository layer

```
UI (React) ──HTTP/JSON──► FastAPI routes ──► services (ranking, search, research, ingest)
                                                   │
                                                   ▼
                                    repositories (interfaces, e.g. ResourceRepo,
                                    ActivityRepo, UserRepo)
                                     │                         │
                            ExcelAdapter (iteration 1)   PostgresAdapter / DynamoAdapter (AWS)
```

- Services never import `openpyxl`; they call repository interfaces.
- `config/settings.toml` chooses the adapter: `storage = "excel"` → `"aws"`.
- Same Pydantic models generate the Excel `_Schema` sheet, the API docs (OpenAPI) and
  later the SQL migrations, so there is one source of truth for fields.
- Taxonomy, ranking weights, brand, feature flags (`partner_offers`, `community`,
  `llm_research`) are config or data, not code.

### 9.3 Folder layout

```
/config        brand.json, ranking.json, schedule.json, settings.toml, features.json
/data          content.xlsx, activity.xlsx, raw/, backups/
/ingest        collectors/, normalize.py, dedupe.py, enrich.py, discover.py,
               publish.py, run_daily.py, run_ingest.py (backfill)
/scripts       discover_sources.py, build_workbooks.py, seed_demo_users.py,
               register_daily_task.ps1
/reports/daily one run report per day (YYYY-MM-DD.md)
/.vscode       settings.json (Python interpreter = .venv), launch.json (run API,
               run UI, run daily update, run tests)
requirements.txt, .env.example, README.md (setup: python -m venv .venv,
               pip install -r requirements.txt, npm install in /ui)
/backend       app/ (routes, services, repositories, models), tests/
/ui            src/ (pages, components, theme), tests/
/reports       source_coverage.md, review_queue.xlsx, analytics exports
/docs          PLAN.md, DATA_DICTIONARY.md, RUNBOOK.md, AWS_MIGRATION.md
```

### 9.4 Security, privacy and compliance (iteration 1 level)

- No patient data (PHI) anywhere; the site is about running organizations. Still show
  a HIPAA notice and block PHI-like input in research questions.
- Passwords hashed with Argon2/bcrypt in a small auth store; Phase 6 moves auth to
  Amazon Cognito. Never store plain passwords; never write passwords to Excel.
- Activity tracking requires consent (banner on first visit; preference in Account);
  IP addresses stored only as salted hashes; data retention setting (e.g., 24 months
  for activity).
- User rights: download my data (Excel/JSON), delete my account (anonymize activity
  rows, keep aggregates).
- Content: respect robots.txt and terms; link to sources; summaries are our own words.
- Secrets (API keys) in a `.env` file excluded from version control.

---

## 10. Phase 4: Analytics from the activity database

Admin dashboard and `reports/analytics.xlsx` (refreshed nightly):

- Daily/weekly active users, logins per user, session length, returning-user rate.
- Most read items and topics by role and facility type; read-completion rate.
- Searches: top queries, zero-result queries (content gaps → new sources), LLM
  escalation rate, LLM cost per user.
- Briefing effectiveness: click-through on briefing items vs. other entry points.
- Source value: reads per source (keep/drop decisions), stale sources (no new items in
  30 days).
- Partner offers: views, quote requests, routed vs. not routed (as in screenshot).

---

## 11. Phase 5: Nice-to-haves after the pilot

Community groups and threads · Org-level team accounts (share collections with
colleagues) · Board packet builder · Daily audio briefing (text-to-speech) · Slack /
Teams digest · Mobile PWA with push notifications · State-specific legislation tracker
for all 50 states · Comment-letter drafting helper for proposed rules.

---

## 12. Phase 6: AWS migration (target design)

| Iteration 1 (Excel/local) | AWS |
|---|---|
| content.xlsx | Amazon Aurora PostgreSQL Serverless v2 (+ pgvector for semantic search) |
| activity.xlsx (clickstream) | Kinesis Data Firehose → S3 (Parquet) → Athena/Glue for analytics; current-state tables (users, saved items, notifications) in Aurora |
| data/raw | S3 bucket with lifecycle rules |
| SQLite FTS index | Amazon OpenSearch Serverless (or Postgres full-text + pgvector) |
| APScheduler | EventBridge Scheduler → Lambda (or ECS Fargate tasks) per collector |
| Local auth store | Amazon Cognito (email, SSO via SAML/OIDC for health systems) |
| Anthropic API | Amazon Bedrock (Claude) or Anthropic API, chosen in config |
| outbox/ | Amazon SES |
| FastAPI local | ECS Fargate or Lambda + API Gateway; UI on S3 + CloudFront |
| .env | AWS Secrets Manager |
| — | CloudWatch logs/alarms, WAF, AWS Backup, IaC with AWS CDK |

Migration steps: generate SQL schema from Pydantic models → `scripts/excel_to_aws.py`
loads every sheet → switch `storage = "aws"` → run the same test suite against AWS →
cut over.

---

## 13. Build order for Claude Code (copy one block at a time)

Each step ends with tests passing and a short note in `docs/CHANGELOG.md`.

1. **Scaffold** the folder layout, config files, Pydantic models for every sheet, and
   `scripts/build_workbooks.py` that creates both workbooks with headers, `_Schema`,
   `_Lookups`, dropdown validation, frozen header rows and Excel tables.
   *Check:* both workbooks open in Excel with every sheet and dropdown working.
2. **Repository layer** with ExcelAdapter + single-writer queue + atomic save + unit
   tests (create/read/update/query/concurrency).
3. **Phase 0 source discovery** script and the populated `Sources` sheet;
   `reports/source_coverage.md`.
4. **Collectors** (Federal Register, RSS, openFDA, CMS data, Congress.gov, sitemap,
   manual CSV) with polite-crawl rules and tests using recorded responses.
5. **Normalize, dedupe, enrich** (LLM JSON with schema validation, rule-based impact,
   review flag); backfill run; `IngestRuns` logging and cost report.
5a. **Daily automatic update** (Section 5A): `ingest/run_daily.py` with collect →
   discover → enrich → publish → report steps, provenance fields, `FetchLog`,
   `SourceCandidates`, `ItemChanges`, run lock and backup, `config/schedule.json`, and
   `scripts/register_daily_task.ps1` for Windows Task Scheduler.
   *Check:* a manual run followed by a second run adds no duplicates; a simulated
   missed day is caught up; a test user sees the right "New since your last visit".
6. **Backend API**: auth (sign up/in/out, sessions), resources, search, policy, events,
   deadlines, reports, saved items, collections, notifications, preferences,
   activity logging middleware (writes `ActivityEvents`, `Logins`, `Sessions`,
   `Queries`).
7. **Ranking engine** + briefing endpoint + "why am I seeing this" explanations.
8. **UI shell**: theme tokens, top nav, footer, DataTable, cards, badges, stat strip,
   date chip, filter chips, side panels; public landing and sign-in.
9. **UI pages**: Briefing, Policy Watch, Deadline Calendar, Resource Library, Search,
   Events, Reports & Benchmarks, Collections, Notifications, Account.
10. **Ask / Research** (LLM web search) with save-to-library and limits.
11. **Admin console** (sources, review queue, editor, users/orgs, analytics).
12. **Digest and alert emails** to `outbox/`; brief export (PDF/Word).
13. **Benchmarks** from CMS cost reports and quality data.
14. **Hardening**: accessibility scan, mobile checks, seed 10 demo users across the
    personas, end-to-end tests of each persona's first visit, `docs/RUNBOOK.md`.
15. **AWS migration** (Section 12), when the pilot is approved.

---

## 14. Success measures for the pilot

- ≥60% of pilot users return weekly for 4 consecutive weeks.
- Median time from sign-in to first useful click < 30 seconds.
- ≥40% of briefing items opened by at least one user in the target role.
- Zero-result search rate < 5% after month one.
- ≥80% thumbs-up on LLM research answers; ≥30% of research sources saved to library.
- Every High-impact federal policy item appears within 24 hours of publication.

---

## 15. Decisions to confirm before building

1. Product name, brand colours and logo (placeholders used until then).
2. Pilot audience size and target states (drives state-level source collection).
3. LLM budget per month and per-user research limit.
4. Whether Partner offers and Community are in the first release (feature flags exist
   either way).
5. Sign-in method for the pilot (email + password, magic link, or a health system's
   SSO).
6. Who edits content (review queue owner) and how often.
