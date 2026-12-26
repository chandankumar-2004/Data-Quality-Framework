"""Fast, deterministic tests: the engine must behave correctly on tiny fixtures
so rule logic is verified independently of the 2500-row synthetic dataset."""
from pathlib import Path

import pytest

from src.config import load_rules
from src.engine import evaluate_all, failed_row_ids

RULES = Path(__file__).resolve().parents[1] / "config" / "rules.yaml"

def _df(rows):
    import pandas as pd
    return pd.DataFrame(rows)

def _tables(**overrides):
    """Minimal fixture with the columns the rules touch."""
    base = {
        "customers": _df([
            {"row_id": 1, "customer_id": "C1", "email": "a@example.com", "signup_date": "2023-01-01",
             "country": "IN", "loyalty_points": 100},
            {"row_id": 2, "customer_id": "C2", "email": "b@example.com", "signup_date": "2023-02-01",
             "country": "US", "loyalty_points": None},
        ]),
        "products": _df([
            {"row_id": 1, "product_id": "P1", "unit_price": 10.0},
        ]),
        "orders": _df([
            {"row_id": 1, "order_id": "ORD0000001", "customer_id": "C1", "order_date": "2023-03-01",
             "status": "Completed", "channel": "Web", "payment_method": "Card",
             "total_amount": 100.0, "discount_amount": 10.0},
            {"row_id": 2, "order_id": "ORD0000002", "customer_id": "C2", "order_date": "2023-04-01",
             "status": "Pending", "channel": "Store", "payment_method": "UPI",
             "total_amount": 50.0, "discount_amount": 0.0},
        ]),
        "order_items": _df([
            {"row_id": 1, "item_id": "ITM0000001", "order_id": "ORD0000001",
             "product_id": "P1", "quantity": 2, "unit_price": 10.0, "line_total": 20.0},
        ]),
    }
    base.update(overrides)
    return base

@pytest.fixture(scope="module")
def specs():
    _, loaded = load_rules(RULES)
    return {spec.rule_id: spec for spec in loaded}

def _failed(specs, tables, rule_id):
    spec = specs[rule_id]
    masks = evaluate_all([spec], tables)
    mask, total = masks[rule_id]
    assert len(mask) == total
    return failed_row_ids(mask, tables[spec.table])

def test_completeness_detects_null_email(specs):
    tables = _tables()
    tables["customers"].loc[1, "email"] = None
    assert _failed(specs, tables, "C-002") == [2]

def test_null_quantity_trips_completeness_not_range(specs):
    """A null quantity must trip C-005, not R-002 - nulls are excluded from range checks."""
    tables = _tables()
    tables["order_items"].loc[0, "quantity"] = None
    assert _failed(specs, tables, "C-005") == [1]
    assert _failed(specs, tables, "R-002") == []

def test_uniqueness_flags_both_members_of_duplicate(specs):
    import pandas as pd
    tables = _tables()
    duplicate = tables["customers"].iloc[[0]].assign(row_id=3, customer_id="C3")
    tables["customers"] = pd.concat([tables["customers"], duplicate], ignore_index=True)
    assert _failed(specs, tables, "U-001") == [1, 3]

def test_negative_total_detected(specs):
    tables = _tables()
    tables["orders"].loc[0, "total_amount"] = -1.0
    assert _failed(specs, tables, "R-001") == [1]

def test_discount_exceeding_total_detected(specs):
    tables = _tables()
    tables["orders"].loc[0, "discount_amount"] = 9999.0
    assert _failed(specs, tables, "K-001") == [1]

def test_order_before_signup_detected(specs):
    tables = _tables()
    # only C1's signup moves, so only C1's order (row 1) may fail
    tables["customers"].loc[0, "signup_date"] = "2023-06-01"
    assert _failed(specs, tables, "K-002") == [1]

def test_orphan_fk_without_consistency_false_alarm(specs):
    """An unmatched join key must fail RI-001 and must NOT be reported by K-002."""
    tables = _tables()
    tables["orders"].loc[0, "customer_id"] = "C99999"
    assert _failed(specs, tables, "RI-001") == [1]
    assert _failed(specs, tables, "K-002") == []

def test_referential_integrity_on_order_items(specs):
    tables = _tables()
    tables["order_items"].loc[0, "product_id"] = "P999"
    assert _failed(specs, tables, "RI-002") == [1]

def test_pattern_rejects_invalid_email(specs):
    tables = _tables()
    tables["customers"].loc[0, "email"] = "not-an-email"
    assert _failed(specs, tables, "P-001") == [1]

def test_future_order_date_detected(specs):
    tables = _tables()
    tables["orders"].loc[0, "order_date"] = "2027-03-15"
    assert _failed(specs, tables, "R-003") == [1]

def test_allowed_values_rejects_unknown_status(specs):
    tables = _tables()
    tables["orders"].loc[0, "status"] = "Unknown"
    assert _failed(specs, tables, "A-001") == [1]

def test_config_rejects_unknown_category(tmp_path):
    broken = RULES.read_text(encoding="utf-8").replace(
        "category: completeness", "category: not_a_category", 1
    )
    path = tmp_path / "bad.yaml"
    path.write_text(broken, encoding="utf-8")
    with pytest.raises(Exception):
        load_rules(path)