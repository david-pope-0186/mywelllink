"""Peer benchmarks (PLAN 8, 7.3 Reports & Benchmarks): how a hospital compares with peers."""

from __future__ import annotations

import threading
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import FileResponse

from app.schema import activity as A
from ingest.benchmarks import (
    GROUP_NAMES, METRICS, MIN_COHORT, OWNERSHIP_NAMES, REGIONS, SMALL_COHORT, Hospital, cohort_label,
    load_hospitals, percentile_rank,
)

from .deps import Ctx, Services, current_user, svc

router = APIRouter(prefix="/api", tags=["benchmarks"])
BANDS = ["<25", "25-99", "100-199", "200-399", "400+"]


class HospitalData:
    """data/benchmarks/hospitals.json, reloaded when the file changes."""

    def __init__(self, root: Path):
        self.path = root / "data" / "benchmarks" / "hospitals.json"
        self.root = root
        self._mtime = None
        self._lock = threading.Lock()
        self.meta: dict[str, Any] = {}
        self.by_ccn: dict[str, Hospital] = {}
        self.members: dict[str, list[Hospital]] = {}

    def get(self) -> "HospitalData":
        try:
            m = self.path.stat().st_mtime
        except OSError:
            return self
        with self._lock:
            if m != self._mtime:
                d = load_hospitals(self.root)
                hs = [Hospital(**h) for h in d.get("hospitals", [])]
                self.by_ccn = {h.ccn: h for h in hs}
                members: dict[str, list[Hospital]] = {}
                for h in hs:
                    for k in h.cohort_keys():
                        members.setdefault(k, []).append(h)
                self.members = members
                self.meta = {k: v for k, v in d.items() if k != "hospitals"}
                self._mtime = m
        return self


_cache: dict[str, HospitalData] = {}


def data(s: Services) -> HospitalData:
    key = str(s.cfg.root)
    if key not in _cache:
        _cache[key] = HospitalData(s.cfg.root)
    return _cache[key].get()


def _benchmarks(s: Services) -> dict[tuple[str, str], Any]:
    return {(b.metric_id, b.cohort_key): b for b in s.snap.extra.get("benchmarks", [])}


@router.get("/benchmarks/options")
def options(ctx: Ctx = Depends(current_user), s: Services = Depends(svc)):
    d = data(s)
    return {
        "groups": [{"id": k, "name": v} for k, v in GROUP_NAMES.items()],
        "bed_bands": BANDS,
        "ownership": [{"id": k, "name": v} for k, v in OWNERSHIP_NAMES.items()],
        "regions": list(REGIONS),
        "metrics": [m.__dict__ for m in METRICS],
        "hospitals": len(d.by_ccn), "built_at": d.meta.get("built_at"),
        "period_financial": d.meta.get("period_financial"), "period_quality": d.meta.get("period_quality"),
        "min_cohort": MIN_COHORT,
    }


@router.get("/benchmarks/hospitals")
def find_hospitals(q: str = "", state: str | None = None, limit: int = Query(20, le=50),
                   ctx: Ctx = Depends(current_user), s: Services = Depends(svc)):
    """Find a hospital's CMS record (to link an organization)."""
    words = q.lower().split()
    st = (state or "").upper().removeprefix("US-")
    rows = [h for h in data(s).by_ccn.values()
            if (not st or h.state == st) and (q.strip() == h.ccn or all(w in f"{h.name} {h.city}".lower() for w in words))]
    rows.sort(key=lambda h: (h.state or "", h.name))
    return [{"ccn": h.ccn, "name": h.name, "city": h.city, "state": h.state, "beds": h.beds,
             "group": GROUP_NAMES.get(h.group or "", h.group)} for h in rows[:limit]]


@router.get("/benchmarks/compare")
def compare(group: str = "acute", bed_band: str | None = None, ownership: str | None = None,
            region: str | None = None, ccn: str | None = None, ctx: Ctx = Depends(current_user),
            s: Services = Depends(svc)):
    """Peer quartiles for each metric, and the hospital's own value and percentile if known."""
    d = data(s)
    if not d.by_ccn:
        raise HTTPException(404, "Benchmarks haven't been built yet (python -m scripts.build_benchmarks).")
    org = s.activity.repo(A.Organization).get(ctx.user.org_id) if ctx.user.org_id else None
    linked = False
    if not ccn and org and org.ccn:
        ccn, linked = org.ccn, True
    hosp = d.by_ccn.get(ccn or "") if ccn else None
    if ccn and hosp is None:
        raise HTTPException(404, "No full-year cost report for that CMS number in the current data.")
    if hosp:
        group, bed_band, ownership, region = hosp.group, hosp.bed_band, hosp.ownership, hosp.region
    if group not in GROUP_NAMES or (bed_band and bed_band not in BANDS) or (ownership and ownership not in OWNERSHIP_NAMES) \
            or (region and region not in REGIONS):
        raise HTTPException(422, "Unknown peer group.")
    probe = Hospital(ccn="", name="", city=None, state=None, group=group, beds=None, bed_band=bed_band,
                     ownership=ownership, region=region, fiscal_year_end=None)
    keys = [k for k in probe.cohort_keys()]
    # only the levels the person actually chose (e.g. no region -> start at size + ownership)
    keys = [k for k in keys if all(part == "*" or part in (group, bed_band, ownership, region) for part in k.split("|"))]
    bm = _benchmarks(s)
    out = []
    for m in METRICS:
        chosen = None
        for k in keys:
            row = bm.get((m.id, k))
            if row and (row.cohort_size or 0) >= MIN_COHORT:
                chosen = row
                break
        if chosen is None:
            chosen = next((bm[(m.id, k)] for k in reversed(keys) if (m.id, k) in bm), None)
        if chosen is None:
            continue
        value = hosp.values.get(m.id) if hosp else None
        pct = None
        if value is not None:
            peers = [h.values[m.id] for h in d.members.get(chosen.cohort_key, []) if m.id in h.values]
            pct = percentile_rank(value, peers)
        verdict = None
        if pct is not None and m.higher_is_better is not None:
            good = pct if m.higher_is_better else 100 - pct
            verdict = "better than most peers" if good >= 75 else "worse than most peers" if good <= 25 else "in the middle"
        out.append({"metric": m.__dict__, "cohort_key": chosen.cohort_key, "cohort": cohort_label(chosen.cohort_key),
                    "cohort_size": chosen.cohort_size, "small_cohort": (chosen.cohort_size or 0) < SMALL_COHORT,
                    "widened": chosen.cohort_key != keys[0], "p25": chosen.p25, "median": chosen.median,
                    "p75": chosen.p75, "period": chosen.period, "source": chosen.source,
                    "value": value, "percentile": pct, "verdict": verdict})
    return {
        "hospital": ({"ccn": hosp.ccn, "name": hosp.name, "city": hosp.city, "state": hosp.state, "beds": hosp.beds,
                      "fiscal_year_end": hosp.fiscal_year_end} if hosp else None),
        "linked_from_organization": linked,
        "peer_group": {"group": group, "bed_band": bed_band, "ownership": ownership, "region": region,
                       "label": cohort_label(keys[0])},
        "metrics": out,
    }


@router.get("/reports/{report_id}/download")
def download_report(report_id: str, ctx: Ctx = Depends(current_user), s: Services = Depends(svc)):
    r = next((x for x in s.snap.reports if x.report_id == report_id), None)
    if r is None or not r.file_path:
        raise HTTPException(404, "Report not found.")
    base = (s.cfg.root / "reports").resolve()
    p = (s.cfg.root / r.file_path).resolve()
    if base not in p.parents or not p.exists():
        raise HTTPException(404, "Report file not found.")
    s.log.event(ctx.user, ctx.session_id, "export_brief", object_type="report", object_id=report_id,
                metadata={"download": True})
    return FileResponse(p, filename=p.name,
                        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
