# %% [1]
# Run checks on clean data and on injected data, side by side.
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

# %% [2] clean baseline
connection = get_connection(ROOT / "data" / "dq.db")
clean = {name: read_table(connection, name) for name in TABLES}
connection.close()

clean_masks = evaluate_all(specs, clean)
baseline = pd.DataFrame([
    {
        "rule_id": s.rule_id,
        "category": s.category,
        "severity": s.severity,
        "failed_rows_clean": int(clean_masks[s.rule_id][0].sum()),
        "status": "FAIL" if clean_masks[s.rule_id][0].any() else "PASS",
    }
    for s in specs
])
print("clean baseline:", (baseline["status"] == "FAIL").sum(), "failing rules")

# %% [3] injected data
mutated, defect_list = defects_module.inject(clean)
masks = evaluate_all(specs, mutated)  # re-evaluate: clean masks are for clean data

defects = pd.DataFrame([asdict(d) for d in defect_list])
results = report.build_results_table(
    [
        {
            "rule_id": s.rule_id,
            "table": s.table,
            "category": s.category,
            "severity": s.severity,
            "failed_rows": int(masks[s.rule_id][0].sum()),
            "failed_row_ids": failed_row_ids(masks[s.rule_id][0], mutated[s.table]),
        }
        for s in specs
    ],
    defects,
)

# %% [4] which rules gained failures after injection?
summary = baseline.set_index("rule_id").join(
    results.set_index("rule_id")[["failed_rows"]].rename(
        columns={"failed_rows": "failed_rows_injected"}
    )
)
summary["new_failures"] = (
    summary["failed_rows_injected"].fillna(0) - summary["failed_rows_clean"]
)
summary.sort_values("new_failures", ascending=False).head(15)

# %% [5] ground truth as a dataframe for eyeballing
cols = [c for c in ["defect_id", "table", "defect_type", "expected_rule_ids", "row_id"]
        if c in defects.columns]
defects[cols]