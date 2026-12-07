"""Digest and alert emails (PLAN 7.7).

* **Digest**: each member's own briefing by email, on the schedule they chose
  (`Users.email_digest`): "daily" on weekdays, "weekly" on Mondays (or when a week was
  missed), "off" never. Built by the same ranking engine as the Briefing page, from items
  that appeared since their last digest, plus deadlines, events and weekly saved searches.
* **Alerts**: members whose `alert_channels` include email get one email per daily run
  listing their new alerts (High-impact items, changes to saved items, saved searches set to
  "instant" or "daily", research answers, delivered analyses).
* Iteration 1 writes each email as an .eml file (HTML plus plain text) to
  outbox/emails/YYYY-MM-DD/ for review; real sending (Amazon SES) arrives in Phase 6.
  `data/email_state.json` remembers what was sent, so nothing goes out twice.
"""

from __future__ import annotations

import html
import json
import logging
import os
import re
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from email.message import EmailMessage
from email.utils import formataddr, make_msgid
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from app.repositories.base import Store
from app.schema import activity as A

from .library import Snapshot, aware, split_ids
from .ranking import Ranker

log = logging.getLogger(__name__)
ALERT_TYPES = {"policy_alert", "item_changed", "saved_search", "research_done", "reply", "deadline"}
LABEL = {"policy_alert": "High impact", "item_changed": "Updated", "saved_search": "Saved search",
         "research_done": "Research answer", "reply": "Analysis delivered", "deadline": "Deadline"}


@dataclass
class EmailConfig:
    app_url: str = "http://127.0.0.1:8000"
    from_name: str = "LeaderLink Hub"
    from_address: str = "help@example.com"
    digest_items: int = 5
    alert_lookback_hours: int = 24
    brand: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_settings(cls, settings: dict, brand: dict) -> "EmailConfig":
        e = settings.get("email", {})
        return cls(app_url=e.get("app_url", cls.app_url).rstrip("/"),
                   from_name=e.get("from_name", brand.get("product_name", cls.from_name)),
                   from_address=brand.get("support_email", cls.from_address),
                   digest_items=e.get("digest_items", 5), alert_lookback_hours=e.get("alert_lookback_hours", 24),
                   brand=brand)


@dataclass
class EmailSummary:
    digests: int = 0
    alerts: int = 0
    files: list[Path] = field(default_factory=list)


# ---- rendering -------------------------------------------------------------------------------
def _e(s: Any) -> str:
    return html.escape(str(s or ""))


class Renderer:
    """Simple, robust email HTML: one column, inline styles, works in Outlook and on phones."""

    def __init__(self, cfg: EmailConfig):
        self.cfg = cfg
        c = cfg.brand.get("colors", {})
        self.accent = c.get("accent", "#8E2A8B")
        self.ink = c.get("text", "#1F2350")
        self.panel = c.get("panel", "#F4F2FA")
        self.name = cfg.brand.get("product_name", "LeaderLink Hub")

    def url(self, path: str) -> str:
        return f"{self.cfg.app_url}{path}"

    def page(self, title: str, intro: str, body: str, why: str) -> str:
        return f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>{_e(title)}</title></head>
<body style="margin:0;background:#ffffff;color:{self.ink};font-family:Segoe UI,Arial,sans-serif;font-size:16px;line-height:1.5">
<div style="max-width:640px;margin:0 auto;padding:24px 16px">
<p style="margin:0 0 4px;font-weight:700;color:{self.accent}">{_e(self.name)}</p>
<h1 style="margin:0 0 8px;font-size:24px;line-height:1.25">{_e(title)}</h1>
<p style="margin:0 0 20px;color:#4a4f73">{intro}</p>
{body}
<hr style="border:none;border-top:1px solid #e3e0ee;margin:28px 0 12px">
<p style="font-size:13px;color:#6b6f8c;margin:0">{why}
<a href="{self.url('/account#emails')}" style="color:{self.accent}">Change your email choices</a>.
Summaries may be written by AI; check the original before acting. Never reply with patient information.</p>
</div></body></html>"""

    def item(self, card: dict[str, Any], ref: str) -> str:
        impact = card.get("impact")
        color = {"High": "#8a1c12", "Medium": "#6b4a00", "Low": "#1d4b7a"}.get(impact, "#4a4f73")
        bg = {"High": "#F9D9D6", "Medium": "#FBEBC4", "Low": "#E3EEF9"}.get(impact, self.panel)
        badge = (f'<span style="background:{bg};color:{color};font-size:13px;font-weight:700;'
                 f'padding:2px 8px;border-radius:10px">{_e(impact)} impact</span> ') if impact else ""
        todo = (f'<p style="margin:8px 0 0;background:{self.panel};padding:8px 10px;border-radius:8px">'
                f'<b>What to do:</b> {_e(card["what_to_do"])}</p>') if card.get("what_to_do") else ""
        meta = " · ".join(x for x in [card.get("publisher"), card.get("deadline")] if x)
        return (f'<div style="margin:0 0 18px">{badge}'
                f'<p style="margin:6px 0 4px;font-size:17px;font-weight:700"><a href="{self.url(card["link"] + ("&" if "?" in card["link"] else "?") + "ref=" + ref)}" '
                f'style="color:{self.ink}">{_e(card["title"])}</a></p>'
                f'<p style="margin:0;color:#4a4f73">{_e(card.get("synopsis"))}</p>{todo}'
                f'<p style="margin:6px 0 0;font-size:13px;color:#6b6f8c">{_e(meta)}</p></div>')

    def section(self, title: str, inner: str) -> str:
        return f'<h2 style="font-size:18px;margin:24px 0 10px">{_e(title)}</h2>{inner}'

    def button(self, label: str, path: str) -> str:
        return (f'<p style="margin:24px 0"><a href="{self.url(path)}" style="background:{self.accent};color:#ffffff;'
                f'text-decoration:none;font-weight:700;padding:12px 18px;border-radius:8px;display:inline-block">{_e(label)}</a></p>')


def html_to_text(h: str) -> str:
    """Plain-text alternative for mail apps that don't show HTML."""
    t = re.sub(r"(?is)<(head|style|script).*?</\1>", "", h)
    t = re.sub(r'(?i)<a [^>]*href="([^"]+)"[^>]*>(.*?)</a>', r"\2 (\1)", t)
    t = re.sub(r"(?i)<br\s*/?>|</p>|</h[1-6]>|</div>|<hr[^>]*>", "\n", t)
    t = re.sub(r"<[^>]+>", "", t)
    t = html.unescape(t)
    return re.sub(r"\n\s*\n+", "\n\n", "\n".join(line.strip() for line in t.splitlines())).strip() + "\n"


# ---- the outbox -------------------------------------------------------------------------------
class Outbox:
    def __init__(self, root: Path, cfg: EmailConfig):
        self.dir = Path(root) / "outbox" / "emails"
        self.cfg = cfg

    def write(self, *, to: str, subject: str, html_body: str, kind: str, user_id: str, when: datetime) -> Path:
        msg = EmailMessage()
        msg["From"] = formataddr((self.cfg.from_name, self.cfg.from_address))
        msg["To"] = to
        msg["Subject"] = subject
        msg["Date"] = when.strftime("%a, %d %b %Y %H:%M:%S +0000")
        msg["Message-ID"] = make_msgid(domain="leaderlink-hub.local")
        msg["X-LLH-Kind"] = kind
        msg.set_content(html_to_text(html_body))
        msg.add_alternative(html_body, subtype="html")
        folder = self.dir / when.strftime("%Y-%m-%d")
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / f"{when:%H%M%S}_{kind}_{user_id[:8]}.eml"
        n = 1
        while path.exists():
            path = folder / f"{when:%H%M%S}_{kind}_{user_id[:8]}-{n}.eml"
            n += 1
        path.write_bytes(bytes(msg))
        return path


# ---- remembering what was sent ----------------------------------------------------------------------
class EmailState:
    def __init__(self, path: Path):
        self.path = Path(path)
        try:
            self.data = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            self.data = {}
        self.data.setdefault("digest", {})          # user_id -> ISO time of last digest
        self.data.setdefault("alerts_through", {})  # user_id -> created_at of newest alert emailed

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.data, indent=1), encoding="utf-8")
        os.replace(tmp, self.path)


# ---- the jobs -----------------------------------------------------------------------------------------
def _local(now: datetime, tz: str | None) -> datetime:
    try:
        return now.astimezone(ZoneInfo(tz or "America/Chicago"))
    except Exception:
        return now.astimezone(ZoneInfo("America/Chicago"))


def digest_due(user: A.User, now: datetime, last: datetime | None) -> bool:
    freq = (user.email_digest or "weekly").lower()
    if freq == "off" or not user.email:
        return False
    local = _local(now, user.timezone)
    if last and _local(last, user.timezone).date() == local.date():
        return False                                    # already sent today
    if freq == "daily":
        return local.weekday() < 5                     # weekdays
    if local.weekday() == 0:
        return True                                    # weekly: Mondays
    return last is not None and now - last > timedelta(days=8)   # a Monday was missed


class Emailer:
    def __init__(self, root: Path, snap: Snapshot, activity: Store, cfg: EmailConfig, ranking: dict | None = None,
                 now: datetime | None = None):
        self.root = Path(root)
        self.snap = snap
        self.activity = activity
        self.cfg = cfg
        self.ranking = ranking or {}
        self.now = now or datetime.now(timezone.utc).replace(microsecond=0)
        self.r = Renderer(cfg)
        self.outbox = Outbox(root, cfg)
        self.state = EmailState(self.root / "data" / "email_state.json")

    def _card(self, x) -> dict[str, Any]:
        r = x.resource if hasattr(x, "resource") else x
        src = self.snap.sources.get(r.source_id or "")
        dl = getattr(x, "next_deadline", None)
        return {"title": r.title, "synopsis": r.synopsis, "what_to_do": r.what_to_do, "impact": r.impact,
                "publisher": r.publisher or (src.name if src else None),
                "deadline": f"Deadline {dl:%b %d, %Y}" if dl else None, "link": f"/item/{r.resource_id}"}

    # ---- digest -------------------------------------------------------------------------------------
    def build_digest(self, user: A.User, since: datetime) -> tuple[str, str, int] | None:
        """(subject, html, item count) or None when there is nothing to say."""
        snap = self.snap
        rk = Ranker(snap, self.activity, user, now=self.now, config=self.ranking, since=since)
        fresh = [r for r in snap.visible if snap.appeared(r) > since and r.resource_id not in rk.read]
        ranked = [x for x in rk.rank(fresh) if x.resource.impact in ("High", "Medium")] or rk.rank(fresh)
        top = ranked[: self.cfg.digest_items]
        today = self.now.date()
        states = {user.state, *split_ids(user.followed_states)} - {None}
        deadlines = sorted((d for d in snap.deadlines if d.due_date
                            and today <= (d.due_date if isinstance(d.due_date, date) else d.due_date.date()) <= today + timedelta(days=14)
                            and (not d.jurisdiction or d.jurisdiction == "US-Federal" or d.jurisdiction in states)),
                           key=lambda d: d.due_date)[:5]
        events = sorted((e for e in snap.events if e.start_at and self.now <= aware(e.start_at) <= self.now + timedelta(days=30)),
                        key=lambda e: aware(e.start_at))[:3]
        weekly = [ss for ss in self.activity.repo(A.SavedSearch).list({"user_id": user.user_id})
                  if (ss.alert_frequency or "weekly") == "weekly"]
        ss_hits = []
        if weekly:
            notes = self.activity.repo(A.Notification).list({"user_id": user.user_id, "type": "saved_search"})
            ids = {ss.saved_search_id: ss for ss in weekly}
            for n in notes:
                if n.object_id in ids and n.created_at and aware(n.created_at) > since:
                    ss_hits.append(n.message)
        if not top and not deadlines and not ss_hits:
            return None

        new_count = len(fresh)
        weekly_mode = (user.email_digest or "weekly") == "weekly"
        title = f"Your {'week' if weekly_mode else 'day'} in healthcare: {self.now:%B %d}"
        body = ""
        if top:
            body += self.r.section("What matters", "".join(self.r.item(self._card(x), "email") for x in top))
        if deadlines:
            rows = "".join(
                f'<li style="margin:0 0 6px"><b>{d.due_date:%b %d}</b> · {_e((d.deadline_type or "deadline").capitalize())}: '
                f'{_e(snap.resources[d.resource_id].title if d.resource_id in snap.resources else d.description)}</li>'
                for d in deadlines)
            body += self.r.section("Deadlines in the next two weeks", f'<ul style="padding-left:20px;margin:0">{rows}</ul>')
        if events:
            rows = "".join(f'<li style="margin:0 0 6px"><b>{aware(e.start_at):%b %d}</b> · {_e(e.title)}'
                           f'{(" · " + _e(e.location)) if e.location else ""}</li>' for e in events)
            body += self.r.section("Coming up", f'<ul style="padding-left:20px;margin:0">{rows}</ul>')
        if ss_hits:
            rows = "".join(f'<li style="margin:0 0 6px">{_e(m)}</li>' for m in ss_hits[:8])
            body += self.r.section("Your saved searches", f'<ul style="padding-left:20px;margin:0">{rows}</ul>')
        body += self.r.button("Open your briefing", "/briefing")
        intro = (f"Good morning{', ' + _e(user.first_name) if user.first_name else ''}. "
                 f"{new_count} new item{'s' if new_count != 1 else ''} since your last email; here is what matters most for you.")
        why = (f"You get this {'every Monday' if weekly_mode else 'every weekday'} because you chose a "
               f"{'weekly' if weekly_mode else 'daily'} briefing email.")
        return title, self.r.page(title, intro, body, why), len(top)

    def digests(self, out: EmailSummary) -> None:
        for u in self.activity.repo(A.User).list():
            if (u.status or "active") != "active":
                continue
            last_s = self.state.data["digest"].get(u.user_id)
            last = datetime.fromisoformat(last_s) if last_s else None
            if not digest_due(u, self.now, last):
                continue
            window = timedelta(days=1 if (u.email_digest or "weekly") == "daily" else 7)
            since = max(filter(None, [last, self.now - window]))
            built = self.build_digest(u, since)
            if built is None:
                continue
            subject, body, _ = built
            out.files.append(self.outbox.write(to=u.email, subject=subject, html_body=body, kind="digest",
                                               user_id=u.user_id, when=self.now))
            self.state.data["digest"][u.user_id] = self.now.isoformat()
            out.digests += 1

    # ---- alerts -------------------------------------------------------------------------------------
    def alerts(self, out: EmailSummary) -> None:
        searches = {s.saved_search_id: s for s in self.activity.repo(A.SavedSearch).list()}
        by_user: dict[str, list[A.Notification]] = {}
        for n in self.activity.repo(A.Notification).list({"channel": ("in_app", None)}):
            if n.type in ALERT_TYPES and n.created_at:
                by_user.setdefault(n.user_id, []).append(n)
        floor = self.now - timedelta(hours=self.cfg.alert_lookback_hours)
        for u in self.activity.repo(A.User).list():
            if (u.status or "active") != "active" or not u.email or "email" not in (u.alert_channels or ""):
                continue
            through_s = self.state.data["alerts_through"].get(u.user_id)
            through = max(filter(None, [datetime.fromisoformat(through_s) if through_s else None, floor]))
            fresh = [n for n in by_user.get(u.user_id, []) if aware(n.created_at) > through]
            fresh = [n for n in fresh if n.type != "saved_search"
                     or (searches.get(n.object_id) and searches[n.object_id].alert_frequency in ("instant", "daily"))]
            if not fresh:
                continue
            fresh.sort(key=lambda n: aware(n.created_at))
            rows = []
            for n in fresh:
                link = (f"/item/{n.object_id}?ref=alert" if n.object_type == "resource"
                        else f"/ask?r={n.object_id}" if n.type == "research_done"
                        else "/reports#requests" if n.type == "reply" else "/notifications")
                rows.append(f'<li style="margin:0 0 10px"><span style="font-size:13px;font-weight:700;color:{self.r.accent}">'
                            f'{_e(LABEL.get(n.type or "", "Alert"))}</span><br><a href="{self.r.url(link)}" '
                            f'style="color:{self.r.ink}">{_e(n.message)}</a></li>')
            title = f"{len(fresh)} new alert{'s' if len(fresh) != 1 else ''} for you"
            body = f'<ul style="padding-left:20px;margin:0">{"".join(rows)}</ul>' + self.r.button("See all notifications", "/notifications")
            page = self.r.page(title, "Here is what changed in the topics and items you follow.", body,
                               "You get these because you asked for alerts by email.")
            out.files.append(self.outbox.write(to=u.email, subject=title, html_body=page, kind="alerts",
                                               user_id=u.user_id, when=self.now))
            self.state.data["alerts_through"][u.user_id] = max(aware(n.created_at) for n in fresh).isoformat()
            out.alerts += 1

    def run(self) -> EmailSummary:
        out = EmailSummary()
        self.alerts(out)
        self.digests(out)
        self.state.save()
        if out.files:
            log.info("Emails written to the outbox: %d digests, %d alert emails", out.digests, out.alerts)
        return out
