# LeaderLink Hub runbook

How to run, look after and fix the hub (iteration 1: one Windows PC, Excel workbooks).
Commands are run from the project folder `C:\Users\dpope\Projects\MyWellLink` in PowerShell;
`py` below means `.\.venv\Scripts\python.exe`.

**First, when in doubt:** `py -m scripts.check_setup` (add `--online` to test the Anthropic key).
It checks software, secrets (never shown), workbooks, locks, members, the last update and the
nightly task, and says what to fix.

---

## 1. What runs where

| Part | What it is | Files |
|---|---|---|
| Web app | Python server (FastAPI) serving the pages and the API on http://127.0.0.1:8000 | `backend/`, built pages in `ui/dist/` |
| Daily update | Collect, discover, summarize, publish, alert, email, report; benchmarks monthly | `ingest/run_daily.py` |
| Library | Sources, items, policy, deadlines, events, benchmarks, run logs | `data/content.xlsx` |
| Members | People, organizations, sign-ins, visits, clicks, searches, saved items, notifications | `data/activity.xlsx` |
| Sign-in secrets | Password hashes and sign-in tokens (never in Excel) | `data/auth.sqlite` |
| Evidence | Every item exactly as collected; CMS downloads | `data/raw/` |
| Outputs | Daily reports, benchmark reports, emails (not sent yet) | `reports/daily/`, `reports/benchmarks/`, `outbox/` |
| Settings | Brand, schedule and budgets, ranking, features, storage, limits | `config/` |
| Secrets | API keys, IP-hash salt | `.env` (never shared or committed) |

The web app writes `activity.xlsx` and only reads `content.xlsx`; the daily update writes
`content.xlsx`. So both can run at the same time. Admin edits to the library briefly take
`content.xlsx` and are refused (with a message) while the daily update is writing it.

## 2. Every day

- **Start the app**: `py -m scripts.serve` (or VS Code: Run web API). Open http://127.0.0.1:8000.
  Stop with Ctrl+C (pending saves are written first).
- **Keep `data\*.xlsx` closed in Excel** while the app or the update runs. To look at data,
  open a copy, or use the admin console. If a workbook is open, saves wait (nothing is lost)
  until it is closed.
- **The daily update** runs at 1:00 a.m. once the task is registered
  (`powershell -ExecutionPolicy Bypass -File .\scripts\register_daily_task.ps1`), or by hand:
  `py -m ingest.run_daily` (`--no-discover` skips web search, `--rules-only` uses no Claude).
  It catches up any missed days by itself.
- **Read the result**: Admin console > Daily runs (or `reports\daily\YYYY-MM-DD.md`). A run that
  was not a full success also leaves an email in `outbox\`.

## 3. Every week (about 20 minutes)

1. **Review queue** (Admin console): High-impact items and anything Claude was unsure about.
   "Looks right", Edit, or Hide. Select several to approve at once.
2. **New sites**: approve trustworthy sites that keep turning up; reject the rest.
3. **Sources**: anything **Failing** (3+ days) or **Quiet 30+ days**: open it, "Check now";
   fix the feed URL, change how often, or switch it off.
4. **Analysis requests**: assign, answer, mark Delivered (the member is notified).
5. **Emails**: skim what the digests and alerts would say (Admin console > Emails).
6. **Analytics**: zero-result searches are content gaps (add sources); most-read items and
   topics by role show what members value.

## 4. Every month

- **Costs**: Admin console > Overview shows Claude cost this month (library and research).
  Typical: $1-2 a day for the update, $0.20-0.40 per research question.
  Limits: `config/schedule.json` (`budget.max_llm_cost_usd_per_day`, `discovery.*`) and
  `config/settings.toml` `[llm]` (`research_monthly_cap_usd`, `research_daily_limit_per_user`).
- **Benchmarks** refresh by themselves once a month (or `py -m scripts.build_benchmarks`).
- **Backups**: copy `data\backups\` (and the whole `data\` folder) to another drive or
  OneDrive. Daily backups keep the newest 14 copies of each workbook.
- `py -m scripts.check_setup`.

## 5. People

| Task | How |
|---|---|
| Add a member (sign-up is invitation only) | Admin console > Members > Add a member; pass the one-off password on privately (they change it in Account > Password) |
| Make someone an administrator | Admin console > Members > open them > Make admin; the first one: stop the app, `py -m scripts.manage_users make-admin --email ...` |
| Reset a password | Admin console > Members > Reset password (shown once; give it privately), or `py -m scripts.manage_users reset-password --email ...` |
| Suspend / reactivate | Admin console > Members (suspending signs them out everywhere) |
| Who may join | `config/settings.toml` `[auth]`: `allow_signup`, `allowed_email_domains` |
| Link an organization to its hospital | Admin console > Members > organization > CMS hospital number > Find by name |
| A member wants their data / to leave | They use Account > Privacy (download my data, delete my account) |

## 6. Content

- **Add a source**: Admin console > Sources > Add a source, then Check now. It is also written
  to `config/sources_seed.csv` (the master list). Bulk changes: edit the CSV in Excel, then
  `py -m scripts.discover_sources`.
- **Paywalled sites and newsletters**: copy `data\manual\TEMPLATE.csv` to `data\manual\inbox\`,
  one row per item; the next update picks it up.
- **Fix an item**: Admin console > Edit items (summary, impact, What to do, tags, featured,
  visible). Every change is kept in the ItemChanges sheet.

## 7. Changing settings

| Change | Where | Then |
|---|---|---|
| Name, colours, footer links, support email | `config/brand.json` | restart the app |
| How the briefing ranks items | `config/ranking.json` | restart the app |
| Update time, frequencies, retries, budgets, discovery | `config/schedule.json` | next run (time: re-run the task script) |
| Models, research limits, sign-up, email links | `config/settings.toml` | restart the app |
| Feature switches (research, emails, partner offers) | `config/features.json` | restart the app |
| Pages or styles | `ui/src/` | `cd ui; npm run build`, then refresh the browser |
| Sheets or columns | `backend/app/schema/` | bump `SCHEMA_VERSION`, stop everything, `py -m scripts.migrate_workbooks --dry-run`, then without `--dry-run` |

## 8. Backups and restore

- Automatic copies: `data\backups\daily\` (before every update, newest 14 kept) and
  `data\backups\*_pre-migrate.xlsx` (before every schema migration).
- **Restore**: stop the app and make sure no update is running; copy the chosen backup over
  `data\content.xlsx` or `data\activity.xlsx` (keep the current one aside first); start the app.
  Items collected after the backup are re-published by the next update from `data\raw\`
  (delete `data\raw\_state\_processed.json` entries for those days if needed).
- `data\auth.sqlite` (password hashes and sign-ins) is backed up with the workbooks every day;
  restore it the same way. Treat backups as sensitive: they hold member details.

## 9. Troubleshooting

| What you see | Why | What to do |
|---|---|---|
| "The daily library update is running" when editing | The update holds `content.xlsx` | Wait a few minutes |
| "... is open in Excel" / saves not happening | A workbook is open in Excel | Close Excel |
| App won't start: "... is held by process N" | A lock left by a crash, or the app is already running | `py -m scripts.check_setup` says which; if that process is gone, delete `data\.activity.xlsx.lock` (or `.content.xlsx.lock`) |
| App won't start: "schema version" | Code and workbooks differ after an update | `py -m scripts.migrate_workbooks` |
| App won't start: port in use | Another copy is running | Close it, or `py -m scripts.serve --port 8080` |
| Summaries say "publisher's own summary" | Claude key missing/rejected or budget reached | `py -m scripts.check_setup --online`; then `py -m scripts.process --re-enrich` |
| Research assistant: "budget reached" | Monthly cap | Raise `research_monthly_cap_usd`, or wait for next month |
| A source keeps failing | Site down, moved, or blocking robots | Admin console > Sources > Check now; fix URL or switch off; never bypass a site that refuses automated access |
| Page looks old after a code change | UI not rebuilt | `cd ui; npm run build` |
| No emails in `outbox\` | Nobody due today, or members chose "off" | Account > Preview my briefing email shows what one would contain |
| Time zone error | `tzdata` missing | `py -m pip install -r requirements.txt` |
| Something else | | The update log: `data\logs\daily_YYYY-MM-DD.log`; the app prints to its window |

## 10. Before real members join (pilot checklist)

- [ ] `py -m scripts.check_setup --online` shows no FIX lines.
- [ ] `IP_HASH_SALT` is a long random value in `.env` (never change it afterwards).
- [ ] Sign-up limited: `allowed_email_domains = ["yourhospital.org"]` or `allow_signup = false`.
- [ ] At least two administrators.
- [ ] Served over HTTPS (behind IIS, a reverse proxy, or after the AWS move) with
      `SECURE_COOKIES=1`; `[email] app_url` set to the real address.
- [ ] Privacy notice, terms and HIPAA notice reviewed (Account footer pages; drafts in
      `ui/src/pages/Simple.tsx`).
- [ ] Nightly task registered; first week of daily reports checked.
- [ ] Monthly backup copied off this PC.

## 11. Tests and the demo

- Quick tests (about a minute): `py -m pytest`.
- Browser tests, accessibility (WCAG 2.2 AA) and phone width, every persona and the admin
  console (about 2 minutes; needs the built UI and Edge or Chrome): `py -m pytest -m e2e`.
- **Demo**: `py -m scripts.seed_demo` builds `demo\` (the real library plus 10 demo members across
  the personas, sign-ins in `demo\demo_users.csv`); run it with `py -m scripts.serve --root demo`.
  It never touches real members. Delete the `demo` folder to remove it.

## 12. Later: AWS

The plan's Phase 6 (`docs/PLAN.md` section 12) moves storage to AWS through the same
repository layer (`config/settings.toml` `[storage] backend`), sign-in to Cognito, emails to
SES and the daily update to EventBridge. Nothing in the pages or services changes.
