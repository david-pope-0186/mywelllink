"""Is everything ready? A checklist for this PC (before a pilot, or when something seems off).

Usage:
    python -m scripts.check_setup            # quick, offline
    python -m scripts.check_setup --online   # also proves the Anthropic key works (free call)

Never prints secrets. Exit code 1 if anything must be fixed.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tomllib
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "backend"), str(ROOT)]

OK, WARN, FAIL = "OK  ", "WARN", "FIX "


class Report:
    def __init__(self):
        self.rows: list[tuple[str, str, str]] = []

    def add(self, level: str, what: str, detail: str = "") -> None:
        self.rows.append((level, what, detail))
        print(f"[{level}] {what}" + (f": {detail}" if detail else ""))

    @property
    def failed(self) -> bool:
        return any(r[0] == FAIL for r in self.rows)


def _age_days(p: Path) -> float | None:
    return (datetime.now().timestamp() - p.stat().st_mtime) / 86400 if p.exists() else None


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--online", action="store_true", help="check the Anthropic key with a free API call")
    ap.add_argument("--root", default=str(ROOT), help="another copy (e.g. demo)")
    args = ap.parse_args(argv)
    root = Path(args.root).resolve()
    r = Report()

    print("\nSoftware")
    r.add(OK if sys.version_info >= (3, 12) else FAIL, "Python", sys.version.split()[0])
    missing = []
    for mod in ("fastapi", "uvicorn", "openpyxl", "anthropic", "docx", "httpx", "feedparser", "dotenv", "tzdata"):
        try:
            __import__(mod)
        except ImportError:
            missing.append(mod)
    r.add(FAIL if missing else OK, "Python packages", f"missing {missing}; run pip install -r requirements.txt" if missing else "all installed")
    dist = ROOT / "ui" / "dist" / "index.html"
    if not dist.exists():
        r.add(FAIL, "Web app build", "run: cd ui; npm install; npm run build")
    else:
        newest_src = max(p.stat().st_mtime for p in (ROOT / "ui" / "src").rglob("*") if p.is_file())
        r.add(WARN if newest_src > dist.stat().st_mtime else OK, "Web app build",
              "ui/src changed since the last build; run npm run build in ui/" if newest_src > dist.stat().st_mtime else "up to date")

    print("\nSecrets and settings (values are never shown)")
    from dotenv import dotenv_values

    env = {**dotenv_values(root / ".env"), **{k: v for k, v in os.environ.items() if k in ("ANTHROPIC_API_KEY", "IP_HASH_SALT")}}
    r.add(OK if (root / ".env").exists() else WARN, ".env file", "present" if (root / ".env").exists() else "missing (copy .env.example)")
    key = env.get("ANTHROPIC_API_KEY") or ""
    r.add(OK if key.startswith("sk-ant-") else WARN, "Anthropic API key",
          "set" if key else "not set: summaries fall back to the rules, research assistant off")
    if args.online and key:
        from dotenv import load_dotenv
        load_dotenv(root / ".env")
        from ingest.enrich.claude import credentials_available
        ok, why = credentials_available()
        r.add(OK if ok else FAIL, "Anthropic key works", why)
    salt = env.get("IP_HASH_SALT") or ""
    r.add(OK if len(salt) >= 16 and salt != "change-me" else FAIL, "IP_HASH_SALT",
          "set" if len(salt) >= 16 and salt != "change-me" else "set a long random value in .env before real members join")
    settings = tomllib.loads((root / "config" / "settings.toml").read_text(encoding="utf-8"))
    auth = settings.get("auth", {})
    if auth.get("allow_signup", True) and not auth.get("allowed_email_domains"):
        r.add(WARN, "Sign-up", "anyone who can reach the app can join; set allowed_email_domains or allow_signup = false for a pilot")
    else:
        r.add(OK, "Sign-up", "invitation only" if not auth.get("allow_signup", True) else f"limited to {auth['allowed_email_domains']}")
    secure = os.environ.get("SECURE_COOKIES", "").lower() in ("1", "true", "yes")
    r.add(OK, "Cookies", "HTTPS-only (SECURE_COOKIES)" if secure else "plain HTTP: fine on this PC; set SECURE_COOKIES=1 behind HTTPS")
    r.add(OK, "Links in emails point to", settings.get("email", {}).get("app_url", "?"))

    print("\nData")
    st = settings["storage"]
    from app.schema import SCHEMA_VERSION
    from app.storage.excel_io import is_open_in_excel, schema_version
    from openpyxl import load_workbook

    for key_ in ("content_workbook", "activity_workbook"):
        p = root / st[key_]
        if not p.exists():
            r.add(FAIL, p.name, "missing: run python -m scripts.build_workbooks")
            continue
        wb = load_workbook(p, read_only=True)
        v = schema_version(wb)
        wb.close()
        r.add(OK if v == SCHEMA_VERSION else FAIL, f"{p.name} version", v if v == SCHEMA_VERSION else f"{v}, code expects {SCHEMA_VERSION}: run python -m scripts.migrate_workbooks")
        r.add(WARN if is_open_in_excel(p) else OK, f"{p.name} in Excel", "open: close it so the app can save" if is_open_in_excel(p) else "closed")
        lock = p.with_name(f".{p.name}.lock")
        if lock.exists():
            try:
                owner = json.loads(lock.read_text(encoding="utf-8"))
                alive = subprocess.run(["tasklist", "/FI", f"PID eq {owner.get('pid')}"], capture_output=True, text=True).stdout
                running = str(owner.get("pid")) in alive
            except Exception:
                running = False
            r.add(OK if running else WARN, f"{p.name} lock",
                  f"held by running process {owner.get('pid')} (the app or the daily run)" if running
                  else f"left by a process that is gone; delete {lock.name} if nothing is running")
    from app.storage.factory import open_stores

    try:
        stores = open_stores(root=root, readonly=True, settings_path=root / "config" / "settings.toml")
    except Exception as e:
        r.add(FAIL, "Open the workbooks", str(e))
        stores = None
    if stores:
        from app.schema import activity as A
        from app.schema import content as C

        bad = stores.content.invalid_rows() + stores.activity.invalid_rows()
        r.add(WARN if bad else OK, "Rows typed in Excel", f"{len(bad)} don't fit (see Admin console > Overview)" if bad else "all valid")
        res = stores.repo(C.Resource).list()
        r.add(OK if res else WARN, "Library", f"{sum(1 for x in res if x.is_active is not False)} items shown")
        users = [u for u in stores.repo(A.User).list() if (u.status or "active") == "active"]
        admins = [u for u in users if u.is_admin]
        r.add(OK if admins else WARN, "Administrators", f"{len(admins)} of {len(users)} members" if admins else
              "none yet: python -m scripts.manage_users make-admin --email you@example.org")
        runs = [x for x in stores.repo(C.IngestRun).list() if x.run_type == "daily" and x.finished_at]
        if runs:
            last = max(runs, key=lambda x: x.finished_at)
            fin = last.finished_at if last.finished_at.tzinfo else last.finished_at.replace(tzinfo=timezone.utc)
            days = (datetime.now(timezone.utc) - fin).days
            r.add(OK if days <= 1 and last.status == "success" else WARN, "Last daily update",
                  f"{last.run_id} {last.status}, {days} day(s) ago")
        else:
            r.add(WARN, "Last daily update", "never: python -m ingest.run_daily")
        stores.close()
    age = _age_days(root / "data" / "benchmarks" / "hospitals.json")
    r.add(OK if age is not None and age <= 35 else WARN, "Peer benchmarks",
          f"built {age:.0f} day(s) ago" if age is not None else "not built: python -m scripts.build_benchmarks")
    backups = list((root / "data" / "backups").rglob("*.xlsx")) if (root / "data" / "backups").exists() else []
    size = sum(p.stat().st_size for p in backups) / 1e6
    r.add(OK, "Backups", f"{len(backups)} files, {size:.0f} MB in data/backups/")

    print("\nSchedule")
    q = subprocess.run(["schtasks", "/Query", "/TN", "LeaderLink Hub daily update"], capture_output=True, text=True)
    r.add(OK if q.returncode == 0 else WARN, "Nightly task",
          "registered" if q.returncode == 0 else "not registered: scripts\\register_daily_task.ps1")

    print("\n" + ("Something needs fixing (lines marked FIX)." if r.failed else "Ready."))
    return 1 if r.failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
