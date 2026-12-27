"""Rule evaluation engine.

Each handler returns (failed_mask, total_rows). The runner turns the mask into
row_ids, which is the only stable row identity available: raw staging tables
carry no primary/unique/FK constraints on purpose, because a duplicate key is a
defect this layer must detect, not a constraint that would abort the load.
"""
from __future__ import annotations

import re
from typing import Any, Callable

import pandas as pd

from .config import RuleSpec

# ------------------------------------------------------------------ primitives

def _is_numeric(series: pd.Series) -> bool:
    return pd.api.types.is_numeric_dtype(series) and not pd.api.types.is_bool_dtype(series)

def _blank_mask(series: pd.Series) -> pd.Series:
    """True where a value is null, NaN, or whitespace-only."""
    if _is_numeric(series) or pd.api.types.is_datetime64_any_dtype(series):
        return series.isna()
    text = series.astype("string").str.strip()
    return series.isna() | text.eq("")

def _numeric(series: pd.Series) -> tuple[pd.Series, pd.Series]:
    """Return (values, unparseable_mask)."""
    if _is_numeric(series):
        return series.astype("float64"), pd.Series(False, index=series.index)
    values = pd.to_numeric(series.astype("string"), errors="coerce")
    unparseable = values.isna() & ~_blank_mask(series)
    return values, unparseable

def _dates(series: pd.Series) -> tuple[pd.Series, pd.Series]:
    """Return (datetimes, unparseable_mask). Requires a single consistent format."""
    if pd.api.types.is_datetime64_any_dtype(series):
        return series, pd.Series(False, index=series.index)
    values = pd.to_datetime(series.astype("string"), errors="coerce")
    unparseable = values.isna() & ~_blank_mask(series)
    return values, unparseable

def _bound(value: Any) -> Any:
    if value is None:
        return None
    if isinstance(value, bool):
        return float(value)
    if isinstance(value, (int, float)):
        return float(value)
    text = str(value).strip()
    try:
        return pd.to_datetime(text, errors="raise").normalize()
    except (ValueError, TypeError):
        return float(text.replace(",", ""))

def _compare(values: pd.Series, other: Any, operator: str) -> pd.Series:
    if operator == "lte":
        return values <= other
    if operator == "gte":
        return values >= other
    if operator == "lt":
        return values < other
    if operator == "gt":
        return values > other
    if operator == "eq":
        return values == other
    if operator == "neq":
        return values != other
    raise ValueError(f"unsupported operator: {operator}")

def _date_like(series: pd.Series) -> bool:
    if pd.api.types.is_datetime64_any_dtype(series):
        return True
    if _is_numeric(series):
        return False
    present = series.notna()
    if not present.any():
        return False
    parsed = pd.to_datetime(series[present].astype("string"), errors="coerce")
    return float(parsed.notna().mean()) >= 0.9

def _parse_pair(left: pd.Series, right: pd.Series) -> tuple[pd.Series, pd.Series]:
    """Coerce two comparison sides to a common type."""
    left_dates = _date_like(left)
    right_dates = _date_like(right)

    if left_dates and right_dates:
        return _dates(left)[0], _dates(right)[0]
    if left_dates != right_dates:
        raise ValueError(
            "consistency rule compares a date column with a non-date column; "
            "that needs an explicit transform in the rule definition"
        )
    if _is_numeric(left) and _is_numeric(right):
        return left.astype("float64"), right.astype("float64")
    return _numeric(left)[0], _numeric(right)[0]

# ------------------------------------------------------------------ handlers

def _check_completeness(spec: RuleSpec, tables: dict[str, pd.DataFrame]) -> tuple[pd.Series, int]:
    df = tables[spec.table]
    return _blank_mask(df[spec.column]), len(df)

def _check_uniqueness(spec: RuleSpec, tables: dict[str, pd.DataFrame]) -> tuple[pd.Series, int]:
    df = tables[spec.table]
    columns = spec.params.get("columns") or [spec.column]
    if isinstance(columns, str):
        columns = [columns]
    duplicated = df.duplicated(subset=columns, keep=False)
    if spec.params.get("ignore_nulls", True):
        duplicated = duplicated & ~df[columns].isna().any(axis=1)
    return duplicated, len(df)

def _check_range(spec: RuleSpec, tables: dict[str, pd.DataFrame]) -> tuple[pd.Series, int]:
    df = tables[spec.table]
    column = spec.column
    assert column is not None
    if spec.params.get("value_type") == "datetime":
        values, unparseable = _dates(df[column])
    else:
        values, unparseable = _numeric(df[column])
    failed = unparseable
    low = spec.params.get("min")
    high = spec.params.get("max")
    if low is not None:
        failed = failed | (values.notna() & ~_compare(values, _bound(low), "gte"))
    if high is not None:
        failed = failed | (values.notna() & ~_compare(values, _bound(high), "lte"))
    if not spec.params.get("exclude_nulls", True):
        failed = failed | _blank_mask(df[column])
    return failed, len(df)

def _check_allowed_values(spec: RuleSpec, tables: dict[str, pd.DataFrame]) -> tuple[pd.Series, int]:
    df = tables[spec.table]
    column = spec.column
    assert column is not None
    allowed = spec.params.get("allowed_values") or []
    if not allowed:
        raise ValueError(f"rule {spec.rule_id} has no allowed_values")
    case_sensitive = bool(spec.params.get("case_sensitive", False))
    if case_sensitive:
        allowed_set = {str(v).strip() for v in allowed}
        values = df[column].astype("string").str.strip()
    else:
        allowed_set = {str(v).strip().lower() for v in allowed}
        values = df[column].astype("string").str.strip().str.lower()
    failed = ~values.isin(allowed_set)
    if spec.params.get("exclude_nulls", True):
        failed = failed & df[column].notna() & ~_blank_mask(df[column])
    return failed, len(df)

def _check_pattern(spec: RuleSpec, tables: dict[str, pd.DataFrame]) -> tuple[pd.Series, int]:
    df = tables[spec.table]
    column = spec.column
    assert column is not None
    pattern = spec.params.get("regex")
    if not pattern:
        raise ValueError(f"rule {spec.rule_id} has no regex")
    re.compile(pattern)
    values = df[column].astype("string")
    failed = ~values.str.fullmatch(pattern, na=False)
    if spec.params.get("exclude_nulls", True):
        failed = failed & ~_blank_mask(df[column])
    return failed.fillna(False).astype(bool), len(df)

def _check_referential_integrity(spec: RuleSpec, tables: dict[str, pd.DataFrame]) -> tuple[pd.Series, int]:
    df = tables[spec.table]
    column = spec.column
    assert column is not None
    ref_table = spec.params.get("ref_table")
    ref_column = spec.params.get("ref_column")
    if not ref_table or not ref_column:
        raise ValueError(f"rule {spec.rule_id} needs ref_table and ref_column")
    reference = set(tables[ref_table][ref_column].dropna().astype("string"))
    child = df[column].astype("string")
    failed = ~child.isin(reference)
    if spec.params.get("exclude_nulls", True):
        failed = failed & ~_blank_mask(df[column])
    return failed, len(df)

def _check_consistency(spec: RuleSpec, tables: dict[str, pd.DataFrame]) -> tuple[pd.Series, int]:
    params = spec.params
    left = params.get("left") or {}
    right = params.get("right") or {}
    if not left or not right:
        raise ValueError(f"rule {spec.rule_id} needs 'left' and 'right' definitions")

    operator = params.get("operator", "eq")
    driving = tables[spec.table]
    left_column = left.get("column") or spec.column
    assert left_column is not None

    right_table = right.get("table", spec.table)
    right_column = right.get("column")
    if right_column is None:
        raise ValueError(f"rule {spec.rule_id} is missing right.column")

    left_values = driving[left_column]

    if "left_key" in right or "right_key" in right:
        left_key = right.get("left_key", spec.column)
        right_key = right.get("right_key", right_column)
        ref = tables[right_table].drop_duplicates(subset=[right_key]).copy()
        ref[right_key] = ref[right_key].astype("string")
        lookup = ref.set_index(right_key)[right_column]
        right_values = driving[left_key].astype("string").map(lookup)
        if right_values.notna().sum() == 0:
            return pd.Series(False, index=driving.index), len(driving)
        left_parsed, right_parsed = _parse_pair(left_values, right_values)
        # operator describes the PASS condition, so failure is its negation
        passed = _compare(left_parsed, right_parsed, operator)
        failed = right_values.notna() & left_parsed.notna() & ~passed.fillna(False)
        return failed.fillna(False).astype(bool), len(driving)

    if right_table != spec.table:
        raise ValueError(
            f"rule {spec.rule_id}: row-wise comparison requires right.table == "
            f"'{spec.table}', or declare left_key/right_key for a join"
        )
    right_values = tables[right_table][right_column]
    left_parsed, right_parsed = _parse_pair(left_values, right_values)
    passed = _compare(left_parsed, right_parsed, operator)
    tolerance = spec.params.get("tolerance", 0)
    if tolerance and pd.api.types.is_numeric_dtype(left_parsed):
        passed = passed | ((left_parsed - right_parsed).abs() <= tolerance)
    failed = left_parsed.notna() & right_parsed.notna() & ~passed.fillna(False)
    return failed.fillna(False).astype(bool), len(driving)

# ------------------------------------------------------------------ dispatch

Handler = Callable[[RuleSpec, dict[str, pd.DataFrame]], tuple[pd.Series, int]]

HANDLERS: dict[str, Handler] = {
    "completeness": _check_completeness,
    "uniqueness": _check_uniqueness,
    "range": _check_range,
    "allowed_values": _check_allowed_values,
    "pattern": _check_pattern,
    "referential_integrity": _check_referential_integrity,
    "consistency": _check_consistency,
}

def evaluate_all(specs: list[RuleSpec], tables: dict[str, pd.DataFrame]) -> dict[str, tuple[pd.Series, int]]:
    """Evaluate every rule; raises on the first misconfigured rule."""
    results: dict[str, tuple[pd.Series, int]] = {}
    for spec in specs:
        handler = HANDLERS.get(spec.category)
        if handler is None:
            raise KeyError(f"no handler for category '{spec.category}' ({spec.rule_id})")
        results[spec.rule_id] = handler(spec, tables)
    return results

def failed_row_ids(mask: pd.Series, frame: pd.DataFrame) -> list[int]:
    return [int(v) for v in frame.loc[mask, "row_id"]]