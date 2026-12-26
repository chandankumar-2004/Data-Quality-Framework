"""SQLite loading helpers.

SQLite only for v1: zero install, and every check logic is engine-agnostic so
the SQL port in sql/checks.sql can be validated against the same tables. A
MySQL adapter is a drop-in addition once the Python path is green.

Deliberately NO primary/unique/FK constraints on staging tables. A duplicate
business key is a defect this layer must detect; a constraint here would abort
the load before the engine ever sees it.
"""
from __future__ import annotations

import sqlite3
from pathlib import Path

import pandas as pd

def get_connection(db_path: str | Path) -> sqlite3.Connection:
    db_path = Path(db_path)
    db_path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(str(db_path))
    connection.execute("PRAGMA foreign_keys = OFF")
    return connection

def load_csv(connection: sqlite3.Connection, table: str, frame: pd.DataFrame) -> None:
    frame.to_sql(f"stg_{table}", connection, if_exists="replace", index=False)

def read_table(connection: sqlite3.Connection, table: str) -> pd.DataFrame:
    return pd.read_sql_query(f"SELECT * FROM stg_{table}", connection)