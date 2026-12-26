"""Output writers: CSV, Markdown and Excel."""
from __future__ import annotations

from pathlib import Path
from typing import Iterable

import pandas as pd

def write_csv(frame: pd.DataFrame, path: str | Path) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    frame.to_csv(path, index=False)
    return path

def build_profile_report(tables: dict[str, pd.DataFrame]) -> pd.DataFrame:
    rows: list[dict] = []
    for table, frame in tables.items():
        for column in frame.columns:
            series = frame[column]
            non_null = int(series.notna().sum())
            row = {
                "table": table,
                "column": column,
                "dtype": str(series.dtype),
                "non_null": non_null,
                "null_count": int(series.isna().sum()),
                "null_pct": round(100 * (1 - non_null / len(frame)), 4) if len(frame) else 0.0,
                "distinct": int(series.nunique(dropna=True)),
                "min": "",
                "max": "",
                "mean": "",
                "example": "",
            }
            if pd.api.types.is_numeric_dtype(series) and not pd.api.types.is_bool_dtype(series):
                if series.notna().any():
                    row["min"] = round(float(series.min()), 4)
                    row["max"] = round(float(series.max()), 4)
                    row["mean"] = round(float(series.mean()), 4)
            elif pd.api.types.is_datetime64_any_dtype(series):
                if series.notna().any():
                    row["min"] = str(series.min().date())
                    row["max"] = str(series.max().date())
            else:
                sample = series.dropna()
                row["example"] = str(sample.iloc[0])[:60] if len(sample) else ""
            rows.append(row)
    return pd.DataFrame(rows)

def _row_id_set(raw: object) -> set[int]:
    """Parse row ids from a list (engine output) or a pipe-separated string
    (ground truth). Never substring-match: '101' inside '1012' is not a hit."""
    if raw is None:
        return set()
    if isinstance(raw, (list, tuple, set)):
        return {int(v) for v in raw}
    text = str(raw).strip()
    if text in ("", "nan", "None", "[]"):
        return set()
    return {int(part) for part in text.split("|") if str(part).strip()}

# A failure is identified by (table, rule_id, row_id). row_id alone is NOT
# unique: it restarts at 1 in every table, so matching on row_id only would
# let a customers failure "detect" an unrelated orders defect.
FailureKey = tuple[str, str, int]

def _expected_keys(defects: pd.DataFrame) -> set[FailureKey]:
    keys: set[FailureKey] = set()
    for _, defect in defects.iterrows():
        rules = [r for r in str(defect["expected_rule_ids"]).split("|") if r]
        for rule_id in rules:
            for row_id in _row_id_set(defect["row_id"]):
                keys.add((str(defect["table"]), rule_id, row_id))
    return keys

def _failed_keys(results: pd.DataFrame) -> set[FailureKey]:
    keys: set[FailureKey] = set()
    for _, row in results.iterrows():
        for row_id in _row_id_set(row["failed_row_ids"]):
            keys.add((str(row["table"]), str(row["rule_id"]), row_id))
    return keys

def build_results_table(
    results: Iterable[dict], defects: pd.DataFrame | None = None
) -> pd.DataFrame:
    frame = pd.DataFrame(list(results))
    if frame.empty:
        return frame
    if defects is not None and not defects.empty:
        expected = _expected_keys(defects)
        in_gt, false_pos = [], []
        for _, row in frame.iterrows():
            ids = _row_id_set(row["failed_row_ids"])
            hits = sum(
                1 for row_id in ids
                if (str(row["table"]), str(row["rule_id"]), row_id) in expected
            )
            in_gt.append(hits)
            false_pos.append(len(ids) - hits)
        frame["failed_rows_in_ground_truth"] = in_gt
        frame["false_positive_rows"] = false_pos
    return frame

def build_validation_report(
    results: pd.DataFrame, defects: pd.DataFrame, totals: dict[str, int]
) -> str:
    """Per-defect and per-rule outcomes derived from the same failed_row_ids the
    engine produced - no hand-typed counts anywhere."""
    expected = _expected_keys(defects)
    failed = _failed_keys(results)
    false_positives = sorted(failed - expected)

    missed: list[str] = []
    outcomes: dict[str, str] = {}
    for _, defect in defects.sort_values("defect_id").iterrows():
        rules = [r for r in str(defect["expected_rule_ids"]).split("|") if r]
        keys = {
            (str(defect["table"]), rule_id, row_id)
            for rule_id in rules
            for row_id in _row_id_set(defect["row_id"])
        }
        detected = bool(keys & failed)
        outcomes[defect["defect_id"]] = "DETECTED" if detected else "MISSED"
        if not detected:
            missed.append(defect["defect_id"])

    lines = [
        "# Validation Report",
        "",
        "## Headline numbers",
        "",
        f"- Injected defects: **{len(defects)}**",
        f"- Detected: **{len(defects) - len(missed)}**",
        f"- Missed: **{len(missed)}**",
        f"- False-positive failures: **{len(false_positives)}**",
        f"- Staging rows: {totals.get('rows', 'n/a')}",
        "",
        "## Per-defect outcome",
        "",
        "| Defect | Type | Table | Row(s) | Expected rule | Outcome |",
        "|---|---|---|---|---|---|",
    ]

    for _, defect in defects.sort_values("defect_id").iterrows():
        row_ids = _row_id_set(defect["row_id"])
        lines.append(
            f"| {defect['defect_id']} | {defect['defect_type']} | {defect['table']} | "
            f"{', '.join(str(v) for v in sorted(row_ids))} | {defect['expected_rule_ids']} | "
            f"{outcomes[defect['defect_id']]} |"
        )

    lines += [
        "",
        "## Per-rule outcome",
        "",
        "| Rule | Category | Severity | Failed rows | In ground truth | False positives | Status |",
        "|---|---|---|---|---|---|---|",
    ]
    for _, row in results.sort_values("rule_id").iterrows():
        lines.append(
            f"| {row['rule_id']} | {row['category']} | {row['severity']} | {row['failed_rows']} | "
            f"{row.get('failed_rows_in_ground_truth', 0)} | {row.get('false_positive_rows', 0)} | {row['status']} |"
        )

    lines += ["", "## Reading this honestly", ""]
    if missed:
        lines.append("Missed defects: " + ", ".join(missed) + ". Each one is a rule gap to fix, not a rounding error.")
    else:
        lines.append("No missed defects on this 20-defect set. That is a good demo result, not a guarantee for unseen data.")
    if false_positives:
        shown = ", ".join(f"{t}/{r}/row {i}" for t, r, i in false_positives[:100])
        lines.append("False-positive failures (table/rule/row): " + shown + ".")
    else:
        lines.append("No false positives. Note that a clean baseline plus a clean injection set cannot show how rules behave on naturally messy data - the null city and null loyalty points are the natural noise, and no rule claims them.")
    lines += [
        "",
        "## Limitations of this validation",
        "",
        "- The injection set is fixed and small (20 defects). A clean run on it proves the",
        "  rules fire on known-bad rows; it does not prove the rules are complete.",
        "- A defect counts as detected when an expected rule fails on one of its rows in",
        "  the same table. Matching is by (table, rule, row_id), never row_id alone.",
        "- False positives are failures with no matching injected defect. A row that is",
        "  genuinely wrong but not in the injection set would count as a false positive.",
    ]
    return "\n".join(lines)

def write_excel(path: str | Path, sheets: dict[str, pd.DataFrame]) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with pd.ExcelWriter(path, engine="openpyxl") as writer:
        for name, frame in sheets.items():
            safe = frame.copy()
            for column in safe.columns:
                safe[column] = safe[column].map(
                    lambda v: "|".join(str(x) for x in v)
                    if isinstance(v, (list, tuple, set)) else v
                )
            safe.to_excel(writer, sheet_name=name[:31], index=False)
    return path