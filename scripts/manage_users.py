"""Create accounts, make administrators, reset passwords (until the admin console, step 11).

Usage:
    python -m scripts.manage_users list
    python -m scripts.manage_users create --email you@example.org --first Pat --last Lee --admin
    python -m scripts.manage_users make-admin --email you@example.org
    python -m scripts.manage_users reset-password --email you@example.org

Passwords are asked for at a hidden prompt (never on the command line). Stop the web app
first: it holds the activity workbook while it runs.
"""

from __future__ import annotations

import argparse
import getpass
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "backend"), str(ROOT)]

from app.config import AppConfig  # noqa: E402
from app.schema import ACTIVITY_MODELS  # noqa: E402
from app.schema import activity as A  # noqa: E402
from app.services.activity import now  # noqa: E402
from app.services.auth_store import AuthStore  # noqa: E402
from app.storage.excel_store import ExcelStore  # noqa: E402


def ask_password(min_len: int) -> str:
    while True:
        pw = getpass.getpass("New password: ")
        if len(pw) < min_len:
            print(f"Use at least {min_len} characters.")
            continue
        if getpass.getpass("Type it again: ") != pw:
            print("They don't match; try again.")
            continue
        return pw


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("list")
    c = sub.add_parser("create")
    c.add_argument("--email", required=True)
    c.add_argument("--first", required=True)
    c.add_argument("--last", required=True)
    c.add_argument("--title")
    c.add_argument("--role", help="role ID, e.g. R-CEO")
    c.add_argument("--admin", action="store_true")
    for name in ("make-admin", "reset-password"):
        sub.add_parser(name).add_argument("--email", required=True)
    args = ap.parse_args(argv)

    cfg = AppConfig.load()
    min_len = cfg.auth.get("min_password_length", 10)
    auth = AuthStore(cfg.auth_db_path)
    store = ExcelStore(cfg.path("activity_workbook"), ACTIVITY_MODELS, autoflush_seconds=None)
    try:
        users = store.repo(A.User)
        if args.cmd == "list":
            for u in users.list(order_by="created_at"):
                print(f"{u.email or '(deleted)':40} {u.first_name or '':12} {u.last_name or '':15} "
                      f"{'admin ' if u.is_admin else ''}{u.status}")
            return 0
        email = args.email.strip().lower()
        user = users.first({"email": email})
        if args.cmd == "create":
            if user or auth.email_taken(email):
                print(f"{email} already has an account.")
                return 1
            pw = ask_password(min_len)
            user = users.add({"email": email, "first_name": args.first, "last_name": args.last,
                              "job_title": args.title, "role_id": args.role, "is_admin": args.admin,
                              "status": "active", "onboarding_state": "new", "email_digest": "weekly",
                              "consent_tracking": False, "consent_at": now()})
            auth.set_password(user.user_id, email, pw)
            print(f"Created {email}{' (administrator)' if args.admin else ''}.")
        elif user is None:
            print(f"No account for {email}.")
            return 1
        elif args.cmd == "make-admin":
            users.update(user.user_id, is_admin=True)
            print(f"{email} is now an administrator.")
        elif args.cmd == "reset-password":
            auth.set_password(user.user_id, email, ask_password(min_len))
            auth.revoke_all(user.user_id)
            print(f"Password reset for {email}; they are signed out everywhere.")
        return 0
    finally:
        store.close()
        auth.close()


if __name__ == "__main__":
    raise SystemExit(main())
