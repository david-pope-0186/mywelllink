"""Save check results to the Sources sheet and write the coverage report."""

from __future__ import annotations

from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlsplit

from app.repositories.base import Repository
from app.schema.content import Source, Topic

from .source_check import CheckResult

GOV_LICENCE = ("US federal government work: generally public domain; full text may be "
               "stored (check each page for third-party material).")
OTHER_LICENCE = "Copyrighted: store title, link and our own synopsis only."
AUTHORITATIVE = 4  # authority_score at or above this counts as authoritative


def licence_for(url: str, publisher_type: str) -> str:
    host = urlsplit(url).netloc.lower()
    return GOV_LICENCE if publisher_type == "gov" and host.endswith(".gov") else OTHER_LICENCE


def save_results(results: list[CheckResult], repo: Repository[Source]) -> tuple[int, int]:
    """Create or update one Sources row per result (matched by name). Returns (new, updated).
    Counters kept by the daily run (items_total, failures, last_success_at) are not touched."""
    created = updated = 0
    for r in results:
        s = r.seed
        fields = dict(
            name=s.name,
            homepage_url=s.homepage_url,
            feed_url=r.feed_url or (s.feed_urls[0] if s.feed_urls else None),
            api_endpoint=s.api_endpoint,  # stored with {KEY} placeholders, never real keys
            api_date_path=s.api_date_path,
            collection_method=r.method if r.method in ("rss", "api", "sitemap", "page", "newsletter") else "manual",
            frequency=s.frequency,
            publisher_type=s.publisher_type,
            authority_score=s.authority_score,
            access=s.access,
            licence=licence_for(s.homepage_url, s.publisher_type),
            robots_ok=r.robots_ok,
            topics_hint=s.topics_hint,
            active=r.status in ("ok", "page_only"),  # page-only sites use the page collector
            check_status=r.status,
            check_detail=r.detail[:500],
            items_per_week=r.items_per_week,
            last_checked_at=r.checked_at,
            last_item_at=r.last_item_at,
            notes=s.notes or None,
        )
        existing = repo.first({"name": s.name})
        if existing:
            repo.update(existing.source_id, **fields)
            updated += 1
        else:
            repo.add(fields)
            created += 1
    return created, updated


def retire_missing(seed_names: set[str], repo: Repository[Source]) -> list[str]:
    """Sources removed from the seed file are switched off, never deleted, because
    collected resources keep pointing at their source_id."""
    retired = []
    for s in repo.list({"name": lambda n: n not in seed_names}):
        if s.active or s.check_status != "manual" or not (s.check_detail or "").startswith("Removed"):
            repo.update(s.source_id, active=False, check_status="manual",
                        check_detail="Removed from config/sources_seed.csv; kept for provenance.")
            retired.append(s.name)
    return retired


def coverage_report(sources: list[Source], topics: list[Topic], *, now: datetime | None = None,
                    target_total: int = 120, target_per_topic: int = 5) -> str:
    now = now or datetime.now(timezone.utc)
    level1 = sorted((t for t in topics if t.level == 1), key=lambda t: t.topic_id)
    ok = [s for s in sources if s.check_status == "ok"]
    collectable = [s for s in sources if s.check_status in ("ok", "page_only")]
    status = Counter(s.check_status or "unchecked" for s in sources)
    method = Counter(s.collection_method or "-" for s in ok)
    ptype = Counter(s.publisher_type or "-" for s in sources)

    def topics_of(s: Source) -> set[str]:
        return {t.strip() for t in (s.topics_hint or "").split(";") if t.strip()}

    lines = [
        "# Source coverage report",
        "",
        f"Generated {now:%Y-%m-%d %H:%M} UTC by `scripts/discover_sources.py`.",
        "",
        "## Summary",
        "",
        f"- **{len(sources)}** sources in the registry",
        f"- **{len(ok)}** collectable automatically today (feed, API or sitemap)",
        f"- **{len(collectable)}** collectable once page collectors exist (adds "
        f"{len(collectable) - len(ok)} page-only sources)",
        f"- Target: {target_total} active sources -> "
        + ("**met**" if len(ok) >= target_total else
           f"**not yet** ({len(ok)} automatic; {len(collectable)} including page-only)"),
        "",
        "| Check result | Sources |", "|---|---|",
        *[f"| {k} | {v} |" for k, v in status.most_common()],
        "",
        "| Method (working sources) | Sources |", "|---|---|",
        *[f"| {k} | {v} |" for k, v in method.most_common()],
        "",
        "| Publisher type | Sources |", "|---|---|",
        *[f"| {k} | {v} |" for k, v in ptype.most_common()],
        "",
        "## Coverage by topic",
        "",
        f"Target: at least {target_per_topic} working sources per topic, including at least one "
        f"authoritative source (authority score {AUTHORITATIVE}+).",
        "",
        "| Topic | Working | Incl. page-only | Authoritative working | Meets target |",
        "|---|---|---|---|---|",
    ]
    gaps = []
    for t in level1:
        w = [s for s in ok if t.topic_id in topics_of(s)]
        c = [s for s in collectable if t.topic_id in topics_of(s)]
        a = [s for s in w if (s.authority_score or 0) >= AUTHORITATIVE]
        meets = len(w) >= target_per_topic and len(a) >= 1
        if not meets:
            gaps.append(t.name)
        lines.append(f"| {t.topic_id} {t.name} | {len(w)} | {len(c)} | {len(a)} | {'yes' if meets else 'NO'} |")
    lines += ["", "**Gaps:** " + (", ".join(gaps) if gaps else "none"), ""]

    def section(title: str, rows: list[Source], what: str) -> None:
        lines.extend([f"## {title} ({len(rows)})", "", what, ""])
        if rows:
            lines.extend(["| Source | Detail |", "|---|---|"])
            for s in sorted(rows, key=lambda s: s.name):
                lines.append(f"| [{s.name}]({s.homepage_url}) | {(s.check_detail or '').replace('|', '/')} |")
        lines.append("")

    section("Blocked by the site", [s for s in sources if s.check_status == "blocked"],
            "These sites refuse automated requests. We do not try to get around that: collect "
            "by hand, use their newsletter, or ask the publisher for feed access.")
    section("Needs a page collector", [s for s in sources if s.check_status == "page_only"],
            "Reachable, with no feed, API or usable sitemap. Build step 4 adds page collectors.")
    section("Fix the URL", [s for s in sources if s.check_status in ("not_found", "error", "robots_disallow")],
            "Wrong address, server error or robots.txt refusal. Correct `config/sources_seed.csv` and re-run.")
    stale_cut = now - timedelta(days=30)
    section("Stale (no new item in 30 days)",
            [s for s in ok if s.last_item_at and s.last_item_at < stale_cut and s.frequency in ("hourly", "daily", "weekly")],
            "Working, but quieter than expected. Check whether a better feed exists.")
    section("Manual and newsletters", [s for s in sources if s.check_status == "manual"],
            "Paywalled sites, newsletters and sources removed from the seed file; editors link "
            "and summarize these by hand.")

    by_feed: dict[str, list[Source]] = {}
    for s in ok:
        if s.feed_url and s.collection_method in ("rss", "sitemap"):
            by_feed.setdefault(s.feed_url, []).append(s)
    shared = [grp for grp in by_feed.values() if len(grp) > 1]
    lines += [f"## Sources sharing one feed ({len(shared)})", "",
              "These were matched to the same feed (often a section page that advertises the whole "
              "site's feed). The daily run collects it once; find a section feed or merge the rows.", ""]
    for grp in shared:
        lines.append(f"- {grp[0].feed_url}: " + ", ".join(s.name for s in grp))
    lines.append("")

    lines += ["## Working sources", "",
              "Items/week comes from feed or API dates. For sitemaps (marked ~) it counts pages "
              "*updated* in the last 30 days, which overstates new articles.", "",
              "| Source | Method | Items/week | Newest item | Authority |", "|---|---|---|---|---|"]
    for s in sorted(ok, key=lambda s: (-(s.items_per_week or 0), s.name)):
        newest = f"{s.last_item_at:%Y-%m-%d}" if s.last_item_at else "-"
        rate = "-" if s.items_per_week is None else (
            f"~{s.items_per_week}" if s.collection_method == "sitemap" else f"{s.items_per_week}")
        lines.append(f"| [{s.name}]({s.homepage_url}) | {s.collection_method} | {rate} | "
                     f"{newest} | {s.authority_score} |")
    return "\n".join(lines) + "\n"


def write_report(text: str, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
