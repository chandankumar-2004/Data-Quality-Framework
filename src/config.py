"""Load and validate the declarative rule configuration."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

VALID_CATEGORIES = {
    "completeness",
    "uniqueness",
    "range",
    "allowed_values",
    "pattern",
    "referential_integrity",
    "consistency",
}

VALID_SEVERITIES = {"critical", "high", "medium", "low"}

META_KEYS = {
    "id",
    "name",
    "category",
    "table",
    "column",
    "severity",
    "description",
}

class ConfigError(Exception):
    """Raised when rules.yaml is missing, unreadable, or malformed."""

@dataclass(frozen=True)
class RuleSpec:
    rule_id: str
    name: str
    category: str
    table: str
    column: str | None
    severity: str
    description: str
    params: dict[str, Any]

    @property
    def threshold(self) -> str:
        if self.category == "uniqueness":
            return f"max_duplicate_rows={self.params.get('max_duplicate_rows', 0)}"
        bounds = [f"{key}={self.params[key]}" for key in ("min", "max") if key in self.params]
        if bounds:
            return ", ".join(bounds)
        if "allowed_values" in self.params:
            return f"allowed={len(self.params['allowed_values'])} values"
        if "regex" in self.params:
            return "pattern match"
        if self.category == "referential_integrity":
            return f"ref {self.params.get('ref_table')}.{self.params.get('ref_column')}"
        return "business rule"

def _require(mapping: dict, key: str, rule_id: str) -> Any:
    if key not in mapping or mapping[key] is None:
        raise ConfigError(f"rule {rule_id} is missing required key '{key}'")
    return mapping[key]

def load_rules(path: str | Path) -> tuple[str, list[RuleSpec]]:
    """Return (reference_date, specs). Fails loudly on unknown categories/severities."""
    path = Path(path)
    if not path.is_file():
        raise ConfigError(f"rules file not found: {path}")

    with path.open("r", encoding="utf-8") as handle:
        raw = yaml.safe_load(handle)

    if not isinstance(raw, dict):
        raise ConfigError("rules file must contain a YAML mapping at the top level")

    reference_date = str(raw.get("reference_date", ""))
    if not reference_date:
        raise ConfigError("rules file is missing 'reference_date'")

    entries = raw.get("rules")
    if not isinstance(entries, list) or not entries:
        raise ConfigError("rules file must contain a non-empty 'rules' list")

    seen: set[str] = set()
    specs: list[RuleSpec] = []

    for index, entry in enumerate(entries):
        if not isinstance(entry, dict):
            raise ConfigError(f"rule at index {index} is not a mapping")

        rule_id = str(_require(entry, "id", f"index {index}"))
        if rule_id in seen:
            raise ConfigError(f"duplicate rule_id: {rule_id}")
        seen.add(rule_id)

        category = str(_require(entry, "category", rule_id))
        if category not in VALID_CATEGORIES:
            raise ConfigError(
                f"rule {rule_id} has unknown category '{category}'. "
                f"Valid: {sorted(VALID_CATEGORIES)}"
            )

        severity = str(entry.get("severity", "medium"))
        if severity not in VALID_SEVERITIES:
            raise ConfigError(
                f"rule {rule_id} has invalid severity '{severity}'. "
                f"Valid: {sorted(VALID_SEVERITIES)}"
            )

        table = entry.get("table")
        if table is None and isinstance(entry.get("left"), dict):
            table = entry["left"].get("table")
        table = str(_require({"t": table}, "t", rule_id))

        # consistency rules compare two columns, so column stays None for them
        column = entry.get("column")
        column = str(column) if column is not None else None

        
        params = {k: v for k, v in entry.items() if k not in META_KEYS}
        if params.get("max") == "${reference_date}":
            params["max"] = reference_date

        specs.append(
            RuleSpec(
                rule_id=rule_id,
                name=str(entry.get("name", rule_id)),
                category=category,
                table=table,
                column=column,
                severity=severity,
                description=str(entry.get("description", "")),
                params=params,
            )
        )

    return reference_date, specs