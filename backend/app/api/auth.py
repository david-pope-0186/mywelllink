"""Sign up, sign in, sign out, who am I, change password."""

from __future__ import annotations

import re
from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field

from app.schema import activity as A
from app.schema.lookups import LOOKUPS
from app.services.activity import now
from app.services.auth_store import LoginResult

from .deps import (
    CSRF_COOKIE, SESSION_COOKIE, Ctx, Services, begin_visit, client_ip, current_user, svc,
)
from .serialize import user_profile

router = APIRouter(prefix="/api/auth", tags=["auth"])
EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def normalize_state(value: str | None) -> str | None:
    if not value:
        return None
    v = value.strip().upper()
    v = v if v.startswith("US-") or v in ("INTERNATIONAL",) else f"US-{v}"
    if v not in LOOKUPS["jurisdiction"]:
        raise HTTPException(422, f"Unknown state {value!r}")
    return v


class SignUp(BaseModel):
    email: str = Field(max_length=200)
    password: str = Field(max_length=200)
    first_name: str = Field(min_length=1, max_length=80)
    last_name: str = Field(min_length=1, max_length=80)
    job_title: str | None = Field(None, max_length=120)
    role_id: str | None = None
    seniority: str | None = None
    organization: str | None = Field(None, max_length=200)
    facility_type_id: str | None = None
    state: str | None = None
    consent_tracking: bool = False


class SignIn(BaseModel):
    email: str = Field(max_length=200)
    password: str = Field(max_length=200)


class PasswordChange(BaseModel):
    current_password: str = Field(max_length=200)
    new_password: str = Field(max_length=200)


def _set_cookies(s: Services, response: Response, token: str, csrf: str) -> None:
    age = int(timedelta(days=s.cfg.auth.get("session_days", 30)).total_seconds())
    secure = s.cfg.secure_cookies
    response.set_cookie(SESSION_COOKIE, token, max_age=age, httponly=True, samesite="lax",
                        secure=secure, path="/")
    response.set_cookie(CSRF_COOKIE, csrf, max_age=age, httponly=False, samesite="lax",
                        secure=secure, path="/")


def _check_password(s: Services, pw: str) -> None:
    n = s.cfg.auth.get("min_password_length", 10)
    if len(pw) < n:
        raise HTTPException(422, f"Use a password of at least {n} characters.")


def _signin(s: Services, request: Request, response: Response, user: A.User, login: A.Login) -> dict:
    token, info = s.auth.create_token(user.user_id)
    session_id, prev = begin_visit(s, user, token, login_id=login.login_id,
                                   user_agent=request.headers.get("user-agent", ""))
    user = s.activity.repo(A.User).require(user.user_id)
    s.log.event(user, session_id, "login")
    _set_cookies(s, response, token, info.csrf)
    return {"csrf_token": info.csrf, "first_visit": prev is None, "user": user_profile(s, user)}


@router.get("/signup-options")
def signup_options(s: Services = Depends(svc)):
    """Lists for the Join form (public, so it works before signing in)."""
    snap = s.snap
    return {
        "roles": [{"id": r.role_id, "name": r.name} for r in snap.roles.values()],
        "facility_types": [{"id": f.facility_type_id, "name": f.name} for f in snap.facilities.values()],
        "states": [j.removeprefix("US-") for j in LOOKUPS["jurisdiction"]
                   if j.startswith("US-") and j != "US-Federal"],
        "seniority": LOOKUPS["seniority"],
        "allow_signup": bool(s.cfg.auth.get("allow_signup", True)),
        "min_password_length": s.cfg.auth.get("min_password_length", 10),
    }


@router.post("/signup", status_code=201)
def signup(body: SignUp, request: Request, response: Response, s: Services = Depends(svc)):
    auth = s.cfg.auth
    if not auth.get("allow_signup", True):
        raise HTTPException(403, "Sign-up is by invitation; ask an administrator.")
    if not s.limiter.allow(f"signup:{client_ip(request)}"):
        raise HTTPException(429, "Too many attempts; try again in a few minutes.")
    email = body.email.strip().lower()
    if not EMAIL.match(email):
        raise HTTPException(422, "Enter a valid email address.")
    domains = [d.lower() for d in auth.get("allowed_email_domains", []) if d]
    if domains and email.rsplit("@", 1)[1] not in domains:
        raise HTTPException(403, "This email domain is not part of the pilot.")
    _check_password(s, body.password)
    snap = s.snap
    if body.role_id and body.role_id not in snap.roles:
        raise HTTPException(422, f"Unknown role {body.role_id!r}")
    if body.facility_type_id and body.facility_type_id not in snap.facilities:
        raise HTTPException(422, f"Unknown facility type {body.facility_type_id!r}")
    if body.seniority and body.seniority not in LOOKUPS["seniority"]:
        raise HTTPException(422, f"Unknown seniority {body.seniority!r}")
    state = normalize_state(body.state)
    if s.auth.email_taken(email):
        raise HTTPException(409, "An account with this email already exists; sign in instead.")

    org_id = None
    if body.organization and body.organization.strip():
        orgs = s.activity.repo(A.Organization)
        name = body.organization.strip()
        org = orgs.first(filter=lambda o: (o.name or "").lower() == name.lower())
        if org is None:
            org = orgs.add({"name": name, "facility_type_id": body.facility_type_id, "state": state,
                            "membership_status": "trial", "joined_at": now()})
        org_id = org.org_id

    role = snap.roles.get(body.role_id) if body.role_id else None
    user = s.activity.repo(A.User).add({
        "org_id": org_id, "first_name": body.first_name.strip(), "last_name": body.last_name.strip(),
        "email": email, "job_title": body.job_title, "role_id": body.role_id,
        "seniority": body.seniority, "state": state,
        "preferred_topics": role.default_topics if role else None,
        "email_digest": "weekly", "alert_channels": "in_app; email", "timezone": "America/Chicago",
        "onboarding_state": "new", "consent_tracking": body.consent_tracking,
        "consent_at": now(), "is_admin": False, "status": "active",
    })
    s.auth.set_password(user.user_id, email, body.password)
    login = s.log.login(user_id=user.user_id, success=True, reason=None, ip=client_ip(request),
                        user_agent=request.headers.get("user-agent", ""))
    return _signin(s, request, response, user, login)


@router.post("/login")
def login(body: SignIn, request: Request, response: Response, s: Services = Depends(svc)):
    ip = client_ip(request)
    ua = request.headers.get("user-agent", "")
    if not s.limiter.allow(f"login:{ip}"):
        raise HTTPException(429, "Too many attempts; try again in a few minutes.")
    email = body.email.strip().lower()
    result, user_id = s.auth.check_login(email, body.password)
    user = s.activity.repo(A.User).get(user_id) if user_id else None
    if result == LoginResult.OK and user is not None and (user.status or "active") != "active":
        s.log.login(user_id=user_id, success=False, reason="locked", ip=ip, user_agent=ua)
        raise HTTPException(403, "This account is suspended. Please contact your administrator.")
    if result != LoginResult.OK or user is None:
        reason = {"unknown_user": "unknown_user", "bad_password": "bad_password",
                  "locked": "locked"}.get(result, "bad_password")
        s.log.login(user_id=user_id, success=False, reason=reason, ip=ip, user_agent=ua)
        if result == LoginResult.LOCKED:
            raise HTTPException(423, "Too many wrong passwords. The account is locked for "
                                     f"{s.cfg.auth.get('lockout_minutes', 15)} minutes.")
        raise HTTPException(401, "Email or password is not right.")
    login_row = s.log.login(user_id=user.user_id, success=True, reason=None, ip=ip, user_agent=ua)
    return _signin(s, request, response, user, login_row)


@router.post("/logout")
def logout(response: Response, ctx: Ctx = Depends(current_user), s: Services = Depends(svc)):
    s.log.event(ctx.user, ctx.session_id, "logout")
    s.log.touch_visit(ctx.session_id)
    s.auth.revoke(ctx.token)
    response.delete_cookie(SESSION_COOKIE, path="/")
    response.delete_cookie(CSRF_COOKIE, path="/")
    return {"ok": True}


@router.get("/me")
def me(ctx: Ctx = Depends(current_user), s: Services = Depends(svc)):
    snap = s.snap
    new = sum(1 for r in snap.visible if snap.appeared(r) > ctx.since)
    unread = s.activity.repo(A.Notification).count(
        {"user_id": ctx.user.user_id, "read_at": None})
    run = snap.last_run
    return {
        "csrf_token": ctx.info.csrf,
        "user": user_profile(s, ctx.user),
        "first_visit": ctx.first_visit,
        "new_since": ctx.since,
        "new_since_last_visit": new,
        "unread_notifications": unread,
        "library": {
            "items": len(snap.visible),
            "updated_at": snap.library_updated_at,
            "last_run_at": run.finished_at if run else None,
            "last_run_new_items": run.items_new if run else None,
        },
    }


@router.post("/password")
def change_password(body: PasswordChange, request: Request, response: Response,
                    ctx: Ctx = Depends(current_user), s: Services = Depends(svc)):
    result, _ = s.auth.check_login(ctx.user.email or "", body.current_password)
    if result != LoginResult.OK:
        raise HTTPException(403, "Current password is not right.")
    _check_password(s, body.new_password)
    s.auth.set_password(ctx.user.user_id, ctx.user.email or "", body.new_password)
    s.auth.revoke_all(ctx.user.user_id)          # sign out everywhere else
    token, info = s.auth.create_token(ctx.user.user_id)
    s.auth.touch(token, visit_id=ctx.session_id, visit_started_at=ctx.info.visit_started_at,
                 prev_visit_at=ctx.info.prev_visit_at, new_visit=True)
    _set_cookies(s, response, token, info.csrf)
    return {"ok": True, "csrf_token": info.csrf}
