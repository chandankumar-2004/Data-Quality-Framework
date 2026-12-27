# %% [1]
# Validation: map every injected defect to an outcome, and check the mapping is exact.
import sys
from dataclasses import asdict
from pathlib import Path

ROOT = Path.cwd()
if ROOT.name == "notebooks":
    ROOT = ROOT.parent
sys.path.insert(0, str(ROOT))

import pandas as pd

from src import defects as defects_module
from src import report
from src.config import load_rules
from src.db import get_connection, read_table
from src.engine import evaluate_all, failed_row_ids

TABLES = ("customers", "products", "orders", "order_items")
_, specs = load_rules(ROOT / "config" / "rules.yaml")
spec_by_id = {s.rule_id: s for s in specs}

# %% [2] inject and evaluate
connection = get_connection(ROOT / "data" / "dq.db")
clean = {name: read_table(connection, name) for name in TABLES}
connection.close()

mutated, defect_list = defects_module.inject(clean)
defects = pd.DataFrame([asdict(d) for d in defect_list])

masks = evaluate_all(specs, mutated)
failed_by_rule = {
    s.rule_id: set(failed_row_ids(masks[s.rule_id][0], mutated[s.table]))
    for s in specs
}
results = report.build_results_table(
    [
        {
            "rule_id": s.rule_id,
            "table": s.table,
            "category": s.category,
            "severity": s.severity,
            "failed_rows": len(failed_by_rule[s.rule_id]),
            "status": "PASS" if len(failed_by_rule[s.rule_id]) == 0 else "FAIL",
            "failed_row_ids": sorted(failed_by_rule[s.rule_id]),
        }
        for s in specs
    ],
    defects,
)

def _ints(value):
    if isinstance(value, (list, tuple, set)):
        return {int(v) for v in value}
    return {int(v) for v in str(value).split("|") if str(v).strip()}

def _strs(value):
    if isinstance(value, (list, tuple, set)):
        return {str(v) for v in value}
    return {v.strip() for v in str(value).split("|") if v.strip()}

# %% [3] per-defect outcome: right table, right row, right rule
def _detected(row):
    rows = _ints(row["row_id"])
    return any(
        spec_by_id[rule].table == row["table"]
        and bool(rows & failed_by_rule.get(rule, set()))
        for rule in _strs(row["expected_rule_ids"])
        if rule in spec_by_id
    )

defects["detected"] = defects.apply(_detected, axis=1)
print("detected:", int(defects["detected"].sum()), "of", len(defects))
print("missed:", defects.loc[~defects["detected"], "defect_id"].tolist())

# %% [4] false positives: (rule, table, row) that no defect claims
claimed = set()
for row in defects.itertuples():
    for rule in _strs(row.expected_rule_ids):
        for row_id in _ints(row.row_id):
            claimed.add((rule, row.table, row_id))

false_positives = sorted(
    (rule, spec_by_id[rule].table, row_id)
    for rule, rows in failed_by_rule.items()
    for row_id in rows
    if (rule, spec_by_id[rule].table, row_id) not in claimed
)
print("false positives:", len(false_positives), false_positives[:20])

# %% [5] the report file
totals = {name: len(df) for name, df in mutated.items()}
totals["rows"] = sum(totals.values())
print(report.build_validation_report(results, defects, totals))