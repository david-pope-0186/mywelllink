"""One-page brief for a board or leadership team (PLAN 1, promise 5).

A reading list (Collection) or a few chosen items become a short, board-ready document:
for each item its impact, plain-language summary, key dates, what to do, and the source.
Word (.docx) for editing; the web app also shows the same brief as a print-ready page
("Save as PDF" in the browser's print dialog).
"""

from __future__ import annotations

import io
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any

from app.schema import content as C

from .library import Snapshot, aware

MAX_ITEMS = 12
ONE_PAGE_ITEMS = 6
IMPACT_ORDER = {"High": 0, "Medium": 1, "Low": 2}


@dataclass
class BriefItem:
    id: str
    title: str
    impact: str | None
    impact_reason: str | None
    synopsis: str | None
    key_points: list[str]
    what_to_do: str | None
    dates: list[tuple[str, date]]
    publisher: str | None
    published: date | None
    url: str | None


def _d(v: date | datetime | None) -> date | None:
    if v is None:
        return None
    return v.date() if isinstance(v, datetime) else v


def brief_items(snap: Snapshot, ids: list[str]) -> list[BriefItem]:
    out = []
    for rid in ids:
        r: C.Resource | None = snap.resources.get(rid)
        if r is None or r.is_active is False:
            continue
        p = snap.policy_by_res.get(rid)
        dates: list[tuple[str, date]] = []
        if p:
            for label, v in (("Comments due", p.comment_deadline), ("Takes effect", p.effective_date),
                             ("Comply by", p.compliance_date)):
                if v:
                    dates.append((label, _d(v)))
        for dl in snap.deadlines:
            if dl.resource_id == rid and dl.due_date and _d(dl.due_date) not in {d for _, d in dates}:
                dates.append(((dl.deadline_type or "Deadline").capitalize(), _d(dl.due_date)))
        src = snap.sources.get(r.source_id or "")
        out.append(BriefItem(
            id=rid, title=r.title, impact=r.impact, impact_reason=r.impact_reason, synopsis=r.synopsis,
            key_points=[x.strip("-• ").strip() for x in (r.key_points or "").splitlines() if x.strip()][:3],
            what_to_do=r.what_to_do, dates=sorted(dates, key=lambda x: x[1]),
            publisher=r.publisher or (src.name if src else None), published=_d(aware(r.published_at)), url=r.url))
    # High impact first, then the nearest deadline
    out.sort(key=lambda b: (IMPACT_ORDER.get(b.impact or "", 3), b.dates[0][1] if b.dates else date.max))
    return out


def as_json(items: list[BriefItem]) -> list[dict[str, Any]]:
    return [{**b.__dict__, "dates": [{"label": label, "date": d} for label, d in b.dates]} for b in items]


# ---- Word ----------------------------------------------------------------------------------------
def to_docx(items: list[BriefItem], *, title: str, prepared_for: str | None, brand: dict[str, Any],
            today: date) -> bytes:
    from docx import Document
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    from docx.shared import Pt, RGBColor, Inches

    accent = RGBColor.from_string((brand.get("colors", {}).get("accent", "#8E2A8B")).lstrip("#").upper())
    ink = RGBColor.from_string((brand.get("colors", {}).get("text", "#1F2350")).lstrip("#").upper())
    impact_rgb = {"High": RGBColor(0x8A, 0x1C, 0x12), "Medium": RGBColor(0x6B, 0x4A, 0x00), "Low": RGBColor(0x1D, 0x4B, 0x7A)}
    compact = len(items) > 3          # keep 4-6 items to one page

    doc = Document()
    sec = doc.sections[0]
    sec.page_width, sec.page_height = Inches(8.5), Inches(11)
    for side in ("left_margin", "right_margin"):
        setattr(sec, side, Inches(0.75))
    sec.top_margin = sec.bottom_margin = Inches(0.6)
    normal = doc.styles["Normal"]
    normal.font.name = "Calibri"
    normal.font.size = Pt(9.5 if compact else 10.5)
    normal.font.color.rgb = ink
    normal.paragraph_format.space_after = Pt(2)

    def para(text: str = "", *, size: float | None = None, bold: bool = False, color=None, after: float = 2,
             italic: bool = False):
        p = doc.add_paragraph()
        p.paragraph_format.space_after = Pt(after)
        if text:
            run = p.add_run(text)
            run.bold, run.italic = bold, italic
            if size:
                run.font.size = Pt(size)
            if color is not None:
                run.font.color.rgb = color
        return p

    def hyperlink(p, url: str, text: str) -> None:
        part = p.part
        r_id = part.relate_to(url, "http://schemas.openxmlformats.org/officeDocument/2006/relationships/hyperlink",
                              is_external=True)
        h = OxmlElement("w:hyperlink")
        h.set(qn("r:id"), r_id)
        r = OxmlElement("w:r")
        rpr = OxmlElement("w:rPr")
        c = OxmlElement("w:color")
        c.set(qn("w:val"), str(accent))
        u = OxmlElement("w:u")
        u.set(qn("w:val"), "single")
        rpr.append(c)
        rpr.append(u)
        r.append(rpr)
        t = OxmlElement("w:t")
        t.text = text
        r.append(t)
        h.append(r)
        p._p.append(h)

    head = para(brand.get("product_name", "LeaderLink Hub").upper(), size=8.5, bold=True, color=accent, after=0)
    head.alignment = WD_ALIGN_PARAGRAPH.LEFT
    para(title, size=17 if compact else 19, bold=True, after=1)
    para(" · ".join(filter(None, [f"Prepared {today:%B %d, %Y}", f"for {prepared_for}" if prepared_for else None,
                                  f"{len(items)} item{'s' if len(items) != 1 else ''}"])), size=9, color=RGBColor(0x4A, 0x4F, 0x73), after=8)

    for i, b in enumerate(items, 1):
        p = para(after=1)
        if b.impact:
            r = p.add_run(f"{b.impact.upper()} IMPACT  ")
            r.bold = True
            r.font.size = Pt(8.5)
            r.font.color.rgb = impact_rgb.get(b.impact, ink)
        r = p.add_run(b.title)
        r.bold = True
        r.font.size = Pt(11 if compact else 12.5)
        if b.synopsis:
            para(b.synopsis, after=1)
        if b.key_points and not compact:
            for k in b.key_points:
                kp = doc.add_paragraph(k, style="List Bullet")
                kp.paragraph_format.space_after = Pt(0)
        if b.what_to_do:
            p = para(after=1)
            r = p.add_run("What to do: ")
            r.bold = True
            p.add_run(b.what_to_do)
        if b.dates:
            p = para(after=1)
            r = p.add_run("Key dates: ")
            r.bold = True
            p.add_run("; ".join(f"{label} {d:%b %d, %Y}" for label, d in b.dates))
        p = para(after=6 if i < len(items) else 2)
        r = p.add_run(" · ".join(filter(None, [b.publisher, b.published and f"{b.published:%b %d, %Y}"])) + "  ")
        r.font.size = Pt(8.5)
        r.font.color.rgb = RGBColor(0x6B, 0x6F, 0x8C)
        if b.url:
            hyperlink(p, b.url, "Source")

    para("Summaries are written in plain language from the publishers' own material, partly with AI. "
         "Check the source before acting. Contains no patient information.", size=7.5, italic=True,
         color=RGBColor(0x6B, 0x6F, 0x8C), after=0)
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()
