"""Orchestration: load -> profile -> baseline -> inject -> validate -> report."""
from __future__ import annotations

import argparse
import shutil
from dataclasses import asdict
from pathlib import Path

import pandas as pd

from . import defects as defects_module
from . import report
from .config import load_rules
from .dataset import build_tables
from .db import get_connection, load_csv, read_table
from .engine import evaluate_all, failed_row_ids

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = PROJECT_ROOT / "data"
OUTPUT_DIR = PROJECT_ROOT / "outputs"
BACKUP_DIR = DATA_DIR / "backup"
DB_PATH = DATA_DIR / "dq.db"

TABLES = ("customers", "products", "orders", "order_items")

def _build_data_if_needed(force: bool = False) -> bool:
    raw = DATA_DIR / "raw"
    if not force and all((raw / f"{name}.csv").is_file() for name in TABLES):
        return False
    build_tables(DATA_DIR)
    return True

def _backup() -> None:
    BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    for name in TABLES:
        source = DATA_DIR / "raw" / f"{name}.csv"
        target = BACKUP_DIR / f"{name}_backup.csv"
        if source.exists() and not target.exists():
            shutil.copy2(source, target)

def _load() -> dict[str, pd.DataFrame]:
    connection = get_connection(DB_PATH)
    try:
        for name in TABLES:
            load_csv(connection, name, pd.read_csv(DATA_DIR / "raw" / f"{name}.csv"))
        return {name: read_table(connection, name) for name in TABLES}
    finally:
        connection.close()

def _evaluate(specs, tables) -> list[dict]:
    masks = evaluate_all(specs, tables)
    rows = []
    for spec in specs:
        mask, total = masks[spec.rule_id]
        allowed = int(spec.params.get("max_duplicate_rows", 0)) if spec.category == "uniqueness" else 0
        failed_count = int(mask.sum())
        rows.append({
            "rule_id": spec.rule_id,
            "rule_name": spec.name,
            "category": spec.category,
            "table": spec.table,
            "column": spec.column or "",
            "severity": spec.severity,
            "threshold": spec.threshold,
            "status": "FAIL" if failed_count > allowed else "PASS",
            "total_rows": total,
            "failed_rows": failed_count,
            "failure_rate_pct": round(100 * failed_count / total, 4) if total else 0.0,
            "failed_row_ids": failed_row_ids(mask, tables[spec.table]),
            "sample_row_ids": failed_row_ids(mask, tables[spec.table])[:20],
        })
    return rows

def run(args: argparse.Namespace) -> int:
    _, specs = load_rules(args.rules)
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    generated = _build_data_if_needed(force=getattr(args, "regenerate", False))
    if generated:
        print(f"Generated synthetic dataset in {DATA_DIR / 'raw'}")
    _backup()

    clean = _load()
    print(f"Loaded {sum(len(df) for df in clean.values())} staging rows across {len(clean)} tables")

    profile = report.build_profile_report(clean)
    report.write_csv(profile, OUTPUT_DIR / "profile_report.csv")
    print(f"profile_report.csv: {len(profile)} columns profiled")

    baseline_rows = _evaluate(specs, clean)
    pd.DataFrame(baseline_rows).drop(columns=["failed_row_ids"], errors="ignore").to_csv(
        OUTPUT_DIR / "baseline_results.csv", index=False
    )
    print(f"baseline_results.csv: {sum(1 for r in baseline_rows if r['status'] == 'FAIL')} rules failing on clean data")

    if args.skip_injection:
        mutated, defects_frame = clean, pd.DataFrame()
    else:
        mutated, defect_list = defects_module.inject(clean)
        defects_frame = pd.DataFrame([asdict(d) for d in defect_list])
        report.write_csv(defects_frame, DATA_DIR / "injected_defects.csv")
        for name, frame in mutated.items():
            frame.to_csv(DATA_DIR / "raw" / f"{name}_injected.csv", index=False)
        print(f"Injected {len(defect_list)} defects")

    result_rows = _evaluate(specs, mutated)
    results = report.build_results_table(result_rows, defects_frame if not defects_frame.empty else None)
    report.write_csv(results, OUTPUT_DIR / "dq_results.csv")

    detail = [
        {"rule_id": row["rule_id"], "table": row["table"], "row_id": row_id}
        for row in result_rows
        for row_id in row["failed_row_ids"]
    ]
    pd.DataFrame(detail, columns=["rule_id", "table", "row_id"]).to_csv(
        OUTPUT_DIR / "failed_rows_detail.csv", index=False
    )

    if defects_frame.empty:
        print("No defects injected (--skip-injection); validation section skipped.")
    else:
        totals = {name: len(df) for name, df in mutated.items()}
        totals["rows"] = sum(totals.values())
        text = report.build_validation_report(results, defects_frame, totals)
        (OUTPUT_DIR / "validation_report.md").write_text(text, encoding="utf-8")
        print(f"validation_report.md written to {OUTPUT_DIR / 'validation_report.md'}")

    report.write_excel(
        OUTPUT_DIR / "dq_report.xlsx",
        {
            "profile": profile,
            "dq_results": results.drop(columns=["failed_row_ids"], errors="ignore"),
            "baseline": pd.DataFrame(baseline_rows).drop(columns=["failed_row_ids"], errors="ignore"),
            "defects": defects_frame,
        },
    )
    print(f"Wrote outputs to {OUTPUT_DIR}")
    return 0