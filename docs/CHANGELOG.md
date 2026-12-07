# Changelog

## 2026-11-30 - Marketing

- New **Marketing** page (`/marketing`, in the top menu; API `GET /api/marketing`). It has
  "start here" tiles, chips for each marketing sub-topic with counts, newest or most-important
  sort, upcoming marketing conferences, and a button to turn on weekly marketing emails.
- 11 new sub-topics under T12, numbered T12-08 to T12-18: trends, success stories, ROI and
  profitable growth, AI and marketing technology, content and social, service-line and referral
  marketing, ideas and inspiration, conferences and awards, search and AI-search visibility,
  recruitment and employer branding, and consumer insights.
- A web research sweep added 70 items and 12 upcoming conferences. It was loaded with the new
  `scripts/load_curated.py` (run RUN-000012), and the raw JSON copies are in
  `data/raw/2026-11-30/curated/`. A backup taken first is at
  `data/backups/content_20261130_pre-marketing.xlsx`.
- The daily discovery now asks a broad marketing question every day instead of rotating the
  marketing topic.
- 148 quick tests and 7 browser tests pass.

## 2026-11-30 - MyWellLink branding

- Header: the WellLink Health Alliance logo (`ui/public/welllink-logo.png`, 36 px tall) and the
  stylized wordmark "MyWellLink" ("My" italic magenta, "Well" indigo, "Link" magenta, colours
  taken from the logo; lighter versions in the dark theme). On phones the circular mark alone
  (`ui/public/welllink-icon.png`) keeps the header from overflowing; it is also the browser-tab icon.
- Product name is now MyWellLink everywhere (`config/brand.json`): page title, footer,
  landing page, emails (`[email] from_name`), briefs and reports.
- 147 quick tests + 7 browser tests pass (header passes the accessibility scan and phone check).

## 2026-11-30 - Pilot checklist

- Sign-up is **invitation only** (`[auth] allow_signup = false`); Join shows "Membership is by
  invitation". New: Admin console > Members > **Add a member** (`POST /api/admin/users`),
  which creates the account and shows a one-off password once.
- The existing account was made an administrator.
- Decisions recorded: the app stays on this PC only for now (no network access or HTTPS
  yet); the nightly task is not registered yet.
- Tests and the demo now copy the config with self-sign-up on, so they don't depend on the
  live sign-up policy. 147 quick tests + 7 browser tests pass; `check_setup --online`: Ready
  (only warning: nightly task not registered).

## 2026-11-30 - Build step 14: hardening

- **Browser tests** (`backend/tests/test_e2e_personas.py`, `pytest -m e2e`): real Edge, real
  server, built UI. Each of the six personas joins through the form, lands on a personal
  briefing, visits all ten main pages, searches, opens an item, saves it and makes a brief;
  the admin console's eleven pages too. On every page: an axe-core scan (WCAG 2.2 A/AA,
  serious or critical problems fail), light and dark themes, no JavaScript errors, no
  Content-Security-Policy violations; at phone width (375 px) no page scrolls sideways.
- Fixed from the scans: filter and topic checkboxes below the 24 px target size; a breadcrumb
  link told apart by colour only; caption grey too faint on tinted panels (now 4.97:1 or
  better everywhere); characters (✓ — · “ ” 👍 ↗) corrupted in five UI files by an earlier
  PowerShell edit, repaired, and stray byte-order marks removed from three Python files.
- **Security headers** on every response: Content-Security-Policy (only the app's own scripts),
  Permissions-Policy, X-Frame-Options, nosniff, Referrer-Policy; HSTS when SECURE_COOKIES is set.
- **Demo** (`scripts/seed_demo.py`): `demo\` with a copy of the real library and 10 demo members
  across the personas (CEO, CFO, CNO, CMO, CIO/CISO, compliance, ASC, skilled nursing, FQHC,
  board), each signed up through the real flow and with some reading, searching and saving;
  sign-ins in `demo\demo_users.csv`; real members untouched.
- **Setup checker** (`scripts/check_setup.py`): software, secrets (never shown), sign-up policy,
  workbooks (version, open in Excel, stale locks, rows to fix), administrators, last update,
  benchmarks, backups, nightly task.
- The daily backup now includes the password store (`auth.sqlite`, via SQLite's backup API).
- **`docs/RUNBOOK.md`**: what runs where; daily, weekly and monthly routines; people, content,
  settings; backup and restore; troubleshooting; the pre-pilot checklist; tests and demo.
- 1 new quick test and 7 browser tests (146 quick + 7 browser).

## 2026-11-30 - Build step 13: peer benchmarks from CMS data

- `ingest/benchmarks.py`, `scripts/build_benchmarks.py`: downloads (politely) the CMS
  Hospital Provider Cost Report (HCRIS), Hospital General Information (Care Compare stars)
  and HCAHPS summary stars; keeps each hospital's latest full-year report; computes 11
  metrics (operating and total margin, cost per adjusted discharge, days cash on hand,
  uncompensated care, Medicare and Medicaid fee-for-service share of days, occupancy, staff
  per occupied bed, overall stars, patient-experience stars) and drops impossible values.
- Peer groups (PLAN 6.1): acute care or critical access x bed-size band x ownership x
  census region, at four levels; quartiles for every group in the Benchmarks sheet. A
  comparison uses the narrowest group with at least 10 hospitals and says when it widened.
- Report library: three Excel reports (financial, operations and workforce, quality) in
  `reports/benchmarks/`, listed on Reports & Benchmarks with a download link; each build
  replaces the previous ones. Raw downloads kept in `data/raw/benchmarks/` (evidence trail).
- `app/api/benchmarks.py`, `ui/src/components/Benchmarks.tsx`: "How do we compare?" on
  Reports & Benchmarks: the member's own hospital (when their organization is linked) or
  any hospital or peer group; each metric with a quartile bar, the hospital's value,
  percentile and a plain verdict, the peer group used and its size.
- Schema 1.2.0: Organizations gain `ccn` (CMS Certification Number). Real workbooks migrated
  (backups in data/backups/). Admin console > Members > organization: "CMS hospital number"
  with find-by-name.
- The daily run refreshes the benchmarks once a month (a failed refresh keeps last month's
  figures and marks the run partial).
- First real build: 6,109 cost reports -> 4,414 hospitals with a full-year report (3,063
  acute, 1,351 critical access); FY2024-25 finances, 2025 quality; 1,261 peer-group rows.
  National medians checked against published figures. Notes shown to members: cost-report
  operating margins run lower than audited ones; days cash on hand is hospital-level (cash
  held by a system isn't included); payer shares are fee-for-service only; cost per
  discharge isn't adjusted for how sick patients are.
- 7 new tests (145 in total).

## 2026-11-30 - Build step 12: digest and alert emails, one-page brief

- `app/services/emails.py`: **digest** emails (each member's own ranked briefing: what
  matters, deadlines in the next two weeks, events, weekly saved-search matches) on the
  schedule they chose: daily on weekdays, weekly on Mondays (or after a missed Monday), in
  their time zone; **alert** emails for members who chose email alerts (High-impact items,
  changes to saved items, saved searches set to instant or daily, research answers, delivered
  analyses). HTML in the brand colours with a plain-text version, links back to the app, a
  "why you get this" line and a link to change email choices. Written as .eml files to
  `outbox/emails/YYYY-MM-DD/` (not sent: SES in Phase 6); `data/email_state.json` makes sure
  nothing is written twice. Runs after each daily update and whenever the web app reloads the
  library. Saved-search alerts now always point at their saved search, so emails can follow
  its frequency.
- `app/services/brief.py`, `ui/src/pages/Brief.tsx`: **one-page brief** from a reading list,
  all saved items or chosen items: impact, summary, key points (when 3 or fewer items), what
  to do, key dates, source link; High impact first; prepared for the member's organization.
  Word download (`/api/me/brief.docx`) and a print-ready page ("Print or save as PDF").
  Buttons on Saved and on every item page.
- Account: "Preview my briefing email". Admin console: **Emails** page to read everything in
  the outbox.
- New dependencies: `python-docx` (Word), `tzdata` (time zones on Windows).
- 6 new tests (139 in total). Checked on a copy of the library: starting the app on a Monday
  wrote the test member's weekly digest and an alert email; a 3-item brief rendered and
  downloaded as Word (36 KB).

## 2026-11-30 - Build step 11: admin console

- `app/services/content_editor.py`: the web app can now change the library safely: it takes
  content.xlsx's lock briefly, saves, and refreshes at once; if the daily run or Excel has
  the workbook it says so instead. Research saves share the same lock. Source changes are
  also written to `config/sources_seed.csv` (the master list), so a later source check keeps them.
- `app/api/admin.py` (administrators only), `ui/src/pages/admin/`:
  - **Overview**: items to review, new sites, failing and quiet sources, open requests,
    members active this week, Claude cost this month, last run, rows to fix in Excel.
  - **Review queue**: flagged items with the reason (High impact, rule summary, saved from
    research, found by web search, low confidence); approve, edit, hide; select several and
    approve or hide them in one save.
  - **Edit items**: find any item (hidden too); edit title, summary (word count), key points,
    what to do, impact and reason, status, jurisdiction, featured, visible, topics, roles,
    facility types. Every change is kept in ItemChanges; edited summaries are credited to
    the editor.
  - **Sources**: health (working, failing, quiet 30+ days, off), method, frequency, newest
    item, items in the library, reads; change frequency, authority, feed; Check now; switch
    on or off; add a source.
  - **New sites**: SourceCandidates from discovery and research, most often seen first;
    approve (becomes a source) or reject.
  - **Members**: people (role, organization, last visit, sign-ins; suspend, which signs them
    out everywhere; make admin; one-off password reset) and organizations (edit, add).
  - **Analysis requests**: status, analyst, link to the answer; Delivered notifies the member.
  - **Analytics** (PLAN 10): active members per day and week, visit length, returning rate,
    most read items, topics by role and facility type, where reads start, briefing
    click-through, read completion, top and zero-result searches, research use and cost,
    reads by source; Excel download.
  - **Daily runs**: every run with its result, counts and cost, and its report.
- Fix: a suspended member signing in was told "too many wrong passwords"; now "suspended".
- 13 new tests (133 in total). Checked in the browser on a copy of the library: approving
  one item takes about 1.8 s (one workbook save), and 10 at once take the same time.

## 2026-11-30 - Build step 10: Ask the research assistant

- `app/services/research.py`, `app/api/research.py`: `POST /api/research` queues a question
  (LLMSearchRequests row) and answers it in the background with Claude and web search; the
  answer (300 words max, every claim cited), key takeaways, what to do and caveats come back
  through a strict `record_answer` tool and are kept in `data/research/`. A notification says
  when it is ready. Searches that found little link straight to it, and mark the search as
  escalated.
- Guardrails: feature flag `llm_research`; 10 questions per person per day (failed ones don't
  count); monthly cap `research_monthly_cap_usd` (default $50) with an email to the support
  address in `outbox/`; questions that look like patient information are refused; every
  answer is labelled "AI-generated summary: verify with the cited source".
- **Save to library**: chosen citations are read politely from their own page (title,
  description, date), matched to a known source (or "Research assistant (web search)", with
  the site added to SourceCandidates), then summarized and tagged by the normal pipeline,
  marked `llm_user_search`, `review_status = pending`, tags `assigned_by = llm_search`. They
  appear in the library at once; if the daily run holds the library they wait for its next run.
- `ui/src/pages/Ask.tsx`: question form (where, how recent, topics), progress, answer with
  clickable [n] citations and bullet lists, sources with "Save selected to the library" and
  "In the library" links, thumbs up/down, question history. "Ask" added to the top menu.
- 7 new tests (120 in total). Live check on a copy of the library: an OPPS site-neutral
  question returned a cited, specific answer from 8 sources for $0.22; two sources saved in
  about 20 seconds, matched to HFMA and rated High impact.

## 2026-11-30 - Build step 5a: daily automatic update

- `ingest/run_daily.py` (`python -m ingest.run_daily`): run lock, workbook backups (14 kept),
  collect what is due, discover, enrich and publish, notify, report; one IngestRuns row per
  run with every count, cost and the report path. Exit code 0/1/2 for Task Scheduler.
- Collection: sources are collected when due (daily; weekly on the set weekday or after 7
  days; monthly after 28 days; manual never), each since its own last success; a failing
  source is retried after 30 s and 2 min and counts as one failed day.
- `ingest/discover.py`: Claude web search (`web_search_20250305`, 4 searches per question),
  results reported through a strict `record_findings` tool. Upcoming events (next four
  months) plus one news question per topic, rotating 4 topics a day. Finds on known sites
  join the normal pipeline as `llm_discovery`; unknown sites go to SourceCandidates.
- `app/services/notifier.py`: alerts for saved searches, High-impact items in a person's
  topics or role (max 5 per run), and changes to High-impact items they saved. Queued in
  `data/notify_queue/`; delivered by the daily run, or by the web app when it is running
  (on start-up and each library reload).
- Reports in `reports/daily/YYYY-MM-DD.md` (per-source table, failing 3+ days, stale 30+
  days, cost); an email to the support address in `outbox/` when a run is not a full success;
  log in `data/logs/`.
- `scripts/register_daily_task.ps1`: Windows Task Scheduler task at 1:00 a.m., runs when the
  PC is back on after a missed time, no stored password; `-RunNow`, `-Remove`, `-NoDiscover`.
- 10 new tests (113 in total), including the plan's checks: a second run adds no
  duplicates, a missed day is caught up, a user sees the right "New since your last visit".
- Live runs on the real library: RUN-000009 collected 95 due sources (0 failed), added 70
  items ($1.33); RUN-000010 (rerun) added nothing ($0.38); RUN-000011 with fixed discovery
  added 3 upcoming events (AHA Rural Leadership Conference, HFMA Revenue Cycle Conference,
  an ACHE virtual session) for $1.15.
- Fixes from those runs: discovery asked for events *announced* in the last 48 hours (none
  qualify) and didn't tell Claude the date; the code-based search tool failed on short
  sweeps. Discovery now costs about $0.25-0.30 per question (`discovery.max_searches_per_day`).

## 2026-11-30 - Build step 9: the remaining pages

- **Resource Library and Search** (`ui/src/pages/Library.tsx`): filter groups for topic, type,
  impact, role, facility type, where it applies and source, with counts; "New since my last
  visit"; sort Best for you / Newest / Impact / Best match; removable filter chips; paging;
  "Save this search and alert me"; matching events; "Not finding it?" panel. Filters live in
  the address, so any view can be bookmarked. Result clicks are recorded on the search.
- **Policy Watch**: shared table with Item, Impact, Status, Published, Comment deadline,
  Effective date (Jurisdiction, Agency, Source in the Columns picker), sorted by impact;
  impact and status chips, "Open for comment"; Details row with summary, what to do, docket;
  "Policy alerts by email" (a daily saved search).
- **Deadline Calendar**: list (by month) and month-grid views, type filters, "Add all to
  Outlook (.ics)".
- **Events**: type and format chips, past events, Register (records it and opens the
  organizer's page), cancel, add to calendar, My registrations, Dates by month.
- **Reports & Benchmarks**: report table, "How the cohorts are built", custom analysis request
  form, My analysis requests with status.
- **Saved**: reading lists (create, rename, delete, move items), saved searches with alert
  frequency. **Notifications**: unread first, mark read, mark all. **Account**: profile,
  topics (main and sub-topics), other states, email digest and alert channels, tracking
  consent, change password, download my data, delete my account.
- Acronyms (CMS, 340B, IPPS...) explained on hover from the Glossary, on cards and item pages.
- API: filter counts now ignore their own group (picking High still shows Medium);
  `PUT /api/me/saved-searches/{id}` to change alert frequency.
- Checked in the browser on a copy of the real library at 1280px and 375px. Fixes from that
  check: Account page crashed on first load; Library search box and Policy Watch table
  widened the page on phones; Policy Watch title column too narrow; badges wrapping.
- 2 new tests (103 in total).

Known limits: the 4 events found so far are weak (two 2016-17 summits, an anniversary, a
Senate resolution), so the Events page is mostly empty until event collection improves;
there are no benchmark reports or notifications until steps 12-13 create them.

## 2026-11-30 - Build step 8: web app shell

- `ui/`: React 19 + TypeScript + Vite 6 + Tailwind CSS 4, TanStack Table, React Router.
- Design tokens for light and dark themes (`src/index.css`); brand colours, name, tagline and
  footer links come from `config/brand.json` via `/api/meta`. Theme follows the computer or
  is chosen in the account menu.
- Shell: top navigation with active-tab underline and the search box on every page,
  notifications bell with unread count, account menu, mobile menu, footer with legal links.
- Components: buttons, impact badges (word plus colour), status and "New" badges, calendar
  date chip, stat strip, side panels, filter chips, "Why am I seeing this?" popover, shared
  DataTable (sort, search, Columns picker, rows per page, expandable rows), resource card.
- Pages: public landing (what members get, upcoming events, library size), Join (role,
  facility type, state, tracking consent never pre-ticked), Sign in, Your Briefing (all
  sections), item detail (summary, key points, what to do, key dates, who it's for, where it
  came from, save, thumbs up/down, related), privacy/terms/accessibility/HIPAA drafts;
  placeholders for the step-9 pages.
- Page views and outbound clicks reported to the activity log (with consent).
- The Python server serves the built app (`ui/dist`) and the API at one address;
  `scripts.serve --root` runs against a copy of the data. New public
  `/api/auth/signup-options` for the Join form.
- Checked in the browser on a copy of the real library: join, briefing, why-panel, item page,
  sign out, wrong and right password, light and dark themes, phone width (375px, no
  sideways scrolling). Fix from that check: empty "Key dates" panel on rules without dates.
- 2 new tests (101 in total).

## 2026-11-30 - Build step 7: ranking engine and briefing

- `app/services/ranking.py`: per-user score from PLAN 7.4 (recency with 5-day half-life, 14 for
  regulations; relevance from followed topics, recent reading, role, facility type; impact;
  source authority; opens by peers in the same role in the last 14 days; deadlines in the
  next 30 days). Penalties: already opened, topics thumbed down, other states' items. Weights
  and windows in `config/ranking.json`.
- "Why am I seeing this?": every ranked item carries plain reasons ("You follow Finance &
  Revenue Cycle", "Relevant to your role (CFO)", "Comment deadline in 12 days", "Applies in
  Texas", "Read by 3 other members in your role") and the score breakdown.
- `GET /api/briefing` (`app/api/briefing.py`): week-of header, library status, stat strip,
  onboarding checklist, 3-5 headlines (High/Medium impact, at most 2 per topic, one copy per
  story), Policy & Compliance Watch, Hot this week, upcoming deadlines and events, top for
  your role, trending with peers, "38 new in Finance" grouping after a long absence, sponsored
  slot (feature flag). Each item appears once on the page.
- `GET /api/resources?sort=for_you` (personal order) and `GET /api/resources/{id}/why`; the
  item detail now includes `why`.
- 8 new tests (99 in total). Live check on the real library: a Texas CFO's briefing leads
  with the CMS CRUSH rule and 340B cuts; a Minnesota critical-access CIO's with patching and
  data-security guidance for small organizations. 8-21 ms per briefing.

## 2026-11-30 - Build step 6: web API

- FastAPI app (`backend/app/main.py`, `scripts/serve.py`); 35 endpoints, documented at `/docs`.
- Sign-in (`app/api/auth.py`, `app/services/auth_store.py`): sign up, sign in/out, change
  password. scrypt password hashes and hashed sign-in tokens in `data/auth.sqlite` (never
  Excel); http-only cookie plus CSRF token; lock after 5 wrong passwords; per-IP rate limit;
  optional sign-up switch and email-domain allow-list in `[auth]` of `settings.toml`.
- Library (`app/api/library.py`, `app/services/library.py`, `app/services/search.py`): resources
  with filters, facets and paging; detail with key points, policy fields, deadlines, related
  items and provenance; search with stemming, Glossary/Topic synonyms and impact/recency
  ranking; Policy Watch; Deadline Calendar and events with `.ics`; reports; catalogue; taxonomy.
  `content.xlsx` is read-only and reloaded automatically when the daily run publishes.
- Personal (`app/api/me.py`): preferences, saved items, collections, saved searches,
  notifications, feedback, custom analysis requests, download my data, delete my account.
- Activity log (`app/services/activity.py`): Logins (always), Sessions per visit (new after
  30 idle minutes), ActivityEvents and Queries (linked to the user only with tracking
  consent), result clicks recorded on the query, salted IP hashes. "New since your last
  visit" uses the start of the previous visit (first visit: last 14 days).
- `scripts/manage_users.py` (create, make admin, reset password, list). VS Code launch entries.
- 20 new tests (91 in total). Live check on a copy of the real library: starts in 0.6 s,
  searches 2-4 ms, activity rows saved and lock released on shutdown.

## 2026-11-30 - Library upgraded with Claude

- Fix: the reply schema used `"type": ["string", "null"]` together with `enum`, which the API
  rejects. Nullable fields now use `anyOf` (value or null), in `ingest/enrich/claude.py`.
- Re-enriched all 488 rule-enriched resources with `claude-opus-5-5` (RUN-000007 trial of 5,
  RUN-000008 for the rest): 2.79 M input + 0.19 M output tokens, **$5.49 in total**
  (about 1.1 cents per item once the cached instructions are reused).
- Result: 298 items shown, 190 hidden as not relevant to provider leaders (kept, not
  deleted: foreign-policy bills, pharma deal news, staff appointments, routine paperwork).
  - Impact of shown items: 21 High, 103 Medium, 174 Low.
  - 153 "What to do" lines (was 26); 112 policy items (was 51); 43 deadlines (was 34);
    4 events (was 0). 65 low-confidence items flagged for review.
- To check later: 16 DOJ health care fraud items were hidden; compliance officers may want them.

## 2026-11-30 - Build step 5: de-duplicate, enrich, publish

- `ingest/process.py`: handles new raw files only (`data/raw/_state/_processed.json`).
  - Duplicate checks by canonical link; changed content goes to ItemChanges.
  - Story clusters across sites (same title within 10 days).
  - A final rule is linked to the proposed rule with the same docket or RIN.
  - Publishes Resources with full provenance plus topic, role and facility links,
    PolicyItems, Deadlines and Events. Refreshes the Catalogue sheet.
  - Clears "New" badges after 7 days and records each run with tokens and cost.
- `ingest/enrich/claude.py`: one structured-output call per item on `claude-opus-5-5`.
  - The reply is constrained to a JSON schema built from the taxonomy.
  - The system prompt (instructions plus taxonomy) is cached between items.
  - Effort is `low` for routine items and `medium` for regulations and alerts.
  - Server-side refusal fallbacks are on.
  - Each run has a spending cap; on any failure the item falls back to the rules.
- `ingest/enrich/rules.py`: no-cost enrichment. Keyword topics, impact rules (provider
  relevance, comment periods, final rules, Class I recalls, known ransomware use) and
  "What to do" lines for comment deadlines, effective dates, recalls and exploited
  software. These items are flagged for review.
- `scripts/process.py` CLI with `--rules-only`, `--re-enrich`, `--budget` and `--limit`.
- First run, rules only because no Anthropic key is configured yet: 514 raw items gave
  488 resources.
  - 26 duplicates; 26 hidden as routine notices; 39 grouped into story clusters.
  - Impact: 25 High, 194 Medium, 243 Low.
  - 51 policy items and 34 deadlines.
- Fixes from reviewing that run: one-letter keyword "(d)" from "HHS 405(d)" mis-tagged 120
  items; exploited-software alerts and non-provider comment periods were over-rated High.
- 11 new tests (71 in total); the Claude client is faked, so no network calls and no cost.

## 2026-11-30 - Build step 4: collectors

- `ingest/collectors/`: one interface, `collect(source, since, client, state) -> [RawItem]`.
  - Web: RSS/Atom, sitemap (section only, opens each new page once for title, description,
    date) and listing-page collectors for sites with no feed.
  - APIs: Federal Register (comment deadlines, effective dates, dockets, RINs),
    Regulations.gov, Congress.gov (health-related bills only), openFDA (drug recalls,
    device recalls, shortages), CISA known exploited vulnerabilities, FEMA disaster
    declarations (one item per disaster), CMS Provider Data Catalog.
  - Manual: editors drop CSV files in `data/manual/inbox/` (template in `data/manual/`).
- `ingest/raw_store.py`: every item saved as received in `data/raw/YYYY-MM-DD/<source_id>/`
  with a content hash; per-source state (links already seen) in `data/raw/_state/`.
- `ingest/collect.py` + `scripts/collect.py`: runs all active sources in parallel (still
  one request per site every 3 s), collects since each source's last success (no gaps
  after a missed day), logs every request in FetchLog with API keys hidden, updates source
  health and records the run in IngestRuns.
- Filters: drops section pages, people bios and menu links from sitemaps/listings;
  repairs feeds that put an HTML anchor in `<link>`; unwraps double-CDATA titles.
- Page-only sources now count as active (they have a collector).
- First live run: 110 sources, 514 raw items after clean-up (264 from feeds, 136 from
  APIs, 91 from sitemaps, 78 from pages... before removing 65 bad items found in review).
- 15 new tests (60 in total) on recorded responses, no network.

Known limits: openFDA drug shortages can't be searched by date, so only shortages on the
newest page are seen; Regulations.gov "information collection" notices are noisy (step 5
scores them low); a 3-word headline can be mistaken for a section page.

## 2026-11-29 - Build step 3: source discovery (Phase 0)

- `config/sources_seed.csv`: 172 sources (government, accreditors, associations,
  research, trade, vendors, events, newsletters) with topics, authority and access.
- `ingest/http.py`: polite HTTP client (honest user agent, robots.txt, 3 s per-site delay,
  5 MB cap, one retry on network errors only, Windows certificate store via truststore).
- `ingest/source_check.py`: finds how each source can be collected (API, listed feed,
  home-page feed, sitemap section, page) and how active it is.
- `ingest/source_registry.py`: saves results to the Sources sheet (matched by name, IDs
  stable), switches off sources removed from the CSV, writes `reports/source_coverage.md`
  (coverage by topic, blocked, page-only, fix-the-URL, stale, shared feeds).
- `scripts/discover_sources.py` CLI with `--only`, `--dry-run`, `--report-only`.
- Schema 1.1.0: Sources gains `api_date_path`, `check_status`, `check_detail`,
  `items_per_week`. Real workbooks migrated (backups in `data/backups/`).
- Live result: 77 sources collectable automatically, 33 more need a page collector
  (step 4), 51 refuse automated access, 9 manual/newsletter/retired, 2 timing out. Every topic has
  5+ working sources including an authoritative one.
- 12 new tests (45 in total) using a fake web, no network.

## 2026-11-29 - Build step 2: repository layer and Excel store

- `app/repositories/base.py`: storage-neutral `Repository` and `Store` interfaces
  (get, require, list with filters/ordering/paging, count, first, add, add_many, update,
  upsert, delete). Services will only use these, so Phase 6 swaps in AWS by config.
- `app/storage/excel_store.py`: Excel implementation. In-memory reads; one background
  writer saves dirty sheets every 2 s; atomic saves; waits (without losing changes)
  while a workbook is open in Excel; refuses workbooks whose columns or schema version
  don't match; keeps rows that fail validation exactly as typed and lists them.
- Automatic IDs (RES-000001, SRC-0001, AR-0001; UUIDs for users) that continue after
  reopening; composite keys for link sheets; created_at/updated_at maintained.
- Dropdown columns now reject values that are not in their list.
- `app/storage/locks.py`: cross-process lock so only one process writes a workbook;
  stale locks (12 h) are broken automatically. `build_workbooks --force` also respects it.
- `app/storage/factory.py`: `open_stores()` opens both workbooks from `config/settings.toml`
  and routes each model to the right one.
- `scripts/migrate_workbooks.py`: rebuilds from the schema and copies every row across
  by column name, with a dry-run report and a pre-migration backup.
- 22 new tests (33 in total), including 20 threads writing 500 rows at once; a
  workbook saved by the store verified in Excel (table resized, dropdowns and notes kept).

## 2026-11-29 - Build step 1: scaffold and workbooks

- Project layout, `requirements.txt`, `pyproject.toml`, `.env.example`, `.gitignore`.
- VS Code settings and launch entries (build workbooks, rebuild, run tests).
- Config files: `brand.json`, `ranking.json`, `schedule.json`, `features.json`, `settings.toml`.
- Pydantic sheet models for both databases: 23 content sheets (including provenance and
  synopsis columns from PLAN Section 5A, `FetchLog`, `SourceCandidates`, `ItemChanges`,
  `Catalogue`) and 15 activity sheets; 45 dropdown lists.
- Starter taxonomy: 13 level-1 topics with 76 sub-topics, 18 resource types, 11 roles,
  11 facility types, 16 glossary terms.
- `scripts/build_workbooks.py` builds `data/content.xlsx`, `data/activity.xlsx` and
  `docs/DATA_DICTIONARY.md`; keeps existing files unless `--force`, backs up first,
  refuses to run while a workbook is open in Excel, saves atomically.
- 11 tests; both workbooks verified to open in Excel with working dropdowns.
