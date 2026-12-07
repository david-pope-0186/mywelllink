"""Password hashes and sign-in tokens (iteration 1; Amazon Cognito in Phase 6).

Kept in a small SQLite file (`data/auth.sqlite`), never in the Excel workbooks, so a
workbook can be opened, shared or backed up without exposing anything secret.

* Passwords are hashed with scrypt (Python standard library) and a random salt.
* The browser holds a random token; only its SHA-256 hash is stored, so a copy of this
  file cannot be used to sign in.
* After `max_failed_logins` wrong passwords an account is locked for `lockout_minutes`.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
import sqlite3
import threading
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path

SCRYPT_N, SCRYPT_R, SCRYPT_P = 2**15, 8, 1
_MAXMEM = 64 * 1024 * 1024


def _now() -> datetime:
    return datetime.now(timezone.utc).replace(microsecond=0)


def _iso(dt: datetime | None) -> str | None:
    return dt.isoformat() if dt else None


def _dt(s: str | None) -> datetime | None:
    return datetime.fromisoformat(s) if s else None


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, n=SCRYPT_N, r=SCRYPT_R, p=SCRYPT_P,
                            maxmem=_MAXMEM, dklen=32)
    b64 = lambda b: base64.b64encode(b).decode()  # noqa: E731
    return f"scrypt${SCRYPT_N}${SCRYPT_R}${SCRYPT_P}${b64(salt)}${b64(digest)}"


def verify_password(password: str, stored: str) -> bool:
    try:
        algo, n, r, p, salt, digest = stored.split("$")
        if algo != "scrypt":
            return False
        got = hashlib.scrypt(password.encode(), salt=base64.b64decode(salt), n=int(n), r=int(r),
                             p=int(p), maxmem=_MAXMEM, dklen=len(base64.b64decode(digest)))
        return hmac.compare_digest(got, base64.b64decode(digest))
    except (ValueError, TypeError):
        return False


_DUMMY_HASH = hash_password(secrets.token_hex(8))


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


@dataclass
class TokenInfo:
    user_id: str
    created_at: datetime
    last_seen_at: datetime
    expires_at: datetime
    csrf: str
    visit_id: str | None          # Sessions row of the current visit
    visit_started_at: datetime | None
    prev_visit_at: datetime | None  # start of the visit before this one ("new since")


class LoginResult:
    OK = "ok"
    BAD_PASSWORD = "bad_password"
    UNKNOWN_USER = "unknown_user"
    LOCKED = "locked"


class AuthStore:
    def __init__(self, path: Path, *, max_failed: int = 5, lockout_minutes: int = 15,
                 session_days: int = 30, idle_days: int = 7):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.max_failed = max_failed
        self.lockout = timedelta(minutes=lockout_minutes)
        self.session_life = timedelta(days=session_days)
        self.idle = timedelta(days=idle_days)
        self._lock = threading.Lock()
        self._db = sqlite3.connect(self.path, check_same_thread=False, isolation_level=None)
        self._db.execute("PRAGMA journal_mode=WAL")
        self._db.executescript("""
            CREATE TABLE IF NOT EXISTS credentials (
                user_id TEXT PRIMARY KEY,
                email TEXT NOT NULL UNIQUE COLLATE NOCASE,
                pw_hash TEXT NOT NULL,
                failed_count INTEGER NOT NULL DEFAULT 0,
                locked_until TEXT,
                updated_at TEXT
            );
            CREATE TABLE IF NOT EXISTS tokens (
                token_hash TEXT PRIMARY KEY,
                user_id TEXT NOT NULL,
                created_at TEXT NOT NULL,
                last_seen_at TEXT NOT NULL,
                expires_at TEXT NOT NULL,
                csrf TEXT NOT NULL,
                visit_id TEXT,
                visit_started_at TEXT,
                prev_visit_at TEXT
            );
            CREATE INDEX IF NOT EXISTS tokens_user ON tokens(user_id);
        """)

    def close(self) -> None:
        with self._lock:
            self._db.close()

    # ---- credentials --------------------------------------------------------------
    def email_taken(self, email: str) -> bool:
        with self._lock:
            return self._db.execute("SELECT 1 FROM credentials WHERE email = ?",
                                    (email,)).fetchone() is not None

    def set_password(self, user_id: str, email: str, password: str) -> None:
        h = hash_password(password)
        with self._lock:
            self._db.execute(
                "INSERT INTO credentials (user_id, email, pw_hash, updated_at) VALUES (?, ?, ?, ?) "
                "ON CONFLICT(user_id) DO UPDATE SET email = excluded.email, pw_hash = excluded.pw_hash, "
                "failed_count = 0, locked_until = NULL, updated_at = excluded.updated_at",
                (user_id, email, h, _iso(_now())))

    def change_email(self, user_id: str, email: str) -> None:
        with self._lock:
            self._db.execute("UPDATE credentials SET email = ?, updated_at = ? WHERE user_id = ?",
                             (email, _iso(_now()), user_id))

    def check_login(self, email: str, password: str) -> tuple[str, str | None]:
        """Returns (LoginResult, user_id). Takes the same time whether or not the email exists."""
        with self._lock:
            row = self._db.execute(
                "SELECT user_id, pw_hash, failed_count, locked_until FROM credentials WHERE email = ?",
                (email,)).fetchone()
        if row is None:
            verify_password(password, _DUMMY_HASH)
            return LoginResult.UNKNOWN_USER, None
        user_id, pw_hash, failed, locked_until = row
        now = _now()
        if locked_until and _dt(locked_until) > now:
            verify_password(password, _DUMMY_HASH)
            return LoginResult.LOCKED, user_id
        if verify_password(password, pw_hash):
            with self._lock:
                self._db.execute("UPDATE credentials SET failed_count = 0, locked_until = NULL "
                                 "WHERE user_id = ?", (user_id,))
            return LoginResult.OK, user_id
        failed = (0 if locked_until else failed) + 1   # a lock that has expired starts afresh
        lock = _iso(now + self.lockout) if failed >= self.max_failed else None
        with self._lock:
            self._db.execute("UPDATE credentials SET failed_count = ?, locked_until = ? WHERE user_id = ?",
                             (0 if lock else failed, lock, user_id))
        return (LoginResult.LOCKED if lock else LoginResult.BAD_PASSWORD), user_id

    def delete_user(self, user_id: str) -> None:
        with self._lock:
            self._db.execute("DELETE FROM credentials WHERE user_id = ?", (user_id,))
            self._db.execute("DELETE FROM tokens WHERE user_id = ?", (user_id,))

    # ---- tokens ---------------------------------------------------------------------
    def create_token(self, user_id: str) -> tuple[str, TokenInfo]:
        token = secrets.token_urlsafe(32)
        now = _now()
        info = TokenInfo(user_id, now, now, now + self.session_life, secrets.token_urlsafe(24),
                         None, None, None)
        with self._lock:
            self._db.execute(
                "INSERT INTO tokens (token_hash, user_id, created_at, last_seen_at, expires_at, csrf) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (token_hash(token), user_id, _iso(now), _iso(now), _iso(info.expires_at), info.csrf))
        return token, info

    def lookup(self, token: str) -> TokenInfo | None:
        with self._lock:
            row = self._db.execute(
                "SELECT user_id, created_at, last_seen_at, expires_at, csrf, visit_id, "
                "visit_started_at, prev_visit_at FROM tokens WHERE token_hash = ?",
                (token_hash(token),)).fetchone()
        if row is None:
            return None
        info = TokenInfo(row[0], _dt(row[1]), _dt(row[2]), _dt(row[3]), row[4], row[5],
                         _dt(row[6]), _dt(row[7]))
        now = _now()
        if info.expires_at <= now or now - info.last_seen_at > self.idle:
            self.revoke(token)
            return None
        return info

    def touch(self, token: str, *, visit_id: str | None = None,
              visit_started_at: datetime | None = None, prev_visit_at: datetime | None = None,
              new_visit: bool = False) -> None:
        with self._lock:
            if new_visit:
                self._db.execute(
                    "UPDATE tokens SET last_seen_at = ?, visit_id = ?, visit_started_at = ?, "
                    "prev_visit_at = ? WHERE token_hash = ?",
                    (_iso(_now()), visit_id, _iso(visit_started_at), _iso(prev_visit_at),
                     token_hash(token)))
            else:
                self._db.execute("UPDATE tokens SET last_seen_at = ? WHERE token_hash = ?",
                                 (_iso(_now()), token_hash(token)))

    def revoke(self, token: str) -> None:
        with self._lock:
            self._db.execute("DELETE FROM tokens WHERE token_hash = ?", (token_hash(token),))

    def revoke_all(self, user_id: str) -> None:
        with self._lock:
            self._db.execute("DELETE FROM tokens WHERE user_id = ?", (user_id,))
