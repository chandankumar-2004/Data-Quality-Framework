"""Command line entry point."""
from __future__ import annotations

import argparse
from pathlib import Path

from .runner import run

PROJECT_ROOT = Path(__file__).resolve().parents[1]

def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="dq-project", description="Automated data quality monitoring"
    )
    parser.add_argument(
        "--rules",
        default=str(PROJECT_ROOT / "config" / "rules.yaml"),
        help="Path to rules YAML",
    )
    parser.add_argument("--skip-injection", action="store_true", help="Run baseline checks only")
    parser.add_argument("--regenerate", action="store_true", help="Regenerate synthetic data before running")
    return parser

def main() -> int:
    args = build_parser().parse_args()
    return run(args)

if __name__ == "__main__":
    raise SystemExit(main())