"""Minimal iCalendar (.ics) files for deadlines and events (RFC 5545)."""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone


def _esc(text: str | None) -> str:
    return (text or "").replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\n", "\\n")


def _fold(line: str) -> str:
    out, line_b = [], line.encode()
    while len(line_b) > 73:
        cut = 73
        while (line_b[cut] & 0xC0) == 0x80:  # don't split a UTF-8 character
            cut -= 1
        out.append(line_b[:cut].decode())
        line_b = b" " + line_b[cut:]
    out.append(line_b.decode())
    return "\r\n".join(out)


def _utc(dt: datetime) -> str:
    dt = dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def calendar(name: str, events: list[dict]) -> str:
    """events: dicts with uid, summary, description, url, and either `day` (all-day date)
    or `start` / `end` datetimes."""
    stamp = _utc(datetime.now(timezone.utc))
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//LeaderLink Hub//EN", "CALSCALE:GREGORIAN",
             f"X-WR-CALNAME:{_esc(name)}"]
    for e in events:
        lines += ["BEGIN:VEVENT", f"UID:{e['uid']}", f"DTSTAMP:{stamp}"]
        if e.get("day"):
            d: date = e["day"]
            lines += [f"DTSTART;VALUE=DATE:{d:%Y%m%d}", f"DTEND;VALUE=DATE:{d + timedelta(days=1):%Y%m%d}"]
        else:
            lines.append(f"DTSTART:{_utc(e['start'])}")
            if e.get("end"):
                lines.append(f"DTEND:{_utc(e['end'])}")
        lines.append(f"SUMMARY:{_esc(e.get('summary'))}")
        if e.get("description"):
            lines.append(f"DESCRIPTION:{_esc(e['description'])}")
        if e.get("location"):
            lines.append(f"LOCATION:{_esc(e['location'])}")
        if e.get("url"):
            lines.append(f"URL:{e['url']}")
        lines.append("END:VEVENT")
    lines.append("END:VCALENDAR")
    return "\r\n".join(_fold(x) for x in lines) + "\r\n"
