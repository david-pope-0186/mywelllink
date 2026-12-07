"""LeaderLink Hub web API (build step 6).

Run it:
    .\\.venv\\Scripts\\python.exe -m scripts.serve          # http://127.0.0.1:8000/docs

On start-up it opens
* data/activity.xlsx for writing (users, sign-ins, visits, clicks, searches...), holding
  that workbook's lock while it runs;
* data/content.xlsx read-only, reloading it automatically when the daily run publishes,
  so the app and the daily run never block each other;
* data/auth.sqlite for password hashes and sign-in tokens (never in Excel).
"""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from app.config import ROOT as CODE_ROOT
from app.config import AppConfig
from app.repositories.base import NotFound, ReadOnlyStore, StorageError
from app.schema import ACTIVITY_MODELS
from app.services.activity import ActivityLog
from app.services.auth_store import AuthStore
from app.services.library import Library
from app.services.notifier import process_pending
from app.storage.excel_store import ExcelStore

from .api import admin, auth, benchmarks, briefing, library, me, research
from .api.deps import RateLimiter, Services

log = logging.getLogger(__name__)
CSP = ("default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
       "font-src 'self'; connect-src 'self'; frame-src 'self'; frame-ancestors 'self'; base-uri 'self'; "
       "form-action 'self'; object-src 'none'")


def open_services(cfg: AppConfig) -> Services:
    a = cfg.auth
    activity = ExcelStore(cfg.path("activity_workbook"), ACTIVITY_MODELS, autoflush_seconds=2.0)
    try:
        lib = Library(cfg.path("content_workbook"), reload_seconds=cfg.content_reload_seconds)
        auth_store = AuthStore(cfg.auth_db_path, max_failed=a.get("max_failed_logins", 5),
                               lockout_minutes=a.get("lockout_minutes", 15),
                               session_days=a.get("session_days", 30), idle_days=a.get("idle_days", 7))
    except Exception:
        activity.close()
        raise
    svc = Services(
        cfg=cfg, activity=activity, library=lib, auth=auth_store,
        log=ActivityLog(activity, cfg.ip_hash_salt,
                        require_consent=cfg.settings.get("privacy", {}).get("require_tracking_consent", True)),
        limiter=RateLimiter(limit=a.get("attempts_per_ip", 20), window=600),
    )
    # alerts queued by the daily run: deliver now, and after every library reload
    queue = cfg.root / cfg.settings["storage"].get("notify_queue", "data/notify_queue")

    def deliver(snap) -> None:
        try:
            process_pending(queue, snap, activity)
        except Exception:   # never let alerts break the app
            log.exception("Delivering queued notifications failed")
        if cfg.features.get("email_digest", True):
            try:
                from app.services.emails import EmailConfig, Emailer

                Emailer(cfg.root, snap, activity, EmailConfig.from_settings(cfg.settings, cfg.brand),
                        ranking=cfg.ranking).run()
            except Exception:
                log.exception("Writing digest and alert emails failed")

    lib.on_reload = deliver
    deliver(lib.snap)

    from app.services.content_editor import ContentEditor

    svc.editor = ContentEditor(cfg.path("content_workbook"), lib)

    if cfg.features.get("llm_research", True):
        from app.services.research import ResearchConfig, ResearchService

        llm = cfg.settings.get("llm", {})
        svc.research = ResearchService(
            cfg.root, activity, lib,
            ResearchConfig(model=llm.get("model_research", "claude-opus-5-5"),
                           daily_limit=llm.get("research_daily_limit_per_user", 10),
                           monthly_cap_usd=llm.get("research_monthly_cap_usd", 50.0),
                           searches_per_question=llm.get("research_searches_per_question", 5),
                           prices=llm.get("prices_per_million")),
            settings=cfg.settings, brand=cfg.brand, client_factory=cfg.research_client_factory,
            page_fetcher=cfg.research_page_fetcher, lock=svc.editor.lock)
    return svc


def close_services(s: Services) -> None:
    if s.research is not None:
        s.research.close()
    s.library.close()
    s.auth.close()
    s.activity.close()   # saves anything still pending, then releases the lock


def create_app(cfg: AppConfig | None = None) -> FastAPI:
    import os
    from pathlib import Path

    if cfg is None:
        # LLH_ROOT points the app at another folder's config/ and data/ (e.g. a test copy)
        alt = os.environ.get("LLH_ROOT")
        cfg = AppConfig.load(Path(alt)) if alt else AppConfig.load()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        app.state.svc = open_services(cfg)
        log.info("Library: %d items; activity workbook open for writing", len(app.state.svc.snap.visible))
        try:
            yield
        finally:
            close_services(app.state.svc)

    app = FastAPI(title=f"{cfg.brand.get('product_name', 'LeaderLink Hub')} API", version="0.6.0",
                  lifespan=lifespan,
                  description="Members-only intelligence hub for healthcare leaders. "
                              "Sign in with POST /api/auth/login; send the X-CSRF-Token header "
                              "on every POST/PUT/DELETE.")

    @app.middleware("http")
    async def headers(request: Request, call_next):
        response = await call_next(request)
        if request.url.path.startswith("/api"):
            response.headers.setdefault("Cache-Control", "no-store")
        # The web app loads only its own scripts and styles; nothing from other sites.
        response.headers.setdefault("Content-Security-Policy", CSP)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("Referrer-Policy", "same-origin")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=(), payment=()")
        if cfg.secure_cookies:   # served over HTTPS
            response.headers.setdefault("Strict-Transport-Security", "max-age=31536000")
        return response

    @app.exception_handler(NotFound)
    async def not_found(request: Request, exc: NotFound):
        return JSONResponse({"detail": "Not found."}, status_code=404)

    @app.exception_handler(ReadOnlyStore)
    async def read_only(request: Request, exc: ReadOnlyStore):
        return JSONResponse({"detail": "This data can't be changed from the app."}, status_code=409)

    @app.exception_handler(StorageError)
    async def storage(request: Request, exc: StorageError):
        log.warning("Storage problem on %s: %s", request.url.path, exc)
        return JSONResponse({"detail": "The database is busy; please try again in a moment."},
                            status_code=503)

    app.include_router(auth.router)
    app.include_router(library.router)
    app.include_router(briefing.router)
    app.include_router(me.router)
    app.include_router(research.router)
    app.include_router(admin.router)
    app.include_router(benchmarks.router)
    mount_ui(app, CODE_ROOT / "ui" / "dist")
    return app


def mount_ui(app: FastAPI, dist) -> None:
    """Serve the built web app (ui/dist, from `npm run build`) at the same address as the API,
    so a single command runs the whole site. Any non-API path returns index.html and the
    browser-side router shows the right page."""
    from fastapi.responses import FileResponse
    from fastapi.staticfiles import StaticFiles

    index = dist / "index.html"
    if not index.exists():
        log.info("ui/dist not found; API only (run `npm run build` in ui/ to serve the web app)")
        return
    if (dist / "assets").exists():
        app.mount("/assets", StaticFiles(directory=dist / "assets"), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    async def spa(path: str):
        if path.startswith("api/"):
            return JSONResponse({"detail": "Not found."}, status_code=404)
        f = (dist / path).resolve()
        if path and f.is_file() and dist.resolve() in f.parents:
            return FileResponse(f)
        return FileResponse(index, headers={"Cache-Control": "no-cache"})
