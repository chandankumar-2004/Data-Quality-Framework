# %% [1]
# Load and profile. Run from the project root:  python notebooks/01_load_and_profile.py
# Or convert: jupytext --to notebook 01_load_and_profile.py
import sys
from pathlib import Path

ROOT = Path.cwd()
if ROOT.name == "notebooks":
    ROOT = ROOT.parent
sys.path.insert(0, str(ROOT))

import pandas as pd

from src import report
from src.config import load_rules
from src.db import get_connection, load_csv, read_table
from src.dataset import build_tables

TABLES = ("customers", "products", "orders", "order_items")
DATA = ROOT / "data" / "raw"
DB = ROOT / "data" / "dq.db"

# %% [2] generate if missing, then load into SQLite staging
if not all((DATA / f"{name}.csv").is_file() for name in TABLES):
    build_tables(ROOT / "data")

connection = get_connection(DB)
for name in TABLES:
    load_csv(connection, name, pd.read_csv(DATA / f"{name}.csv"))

clean = {name: read_table(connection, name) for name in TABLES}
connection.close()

print({name: len(df) for name, df in clean.items()})
pd.DataFrame({name: len(df) for name, df in clean.items()}, index=["rows"]).T

# %% [3] profile every column
profile = report.build_profile_report(clean)
(ROOT / "outputs").mkdir(parents=True, exist_ok=True)
profile.sort_values(["table", "column"]).to_csv(
    ROOT / "outputs" / "profile_report.csv", index=False
)
profile.head(20)

# %% [4] blind spots: columns with no rule at all
_, specs = load_rules(ROOT / "config" / "rules.yaml")
covered = {(spec.table, spec.column) for spec in specs if spec.column}
for spec in specs:
    for side in ("left", "right"):
        part = spec.params.get(side)
        if isinstance(part, dict) and part.get("column"):
            covered.add((part.get("table", spec.table), part["column"]))
        if spec.params.get("ref_column"):
            covered.add((spec.params.get("ref_table", spec.table), spec.params["ref_column"]))
uncovered = [
    (row.table, row.column)
    for row in profile.itertuples()
    if (row.table, row.column) not in covered and row.column != "row_id"
]
pd.DataFrame(uncovered, columns=["table", "column"])
print(uncovered)