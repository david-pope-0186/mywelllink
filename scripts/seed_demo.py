"""A demo copy of the hub with 10 members across the personas (PLAN 1 "Personas", step 14).

Usage:
    python -m scripts.seed_demo                 # builds ./demo (replaces an earlier demo)
    python -m scripts.serve --root demo         # then open http://127.0.0.1:8000

The demo uses a copy of the real library (content.xlsx, benchmarks, reports) and a fresh,
separate members workbook, so demo people and their clicks never mix with real members.
Each persona signs up through the real sign-up flow, then reads, searches and saves a
little, so the briefing's "trending with peers" and the admin analytics have data.
Passwords are random and written only to demo/demo_users.csv (not shown on screen).
"""

from __future__ import annotations

import argparse
import csv
import random
import secrets
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "backend"), str(ROOT)]

# (first, last, title, role, seniority, organization, facility type, state, digest, admin, searches)
PERSONAS = [
    ("Morgan", "Reyes", "Chief Executive Officer", "R-CEO", "c_suite", "Demo Valley Community Hospital", "F-ACUTE", "TX",
     "weekly", True, ["site-neutral", "rural emergency hospital"]),
    ("Jordan", "Lee", "Chief Financial Officer", "R-CFO", "c_suite", "Demo Lakes Health System", "F-SYSTEM", "IL",
     "weekly", False, ["340B", "Medicare Advantage denials"]),
    ("Casey", "Nguyen", "Chief Nursing Officer", "R-CNO", "c_suite", "Demo Lakes Health System", "F-SYSTEM", "IL",
     "daily", False, ["staffing ratios", "workplace violence"]),
    ("Avery", "Patel", "Chief Medical Officer", "R-CMO", "c_suite", "Demo Pacific Medical Center", "F-AMC", "CA",
     "weekly", False, ["sepsis measure", "AI clinical decision support"]),
    ("Riley", "Johnson", "CIO / CISO", "R-CIO", "c_suite", "Demo Prairie Critical Access Hospital", "F-CAH", "MN",
     "daily", False, ["ransomware", "information blocking"]),
    ("Taylor", "Brooks", "Chief Compliance Officer", "R-COMP", "vp", "Demo Gulf Coast Hospital", "F-ACUTE", "FL",
     "weekly", False, ["HIPAA settlement", "False Claims Act"]),
    ("Jamie", "Ortiz", "ASC Administrator", "R-MGR", "director", "Demo Desert Surgery Center", "F-ASC", "AZ",
     "weekly", False, ["ASC payment", "price transparency"]),
    ("Drew", "Kim", "Administrator, skilled nursing", "R-MGR", "director", "Demo Keystone Senior Care", "F-POST", "PA",
     "off", False, ["nursing home staffing", "SNF"]),
    ("Sam", "Washington", "Executive Director", "R-MGR", "director", "Demo Harbor Community Health Center", "F-FQHC", "NY",
     "weekly", False, ["FQHC", "Medicaid unwinding"]),
    ("Quinn", "Foster", "Board Chair", "R-BOARD", "board", "Demo Valley Community Hospital", "F-ACUTE", "TX",
     "weekly", False, ["hospital merger", "board oversight"]),
]


def make_copy(src: Path, dest: Path) -> None:
    from scripts import build_workbooks

    if dest.exists():
        shutil.rmtree(dest)
    (dest / "data").mkdir(parents=True)
    shutil.copytree(src / "config", dest / "config")
    # the demo's personas join through the sign-up form, whatever the live sign-up policy is
    import re
    s = dest / "config" / "settings.toml"
    s.write_text(re.sub(r"(?m)^allow_signup\s*=.*$", "allow_signup = true", s.read_text(encoding="utf-8")), encoding="utf-8")
    build_workbooks.main(["--out-dir", str(dest / "data"), "--docs", str(dest / "DATA_DICTIONARY.md")])
    shutil.copy2(src / "data" / "content.xlsx", dest / "data" / "content.xlsx")     # the real library
    for folder in ("data/benchmarks", "reports/benchmarks"):
        if (src / folder).exists():
            shutil.copytree(src / folder, dest / folder)
    (dest / "README.txt").write_text(
        "Demo copy of LeaderLink Hub. Start it with:  python -m scripts.serve --root demo\n"
        "Demo sign-ins are in demo_users.csv. Delete this folder to remove the demo.\n", encoding="utf-8")


def seed(dest: Path, *, rng: random.Random, progress=print) -> list[dict]:
    from fastapi.testclient import TestClient

    from app.config import AppConfig
    from app.main import create_app
    from app.schema import activity as A

    cfg = AppConfig.load(root=dest, content_reload_seconds=0, ip_hash_salt="demo-" + secrets.token_hex(8))
    cfg.features = {**cfg.features, "llm_research": False}       # the demo never spends on Claude
    people = []
    with TestClient(create_app(cfg)) as c:
        svc = c.app.state.svc
        for first, last, title, role, seniority, org, fac, state, digest, admin, searches in PERSONAS:
            email = f"{first.lower()}.{last.lower()}@demo.example"
            pw = secrets.token_urlsafe(12)
            c.cookies.clear()
            c.headers.pop("X-CSRF-Token", None)
            r = c.post("/api/auth/signup", json={
                "email": email, "password": pw, "first_name": first, "last_name": last, "job_title": f"{title} (demo)",
                "role_id": role, "seniority": seniority, "organization": org, "facility_type_id": fac, "state": state,
                "consent_tracking": True}, headers={"user-agent": "Mozilla/5.0 (demo) Chrome/130"})
            r.raise_for_status()
            c.headers["X-CSRF-Token"] = r.json()["csrf_token"]
            c.put("/api/me/preferences", json={"email_digest": digest, "onboarding_state": "emails_chosen"})
            # a little real use: briefing, a few reads, searches, one save
            b = c.get("/api/briefing").json()
            picks = (b["headlines"] + b["hot_this_week"] + b["for_your_role"])[:6]
            for pos, item in enumerate(rng.sample(picks, k=min(len(picks), rng.randint(2, 4))), 1):
                c.get(f"/api/resources/{item['id']}", params={"ref": "briefing", "pos": pos})
                c.post("/api/me/activity", json={"event_type": "page_view", "page": f"/item/{item['id']}"})
                if rng.random() < 0.5:
                    c.post("/api/me/activity", json={"event_type": "resource_read_complete", "object_type": "resource",
                                                     "object_id": item["id"]})
            for q in searches:
                res = c.get("/api/search", params={"q": q}).json()
                if res["items"]:
                    c.get(f"/api/resources/{res['items'][0]['id']}",
                          params={"ref": "search", "pos": 1, "query_id": res["query_id"]})
            if picks:
                c.post("/api/me/saved", json={"object_type": "resource", "object_id": picks[0]["id"]})
            if admin:
                uid = svc.activity.repo(A.User).first({"email": email}).user_id
                svc.activity.repo(A.User).update(uid, is_admin=True)
            people.append({"name": f"{first} {last}", "persona": title, "organization": org, "state": state,
                           "email": email, "password": pw, "admin": "yes" if admin else ""})
            progress(f"  {first} {last}: {title}, {org} ({state})")
    return people


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dest", default=str(ROOT / "demo"), help="where to build the demo copy")
    ap.add_argument("--seed", type=int, default=7, help="random seed (same demo every time)")
    args = ap.parse_args(argv)
    dest = Path(args.dest).resolve()
    if dest == ROOT or dest == ROOT / "data":
        raise SystemExit("Refusing to build the demo over the real project.")
    print(f"Building the demo copy in {dest}")
    make_copy(ROOT, dest)
    people = seed(dest, rng=random.Random(args.seed))
    out = dest / "demo_users.csv"
    with open(out, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(people[0]))
        w.writeheader()
        w.writerows(people)
    print(f"\n{len(people)} demo members created. Sign-ins (with passwords): {out}")
    print(f"Start the demo:  python -m scripts.serve --root {dest.name if dest.parent == ROOT else dest}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
