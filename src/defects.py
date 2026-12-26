"""Inject a controlled set of defects and record ground truth.

Ground truth is the reason this project proves anything: 20 known-bad changes
let you report detected / missed / false-positive counts from real output.

Design rule: a duplicate-key defect is created by APPENDING a copy that carries
the colliding key, not by renaming an existing row. Renaming would orphan that
row's children (its order_items), which would fabricate foreign-key failures
that have nothing to do with the defect being tested. Ground truth is built from
the exact rows touched, so this kind of collateral damage would show up as a
false positive rather than hiding.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

import pandas as pd

@dataclass
class Defect:
    defect_id: str
    table: str
    row_id: str            # pipe-separated surrogate row_ids; multi-row defects list all
    column: str
    defect_type: str
    old_value: str
    new_value: str
    expected_rule_ids: str
    note: str

def _mutate(
    df: pd.DataFrame, key: dict[str, Any], changes: dict[str, Any]
) -> list[int]:
    """Apply changes to the single row matching `key`, return its row_ids."""
    mask = pd.Series(True, index=df.index)
    for column, value in key.items():
        mask &= df[column].astype("string").eq(str(value))
    matches = df[mask]
    if len(matches) != 1:
        raise LookupError(f"expected exactly 1 row for {key}, found {len(matches)}")
    for column, value in changes.items():
        df.loc[matches.index, column] = value
    return [int(v) for v in matches["row_id"]]

def _append_duplicate(
    df: pd.DataFrame,
    duplicate_column: str,
    duplicate_value: str,
    id_column: str,
    new_id: str,
) -> tuple[pd.DataFrame, list[int]]:
    """Append a copy of the row identified by `duplicate_value` that carries the
    same duplicate key but a fresh `id_column` value."""
    source = df[df[duplicate_column].astype("string").eq(duplicate_value)]
    if len(source) != 1:
        raise LookupError(
            f"expected 1 row with {duplicate_column}={duplicate_value}, found {len(source)}"
        )
    new_row_id = int(df["row_id"].max()) + 1
    copy = source.iloc[[0]].copy()
    copy["row_id"] = [new_row_id]
    copy[id_column] = new_id
    updated = pd.concat([df, copy], ignore_index=True)
    return updated, [new_row_id, int(source.iloc[0]["row_id"])]

def inject(tables: dict[str, pd.DataFrame]) -> tuple[dict[str, pd.DataFrame], list[Defect]]:
    mutated = {name: frame.copy(deep=True) for name, frame in tables.items()}
    defects: list[Defect] = []

    def record(defect_id, table, row_ids, column, dtype, old, new, rules, note):
        defects.append(Defect(
            defect_id=defect_id,
            table=table,
            row_id="|".join(str(v) for v in row_ids),
            column=column,
            defect_type=dtype,
            old_value=str(old),
            new_value=str(new),
            expected_rule_ids="|".join(rules),
            note=note,
        ))

    # ---------------- completeness (3) ----------------
    rows = _mutate(mutated["customers"], {"customer_id": "CUST00101"}, {"email": None})
    record("D01", "customers", rows, "email", "null_email", "user00101@example.com", "NULL",
           ["C-002"], "Null contact email.")

    rows = _mutate(mutated["orders"], {"order_id": "ORD0000501"}, {"total_amount": None})
    record("D02", "orders", rows, "total_amount", "null_total", "<numeric>", "NULL",
           ["C-006"], "Null order total.")

    rows = _mutate(mutated["order_items"], {"item_id": "ITM0000201"}, {"quantity": None})
    record("D03", "order_items", rows, "quantity", "null_quantity", "<int>", "NULL",
           ["C-005"], "Null line quantity (nulls are excluded from R-002 by design).")

    # ---------------- uniqueness (3) ----------------
    mutated["customers"], rows = _append_duplicate(
        mutated["customers"],
        duplicate_column="email",
        duplicate_value="user00202@example.com",
        id_column="customer_id",
        new_id="CUST90001",
    )
    record("D04", "customers", rows, "email", "duplicate_email",
           "user00202@example.com", "user00202@example.com (second row)", ["U-001"],
           "Duplicate customer record carrying the same email.")

    mutated["orders"], rows = _append_duplicate(
        mutated["orders"],
        duplicate_column="order_id",
        duplicate_value="ORD0000702",
        id_column="order_id",
        new_id="ORD0000702",
    )
    record("D05", "orders", rows, "order_id", "duplicate_order_id",
           "ORD0000702", "ORD0000702 (second row)", ["U-002"], "Duplicate order record.")

    mutated["order_items"], rows = _append_duplicate(
        mutated["order_items"],
        duplicate_column="item_id",
        duplicate_value="ITM0000102",
        id_column="item_id",
        new_id="ITM0000102",
    )
    record("D06", "order_items", rows, "item_id", "duplicate_item_id",
           "ITM0000102", "ITM0000102 (second row)", ["U-003"], "Duplicate line-item record.")

    # ---------------- range / value validity ----------------
    rows = _mutate(mutated["orders"], {"order_id": "ORD0000801"}, {"total_amount": -100.00})
    record("D07", "orders", rows, "total_amount", "negative_amount", "<numeric>", "-100.00",
           ["R-001", "K-001"], "Negative order total. K-001 also flags this row because "
           "the discount is not <= a negative total; that is a genuine secondary "
           "signal, so it is listed as expected rather than counted a false positive.")

    rows = _mutate(mutated["orders"], {"order_id": "ORD0000802"}, {"discount_amount": 999999.00})
    record("D08", "orders", rows, "discount_amount", "discount_exceeds_total", "<numeric>", "999999.00",
           ["K-001"], "Discount greater than the order total.")

    rows = _mutate(mutated["customers"], {"customer_id": "CUST00301"}, {"email": "invalid-email"})
    record("D09", "customers", rows, "email", "invalid_email_format", "user00301@example.com",
           "invalid-email", ["P-001"], "Email with no @ or domain (still non-null, so C-002 passes).")

    rows = _mutate(mutated["order_items"], {"item_id": "ITM0000202"}, {"quantity": 0})
    record("D10", "order_items", rows, "quantity", "non_positive_quantity", "<int>", "0",
           ["R-002"], "Zero quantity.")

    rows = _mutate(mutated["orders"], {"order_id": "ORD0000803"}, {"status": "Unknown"})
    record("D11", "orders", rows, "status", "invalid_status", "Completed", "Unknown",
           ["A-001"], "Status outside the agreed domain.")

    rows = _mutate(mutated["customers"], {"customer_id": "CUST00302"}, {"country": "XYZ"})
    record("D12", "customers", rows, "country", "invalid_country", "IN", "XYZ",
           ["A-004"], "Country code outside the supported list.")

    rows = _mutate(mutated["orders"], {"order_id": "ORD0000804"}, {"order_date": "2027-03-15"})
    record("D13", "orders", rows, "order_date", "future_order_date", "<date>", "2027-03-15",
           ["R-003"], "Order dated after the reference date (timeliness).")

    # ---------------- referential integrity ----------------
    rows = _mutate(mutated["orders"], {"order_id": "ORD0000901"}, {"customer_id": "CUST99999"})
    record("D14", "orders", rows, "customer_id", "orphan_customer", "<fk>", "CUST99999",
           ["RI-001"], "Order references a non-existent customer. K-002 must NOT also "
           "flag it: an unmatched join key is unknown, not inconsistent.")

    rows = _mutate(mutated["order_items"], {"item_id": "ITM0000203"}, {"product_id": "PRD99999"})
    record("D15", "order_items", rows, "product_id", "orphan_product", "<fk>", "PRD99999",
           ["RI-002"], "Line item references a non-existent product.")

    rows = _mutate(mutated["order_items"], {"item_id": "ITM0000204"}, {"order_id": "ORD999999"})
    record("D16", "order_items", rows, "order_id", "orphan_order", "<fk>", "ORD999999",
           ["RI-003"], "Line item references a non-existent order.")

    # ---------------- consistency ----------------
    # One root cause, many affected rows: push the busiest customer's signup date
    # past all their orders, so every one of those orders fails K-002. Ground
    # truth lists the ORDER rows, because K-002 runs on orders; the customer row
    # is the root cause, not a failing row.
    top_customer = mutated["orders"]["customer_id"].value_counts().idxmax()
    _mutate(mutated["customers"], {"customer_id": top_customer}, {"signup_date": "2027-01-01"})
    affected = [
        int(v) for v in mutated["orders"][
            mutated["orders"]["customer_id"].astype("string").eq(str(top_customer))
        ]["row_id"]
    ]
    record("D17", "orders", affected, "signup_date", "order_before_signup", "<date>", "2027-01-01",
           ["K-002"],
           f"Customer {top_customer} signup date moved after their {len(affected)} "
           "order(s); each such order fails K-002. Root cause is one customer row, "
           "impact is many order rows.")

    rows = _mutate(mutated["orders"], {"order_id": "ORD0001401"}, {"payment_method": "Bitcoin"})
    record("D18", "orders", rows, "payment_method", "invalid_payment_method", "Card", "Bitcoin",
           ["A-003"], "Payment method outside the agreed domain.")

    rows = _mutate(mutated["customers"], {"customer_id": "CUST00303"}, {"loyalty_points": -25})
    record("D19", "customers", rows, "loyalty_points", "negative_loyalty_points", "<int>", "-25",
           ["R-004"], "Negative loyalty points.")

    rows = _mutate(mutated["order_items"], {"item_id": "ITM0000205"}, {"unit_price": None})
    record("D20", "order_items", rows, "unit_price", "null_unit_price", "<numeric>", "NULL",
           ["C-007"], "Null line unit price.")

    return mutated, defects

def write_ground_truth(defects: list[Defect], path: str | Path) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    pd.DataFrame([asdict(d) for d in defects]).to_csv(path, index=False)
    return path