"""Checks for the schema models and the generated Excel workbooks."""

from __future__ import annotations

import re

import pytest
from openpyxl import load_workbook

from app.schema import LOOKUPS, SCHEMA_VERSION, WORKBOOK_MODELS
from app.schema.base import field_lookup
from scripts import build_workbooks


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    out = tmp_path_factory.mktemp("data")
    docs = out / "DATA_DICTIONARY.md"
    assert build_workbooks.main(["--out-dir", str(out), "--docs", str(docs)]) == 0
    return out, docs


def all_models():
    return [m for models in WORKBOOK_MODELS.values() for m in models]


def test_sheet_names_are_unique_and_valid():
    names = [m.SHEET for m in all_models()]
    assert len(names) == len(set(names))
    for n in names:
        assert len(n) <= 31 and re.fullmatch(r"[A-Za-z][A-Za-z0-9]*", n)


def test_every_lookup_reference_exists():
    for m in all_models():
        for name, info in m.model_fields.items():
            lk = field_lookup(info)
            assert lk is None or lk in LOOKUPS, f"{m.SHEET}.{name} uses unknown list {lk}"


def test_id_column_comes_first():
    for m in all_models():
        if m.ID_FIELD:
            assert m.columns()[0] == m.ID_FIELD
        assert m.columns()[-2:] == ["created_at", "updated_at"]


def test_workbooks_have_every_sheet_and_header(built):
    out, _ = built
    for key, models in WORKBOOK_MODELS.items():
        wb = load_workbook(out / f"{key}.xlsx")
        assert wb.sheetnames[0] == "_About"
        assert {"_Schema", "_Lookups"} <= set(wb.sheetnames)
        assert SCHEMA_VERSION in wb["_About"]["A3"].value
        for m in models:
            ws = wb[m.SHEET]
            header = [c.value for c in ws[1]]
            assert header == m.columns(), m.SHEET
            assert f"tbl_{m.SHEET}" in ws.tables
            assert ws.freeze_panes == "B2"


def test_dropdowns_point_at_named_lists(built):
    out, _ = built
    wb = load_workbook(out / "content.xlsx")
    for name in LOOKUPS:
        assert f"lk_{name}" in wb.defined_names
    formulas = {dv.formula1 for dv in wb["Resources"].data_validations.dataValidation}
    assert {"lk_impact", "lk_jurisdiction", "lk_item_collection_method"} <= formulas


def test_provenance_and_synopsis_columns_present():
    from app.schema.content import Resource
    cols = set(Resource.columns())
    assert {"source_id", "publisher", "collection_method", "fetch_id", "ingest_run_id",
            "retrieved_at", "raw_path", "content_hash", "synopsis", "synopsis_basis",
            "is_new", "published_to_app_at"} <= cols


def test_seed_rows_written(built):
    out, _ = built
    wb = load_workbook(out / "content.xlsx")
    topics = list(wb["Topics"].iter_rows(min_row=2, values_only=True))
    assert sum(1 for r in topics if r[3] == 1) == 13  # 13 level-1 topics
    assert wb["ResourceTypes"].max_row - 1 == 18
    assert wb["Topics"]["H2"].value == "Y"  # booleans stored as Y/N


def test_no_password_column_anywhere():
    for m in all_models():
        assert not any("password" in c for c in m.columns()), m.SHEET


def test_rebuild_keeps_existing_without_force(built, capsys):
    out, docs = built
    before = (out / "content.xlsx").stat().st_mtime_ns
    build_workbooks.main(["--out-dir", str(out), "--docs", str(docs)])
    assert (out / "content.xlsx").stat().st_mtime_ns == before
    assert "already exists" in capsys.readouterr().out


def test_force_makes_backup(built):
    out, docs = built
    build_workbooks.main(["--out-dir", str(out), "--docs", str(docs), "--force"])
    assert len(list((out / "backups").glob("content_*.xlsx"))) >= 1


def test_data_dictionary_lists_every_sheet(built):
    _, docs = built
    text = docs.read_text(encoding="utf-8")
    for m in all_models():
        assert f"### {m.SHEET}" in text
