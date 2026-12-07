"""Peer benchmarks from free CMS data (PLAN 8, build step 13).

Sources (all public, no key needed):
* **Hospital Provider Cost Report** (data.cms.gov, from HCRIS, form CMS-2552-10): margins,
  costs, cash, payer days, beds, staffing. The newest year available.
* **Hospital General Information** (Provider Data Catalog `xubh-q36u`): Care Compare overall
  star rating, type and ownership.
* **HCAHPS** (Provider Data Catalog `dgck-syfz`): patient-experience summary star rating.

Each hospital's metrics are computed from its most recent full-year report, impossible
values are dropped, and peers are grouped (PLAN 6.1) by facility group (acute care /
critical access) x bed-size band x ownership x census region. Quartiles are written to the
Benchmarks sheet for every cohort at four levels (national, size, size + ownership,
size + ownership + region), so a member is always compared with the narrowest cohort that
has at least MIN_COHORT hospitals. Per-hospital values go to data/benchmarks/hospitals.json
(for "your position"), and an Excel report per category to reports/benchmarks/.
"""

from __future__ import annotations

import json
import logging
import os
import statistics
from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, Callable, Iterable

log = logging.getLogger(__name__)

COST_REPORT_URL = "https://data.cms.gov/data-api/v1/dataset/44060663-47d8-4ced-a115-b53b4c270acb/data"
GENERAL_INFO_URL = "https://data.cms.gov/provider-data/api/1/datastore/query/xubh-q36u/0"
HCAHPS_URL = "https://data.cms.gov/provider-data/api/1/datastore/query/dgck-syfz/0"
MIN_COHORT = 10
SMALL_COHORT = 10


@dataclass(frozen=True)
class Metric:
    id: str
    name: str
    unit: str             # "%", "$", "days", "stars", "ratio"
    category: str         # financial / quality / operations / workforce
    higher_is_better: bool | None
    description: str


METRICS: list[Metric] = [
    Metric("operating_margin", "Operating margin (patient care)", "%", "financial", True,
           "(Net patient revenue - operating expenses) / net patient revenue, from the cost report. "
           "Usually lower than audited margins, which count other operating income."),
    Metric("total_margin", "Total margin", "%", "financial", True,
           "Net income / (net patient revenue + other income)."),
    Metric("cost_per_adjusted_discharge", "Cost per adjusted discharge", "$", "financial", False,
           "Total costs / discharges adjusted for outpatient volume (by charges). Not adjusted for how sick "
           "patients are: teaching and referral hospitals naturally run higher."),
    Metric("days_cash_on_hand", "Days cash on hand", "days", "financial", True,
           "(Cash + temporary and other investments) / daily operating expenses less depreciation. "
           "Hospital level only: cash a health system holds centrally is not included."),
    Metric("uncompensated_care_pct", "Uncompensated care", "%", "financial", None,
           "Cost of uncompensated care as a share of total costs."),
    Metric("medicare_day_share", "Medicare fee-for-service share of days", "%", "operations", None,
           "Medicare fee-for-service (Title XVIII) inpatient days / all inpatient days. "
           "Medicare Advantage days are not in this line."),
    Metric("medicaid_day_share", "Medicaid fee-for-service share of days", "%", "operations", None,
           "Medicaid fee-for-service (Title XIX) inpatient days / all inpatient days. "
           "Medicaid managed-care days are not in this line."),
    Metric("occupancy", "Occupancy", "%", "operations", None,
           "Inpatient days / bed days available."),
    Metric("fte_per_occupied_bed", "Staff per occupied bed", "ratio", "workforce", None,
           "Employee FTEs / average daily census."),
    Metric("overall_star_rating", "Overall star rating", "stars", "quality", True,
           "Care Compare hospital overall rating (1-5)."),
    Metric("patient_experience_stars", "Patient experience stars", "stars", "quality", True,
           "HCAHPS summary star rating (1-5)."),
]
METRIC_BY_ID = {m.id: m for m in METRICS}

# Cost report "Type of Control" codes
NONPROFIT = {"1", "2"}
FOR_PROFIT = {"3", "4", "5", "6"}
GOVERNMENT = {"7", "8", "9", "10", "11", "12", "13"}

REGIONS = {
    "Northeast": "CT ME MA NH RI VT NJ NY PA",
    "Midwest": "IL IN MI OH WI IA KS MN MO NE ND SD",
    "South": "DE DC FL GA MD NC SC VA WV AL KY MS TN AR LA OK TX PR",
    "West": "AZ CO ID MT NV NM UT WY AK CA HI OR WA",
}
STATE_REGION = {s: r for r, states in REGIONS.items() for s in states.split()}
GROUP_NAMES = {"acute": "Acute care hospitals", "cah": "Critical access hospitals"}
OWNERSHIP_NAMES = {"nonprofit": "Nonprofit", "for_profit": "For-profit", "public": "Public"}


def bed_band(beds: float | None) -> str | None:
    if not beds:
        return None
    return "<25" if beds < 25 else "25-99" if beds < 100 else "100-199" if beds < 200 else "200-399" if beds < 400 else "400+"


def ownership(code: str | None) -> str | None:
    c = (code or "").strip()
    return "nonprofit" if c in NONPROFIT else "for_profit" if c in FOR_PROFIT else "public" if c in GOVERNMENT else None


def num(v: Any) -> float | None:
    try:
        f = float(str(v).replace(",", "").strip())
    except (TypeError, ValueError):
        return None
    return f


def _div(a: float | None, b: float | None) -> float | None:
    return a / b if a is not None and b else None


@dataclass
class Hospital:
    ccn: str
    name: str
    city: str | None
    state: str | None
    group: str | None              # acute / cah
    beds: int | None
    bed_band: str | None
    ownership: str | None
    region: str | None
    fiscal_year_end: str | None
    values: dict[str, float] = field(default_factory=dict)

    def cohort_keys(self) -> list[str]:
        """Narrowest first: group|band|ownership|region ... group|*|*|*."""
        g, b, o, r = self.group, self.bed_band or "*", self.ownership or "*", self.region or "*"
        return [f"{g}|{b}|{o}|{r}", f"{g}|{b}|{o}|*", f"{g}|{b}|*|*", f"{g}|*|*|*"]


def hospital_from_cost_report(row: dict[str, Any]) -> Hospital | None:
    ftype = (row.get("CCN Facility Type") or "").upper()
    group = "acute" if ftype == "STH" else "cah" if ftype == "CAH" else None
    if group is None:
        return None
    begin, end = row.get("Fiscal Year Begin Date"), row.get("Fiscal Year End Date")
    try:
        days = (date.fromisoformat(end) - date.fromisoformat(begin)).days + 1
    except (TypeError, ValueError):
        return None
    if days < 330:                     # partial-year reports distort every ratio
        return None
    beds = num(row.get("Number of Beds")) or num(row.get("Number of Beds + Total for all Subproviders"))
    npr = num(row.get("Net Patient Revenue"))
    opex = num(row.get("Less Total Operating Expense"))
    other = num(row.get("Total Other Income")) or 0.0
    net_income = num(row.get("Net Income"))
    costs = num(row.get("Total Costs"))
    discharges = num(row.get("Total Discharges (V + XVIII + XIX + Unknown)"))
    ip_charges = num(row.get("Inpatient Total Charges"))
    all_charges = num(row.get("Combined Outpatient + Inpatient Total Charges"))
    adj_discharges = discharges * all_charges / ip_charges if discharges and all_charges and ip_charges else None
    cash = sum(num(row.get(k)) or 0.0 for k in ("Cash on Hand and in Banks", "Temporary Investments", "Investments"))
    dep = num(row.get("Depreciation Cost")) or 0.0
    total_days = num(row.get("Total Days (V + XVIII + XIX + Unknown)"))
    bed_days = num(row.get("Total Bed Days Available"))
    fte = num(row.get("FTE - Employees on Payroll"))

    v: dict[str, float | None] = {
        "operating_margin": _div((npr - opex) if npr is not None and opex is not None else None, npr),
        "total_margin": _div(net_income, (npr or 0) + other if npr else None),
        "cost_per_adjusted_discharge": _div(costs, adj_discharges),
        "days_cash_on_hand": _div(cash, (opex - dep) / 365 if opex else None) if cash else None,
        "uncompensated_care_pct": _div(num(row.get("Cost of Uncompensated Care")), costs),
        "medicare_day_share": _div(num(row.get("Total Days Title XVIII")), total_days),
        "medicaid_day_share": _div(num(row.get("Total Days Title XIX")), total_days),
        "occupancy": _div(total_days, bed_days),
        "fte_per_occupied_bed": _div(fte, total_days / 365 if total_days else None),
    }
    # drop values that can only come from data-entry errors
    sane = {"operating_margin": (-1.0, 1.0), "total_margin": (-1.0, 1.0),
            "cost_per_adjusted_discharge": (500, 200_000), "days_cash_on_hand": (0, 2000),
            "uncompensated_care_pct": (0, 0.6), "medicare_day_share": (0, 1), "medicaid_day_share": (0, 1),
            "occupancy": (0.01, 1.2), "fte_per_occupied_bed": (0.5, 40)}
    values = {k: float(x) for k, x in v.items() if x is not None and sane[k][0] <= x <= sane[k][1]}
    state = (row.get("State Code") or "").upper() or None
    return Hospital(ccn=str(row.get("Provider CCN") or "").strip(), name=(row.get("Hospital Name") or "").strip(),
                    city=(row.get("City") or "").title() or None, state=state, group=group,
                    beds=int(beds) if beds else None, bed_band=bed_band(beds), ownership=ownership(row.get("Type of Control")),
                    region=STATE_REGION.get(state or ""), fiscal_year_end=end, values=values)


def quartiles(xs: list[float]) -> tuple[float, float, float]:
    xs = sorted(xs)
    if len(xs) == 1:
        return xs[0], xs[0], xs[0]
    q = statistics.quantiles(xs, n=4, method="inclusive")
    return q[0], q[1], q[2]


def percentile_rank(value: float, xs: list[float]) -> float:
    """Share of the cohort at or below the value (0-100)."""
    if not xs:
        return 0.0
    below = sum(1 for x in xs if x < value)
    equal = sum(1 for x in xs if x == value)
    return round(100 * (below + 0.5 * equal) / len(xs), 1)


def cohort_label(key: str) -> str:
    g, b, o, r = key.split("|")
    parts = [GROUP_NAMES.get(g, g)]
    if b != "*":
        parts.append(f"{b} beds")
    if o != "*":
        parts.append(OWNERSHIP_NAMES.get(o, o).lower())
    if r != "*":
        parts.append(f"in the {r}")
    return ", ".join(parts) if len(parts) > 1 else f"All {parts[0].lower()}"


def cohorts(hospitals: Iterable[Hospital]) -> dict[tuple[str, str], list[float]]:
    """(metric, cohort_key) -> values."""
    out: dict[tuple[str, str], list[float]] = {}
    for h in hospitals:
        for key in h.cohort_keys():
            for m, val in h.values.items():
                out.setdefault((m, key), []).append(val)
    return out


# ---- fetching -------------------------------------------------------------------------------------
Fetch = Callable[[str], Any]


def fetch_all(fetch_json: Fetch, progress: Callable[[str], None] = print) -> tuple[list[dict], list[dict], list[dict]]:
    """(cost report rows, general information rows, HCAHPS summary-star rows)."""
    cost: list[dict] = []
    offset = 0
    while True:
        page = fetch_json(f"{COST_REPORT_URL}?size=1000&offset={offset}") or []
        cost += page
        if len(page) < 1000:
            break
        offset += 1000
    progress(f"  cost reports: {len(cost)} rows")

    def provider(url: str, extra: str = "") -> list[dict]:
        rows, off = [], 0
        while True:
            page = fetch_json(f"{url}?limit=1500&offset={off}{extra}") or {}
            res = page.get("results") or []
            rows += res
            if len(res) < 1500:
                return rows
            off += 1500

    general = provider(GENERAL_INFO_URL)
    progress(f"  hospital general information: {len(general)} rows")
    stars = provider(HCAHPS_URL, "&conditions[0][property]=hcahps_measure_id&conditions[0][value]=H_STAR_RATING"
                                 "&conditions[0][operator]=%3D")
    progress(f"  HCAHPS summary stars: {len(stars)} rows")
    return cost, general, stars


def build_hospitals(cost: list[dict], general: list[dict], stars: list[dict]) -> list[Hospital]:
    best: dict[str, Hospital] = {}
    for row in cost:
        h = hospital_from_cost_report(row)
        if h is None or not h.ccn:
            continue
        old = best.get(h.ccn)
        if old is None or (h.fiscal_year_end or "") > (old.fiscal_year_end or ""):
            best[h.ccn] = h
    for g in general:
        h = best.get(str(g.get("facility_id") or "").strip())
        r = num(g.get("hospital_overall_rating"))
        if h and r and 1 <= r <= 5:
            h.values["overall_star_rating"] = r
    for s in stars:
        h = best.get(str(s.get("facility_id") or "").strip())
        r = num(s.get("patient_survey_star_rating"))
        if h and r and 1 <= r <= 5:
            h.values["patient_experience_stars"] = r
    return list(best.values())


# ---- writing ---------------------------------------------------------------------------------------
@dataclass
class BuildSummary:
    hospitals: int = 0
    benchmarks: int = 0
    period_financial: str = ""
    period_quality: str = ""
    reports: list[str] = field(default_factory=list)


def write_outputs(root: Path, stores, hospitals: list[Hospital], *, now: datetime | None = None,
                  quality_period: str = "") -> BuildSummary:
    from app.schema.content import Benchmark, Report

    now = now or datetime.now(timezone.utc).replace(microsecond=0)
    years = sorted({(h.fiscal_year_end or "")[:4] for h in hospitals if h.fiscal_year_end})
    # hospitals' fiscal years end in different months, so the newest file spans two years
    fin_period = (f"FY{years[0]}" if len(years) == 1 else f"FY{years[0]}-{years[-1][2:]}") if years else ""
    out = BuildSummary(hospitals=len(hospitals), period_financial=fin_period, period_quality=quality_period)

    # per-hospital values (for "your position"), and the cohort quartiles
    bdir = root / "data" / "benchmarks"
    bdir.mkdir(parents=True, exist_ok=True)
    tmp = bdir / "hospitals.tmp"
    tmp.write_text(json.dumps({"built_at": now.isoformat(), "period_financial": fin_period,
                               "period_quality": quality_period,
                               "hospitals": [h.__dict__ for h in hospitals]}), encoding="utf-8")
    os.replace(tmp, bdir / "hospitals.json")

    repo = stores.repo(Benchmark)
    for old in repo.list():
        repo.delete(old.benchmark_id)
    rows = []
    for (metric, key), xs in sorted(cohorts(hospitals).items()):
        m = METRIC_BY_ID[metric]
        p25, med, p75 = quartiles(xs)
        period = quality_period if m.category == "quality" else fin_period
        rows.append({"benchmark_id": f"{metric}|{key}", "metric_id": metric, "metric_name": m.name, "unit": m.unit,
                     "cohort_key": key, "cohort_size": len(xs), "p25": round(p25, 4), "median": round(med, 4),
                     "p75": round(p75, 4), "period": period,
                     "source": "CMS Care Compare" if m.category == "quality" else "CMS Hospital Cost Reports (HCRIS)"})
    repo.add_many(rows)
    out.benchmarks = len(rows)

    # report library rows + Excel files
    reports = stores.repo(Report)
    rdir = root / "reports" / "benchmarks"
    rdir.mkdir(parents=True, exist_ok=True)
    # each build replaces the reports the previous build made (other reports are left alone)
    for old in reports.list():
        if (old.file_path or "").startswith("reports/benchmarks/"):
            reports.delete(old.report_id)
            stale = root / old.file_path
            if stale.exists() and stale.parent == rdir:
                stale.unlink()
    for category, title, period, src in (
            ("financial", f"Financial benchmarks {fin_period}", fin_period, "CMS Hospital Provider Cost Reports (HCRIS)"),
            ("operations", f"Operations and workforce benchmarks {fin_period}", fin_period, "CMS Hospital Provider Cost Reports (HCRIS)"),
            ("quality", f"Quality and patient experience {quality_period}".strip(), quality_period, "CMS Care Compare, HCAHPS")):
        cats = {"operations": {"operations", "workforce"}}.get(category, {category})
        metrics = [m for m in METRICS if m.category in cats]
        path = rdir / f"{category}_{(period or 'latest').replace(' ', '_')}.xlsx"
        n = _write_report_xlsx(path, title, metrics, rows, hospitals, src)
        rel = path.relative_to(root).as_posix()
        data = {"title": title, "category": "operations" if category == "operations" else category,
                "description": "Quartiles by bed size, ownership and region: " + ", ".join(m.name.lower() for m in metrics) + ".",
                "cohort_definition": "Acute care or critical access x bed-size band x ownership x census region; "
                                     f"cohorts under {SMALL_COHORT} hospitals are flagged and widened.",
                "cohort_size": n, "data_source": src, "period": period, "generated_at": now,
                "file_path": rel, "premium": False}
        reports.add(data)
        out.reports.append(rel)
    return out


def _write_report_xlsx(path: Path, title: str, metrics: list[Metric], rows: list[dict], hospitals: list[Hospital],
                       source: str) -> int:
    from openpyxl import Workbook
    from openpyxl.styles import Font

    wb = Workbook()
    ws = wb.active
    ws.title = "About"
    n = sum(1 for h in hospitals if any(m.id in h.values for m in metrics))
    for line in (title, f"Source: {source}", f"Hospitals with data: {n}",
                 f"Cohorts with fewer than {SMALL_COHORT} hospitals are marked small; read them with care.",
                 "Metrics:", *[f"  {m.name}: {m.description}" for m in metrics]):
        ws.append([line])
    ws["A1"].font = Font(bold=True, size=14)
    ids = {m.id for m in metrics}
    q = wb.create_sheet("Quartiles")
    q.append(["Metric", "Unit", "Cohort", "Hospitals", "25th percentile", "Median", "75th percentile", "Small cohort", "Period"])
    for r in rows:
        if r["metric_id"] in ids:
            q.append([r["metric_name"], r["unit"], cohort_label(r["cohort_key"]), r["cohort_size"], r["p25"], r["median"],
                      r["p75"], "yes" if r["cohort_size"] < SMALL_COHORT else "", r["period"]])
    for c in q[1]:
        c.font = Font(bold=True)
    q.freeze_panes = "A2"
    tmp = path.with_suffix(".tmp.xlsx")
    wb.save(tmp)
    os.replace(tmp, path)
    return n


def load_hospitals(root: Path) -> dict[str, Any]:
    try:
        return json.loads((root / "data" / "benchmarks" / "hospitals.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"hospitals": []}
