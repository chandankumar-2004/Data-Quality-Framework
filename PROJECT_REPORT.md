# Data Quality Monitor — Ecommerce Orders
### Full project report (all files read, not just README)

> Honesty note: I read every file in the project. This session has no shell, so I did **not**
> re-run `run_all.py` or `pytest`. Every number below comes from the output files that are
> already in the repo (`outputs/`, `data/`), and I checked that they match what the code
> should produce. Anything the code does not do is marked "not in code".

---

## 1. What the project does

It is an automated **data quality checker** for an e-commerce database with four tables:
`customers`, `products`, `orders`, `order_items`.

You write rules in a YAML file. The program loads the data, runs all rules, and tells you:
which rules failed, on which rows, and whether those failures are real defects or noise.

The unusual part: it **injects its own known defects** (20 of them, with the exact row
numbers written down), then runs the same checks and measures itself — detected, missed,
false positives. So the output is a measurement, not a claim.

It also proves the checks are not fake: a "clean" run of the same data shows 0 failures,
then a "dirty" run shows exactly the 20 planted rows caught.

Stack: Python 3.13, pandas, numpy, PyYAML, openpyxl, pytest. Storage: SQLite
(`data/dq.db`). No server, no dashboard, no database server install.

The dataset is **synthetic** (generated, seed 20270101). It is not real customer or order
data. The README says this too, correctly.

---

## 2. How it works, end to end

One command: `python run_all.py` (which is a 3-line wrapper around `src/cli.py`).

1. **Read the rules** — `src/config.py::load_rules` opens `config/rules.yaml`.
   It validates: `reference_date` exists, `rules` is a non-empty list, rule ids are unique,
   category is one of 7 known values, severity is one of 4 known values. Any problem
   raises `ConfigError` and stops. Output: a `reference_date` plus 26 `RuleSpec` objects.
2. **Make sure data exists** — `src/runner.py::_build_data_if_needed`. If
   `data/raw/{customers,products,orders,order_items}.csv` are all present, do nothing.
   Otherwise call `src/dataset.py::build_tables`, which generates the synthetic data with a
   fixed seed and writes those four CSVs. (`--regenerate` forces it.)
3. **Back up the clean data** — `runner._backup()` copies `data/raw/*.csv` to
   `data/backup/*_backup.csv`, but only if the backup file does not already exist.
4. **Load into SQLite staging** — `runner._load()` reads each CSV with pandas and writes it
   into a table named `stg_<table>` via `src/db.py::load_csv` (`to_sql`, replace). Then it
   reads the tables back with `read_table`. The `stg_` prefix matters: staging is deliberately
   constraint-free (see §4, example 3).
5. **Profile** — `src/report.py::build_profile_report` walks every column of every table and
   writes `outputs/profile_report.csv`: nulls, null %, distinct count, min/max/mean for
   numbers, min/max date for dates, one example value for text.
6. **Baseline** — run all 26 rules on the clean data, write `outputs/baseline_results.csv`.
   Expected: all PASS. This is the "the data is clean" control.
7. **Inject 20 defects** — `src/defects.py::inject` copies the clean frames, applies 20
   changes, and returns the mutated frames plus a list of `Defect` objects. Each `Defect`
   records: defect id, table, row id(s), column, type, old value, new value, and
   `expected_rule_ids` (the rules that *should* fail). Written to `data/injected_defects.csv`
   and the mutated tables to `data/raw/*_injected.csv`.
8. **Re-run all rules on the dirty data** — `runner._evaluate` produces, per rule: status,
   total rows, failed count, failure rate, the full list of failed row ids, and the first 20
   as a sample.
9. **Score against ground truth** — `src/report.py::build_results_table` matches each failure
   to a planted defect using the key **(table, rule_id, row_id)**. It adds two columns:
   `failed_rows_in_ground_truth` and `false_positive_rows`.
10. **Write outputs** — `outputs/dq_results.csv` (all rules, with the scoring columns),
    `outputs/failed_rows_detail.csv` (one row per failed rule+row),
    `outputs/validation_report.md` (headline numbers, per-defect table, per-rule table,
    and an honest limitations section), `outputs/dq_report.xlsx` (4 sheets: profile,
    dq_results, baseline, defects).

Rules are pure functions of (rule spec, table frame). Nothing in the engine reads the clock,
the network, or the previous run. That is why the same input always gives the same output.

Flow in one line:
`rules.yaml → config (validate) → dataset (CSV) → SQLite staging → engine (26 masks) →
runner (counts) → report (score vs ground truth) → CSV/MD/XLSX`

---

## 3. What each file is for

| File | Job |
|---|---|
| `run_all.py` | Entry point. Calls `src.cli.main()`. |
| `src/cli.py` | Argument parsing: `--rules`, `--skip-injection`, `--regenerate`. Prints help text. Does no work itself. |
| `src/runner.py` | The conductor. Generates/loads data, backs up, profiles, runs baseline, injects, runs dirty, scores, writes every output. |
| `src/config.py` | Turns YAML into typed `RuleSpec` objects and rejects bad config early. Also builds the human-readable `threshold` string per rule. |
| `src/engine.py` | The actual check logic. One handler per category plus small helpers (blank detection, numeric/date coercion, comparison). Returns a boolean mask per rule. |
| `src/defects.py` | Plants the 20 defects and records ground truth (`Defect` dataclass). Also has `write_ground_truth`, which nothing calls (runner writes the CSV itself). |
| `src/db.py` | SQLite connection helper. `PRAGMA foreign_keys = OFF`, loads CSV → `stg_*`, reads `stg_*`. Comment explains why staging has no PK/FK/UNIQUE. |
| `src/report.py` | All output writing: profile table, ground-truth scoring, validation markdown, Excel. Also the matching logic (`_row_id_set`, `_expected_keys`, `_failed_keys`). |
| `src/dataset.py` | Synthetic generator. Fixed seed, fixed sizes, writes CSVs with a `row_id` column. |
| `sql/schema.sql` | The **target** DDL: PK/UNIQUE/FK/CHECK + indexes. Comment says apply after remediation, never to raw staging. Not executed by any code. |
| `sql/checks.sql` | A SQL port of all 26 rules, returning `rule_id, tbl, row_id`. The `db.py` docstring says it "can be validated" — nothing validates it. Not executed by any code. |
| `tests/test_engine.py` | 12 fast pytest tests on tiny hand-made frames, so rule logic is tested without the 2500-row dataset. |
| `notebooks/00_run_all.py` | Percent-format script (jupytext style). Runs `run_all.py` as a subprocess and prints `validation_report.md`. |
| `notebooks/01_load_and_profile.py` | Loads data, profiles, then tries to list columns with no rule (blind spots). Has a bug (§6). |
| `notebooks/02_run_checks.py` | Baseline vs injected side by side; shows which rules gained failures; prints ground truth. |
| `notebooks/03_validation.py` | Re-implements the per-defect detected/missed and false-positive logic and prints the report text. |
| `outputs/*` | Previous run's results: profile CSV, baseline CSV, dirty results CSV, failed-row detail, validation markdown, Excel workbook. |
| `data/raw/*.csv` | Clean data (and `*_injected.csv` copies). `data/backup/*` one-time clean snapshot. `data/dq.db` SQLite staging. `data/injected_defects.csv` ground truth. |

README is short (32 lines): what it demonstrates, the synthetic-data warning, and the
quick-start commands. It does **not** list the 26 rules, the output files, the SQL files,
or the notebooks.

---

## 4. How the rules work, with examples

### 4.1 The mechanics

A rule in YAML looks like this (C-002, "email must not be null"):

```yaml
- id: C-002
  name: email_not_null
  category: completeness
  table: customers
  column: email
  severity: critical
```

`config.py` turns it into a `RuleSpec`. `engine.py` dispatches on `category` to a handler:

| category | what it does | null handling |
|---|---|---|
| completeness | blank mask on one column (null, NaN, or whitespace-only) | n/a — this is the null rule |
| uniqueness | `df.duplicated(subset=[col], keep=False)`; all members of a duplicate group are flagged; nulls ignored by default | nulls excluded |
| range | numeric or date parse, then compare to `min`/`max`; unparseable non-blank values count as failed | nulls excluded by default (`exclude_nulls: true`) |
| allowed_values | value must be in the list; case-insensitive by default | nulls excluded by default |
| pattern | Python `re.fullmatch` on the string | nulls excluded by default (`P-001/P-002` set it explicitly) |
| referential_integrity | build a Python `set` of the parent column, then check membership | nulls excluded by default |
| consistency | compare two columns, same table or joined by keys | pairs where either side is null are not failures |

Why exclude nulls from everything but completeness? Because a null is one kind of problem
reported by one rule. If a null also failed `P-001` (format), every missing value would
look like a format error and the false-positive count would be meaningless. The YAML
comments say this explicitly, and `tests/test_engine.py::test_null_quantity_trips_completeness_not_range`
locks it in.

Uniqueness detail: `keep=False` means **both** rows of a duplicate pair are failures, not
just the second one. So one duplicate email shows `failed_rows = 2`. That is why
`U-001` reports 2, not 1, in the results.

Uniqueness also has `max_duplicate_rows` (default 0). Status is FAIL when
`failed_rows > max_duplicate_rows`. So you could allow a small number of duplicates and
still PASS. The YAML sets 0 everywhere.

Consistency detail: the operator is the **pass** condition, and failure is its negation.
`K-001` uses `operator: lte` on `discount_amount <= total_amount`; a row failing is one
where discount is greater. For the keyed form (`K-002`), the engine looks up the right-hand
value per left key, then applies the same operator, then negates. If the lookup returns
nothing (orphan key), it is **not** a failure — see example 2.

### 4.2 Example 1 — D14, an orphan customer (one defect, one rule, one row)

Setup: `orders` row for `ORD...901` has `customer_id = CUST99999`, which does not exist in
`customers`. (`data/injected_defects.csv`, line for D14.)

1. `C-004` (completeness on `orders.customer_id`): the value is not null, so PASS.
2. `RI-001` (referential integrity, `orders.customer_id` → `customers.customer_id`):
   the engine builds the set of valid customer ids, `CUST99999` is not in it, and the value
   is not blank, so the mask marks that order row as failed. Result: 1 failed row, in
   ground truth, 0 false positives.
3. `K-002` (order date must be >= customer signup date): the key lookup for `CUST99999`
   returns nothing (NaN). The handler requires both sides to be non-null before marking a
   failure, so `K-002` does **not** flag it.

That third point is a deliberate design decision, written into the defect note:
*"an unmatched join key is unknown, not inconsistent."* An orphan id means "I cannot
verify this rule", not "this rule is false". Flagging it would double-count one data problem
as two. `tests/test_engine.py::test_orphan_fk_without_consistency_false_alarm` protects it.

This is also why the matching key is `(table, rule_id, row_id)` and not `row_id` alone:
row ids restart at 1 in every table, so a customers failure could otherwise "detect" an
orders defect.

### 4.3 Example 2 — D17, one bad customer row causes 12 failed order rows

Setup: the code finds the customer with the most orders (`value_counts().idxmax()`), moves
that customer's `signup_date` to `2027-01-01`, and records **all** of that customer's order
row ids as ground truth for `K-002`. Result: 12 order rows fail, all in ground truth,
0 false positives.

The customer row itself is the root cause, not a failing row — and note what is *not* here:
there is no rule on `customers.signup_date` at all (no format, no range, no "not in the
future"). So the bad customer row would pass every rule on its own. Detection works only
because of the downstream effect on orders. If that customer had zero orders, D17's change
would be invisible.

This is the clearest illustration in the project of "root cause vs impacted rows", and also
of a coverage gap (§6).

### 4.4 Example 3 — why staging has no constraints, and what the target schema adds

`src/db.py` says it plainly: no PK/UNIQUE/FK on staging, because a duplicate business key
is a defect this layer must detect; a constraint would abort the load before the engine ever
sees the row. So the loader will happily load two rows with the same `order_id`, and `U-002`
then flags both.

`sql/schema.sql` is the opposite: `customers.customer_id` PRIMARY KEY, `email` UNIQUE,
`orders.order_id` PRIMARY KEY and FK to customers, `order_items` FKs to both, plus CHECKs
for ranges and allowed domains, plus indexes on the FK columns.

The comment in `schema.sql` states the key limitation, and it is correct: constraints are
row-local and single-table, so they **cannot** catch `K-002` (order before the customer's
signup date, two tables) or a total that disagrees with its line items (many rows, one
order). Those need the engine. That contrast is the point of having both files.

---

## 5. Results (from `outputs/`, consistent with the code)

Data size:
- Clean: customers 2500, products 400, orders 10000, order_items 19913 → **32813 rows**.
- After injection: 2501 / 400 / 10001 / 19914 → **32816 rows**. The +3 are exactly the three
  appended duplicates (D04, D05, D06). D17 changes a value, not a row count.
- 26 rules across 7 categories (completeness 7, uniqueness 3, range 5, allowed_values 4,
  pattern 2, referential_integrity 3, consistency 2). Note: the comment at the top of
  `rules.yaml` says "24 rules" — that is stale; there are 26, and both output files have 26 rows.

Baseline (clean data, `outputs/baseline_results.csv`): **0 of 26 rules fail.** Every row is
PASS with 0 failed rows.

Injected run (`outputs/dq_results.csv`, `outputs/validation_report.md`):

- Injected defects: **20** (D01–D20)
- Detected: **20**
- Missed: **0**
- False-positive failures: **0**
- Rules FAIL: 20. Rules PASS: 6 (C-001, C-003, C-004, R-005, A-002, P-002).

Per-defect: every D01–D20 is DETECTED. D17 lists 12 order rows; D04/D05/D06 list 2 rows
each (both copies); D07 lists 1 row but is expected by **two** rules (R-001 and K-001),
which is why K-001 has 2 failed rows (801 from D07, 802 from D08).

Failed-row counts by rule: K-002 = 12; K-001 = 2; U-001/U-002/U-003 = 2 each; the other
16 failing rules = 1 each. Total failed rule-row pairs = 12+2+6+16 = 36, but 20 defects,
because one defect can produce several (D07 → 2 rules, D17 → 12 rows, duplicates → 2 rows).

Failure rates look tiny and they are not reassuring by themselves:
1/10001 = 0.01%, 1/19914 = 0.005%, 1/2501 = 0.04%, 12/10001 = 0.12%, 2/2501 = 0.08%.
A 0.12% failure rate still means 12 bad orders in a real system. Percentage on a large
table hides absolute damage, which is why the report also gives raw failed row counts.

Natural noise present in clean data that no rule claims: `customers.city` has 25 nulls
(1.0%) and 2475 distinct values; `customers.loyalty_points` has 26 nulls (1.04%).
`signup_date` has 661 distinct values; `country` has 20 distinct values. The YAML comment
says `city` has no rule on purpose — it is reported as a coverage blind spot, and
`loyalty_points` only has the range rule R-004.

---

## 6. Weaknesses (all from reading the code, not guessed)

1. **The self-test is partly circular.** The 20 defects were planted by someone who knew the
   rules, and each one lists the expected rule. So 20/20/0/0 proves "these rules fire on
   these 20 known rows". It does not measure recall on real messy data, and it cannot find a
   rule that is missing. There is no held-out defect set and no negative control that should
   be missed.
2. **The clean fixture is too clean by construction.** `dataset.py` computes `total_amount`
   as (sum of line totals) − discount, and caps the discount at 50% of the subtotal; orders
   are generated with `order_date` after the customer's `signup_date`. So K-001 and K-002
   cannot fail on clean data, and a future rule comparing `total_amount` to
   `sum(line_total)` would be tautological here (total is derived from line items). Any
   arithmetic-reconciliation rule needs dirty data to be testable at all.
3. **No rule on `customers.signup_date`** (format, range, future date). Consequence: D17's
   root-cause row is not flagged by any rule; only its 12 order children are. A bad signup
   date on a customer with no orders is invisible.
4. **No reconciliation rules.** `line_total` exists in the data (generated as
   quantity × unit_price) and `total_amount` exists, but nothing checks
   `line_total = quantity * unit_price` or `total_amount = sum(line_total) − discount`.
   For an orders model that is the most valuable check and it is missing.
5. **Coverage gaps by design or omission:** `city` (no rule), `products.is_active`,
   `products.product_name`, `customers.customer_segment`, `orders.channel` is covered
   (A-002) but `products` has only a price rule. No rule for late-arriving/fresh data, no
   volume/anomaly rule, no schema-drift check, no duplicate detection on composite keys.
6. **A real inconsistency between the three "allowed values" definitions.** `rules.yaml`
   A-004 allows 21 codes including both `AE` and `UAE`. The data uses 20 codes including
   `AE`. `sql/schema.sql` CHECKs 20 codes including `AE`, not `UAE`. So `AE` passes the
   rule but would fail the schema CHECK, and `UAE` passes the rule but is not an ISO-3166
   code and is not in the schema. One of the three is wrong.
7. **`reference_date` is loaded and never used.** `runner.run` does
   `_, specs = load_rules(args.rules)` and throws the date away. `R-003`'s cutoff is the
   literal `max: "2026-12-31"` in the YAML. Editing `reference_date` alone changes nothing.
8. **The SQL files are decorative.** Nothing executes `sql/schema.sql` or `sql/checks.sql`.
   The port is also not equivalent: `P-001` uses `LIKE '%_@_%._%'` (looser than the Python
   `fullmatch` regex, which requires a 2+ letter TLD); completeness uses `IS NULL` only,
   while the engine also flags whitespace-only strings; `K-002` joins without
   de-duplicating, so if `customers.customer_id` had duplicates the SQL would emit the order
   multiple times while Python keeps the first. Untested, and described in a docstring as
   "can be validated" — it has not been.
9. **Two notebook bugs.** `01_load_and_profile.py` builds its "columns with no rule" list
   from `spec.column` plus a `spec.join_left` attribute that does not exist, so
   `orders.discount_amount` gets reported as uncovered even though K-001 covers it.
   `02_run_checks.py` calls `report.build_results_table` with dicts that have no `table` key,
   and that function reads `row["table"]` whenever defects are supplied — that would raise
   `KeyError`.
10. **CSV round-trip is fragile.** `dq_results.csv` writes `failed_row_ids` as a Python-list
    string like `[101]` or `[202, 2501]`. The parser in `report.py` expects pipe-separated
    ints (`202|2501`) and would raise if you re-read that CSV and fed it back. Nothing does
    this today, so it is latent, not a live bug.
11. **Reports give row numbers, not the offending values.** `failed_rows_detail.csv` is only
    `rule_id, table, row_id`. There is no `order_id`, `email`, or other business key in the
    output, so a human has to re-join to act on it. The surrogate `row_id` is also not
    stable across a reload/regeneration.
12. **Exit code is always 0.** `runner.run` ends with `return 0` and does not look at the
    failures. So a run with 20 failing rules still exits successfully — it cannot gate a
    CI pipeline or trigger an alert. `severity` is carried in the output but consumed by
    nothing (no threshold, no routing, no summary by severity).
13. **No history.** Every run recomputes everything and overwrites the same output files.
    There is no snapshot, so you cannot tell whether a rule started failing last week.
14. **Backup is one-shot and unrestorable.** `_backup` copies only if the target does not
    exist, and there is no restore command. Injected CSVs are also written into `data/raw`
    beside the clean ones (the loader only reads the clean names, so it works, but it is an
    awkward convention).
15. **Tests cover 12 behaviors and miss several paths:** multi-column uniqueness
    (`params.columns`), `ignore_nulls: false`, `exclude_nulls: false`, `case_sensitive`,
    the `tolerance` in K-001, unparseable values like `"abc"` in a numeric column, duplicate
    right-keys in K-002's lookup, the error paths (missing `allowed_values`/`regex`/ref,
    `right.table != self.table` without keys), the report builders, multi-row D17, and the
    SQL-vs-Python equivalence. No pinned dependency versions (`>=` only), no lock file, no
    CI, no license.
16. **Scale is untested.** RI builds a Python set per rule; that is fine at tens of thousands
    of rows and would be slow/memory-heavy at warehouse scale. No parallelism, no
    incremental (only-new-rows) mode, no timing numbers anywhere, so no claim about speed.

**What to add next, in priority order:** (a) reconciliation rules (`line_total`,
`total` vs sum of lines) — the biggest real-world gap; (b) a rule on `signup_date` and a
rule that catches root-cause rows, not just children; (c) make the run exit non-zero on
critical failures and write a run-history table so trends are possible; (d) put the actual
business keys in the failed-row output; (e) wire and test `sql/checks.sql` against the
engine, or delete it so nobody trusts an unverified port; (f) fix the A-004 `AE`/`UAE`
mismatch and the stale "24 rules" comment; (g) fix the two notebook bugs.

---

## 7. 40 questions and answers

**Basics**

1. **What does this project do, in one sentence?** It loads four e-commerce tables into
   SQLite, runs 26 declared rules, and reports which rules fail on which rows — then plants
   20 known defects and scores the rules against that ground truth.
2. **Why is the data synthetic?** So the defects can be planted with exact row identities and
   the results be reproducible (fixed seed 20270101). It is not real customer or payment
   data, and the README says so.
3. **How many rules and which categories?** 26 rules in 7 categories: completeness 7,
   uniqueness 3, range 5, allowed_values 4, pattern 2, referential_integrity 3,
   consistency 2. (The YAML header comment says 24 — that is stale.)
4. **What is `row_id`?** A surrogate 1..N column added by the generator at the start of each
   table. It is unique inside a table but restarts at 1 in every table, which is exactly why
   failure matching includes the table name.
5. **Why no primary keys on the staging tables?** Because a duplicate key is a defect to be
   detected, and a PK/UNIQUE would abort the load before the engine sees it. Constraints
   belong in the target schema after remediation.
6. **What is the difference between staging and target?** Staging (`stg_*` in SQLite) is
   constraint-free and holds whatever the source has, including defects. Target (`sql/schema.sql`)
   has PK/UNIQUE/FK/CHECK and is the shape data should have after fixes.
7. **Can the target schema catch everything?** No. It is row-local and single-table, so it
   cannot catch K-002 (cross-table date comparison) or any total-vs-line-items check
   (cross-row). Those need the engine.

**How a rule runs**

8. **From YAML to a check, step by step?** YAML is parsed and validated by `config.py`
   (unique ids, known category/severity, required keys) into `RuleSpec` objects; `runner`
   calls `engine.evaluate_all`, which dispatches on category to a handler; each handler
   returns a boolean mask plus the row count; `runner` turns the mask into row ids and counts.
9. **What counts as "blank" for a completeness rule?** Null, NaN, or a whitespace-only
   string. For numeric/date columns only null/NaN. This is `_blank_mask` in `engine.py`.
10. **Why do range/allowed/pattern rules ignore nulls?** So one problem is reported once, by
    the completeness rule. Otherwise every null would also be a format error and false
    positives would be meaningless. A test locks this in for null quantity.
11. **When does a uniqueness rule fail?** When the number of rows in duplicate groups exceeds
    `max_duplicate_rows` (0 in this file). `keep=False` flags every member, so one duplicate
    pair gives 2 failed rows.
12. **How does referential integrity work without a JOIN?** It takes the parent column,
    drops nulls, makes a Python `set`, and checks membership with `isin`. Same result as an
    anti-join, in memory. At warehouse scale a set this large is a concern.
13. **How does K-002 join?** It builds a lookup from `customers` keyed by `customer_id`
    (de-duplicated, first row wins), maps each order's `customer_id` to that customer's
    `signup_date`, and fails when order date < signup date.
14. **Why doesn't K-002 also flag an orphan order?** Because the lookup returns nothing, and
    the handler treats "could not verify" as not-failed. The defect note calls this
    "unknown, not inconsistent". A test protects it.
15. **What if the right-hand key has duplicates in a keyed consistency rule?** The engine
    silently keeps the first row (`drop_duplicates` without a check). It should probably
    error, or rely on the uniqueness rule and document the ordering dependence.
16. **How does the engine handle `"abc"` in a numeric column?** It is not blank, so numeric
    parsing marks it unparseable, and range rules count unparseable as failed. For
    allowed_values/pattern it simply fails the value test. There is no test for this path.
17. **What does the `operator` mean in a consistency rule?** The pass condition; failure is
    its negation. `K-001` is `lte` (discount ≤ total), so a failure is discount > total.
18. **What is `tolerance` for?** A numeric slack added to the pass condition in same-table
    comparisons (`|left − right| <= tolerance` also passes). K-001 sets 0.01. There is no
    test for it.
19. **How are dates compared?** They are parsed to datetime and compared; a bound string is
    first tried as a date, then as a number. Mixing a date column with a non-date column
    raises an explicit error rather than silently comparing wrong types.
20. **What happens if I add a rule with an unknown category or severity?** `load_rules`
    raises `ConfigError` listing the valid values, and the run stops before touching data.
    A duplicate rule id also stops it.

**Injection and scoring**

21. **How are duplicate defects planted?** By appending a copy of an existing row with the
    same business key but a new `id`/surrogate, not by renaming a row. Renaming would orphan
    the children and create fake foreign-key failures unrelated to the defect being tested.
22. **Why does D07 fail two rules?** A negative total violates R-001, and the existing
    discount is then greater than that negative total, so K-001 also fails. The defect file
    lists both as expected, so the second hit is counted as a true positive, not a false
    positive. That is a genuine secondary signal, not noise.
23. **What exactly counts as "detected"?** For each defect, take its table, its row ids and
    its expected rule ids; the defect is DETECTED if at least one (table, rule, row) key is
    in the engine's failed set. One hit is enough; all expected rules do not have to fire.
24. **Why is row id alone not enough for matching?** Row ids restart at 1 per table, so
    matching on row id alone could let a customers failure "detect" an orders defect. The
    key is (table, rule, row).
25. **What do 20 detected / 0 missed / 0 false positives prove?** That the 26 rules fire on
    these 20 planted rows and do not fire on any other row in this dataset. It is a
    demonstration that the plumbing works and the rules are not decorative.
26. **What do they not prove?** Nothing about real messy data: no held-out defects, no
    missing-rule discovery, no precision/recall estimate, and the clean fixture is
    artificially clean. The report's own limitations section says this.
27. **Why is the clean baseline 0/26 failures?** Because the generator is designed to
    satisfy every rule: order dates come after signup, totals are computed from line items
    and discounts are capped at half the subtotal. It is a control, not evidence of clean
    real-world data.
28. **Why is the fixture "too clean" for reconciliation tests?** Because `total_amount` is
    derived from the line items, so any check comparing them would pass by construction.
29. **How many failed rows in total?** 36 failed rule-row pairs across 20 defects: K-002
    contributes 12, K-001 and the three uniqueness rules 2 each, and 16 rules contribute 1.
30. **Why does U-001 show 2 failed rows for one bad email?** Because every member of a
    duplicate group is flagged, not just the added copy. That is the intended behaviour.

**Running and outputs**

31. **How do I run it?** `python run_all.py` (or `python -m src.cli`). Add
    `--skip-injection` for clean data only, `--regenerate` to rebuild the synthetic CSVs
    first. Tests: `python -m pytest -q` (the `-m` form matters for imports; bare `pytest`
    may not find the `src` package).
32. **What files appear in `outputs/`?** `profile_report.csv`, `baseline_results.csv`,
    `dq_results.csv`, `failed_rows_detail.csv`, `validation_report.md`, `dq_report.xlsx`
    (4 sheets). Ground truth goes to `data/injected_defects.csv`, and mutated tables to
    `data/raw/*_injected.csv`.
33. **Which file should I open first?** `outputs/validation_report.md` — headline numbers,
    per-defect table, per-rule table, limitations.
34. **What is `--skip-injection`?** It skips steps 7–10's dirty half: it evaluates the clean
    data and writes results without ground-truth columns and without the validation markdown
    (the code says the validation section is skipped). Consequence: the results table then
    has no `failed_rows_in_ground_truth`/`false_positive_rows` columns, so anything expecting
    them breaks.
35. **What is `data/backup` for?** A one-time snapshot of the clean CSVs, copied only if the
    backup file does not exist. There is no restore command, so it is a safety copy, not a
    working rollback.
36. **Why is `reference_date` in the YAML if nothing uses it?** It looks like leftover
    intent: `load_rules` requires it, but `runner` discards the returned value and R-003
    uses the literal `max` in the YAML. Either wire it in or remove it.
37. **Are `sql/schema.sql` and `sql/checks.sql` used?** No. Nothing executes them. The SQL
    port also differs from the engine in places (LIKE vs fullmatch regex, `IS NULL` vs
    whitespace-aware blank, K-002 join fan-out on duplicate keys), so it should not be
    trusted until it is run and diffed.

**Weaknesses and next steps**

38. **What is the biggest gap?** Reconciliation: nothing checks `line_total = quantity ×
    unit_price` or `total_amount = sum(line_total) − discount`, even though those columns
    exist and are generated. Second biggest: no rule on `customers.signup_date`, which is why
    D17's root cause is not itself flagged.
39. **Why does the report give row numbers instead of the bad values?** Because the engine
    only produces masks and the runner converts them to `row_id`. Adding the business key
    (order_id, email, product_id) to the failed-row detail would make the output actionable
    without a re-join.
40. **If I could change one thing first?** Make the exit code non-zero when critical rules
    fail, and add a run-history table. Today a 20-failure run exits 0, so it cannot gate
    anything and you cannot see trends. After that: reconciliation rules, the
    signup_date rule, and fixing the A-004 AE/UAE mismatch and the stale "24 rules" text.
