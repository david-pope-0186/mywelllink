"""Create the two Excel databases (data/content.xlsx and data/activity.xlsx) from the
sheet models in backend/app/schema, plus docs/DATA_DICTIONARY.md.

Each workbook gets:
  * _About    - what the workbook is, schema version, every sheet with row count
  * one sheet per model, formatted as an Excel table with frozen headers,
    a hover note on each header and dropdowns for lookup columns
  * _Schema   - every column: type, required, allowed values, description
  * _Lookups  - the dropdown lists (named ranges lk_<name>)

Usage (from the project folder):
    python -m scripts.build_workbooks            # create missing workbooks only
    python -m scripts.build_workbooks --force    # back up, then rebuild both
    python -m scripts.build_workbooks --out-dir some/folder
"""

from __future__ import annotations

import argparse
import shutil
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from openpyxl import Workbook  # noqa: E402
from openpyxl.comments import Comment  # noqa: E402
from openpyxl.styles import Alignment, Font, PatternFill  # noqa: E402
from openpyxl.utils import get_column_letter, quote_sheetname  # noqa: E402
from openpyxl.workbook.defined_name import DefinedName  # noqa: E402
from openpyxl.worksheet.datavalidation import DataValidation  # noqa: E402
from openpyxl.worksheet.table import Table, TableStyleInfo  # noqa: E402

from app.schema import LOOKUPS, SCHEMA_VERSION, WORKBOOK_MODELS, SheetModel  # noqa: E402
from app.schema.base import field_example, field_lookup, field_type_name  # noqa: E402
from app.schema.seeds import SEEDS  # noqa: E402
from app.storage.excel_io import atomic_save, iso, to_cell, utc_now  # noqa: E402
from app.storage.locks import FileLock  # noqa: E402

VALIDATION_ROWS = 10_000  # dropdowns cover this many data rows
HEADER_FILL = PatternFill("solid", fgColor="1F2350")
HEADER_FONT = Font(bold=True, color="FFFFFF")
WIDE_COLUMNS = {"title", "synopsis", "key_points", "what_to_do", "description", "definition",
                "notes", "impact_reason", "message", "question", "answer_summary",
                "comment", "url", "canonical_url", "homepage_url", "feed_url", "licence"}

WORKBOOK_DESCRIPTIONS = {
    "content": "Content database: sources, resources (with synopsis and provenance), "
               "taxonomy, policy items, deadlines, events, reports and run logs.",
    "activity": "User and interaction database: organizations, users, sign-ins, "
                "sessions, clickstream, searches, saved items, alerts and requests. "
                "No passwords are stored here.",
}


def now_iso() -> str:
    return iso(utc_now())


def lookup_values(name: str) -> list[str]:
    return [v for v in LOOKUPS[name] if v != ""]


def style_header(ws, ncols: int) -> None:
    for c in range(1, ncols + 1):
        cell = ws.cell(row=1, column=c)
        cell.font = HEADER_FONT
        cell.fill = HEADER_FILL
        cell.alignment = Alignment(vertical="center")


def add_table(ws, name: str, ncols: int, nrows: int, style: str = "TableStyleLight9") -> None:
    ref = f"A1:{get_column_letter(ncols)}{max(2, nrows + 1)}"
    table = Table(displayName=name, ref=ref)
    table.tableStyleInfo = TableStyleInfo(name=style, showRowStripes=True)
    ws.add_table(table)


def write_lookups_sheet(wb: Workbook) -> None:
    ws = wb.create_sheet("_Lookups")
    for idx, name in enumerate(LOOKUPS, start=1):
        values = lookup_values(name)
        letter = get_column_letter(idx)
        ws.cell(row=1, column=idx, value=name)
        for r, v in enumerate(values, start=2):
            ws.cell(row=r, column=idx, value=v)
        ws.column_dimensions[letter].width = max(14, len(name) + 2)
        ref = f"{quote_sheetname('_Lookups')}!${letter}$2:${letter}${len(values) + 1}"
        wb.defined_names[f"lk_{name}"] = DefinedName(f"lk_{name}", attr_text=ref)
    style_header(ws, len(LOOKUPS))
    ws.freeze_panes = "A2"


def write_model_sheet(wb: Workbook, model: type[SheetModel], stamp: str) -> int:
    ws = wb.create_sheet(model.SHEET)
    columns = model.columns()
    fields = model.model_fields

    for c, name in enumerate(columns, start=1):
        info = fields[name]
        cell = ws.cell(row=1, column=c, value=name)
        lk = field_lookup(info)
        note = f"{info.description or ''}\nType: {field_type_name(info)}"
        if info.is_required():
            note += " (required)"
        if lk:
            note += f"\nDropdown: {lk}"
        cell.comment = Comment(note, "schema", width=260, height=110)
        width = 60 if name in WIDE_COLUMNS else max(12, min(40, len(name) + 4))
        ws.column_dimensions[get_column_letter(c)].width = width

    # starter rows (validated through the model so seeds can never drift from the schema)
    seed_fn = SEEDS.get(model.SHEET)
    rows = [model(**r, created_at=stamp, updated_at=stamp) for r in seed_fn()] if seed_fn else []
    for r, row in enumerate(rows, start=2):
        data = row.model_dump()
        for c, name in enumerate(columns, start=1):
            ws.cell(row=r, column=c, value=to_cell(data[name]))

    style_header(ws, len(columns))
    ws.freeze_panes = "B2"
    add_table(ws, f"tbl_{model.SHEET}", len(columns), len(rows))

    for c, name in enumerate(columns, start=1):
        lk = field_lookup(fields[name])
        if not lk:
            continue
        letter = get_column_letter(c)
        dv = DataValidation(
            type="list", formula1=f"lk_{lk}", allow_blank=True, showErrorMessage=True,
            errorTitle="Not in the list",
            error=f"Choose a value from the list ({lk} on the _Lookups sheet).",
        )
        dv.add(f"{letter}2:{letter}{VALIDATION_ROWS + 1}")
        ws.add_data_validation(dv)
    return len(rows)


def write_schema_sheet(wb: Workbook, models: list[type[SheetModel]]) -> None:
    ws = wb.create_sheet("_Schema")
    headers = ["sheet", "column", "position", "type", "required", "dropdown",
               "allowed_values", "description", "example"]
    ws.append(headers)
    for model in models:
        for pos, name in enumerate(model.columns(), start=1):
            info = model.model_fields[name]
            lk = field_lookup(info)
            allowed = ""
            if lk:
                vals = lookup_values(lk)
                allowed = ", ".join(vals[:12]) + (" ..." if len(vals) > 12 else "")
            ex = field_example(info)
            ws.append([model.SHEET, name, pos, field_type_name(info),
                       "Y" if info.is_required() else "N", lk or "", allowed,
                       info.description or "", "" if ex is None else str(ex)])
    widths = [22, 26, 9, 10, 9, 22, 50, 70, 20]
    for i, w in enumerate(widths, start=1):
        ws.column_dimensions[get_column_letter(i)].width = w
    style_header(ws, len(headers))
    ws.freeze_panes = "C2"
    add_table(ws, "tbl_Schema", len(headers), ws.max_row - 1)


def write_about_sheet(wb: Workbook, key: str, models: list[type[SheetModel]],
                      counts: dict[str, int], stamp: str) -> None:
    ws = wb["_About"]
    ws["A1"] = f"{key}.xlsx"
    ws["A1"].font = Font(bold=True, size=16, color="1F2350")
    ws["A2"] = WORKBOOK_DESCRIPTIONS[key]
    ws["A3"] = f"Schema version {SCHEMA_VERSION} - generated {stamp} by scripts/build_workbooks.py"
    ws["A4"] = ("Rules: one row per record; keep the header row; do not rename sheets or columns "
                "(change backend/app/schema and rebuild instead); dates are ISO 8601 UTC text; "
                "yes/no columns use Y or N. Close Excel before the app or the daily run writes.")
    ws["A4"].alignment = Alignment(wrap_text=True, vertical="top")
    ws.row_dimensions[4].height = 48
    start = 6
    headers = ["sheet", "description", "id_column", "id_prefix", "columns", "starter_rows"]
    for c, h in enumerate(headers, start=1):
        ws.cell(row=start, column=c, value=h)
    for r, model in enumerate(models, start=start + 1):
        ws.cell(row=r, column=1, value=model.SHEET)
        ws.cell(row=r, column=2, value=model.DESCRIPTION)
        ws.cell(row=r, column=3, value=model.ID_FIELD or "")
        ws.cell(row=r, column=4, value=model.ID_PREFIX or "")
        ws.cell(row=r, column=5, value=len(model.columns()))
        ws.cell(row=r, column=6, value=counts.get(model.SHEET, 0))
    for c in range(1, len(headers) + 1):
        cell = ws.cell(row=start, column=c)
        cell.font, cell.fill = HEADER_FONT, HEADER_FILL
    for col_letter, w in zip("ABCDEF", [24, 90, 18, 11, 9, 12]):
        ws.column_dimensions[col_letter].width = w


def build_workbook(key: str, path: Path, stamp: str) -> dict[str, int]:
    models = WORKBOOK_MODELS[key]
    wb = Workbook()
    wb.active.title = "_About"
    counts = {m.SHEET: write_model_sheet(wb, m, stamp) for m in models}
    write_schema_sheet(wb, models)
    write_lookups_sheet(wb)
    write_about_sheet(wb, key, models, counts, stamp)
    wb.active = 0

    path.parent.mkdir(parents=True, exist_ok=True)
    atomic_save(wb, path)  # readers never see a half-written file
    return counts


def write_data_dictionary(path: Path, stamp: str) -> None:
    lines = [
        "# Data dictionary",
        "",
        f"Generated {stamp} from `backend/app/schema` (schema version {SCHEMA_VERSION}). "
        "Do not edit by hand: change the models and run `python -m scripts.build_workbooks --force`.",
        "",
    ]
    for key, models in WORKBOOK_MODELS.items():
        lines += [f"## {key}.xlsx", "", WORKBOOK_DESCRIPTIONS[key], ""]
        for model in models:
            id_note = f" ID: `{model.ID_FIELD}`" if model.ID_FIELD else ""
            if model.ID_PREFIX:
                id_note += f" (prefix `{model.ID_PREFIX}`)"
            lines += [f"### {model.SHEET}", "", f"{model.DESCRIPTION}{id_note}", "",
                      "| Column | Type | Req. | Dropdown | Description |",
                      "|---|---|---|---|---|"]
            for name in model.columns():
                info = model.model_fields[name]
                desc = (info.description or "").replace("|", "/")
                lines.append(f"| `{name}` | {field_type_name(info)} | "
                             f"{'Y' if info.is_required() else ''} | {field_lookup(info) or ''} | {desc} |")
            lines.append("")
    lines += ["## Dropdown lists", "", "| List | Values |", "|---|---|"]
    for name in LOOKUPS:
        lines.append(f"| `{name}` | {', '.join(lookup_values(name))} |")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--force", action="store_true", help="back up and rebuild existing workbooks")
    ap.add_argument("--out-dir", default=str(ROOT / "data"), help="where to write the workbooks")
    ap.add_argument("--backup-dir", default=None, help="default: <out-dir>/backups")
    ap.add_argument("--docs", default=str(ROOT / "docs" / "DATA_DICTIONARY.md"))
    args = ap.parse_args(argv)

    out_dir = Path(args.out_dir)
    backup_dir = Path(args.backup_dir) if args.backup_dir else out_dir / "backups"
    (out_dir / "raw").mkdir(parents=True, exist_ok=True)
    stamp = now_iso()

    for key in WORKBOOK_MODELS:
        path = out_dir / f"{key}.xlsx"
        if (out_dir / f"~${key}.xlsx").exists():
            print(f"STOP: {path.name} is open in Excel. Close it and run again.")
            return 1
        if path.exists() and not args.force:
            print(f"kept     {path} (already exists; use --force to rebuild)")
            continue
        if FileLock(path).owner():
            print(f"STOP: {path.name} is in use by the app or the daily run "
                  f"(lock file .{path.name}.lock). Stop it first.")
            return 1
        if path.exists():
            backup_dir.mkdir(parents=True, exist_ok=True)
            backup = backup_dir / f"{key}_{datetime.now():%Y%m%d-%H%M%S}.xlsx"
            shutil.copy2(path, backup)
            print(f"backup   {backup}")
        counts = build_workbook(key, path, stamp)
        seeded = sum(counts.values())
        print(f"built    {path} ({len(counts)} sheets, {seeded} starter rows)")

    write_data_dictionary(Path(args.docs), stamp)
    print(f"wrote    {args.docs}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
