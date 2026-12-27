#!/usr/bin/env python3
"""Run the full pipeline: load, profile, baseline, inject, validate, report."""
import sys

from src.cli import main

if __name__ == "__main__":
    sys.exit(main())
