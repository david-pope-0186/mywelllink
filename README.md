# LeaderLink Hub (working name)

Members-only intelligence hub for hospital and healthcare-facility leaders: policy and
regulation watch, news, reports, events and deadlines, gathered daily from free sources,
personalized per user, with an LLM research assistant. Full plan: [docs/PLAN.md](docs/PLAN.md).

Iteration 1 stores everything in two Excel workbooks; Phase 6 moves to AWS through the
same data-access layer.

## Set up (Windows, VS Code)

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
copy .env.example .env    # then add API keys
```

Open the folder in VS Code. It picks up `.venv` automatically (see `.vscode/settings.json`);
the Run and Debug panel has **Build Excel workbooks**, **Rebuild workbooks** and **Run tests**.

## Build the databases

```powershell
.\.venv\Scripts\python.exe -m scripts.build_workbooks
```

Creates `data/content.xlsx` and `data/activity.xlsx` if they don't exist, and
regenerates [docs/DATA_DICTIONARY.md](docs/DATA_DICTIONARY.md). Add `--force` to rebuild
(the old files are copied to `data/backups/` first). **Close the workbooks in Excel first.**

Each workbook opens on an `_About` sheet listing every sheet. Data sheets are Excel tables
with frozen headers, a hover note on every column header and dropdowns for fixed lists.
`_Schema` documents every column; `_Lookups` holds the dropdown lists.

## Change the schema

All sheets are defined once in `backend/app/schema/` (Pydantic models):

| File | Holds |
|---|---|
| `content.py` | Content database sheets (Sources, Resources, Topics, PolicyItems, Events, run logs...) |
| `activity.py` | User and interaction sheets (Users, Logins, Sessions, ActivityEvents, Queries...) |
| `lookups.py` | Dropdown lists |
| `seeds.py` | Starter taxonomy: 13 topics with sub-topics, 18 resource types, roles, facility types, glossary |

Edit a model, bump `SCHEMA_VERSION` in `backend/app/schema/__init__.py`, then migrate:

```powershell
.\.venv\Scripts\python.exe -m scripts.migrate_workbooks --dry-run   # see what will happen
.\.venv\Scripts\python.exe -m scripts.migrate_workbooks
```

Migration rebuilds each workbook from the schema and copies every existing row across by
column name. New columns start blank; removed columns are listed and kept in the backup
(`data/backups/*_pre-migrate.xlsx`). Never rename or reorder columns directly in Excel: the
app refuses to open a workbook whose columns don't match the schema.

## Reading and writing data from code

All code goes through the repository layer, never through `openpyxl` directly, so the
storage can move to AWS later without changing callers:

```python
from app.storage import open_stores
from app.schema.content import Resource

with open_stores() as stores:                       # opens both workbooks
    res = stores.repo(Resource)
    item = res.add({"title": "CMS final rule", "impact": "High"})   # ID RES-000001 assigned
    res.update(item.resource_id, status="Final")
    high = res.list({"impact": "High", "is_new": True}, order_by="published_at", descending=True)
```

- Reads come from memory; writes are saved by one background writer every 2 seconds
  (atomic save: temp file, then swap). `close()` (or leaving the `with` block) saves the rest.
- Dropdown columns only accept values from their list; other bad values are rejected.
- Only one process may write a workbook at a time (lock file `data/.content.xlsx.lock`).
  `open_stores(readonly=True)` reads without the lock. A lock left by a crash is broken
  automatically after 12 hours, or delete the lock file once that process is gone.
- **If a workbook is open in Excel, saves wait** until it is closed; nothing is lost
  while the app keeps running. Close Excel before stopping the app.
- Rows typed in Excel that fail validation are kept exactly as typed and listed by
  `store.invalid_rows()` (shown in the admin console later).

## Sources (Phase 0)

The list of places we collect from lives in [config/sources_seed.csv](config/sources_seed.csv)
(open it in Excel to add or fix a source). Check them all and refresh the Sources sheet:

```powershell
.\.venv\Scripts\python.exe -m scripts.discover_sources
.\.venv\Scripts\python.exe -m scripts.discover_sources --only "CMS" "Becker"   # just some
```

For each source it tries the API, the listed feeds, feeds advertised on the home page,
then the sitemap, and records what works in the Sources sheet (`check_status`,
`collection_method`, newest item, items per week). It obeys robots.txt, waits 3 seconds
between requests to the same site and never tries to get around a site that refuses
automated access. Results are summarized in
[reports/source_coverage.md](reports/source_coverage.md). Sources removed from the CSV are
switched off, not deleted. Optional API keys (Regulations.gov, Congress.gov) go in `.env`;
without them the shared `DEMO_KEY` is used, which has low rate limits.

## Collecting new items

```powershell
.\.venv\Scripts\python.exe -m scripts.collect                       # all active sources
.\.venv\Scripts\python.exe -m scripts.collect --only "Federal Register" KFF
.\.venv\Scripts\python.exe -m scripts.collect --since-days 30       # look further back
```

Each source is collected from the moment of its last successful run (7 days back the
first time), so a missed day is caught up automatically. The right collector is chosen
from the Sources sheet:

| Method | Collector | What it reads |
|---|---|---|
| `api` | Federal Register, Regulations.gov, Congress.gov, openFDA, CISA KEV, FEMA, CMS Provider Data | Structured items with dockets, comment deadlines, effective dates, recall class |
| `rss` | RSS/Atom | Title, link, date, the publisher's summary |
| `sitemap` | Sitemap | New or changed pages in the source's section; opens each once for title, description, date |
| `page` | Listing page | Headline links not seen before; opens each once |

Every item is saved as it was received in `data/raw/YYYY-MM-DD/<source_id>/` (the
evidence trail), every request is logged in the FetchLog sheet (API keys hidden), each
source's health (`last_success_at`, `consecutive_failures`, newest item) is updated and
the run is recorded in IngestRuns. Turning raw items into library Resources (removing
duplicates, writing the synopsis and tags) is build step 5.

**Adding items by hand** (blocked sites, newsletters, paywalled articles): copy
`data/manual/TEMPLATE.csv` into `data/manual/inbox/`, fill one row per item
(`source_name` must match the Sources sheet) and run the collector. Processed files move to
`data/manual/done/`, with an `.errors.txt` next to any file that had bad rows.

## Turning collected items into the library

```powershell
.\.venv\Scripts\python.exe -m scripts.process                 # new raw items -> Resources
.\.venv\Scripts\python.exe -m scripts.process --re-enrich     # upgrade rule-enriched items with Claude
.\.venv\Scripts\python.exe -m scripts.process --rules-only    # never call the API
```

For each raw item not handled before it:

1. **Checks for duplicates.** The same link already in the library only updates
   `last_seen_at`; changed content is recorded in ItemChanges. The same story from another
   site joins a `story_cluster_id`, and a final rule is linked to the proposed rule it replaces.
2. **Enriches it**: a synopsis of at most 60 words, up to 3 key points, a "What to do" line,
   resource type, topics, roles, facility types, jurisdiction, impact (with the reason),
   regulation status, and comment, effective, compliance and event dates.
   - With an Anthropic key, Claude (`claude-opus-5-5`, set in `config/settings.toml`) does
     this with a structured reply that is checked against the taxonomy. The instructions
     and taxonomy are cached between items to save cost. Each run stops calling Claude once
     the daily budget in `config/schedule.json` is reached (`--budget` overrides it).
   - Without a key, or if a call fails, rules do it: the publisher's own summary, keyword
     topics and rule-based impact. These items are flagged for review and can be upgraded
     later with `--re-enrich`.
3. **Publishes it**: a Resources row with full provenance (source, raw file, fetch, run),
   topic, role and facility-type links, PolicyItems for regulations, Deadlines and Events,
   the Catalogue counts, and the run in IngestRuns (with tokens and cost).

Routine notices (information collections, meeting notices, systems of records) and
irrelevant items are kept but hidden (`is_active = N`). "New" badges clear after 7 days.

To use Claude, put your key in `.env` (copy `.env.example`): `ANTHROPIC_API_KEY=...`.
The key must come from console.anthropic.com (API Keys), with credit on the account.
Cost so far: about 1.1 cents per item (the first 488 items cost $5.49).

## The daily automatic update

One command does a whole day's work, in order:

```powershell
.\.venv\Scripts\python.exe -m ingest.run_daily
```

1. **Lock and back up**: one run at a time; both workbooks are copied to
   `data/backups/daily/` first (the newest 14 are kept).
2. **Collect** every source that is due: daily sources every day, weekly ones on the
   weekday in `config/schedule.json` (or once a week has passed), monthly ones after a month.
   Each collects from its own last success, so nights when the PC was off are caught up.
   A failing source is retried twice (after 30 s and 2 min) and counts as one failed day.
3. **Discover** with Claude's web search what the feeds miss: one question per main topic
   plus one for newly announced conferences and webinars. Finds on sites already in Sources
   go into the library; other sites are added to the SourceCandidates sheet for you to
   approve (the more often a site turns up, the higher its `times_seen`).
4. **Enrich and publish** (de-duplicate, summarize, tag, rate, dates) exactly as
   `scripts.process`. The web app shows the new items within a minute, even while running.
5. **Alert** people: saved searches that match new items, High-impact items in their
   topics or role, and changes to High-impact items they saved (in-app; email in step 12).
6. **Report** to `reports/daily/YYYY-MM-DD.md` (per-source table, failing and stale sources,
   cost) and the IngestRuns sheet; if anything failed, an email to the support address is
   written to `outbox/`. The full log is in `data/logs/daily_YYYY-MM-DD.log`.

Options: `--no-discover` (skip the web search), `--rules-only` (no Claude at all, no cost),
`--discover-queries 3`, `--budget 5`. Daily limits live in `config/schedule.json`
(`budget.max_llm_cost_usd_per_day`, `discovery.max_searches_per_day` = questions per day,
`discovery.max_cost_usd`).

**Run it every night** with Windows Task Scheduler (asks Windows to create a task that runs
as you, at 1:00 a.m., or as soon as the PC is on if it was off at that time):

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\register_daily_task.ps1
```

`-Time 02:00` changes the time, `-NoDiscover` skips the web search, `-RunNow` starts a
run straight away, `-Remove` deletes the task. The task runs only while you are signed in
to Windows (so no password is stored); leave the PC signed in (it can be locked).

## Running the app

First time only, build the web app (needs Node.js 20+):

```powershell
cd ui; npm install; npm run build; cd ..
```

Then start everything with one command and open http://127.0.0.1:8000:

```powershell
.\.venv\Scripts\python.exe -m scripts.serve
```

It runs only on this PC (127.0.0.1). The Python server serves both the web app (from
`ui/dist`) and the API; `/docs` lists every API endpoint. Re-run `npm run build` after
changing anything in `ui/`.

**Working on the screens:** run the API as above, plus `npm run dev` in `ui/` (or the VS
Code entry "Web app dev server"), and open http://localhost:5173. Changes appear as you
save. **Trying things without touching real data:** `scripts.serve --root <folder>` uses
another folder's `config/` and `data/` (for example a copy made for testing).

### The web app (`ui/`)

React + TypeScript + Vite + Tailwind CSS, with TanStack Table and React Router.

| Where | What |
|---|---|
| `src/index.css` | Design tokens (colours for light and dark themes); brand colours from `config/brand.json` override them at start-up |
| `src/components/Shell.tsx` | Top navigation with the search box, account menu (theme, sign out), mobile menu, footer |
| `src/components/ui.tsx` | Buttons, impact/status badges, calendar date chip, stat tiles, side panels, filter chips, "Why am I seeing this?" |
| `src/components/DataTable.tsx` | Shared table: sortable columns, search, Columns picker, rows per page, expandable rows |
| `src/components/ResourceCard.tsx` | How an item looks everywhere |
| `src/pages/` | Landing, Sign in, Join, Briefing, Item detail, Library/Search, Policy Watch, Deadline Calendar, Events, Reports & Benchmarks, Saved, Notifications, Account, legal pages |
| `src/data.ts` | Loading helpers; taxonomy and glossary loaded once per visit |
| `src/components/Glossary.tsx` | Explains acronyms on hover from the Glossary sheet |

Accessibility built in: skip link, visible keyboard focus, 16px text, labels on every
field, impact shown as a word as well as a colour, works at 375px wide.

## Running the web API

- **Accounts.** Anyone can sign up (`POST /api/auth/signup`) unless `[auth] allow_signup`
  is false or `allowed_email_domains` is set in `config/settings.toml`. To create an
  administrator from the command line (stop the API first):
  ```powershell
  .\.venv\Scripts\python.exe -m scripts.manage_users create --email you@example.org --first Pat --last Lee --admin
  ```
- **Passwords** are hashed (scrypt) in `data/auth.sqlite`, never in Excel. Five wrong
  passwords lock an account for 15 minutes. Sign-ins last up to 30 days (7 days idle).
- **Workbooks.** The API writes `activity.xlsx` (keep it closed in Excel while the API runs)
  and only reads `content.xlsx`, picking up the daily run's new items within 30 seconds
  without a restart, so the daily run and the API can run at the same time.
- **What is recorded.** Every sign-in attempt (Logins), each visit (Sessions), and, for users
  who agreed to tracking, opens, saves, searches and clicks (ActivityEvents, Queries).
  Without consent, searches are kept without the user's ID. IPs are stored only as salted
  hashes: set `IP_HASH_SALT` in `.env` to a long random value.
- **Browser calls** must send the `X-CSRF-Token` header (returned at sign-in and by
  `/api/auth/me`) on every POST, PUT and DELETE.

| Group | Endpoints |
|---|---|
| Briefing | `/api/briefing`, `/api/resources/{id}/why` |
| Sign-in | `/api/auth/signup`, `login`, `logout`, `me` (profile, "new since your last visit", library status), `password` |
| Library | `/api/resources` (filters, facets, paging, `q`), `/api/resources/{id}` (detail, related items, provenance), `/api/search` (also events), `/api/policy`, `/api/deadlines` (+ `.ics`), `/api/events` (+ `.ics`, register), `/api/reports`, `/api/catalogue`, `/api/taxonomy`, `/api/glossary`, `/api/meta` (public) |
| Personal | `/api/me/preferences`, `saved`, `collections`, `saved-searches`, `notifications`, `feedback`, `activity` (page views, clicks from the browser), `analysis-requests`, `data` (download my data), `delete-account` |

**The briefing** (`GET /api/briefing`) is each member's home page: headlines, Policy &
Compliance Watch, hot this week, deadlines and events, items for their role and what peers
are reading, all ranked for that person. Every item says why it was picked ("You follow
Finance", "Comment deadline in 12 days"). Tune the ranking in `config/ranking.json`
(weights, half-lives, penalties, number of headlines) without changing code.
`GET /api/resources?sort=for_you` uses the same ranking for the library.

Search uses an in-memory SQLite FTS5 index: word stems, acronyms from the Glossary
(IPPS finds "Inpatient Prospective Payment System"), partial last words, and ranking
nudged towards High-impact and recent items.

## Settings

`config/` holds everything meant to change without code: `brand.json` (name, colours),
`ranking.json` (briefing weights), `schedule.json` (daily run times and budgets),
`features.json` (feature flags) and `settings.toml` (storage backend, models, limits).

## Tests

```powershell
.\.venv\Scripts\python.exe -m pytest            # quick tests (about a minute)
.\.venv\Scripts\python.exe -m pytest -m e2e     # browser tests: every persona, accessibility, phone width
```

The browser tests need the built UI (`npm run build` in `ui/`), Edge or Chrome, and
`ui/node_modules/axe-core` (installed by `npm install`).

## Status

Build steps 1-5 are done (scaffold and workbooks, repository layer, source discovery,
collectors, processing into the library), and the library has been enriched by Claude.
Build steps 1-14 (and 5a) are done: iteration 1 is complete and ready for a pilot on this PC.
**Operating it: [docs/RUNBOOK.md](docs/RUNBOOK.md).** Quick check: `.\.venv\Scripts\python.exe -m scripts.check_setup`.
Try it with demo members: `python -m scripts.seed_demo`, then `python -m scripts.serve --root demo`.
Remaining before real members join: the pilot checklist in the runbook (limit sign-up, make
administrators, HTTPS, register the nightly task). Next phase: AWS (PLAN section 12).

**Peer benchmarks**: `.\.venv\Scripts\python.exe -m scripts.build_benchmarks` (about a
minute; the daily run repeats it monthly). To show an organization its own figures, set its
CMS hospital number in Admin console > Members > organization ("Find by name").

**Emails** are written to `outbox/emails/` (read them in Admin console > Emails), not sent:
real sending arrives with the AWS move. Members choose daily, weekly or no digest and
whether alerts come by email in Account; links in emails use `[email] app_url` in
`config/settings.toml`. **Briefs**: Saved > "Make a one-page brief" (print or save as PDF)
or "Download as Word"; also on every item page.

**Admin console** (`/admin`, from the account menu): to make your own account an
administrator, stop the app and run
`.\.venv\Scripts\python.exe -m scripts.manage_users make-admin --email you@example.org`.
Changes to the library from the console are refused (with a message) while the daily run
is writing it or while content.xlsx is open in Excel.

**Research assistant** (`/ask` in the app): about $0.20-0.40 per question; 10 per person per
day and $50 a month in total by default (`[llm]` in `config/settings.toml`).

Typical daily cost with Claude: about $1-2 (summaries of new items at about 1 cent each,
plus about $0.25-0.30 per discovery question; 5 questions a day by default).
See [docs/CHANGELOG.md](docs/CHANGELOG.md).
