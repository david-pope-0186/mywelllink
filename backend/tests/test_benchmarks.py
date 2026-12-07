"""Peer benchmarks from CMS data (build step 13). Synthetic hospitals; no network."""

from __future__ import annotations

import json

from fastapi.testclient import TestClient

from app.config import AppConfig
from app.main import create_app
from app.schema import CONTENT_MODELS
from app.schema import activity as A
from app.schema import content as C
from app.storage import ExcelStore
from app.storage.factory import Stores
from ingest.benchmarks import (
    bed_band, build_hospitals, cohort_label, hospital_from_cost_report, ownership, percentile_rank, quartiles,
    write_outputs,
)
from test_api import root, signup  # noqa: F401  (fixtures)
from test_daily import env  # noqa: F401  (fixture: temporary project with fake sources)


def cost_row(ccn: str, *, state="TX", beds=150, control="2", ftype="STH", npr=100e6, opex=95e6, begin="2024-01-01",
             end="2024-12-31", **extra) -> dict:
    row = {"Provider CCN": ccn, "Hospital Name": f"HOSPITAL {ccn}", "City": "AUSTIN", "State Code": state,
           "CCN Facility Type": ftype, "Type of Control": control, "Fiscal Year Begin Date": begin,
           "Fiscal Year End Date": end, "Number of Beds": str(beds), "Net Patient Revenue": str(npr),
           "Less Total Operating Expense": str(opex), "Total Other Income": "2000000", "Net Income": "7000000",
           "Total Costs": "90000000", "Total Discharges (V + XVIII + XIX + Unknown)": "6000",
           "Inpatient Total Charges": "200000000", "Combined Outpatient + Inpatient Total Charges": "400000000",
           "Cash on Hand and in Banks": "10000000", "Temporary Investments": "5000000", "Investments": "",
           "Depreciation Cost": "5000000", "Total Days (V + XVIII + XIX + Unknown)": "36500",
           "Total Days Title XVIII": "12000", "Total Days Title XIX": "5000", "Total Bed Days Available": "54750",
           "FTE - Employees on Payroll": "900", "Cost of Uncompensated Care": "3000000"}
    row.update(extra)
    return row


def test_metric_maths_and_grouping():
    h = hospital_from_cost_report(cost_row("450001"))
    v = h.values
    assert round(v["operating_margin"], 3) == 0.05 and round(v["total_margin"], 4) == round(7e6 / 102e6, 4)
    assert round(v["cost_per_adjusted_discharge"]) == 7500          # 90M / (6000 * 400M/200M)
    assert round(v["days_cash_on_hand"]) == round(15e6 / (90e6 / 365))
    assert round(v["occupancy"], 3) == round(36500 / 54750, 3) and round(v["fte_per_occupied_bed"], 1) == 9.0
    assert (h.group, h.bed_band, h.ownership, h.region) == ("acute", "100-199", "nonprofit", "South")
    assert h.cohort_keys() == ["acute|100-199|nonprofit|South", "acute|100-199|nonprofit|*", "acute|100-199|*|*", "acute|*|*|*"]
    assert hospital_from_cost_report(cost_row("1", begin="2024-07-01")) is None              # part year
    assert hospital_from_cost_report(cost_row("2", ftype="LTCH")) is None                    # not acute/CAH
    odd = hospital_from_cost_report(cost_row("3", opex="900000000"))                         # impossible margin
    assert "operating_margin" not in odd.values and "occupancy" in odd.values
    assert bed_band(24) == "<25" and bed_band(400) == "400+" and ownership("4") == "for_profit" and ownership("9") == "public"
    assert quartiles([1, 2, 3, 4, 5]) == (2, 3, 4) and percentile_rank(3, [1, 2, 3, 4, 5]) == 50.0
    assert cohort_label("cah|<25|public|West") == "Critical access hospitals, <25 beds, public, in the West"
    assert cohort_label("acute|*|*|*") == "All acute care hospitals"


def test_quality_joined_and_latest_report_kept():
    cost = [cost_row("450001", end="2024-12-31"), cost_row("450001", begin="2025-01-01", end="2025-12-31", opex="99000000")]
    general = [{"facility_id": "450001", "hospital_overall_rating": "4"}, {"facility_id": "999", "hospital_overall_rating": "5"}]
    stars = [{"facility_id": "450001", "patient_survey_star_rating": "Not Available"}]
    hs = build_hospitals(cost, general, stars)
    assert len(hs) == 1 and hs[0].fiscal_year_end == "2025-12-31" and round(hs[0].values["operating_margin"], 2) == 0.01
    assert hs[0].values["overall_star_rating"] == 4 and "patient_experience_stars" not in hs[0].values


def synthetic(n_tx=14, n_ca=4):
    rows = []
    for i in range(n_tx):          # Texas nonprofits, 100-199 beds: a full cohort
        rows.append(cost_row(f"45{i:04d}", opex=str(90e6 + i * 1e6)))
    for i in range(n_ca):          # a small California cohort: widened to national
        rows.append(cost_row(f"05{i:04d}", state="CA", control="4", opex=str(98e6 - i * 1e6)))
    return build_hospitals(rows, [{"facility_id": r["Provider CCN"], "hospital_overall_rating": str(1 + i % 5)}
                                  for i, r in enumerate(rows)], [])


def build(root, hospitals):
    s = ExcelStore(root / "data" / "content.xlsx", CONTENT_MODELS, autoflush_seconds=None)
    try:
        out = write_outputs(root, Stores(s, s), hospitals, quality_period="2025")
        s.flush()
    finally:
        s.close()
    return out


def test_outputs_and_rebuild(root):
    out = build(root, synthetic())
    assert out.hospitals == 18 and out.period_financial == "FY2024" and len(out.reports) == 3
    s = ExcelStore(root / "data" / "content.xlsx", CONTENT_MODELS, readonly=True)
    bm = {b.benchmark_id: b for b in s.repo(C.Benchmark).list()}
    reports = s.repo(C.Report).list()
    s.close()
    row = bm["operating_margin|acute|100-199|nonprofit|South"]
    assert row.cohort_size == 14 and row.p25 < row.median < row.p75 and row.source.startswith("CMS Hospital Cost")
    assert bm["overall_star_rating|acute|*|*|*"].period == "2025"
    assert {r.category for r in reports} == {"financial", "operations", "quality"}
    assert all((root / r.file_path).exists() for r in reports)
    build(root, synthetic())                                      # a rebuild replaces, not adds
    s = ExcelStore(root / "data" / "content.xlsx", CONTENT_MODELS, readonly=True)
    assert len(s.repo(C.Report).list()) == 3
    s.close()
    data = json.loads((root / "data" / "benchmarks" / "hospitals.json").read_text())
    assert len(data["hospitals"]) == 18 and data["period_financial"] == "FY2024"


def make_client(root):
    cfg = AppConfig.load(root=root, content_reload_seconds=0, ip_hash_salt="t")
    return TestClient(create_app(cfg))


def test_compare_api(root):
    build(root, synthetic())
    with make_client(root) as c:
        signup(c)
        opts = c.get("/api/benchmarks/options").json()
        assert opts["hospitals"] == 18 and opts["period_financial"] == "FY2024" and len(opts["metrics"]) == 11
        # a peer group without a hospital
        r = c.get("/api/benchmarks/compare", params={"group": "acute", "bed_band": "100-199", "ownership": "nonprofit",
                                                     "region": "South"}).json()
        om = next(m for m in r["metrics"] if m["metric"]["id"] == "operating_margin")
        assert om["cohort_size"] == 14 and not om["widened"] and om["value"] is None
        # a hospital in a small cohort: widened to the narrowest group with 10+
        r = c.get("/api/benchmarks/compare", params={"ccn": "050001"}).json()
        om = next(m for m in r["metrics"] if m["metric"]["id"] == "operating_margin")
        assert r["hospital"]["state"] == "CA" and om["widened"] and om["cohort_size"] >= 10
        assert om["percentile"] is not None and om["verdict"] in ("better than most peers", "in the middle", "worse than most peers")
        # the best margin in Texas is better than most peers
        best = c.get("/api/benchmarks/compare", params={"ccn": "450000"}).json()
        assert next(m for m in best["metrics"] if m["metric"]["id"] == "operating_margin")["verdict"] == "better than most peers"
        assert c.get("/api/benchmarks/compare", params={"ccn": "999999"}).status_code == 404
        assert c.get("/api/benchmarks/compare", params={"group": "zoo"}).status_code == 422
        found = c.get("/api/benchmarks/hospitals", params={"q": "hospital 4500", "state": "TX"}).json()
        assert found and all(f["state"] == "TX" for f in found)
        rep = c.get("/api/reports").json()["items"]
        assert all(x["downloadable"] for x in rep)
        dl = c.get(f"/api/reports/{rep[0]['report_id']}/download")
        assert dl.status_code == 200 and dl.content[:2] == b"PK"


def test_linked_organization(root):
    build(root, synthetic())
    with make_client(root) as c:
        signup(c)
        svc = c.app.state.svc
        uid = svc.activity.repo(A.User).first({"email": "pat@hospital.test"}).user_id
        svc.activity.repo(A.User).update(uid, is_admin=True)
        org = c.get("/api/admin/organizations").json()[0]
        assert c.put(f"/api/admin/organizations/{org['org_id']}", json={"ccn": "123"}).status_code == 422
        assert c.put(f"/api/admin/organizations/{org['org_id']}", json={"ccn": "450003"}).json()["ok"]
        r = c.get("/api/benchmarks/compare").json()
        assert r["linked_from_organization"] and r["hospital"]["ccn"] == "450003"
        assert r["peer_group"]["label"] == "Acute care hospitals, 100-199 beds, nonprofit, in the South"


def test_daily_run_refreshes_monthly(env):
    """The daily run rebuilds benchmarks when they are missing or a month old, not otherwise."""
    import os
    import time

    from ingest.run_daily import DailyRun

    root, _ = env
    calls = []

    def builder(r, stores):
        calls.append(r)
        (r / "data" / "benchmarks").mkdir(parents=True, exist_ok=True)
        (r / "data" / "benchmarks" / "hospitals.json").write_text("{}")

    def run():
        return DailyRun(root, client=object(), progress=lambda m: None, sleep=lambda s: None,
                        benchmarks_builder=builder).run(discover=False)

    assert "benchmarks" in run().steps and len(calls) == 1          # none yet: built
    assert "benchmarks" not in run().steps and len(calls) == 1      # fresh: skipped
    stamp = root / "data" / "benchmarks" / "hospitals.json"
    old = time.time() - 31 * 86400
    os.utime(stamp, (old, old))
    assert "benchmarks" in run().steps and len(calls) == 2          # a month old: rebuilt

    def offline(r, stores):
        raise RuntimeError("CMS unreachable")
    os.utime(stamp, (old, old))
    res = DailyRun(root, client=object(), progress=lambda m: None, sleep=lambda s: None,
                   benchmarks_builder=offline).run(discover=False)
    assert res.status == "partial" and "benchmarks not refreshed" in res.errors[0]
