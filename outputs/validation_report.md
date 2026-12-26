# Validation Report

## Headline numbers

- Injected defects: **20**
- Detected: **20**
- Missed: **0**
- False-positive failures: **0**
- Staging rows: 32816

## Per-defect outcome

| Defect | Type | Table | Row(s) | Expected rule | Outcome |
|---|---|---|---|---|---|
| D01 | null_email | customers | 101 | C-002 | DETECTED |
| D02 | null_total | orders | 501 | C-006 | DETECTED |
| D03 | null_quantity | order_items | 201 | C-005 | DETECTED |
| D04 | duplicate_email | customers | 202, 2501 | U-001 | DETECTED |
| D05 | duplicate_order_id | orders | 702, 10001 | U-002 | DETECTED |
| D06 | duplicate_item_id | order_items | 102, 19914 | U-003 | DETECTED |
| D07 | negative_amount | orders | 801 | R-001|K-001 | DETECTED |
| D08 | discount_exceeds_total | orders | 802 | K-001 | DETECTED |
| D09 | invalid_email_format | customers | 301 | P-001 | DETECTED |
| D10 | non_positive_quantity | order_items | 202 | R-002 | DETECTED |
| D11 | invalid_status | orders | 803 | A-001 | DETECTED |
| D12 | invalid_country | customers | 302 | A-004 | DETECTED |
| D13 | future_order_date | orders | 804 | R-003 | DETECTED |
| D14 | orphan_customer | orders | 901 | RI-001 | DETECTED |
| D15 | orphan_product | order_items | 203 | RI-002 | DETECTED |
| D16 | orphan_order | order_items | 204 | RI-003 | DETECTED |
| D17 | order_before_signup | orders | 715, 2238, 3014, 3144, 3217, 4704, 5863, 6334, 8499, 8553, 8949, 9691 | K-002 | DETECTED |
| D18 | invalid_payment_method | orders | 1401 | A-003 | DETECTED |
| D19 | negative_loyalty_points | customers | 303 | R-004 | DETECTED |
| D20 | null_unit_price | order_items | 205 | C-007 | DETECTED |

## Per-rule outcome

| Rule | Category | Severity | Failed rows | In ground truth | False positives | Status |
|---|---|---|---|---|---|---|
| A-001 | allowed_values | high | 1 | 1 | 0 | FAIL |
| A-002 | allowed_values | medium | 0 | 0 | 0 | PASS |
| A-003 | allowed_values | medium | 1 | 1 | 0 | FAIL |
| A-004 | allowed_values | medium | 1 | 1 | 0 | FAIL |
| C-001 | completeness | critical | 0 | 0 | 0 | PASS |
| C-002 | completeness | critical | 1 | 1 | 0 | FAIL |
| C-003 | completeness | critical | 0 | 0 | 0 | PASS |
| C-004 | completeness | critical | 0 | 0 | 0 | PASS |
| C-005 | completeness | high | 1 | 1 | 0 | FAIL |
| C-006 | completeness | high | 1 | 1 | 0 | FAIL |
| C-007 | completeness | high | 1 | 1 | 0 | FAIL |
| K-001 | consistency | high | 2 | 2 | 0 | FAIL |
| K-002 | consistency | critical | 12 | 12 | 0 | FAIL |
| P-001 | pattern | high | 1 | 1 | 0 | FAIL |
| P-002 | pattern | medium | 0 | 0 | 0 | PASS |
| R-001 | range | critical | 1 | 1 | 0 | FAIL |
| R-002 | range | high | 1 | 1 | 0 | FAIL |
| R-003 | range | high | 1 | 1 | 0 | FAIL |
| R-004 | range | medium | 1 | 1 | 0 | FAIL |
| R-005 | range | medium | 0 | 0 | 0 | PASS |
| RI-001 | referential_integrity | critical | 1 | 1 | 0 | FAIL |
| RI-002 | referential_integrity | high | 1 | 1 | 0 | FAIL |
| RI-003 | referential_integrity | high | 1 | 1 | 0 | FAIL |
| U-001 | uniqueness | high | 2 | 2 | 0 | FAIL |
| U-002 | uniqueness | critical | 2 | 2 | 0 | FAIL |
| U-003 | uniqueness | high | 2 | 2 | 0 | FAIL |

## Reading this honestly

No missed defects on this 20-defect set. That is a good demo result, not a guarantee for unseen data.
No false positives. Note that a clean baseline plus a clean injection set cannot show how rules behave on naturally messy data - the null city and null loyalty points are the natural noise, and no rule claims them.

## Limitations of this validation

- The injection set is fixed and small (20 defects). A clean run on it proves the
  rules fire on known-bad rows; it does not prove the rules are complete.
- A defect counts as detected when an expected rule fails on one of its rows in
  the same table. Matching is by (table, rule, row_id), never row_id alone.
- False positives are failures with no matching injected defect. A row that is
  genuinely wrong but not in the injection set would count as a false positive.