"""End-to-end: each persona's first visit in a real browser (build step 14).

Run with:  .\\.venv\\Scripts\\python.exe -m pytest -m e2e
Needs the built web app (cd ui; npm run build), Microsoft Edge (or Chrome), and
ui/node_modules/axe-core. A temporary project and a real server are used; no real data.

For every persona: join through the form, land on the briefing, visit every main page,
search, open an item, save it, make a brief. On every page:
* an axe-core accessibility scan (WCAG 2.2 A/AA): serious or critical problems fail the test;
* no JavaScript errors.
At phone width (375 px) the main pages must not scroll sideways.
"""

from __future__ import annotations

import re
import secrets
import socket
import threading
import time
from pathlib import Path

import pytest

pytestmark = pytest.mark.e2e
ROOT = Path(__file__).resolve().parents[2]
AXE = ROOT / "ui" / "node_modules" / "axe-core" / "axe.min.js"
DIST = ROOT / "ui" / "dist" / "index.html"

PERSONAS = [
    # (label, role name in the form, facility type, state, a search that should find something)
    ("CEO, community hospital", "CEO", "Acute care hospital", "TX", "ransomware"),
    ("CFO, health system", "CFO", "Health system", "IL", "inpatient"),
    ("CNO / CMO", "CNO", "Acute care hospital", "OH", "hospital"),
    ("CIO / CISO", "CIO / CISO", "Critical access hospital", "MN", "ransomware"),
    ("Compliance officer", "Compliance", "Acute care hospital", "FL", "Medicare"),
    ("Administrator / manager", "Manager", "Ambulatory surgery center", "AZ", "hospital"),
]
PAGES = [("/briefing", "Your briefing"), ("/library", "Resource Library"), ("/policy", "Policy Watch"),
         ("/calendar", "Deadline Calendar"), ("/events", "Events"), ("/reports", "Reports & Benchmarks"),
         ("/ask", "Ask the research assistant"), ("/saved", "Saved"), ("/notifications", "Notifications"),
         ("/account", "Account & preferences")]


_APP: dict = {}   # the running app, so a test can make someone an administrator


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture(scope="module")
def server(tmp_path_factory):
    if not DIST.exists() or not AXE.exists():
        pytest.skip("build the web app (npm run build) and install axe-core first")
    pw = pytest.importorskip("playwright.sync_api")
    import shutil

    import uvicorn

    from app.config import AppConfig
    from app.main import create_app
    from scripts import build_workbooks
    from test_api import seed_content

    root = tmp_path_factory.mktemp("e2e")
    from test_api import copy_config
    copy_config(root / "config")
    (root / "data").mkdir()
    build_workbooks.main(["--out-dir", str(root / "data"), "--docs", str(root / "dd.md")])
    seed_content(root / "data" / "content.xlsx")
    cfg = AppConfig.load(root=root, content_reload_seconds=0, ip_hash_salt="e2e")
    cfg.features = {**cfg.features, "llm_research": True}
    port = _free_port()
    app = create_app(cfg)
    srv = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning"))
    _APP["app"] = app
    t = threading.Thread(target=srv.run, daemon=True)
    t.start()
    while not srv.started:
        time.sleep(0.1)
    with pw.sync_playwright() as p:
        browser = None
        for channel in ("msedge", "chrome"):
            try:
                browser = p.chromium.launch(channel=channel, headless=True)
                break
            except Exception:
                continue
        if browser is None:
            pytest.skip("no Edge or Chrome found")
        yield f"http://127.0.0.1:{port}", browser
        browser.close()
    srv.should_exit = True
    t.join(timeout=10)


def serve_axe(ctx) -> None:
    """axe is served from the app's own address, so the real Content-Security-Policy stays on."""
    body = AXE.read_bytes()
    ctx.route("**/__test/axe.js", lambda route: route.fulfill(body=body, content_type="application/javascript"))


def axe_problems(page) -> list[str]:
    page.add_script_tag(url="/__test/axe.js")
    res = page.evaluate("""async () => {
        const r = await axe.run(document, {runOnly: {type: 'tag', values: ['wcag2a','wcag2aa','wcag21a','wcag21aa','wcag22aa']}});
        return r.violations.map(v => ({id: v.id, impact: v.impact, help: v.help,
                                       nodes: v.nodes.slice(0, 3).map(n => n.target.join(' '))}));
    }""")
    return [f"{v['impact']}: {v['id']} ({v['help']}) at {v['nodes']}" for v in res if v["impact"] in ("serious", "critical")]


def check(page, where: str, problems: list[str], errors: list[str]) -> None:
    page.wait_for_load_state("networkidle")
    for p in axe_problems(page):
        problems.append(f"{where}: {p}")
    for e in errors:
        problems.append(f"{where}: JavaScript error: {e}")
    errors.clear()


@pytest.mark.parametrize("persona,role,facility,state,query", PERSONAS, ids=[p[0] for p in PERSONAS])
def test_first_visit(server, persona, role, facility, state, query):
    base, browser = server
    ctx = browser.new_context(viewport={"width": 1280, "height": 900})
    serve_axe(ctx)
    page = ctx.new_page()
    errors: list[str] = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.on("console", lambda m: errors.append(m.text) if "Content Security Policy" in m.text else None)
    problems: list[str] = []
    expect = __import__("playwright.sync_api", fromlist=["expect"]).expect

    # landing and join
    page.goto(base + "/")
    expect(page.get_by_role("heading", level=1)).to_be_visible()
    check(page, "landing", problems, errors)
    page.get_by_role("link", name="Join as a member").click()
    expect(page.get_by_role("heading", name=re.compile("Join"))).to_be_visible()
    page.get_by_label("First name").fill("Test")
    page.get_by_label("Last name").fill(persona.split(",")[0].replace("/", "").replace(" ", ""))
    page.get_by_label("Your role").select_option(label=role)
    page.get_by_label("Organization").fill(f"E2E {persona}")
    page.get_by_label("Facility type").select_option(label=facility)
    page.get_by_label("State").select_option(label=state)
    page.get_by_label("Work email").fill(f"e2e.{secrets.token_hex(4)}@example.test")
    page.get_by_label("Password").fill("e2e-" + secrets.token_urlsafe(10))
    page.get_by_role("checkbox", name=re.compile("Use what I read")).check()
    check(page, "join form", problems, errors)
    page.get_by_role("button", name="Create my account").click()

    # the briefing, personal from the first visit
    page.wait_for_url("**/briefing")
    expect(page.get_by_role("heading", name=re.compile("Your briefing"))).to_be_visible()
    expect(page.get_by_text("First visit")).to_be_visible()
    expect(page.get_by_role("heading", name="What matters this week")).to_be_visible()

    # every main page loads, has its heading and passes the scan
    for path, heading in PAGES:
        page.goto(base + path)
        expect(page.get_by_role("heading", name=heading, level=1).first).to_be_visible()
        check(page, path, problems, errors)

    # search from the top bar, open a result, save it, make a brief
    box = page.get_by_role("searchbox", name="Search everything")
    box.fill(query)
    box.press("Enter")
    page.wait_for_url("**/search?q=*")
    first = page.locator("article h3 a").first
    expect(first).to_be_visible()
    title = first.inner_text()
    check(page, "search results", problems, errors)
    first.click()
    page.wait_for_url("**/item/*")
    check(page, "item page", problems, errors)
    page.get_by_role("button", name="Save").click()
    expect(page.get_by_role("button", name="Saved ✓")).to_be_visible()
    page.goto(base + "/saved")
    expect(page.get_by_text(title).first).to_be_visible()
    page.get_by_role("link", name="Make a one-page brief").click()
    page.wait_for_url("**/brief*")
    expect(page.get_by_role("heading", name=title).first).to_be_visible()
    check(page, "brief", problems, errors)

    # dark theme passes too
    page.emulate_media(color_scheme="dark")
    page.goto(base + "/briefing")
    check(page, "briefing (dark)", problems, errors)

    # phone width: nothing scrolls sideways
    phone = browser.new_context(viewport={"width": 375, "height": 812}, storage_state=ctx.storage_state(),
                                is_mobile=True, has_touch=True)
    m = phone.new_page()
    for path in ("/briefing", "/library", "/policy", "/calendar", "/reports", "/account", "/ask"):
        m.goto(base + path)
        m.wait_for_load_state("networkidle")
        wide = m.evaluate("document.documentElement.scrollWidth > window.innerWidth + 1")
        if wide:
            problems.append(f"phone {path}: page scrolls sideways")
    phone.close()
    ctx.close()
    assert not problems, "\n".join(problems)


ADMIN_PAGES = [("/admin", "Overview"), ("/admin/review", "Review queue"), ("/admin/library", "Edit items"),
               ("/admin/item/RES-000001", "Edit item"), ("/admin/sources", "Sources"), ("/admin/candidates", "New sites"),
               ("/admin/people", "Members"), ("/admin/requests", "Analysis requests"), ("/admin/analytics", "Analytics"),
               ("/admin/runs", "Daily runs"), ("/admin/emails", "Emails")]


def test_admin_console(server):
    """An administrator's pages pass the same accessibility scan."""
    from app.schema import activity as A

    base, browser = server
    ctx = browser.new_context(viewport={"width": 1280, "height": 900})
    serve_axe(ctx)
    page = ctx.new_page()
    errors: list[str] = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.on("console", lambda m: errors.append(m.text) if "Content Security Policy" in m.text else None)
    problems: list[str] = []
    expect = __import__("playwright.sync_api", fromlist=["expect"]).expect
    email =f"admin.{secrets.token_hex(4)}@example.test"
    page.goto(base + "/join")
    page.get_by_label("First name").fill("Ada")
    page.get_by_label("Last name").fill("Admin")
    page.get_by_label("Work email").fill(email)
    page.get_by_label("Password").fill("e2e-" + secrets.token_urlsafe(10))
    page.get_by_role("button", name="Create my account").click()
    page.wait_for_url("**/briefing")
    svc = _APP["app"].state.svc
    uid = svc.activity.repo(A.User).first({"email": email}).user_id
    svc.activity.repo(A.User).update(uid, is_admin=True)
    for path, heading in ADMIN_PAGES:
        page.goto(base + path)
        expect(page.get_by_role("heading", name=heading, level=1).first).to_be_visible()
        check(page, path, problems, errors)
    ctx.close()
    assert not problems, "\n".join(problems)
