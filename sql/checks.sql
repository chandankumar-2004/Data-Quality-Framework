-- Portable SQL equivalent of the Python engine, run against staging tables
-- (stg_*, no PK/FK constraints). Every rule returns rule_id, tbl, row_id so
-- the output can be diffed against outputs/failed_rows_detail.csv.
-- Nulls are excluded from range/allowed/pattern/FK checks, matching the
-- engine: a null is reported once, by its completeness rule.

-- completeness
SELECT 'C-001' AS rule_id, 'customers' AS tbl, row_id FROM stg_customers WHERE customer_id IS NULL
UNION ALL SELECT 'C-002', 'customers', row_id FROM stg_customers WHERE email IS NULL
UNION ALL SELECT 'C-003', 'orders', row_id FROM stg_orders WHERE order_id IS NULL
UNION ALL SELECT 'C-004', 'orders', row_id FROM stg_orders WHERE customer_id IS NULL
UNION ALL SELECT 'C-005', 'order_items', row_id FROM stg_order_items WHERE quantity IS NULL
UNION ALL SELECT 'C-006', 'orders', row_id FROM stg_orders WHERE total_amount IS NULL
UNION ALL SELECT 'C-007', 'order_items', row_id FROM stg_order_items WHERE unit_price IS NULL

-- uniqueness: every member of a duplicate group, not one row per group
UNION ALL SELECT 'U-001', 'customers', c.row_id FROM stg_customers c
  JOIN (SELECT email FROM stg_customers WHERE email IS NOT NULL
        GROUP BY email HAVING COUNT(*) > 1) d ON d.email = c.email
UNION ALL SELECT 'U-002', 'orders', o.row_id FROM stg_orders o
  JOIN (SELECT order_id FROM stg_orders WHERE order_id IS NOT NULL
        GROUP BY order_id HAVING COUNT(*) > 1) d ON d.order_id = o.order_id
UNION ALL SELECT 'U-003', 'order_items', i.row_id FROM stg_order_items i
  JOIN (SELECT item_id FROM stg_order_items WHERE item_id IS NOT NULL
        GROUP BY item_id HAVING COUNT(*) > 1) d ON d.item_id = i.item_id

-- range / timeliness (fixed reference date, not "today")
UNION ALL SELECT 'R-001', 'orders', row_id FROM stg_orders WHERE total_amount < 0
UNION ALL SELECT 'R-002', 'order_items', row_id FROM stg_order_items WHERE quantity < 1
UNION ALL SELECT 'R-003', 'orders', row_id FROM stg_orders
  WHERE order_date IS NOT NULL AND DATE(order_date) > DATE('2026-12-31')
UNION ALL SELECT 'R-004', 'customers', row_id FROM stg_customers
  WHERE loyalty_points < 0 OR loyalty_points > 5000000
UNION ALL SELECT 'R-005', 'products', row_id FROM stg_products WHERE unit_price < 0.01

-- allowed values
UNION ALL SELECT 'A-001', 'orders', row_id FROM stg_orders
  WHERE status IS NOT NULL AND status NOT IN ('Completed','Shipped','Pending','Cancelled','Returned')
UNION ALL SELECT 'A-002', 'orders', row_id FROM stg_orders
  WHERE channel IS NOT NULL AND channel NOT IN ('Web','Mobile','Store')
UNION ALL SELECT 'A-003', 'orders', row_id FROM stg_orders
  WHERE payment_method IS NOT NULL AND payment_method NOT IN ('Card','UPI','NetBanking','COD')
UNION ALL SELECT 'A-004', 'customers', row_id FROM stg_customers
  WHERE country IS NOT NULL AND country NOT IN
    ('IN','US','GB','DE','FR','CA','AU','JP','BR','ZA','NG','PK','BD','NL','SE','EG','AE','SG','MY','PH')

-- pattern (SQLite  is the closest portable match to the engine regex)
UNION ALL SELECT 'P-001', 'customers', row_id FROM stg_customers
  WHERE email IS NOT NULL AND email NOT LIKE '%_@_%._%'
UNION ALL SELECT 'P-002', 'orders', row_id FROM stg_orders
  WHERE order_id IS NOT NULL AND (
    LENGTH(order_id) <> 10
    OR SUBSTR(order_id, 1, 3) <> 'ORD'
    OR SUBSTR(order_id, 4, 1) NOT BETWEEN '0' AND '9'
    OR SUBSTR(order_id, 5, 1) NOT BETWEEN '0' AND '9'
    OR SUBSTR(order_id, 6, 1) NOT BETWEEN '0' AND '9'
    OR SUBSTR(order_id, 7, 1) NOT BETWEEN '0' AND '9'
    OR SUBSTR(order_id, 8, 1) NOT BETWEEN '0' AND '9'
    OR SUBSTR(order_id, 9, 1) NOT BETWEEN '0' AND '9'
    OR SUBSTR(order_id, 10, 1) NOT BETWEEN '0' AND '9')

-- referential integrity (anti-join, nulls excluded: completeness owns them)
UNION ALL SELECT 'RI-001', 'orders', o.row_id FROM stg_orders o
  LEFT JOIN stg_customers c ON c.customer_id = o.customer_id
  WHERE o.customer_id IS NOT NULL AND c.customer_id IS NULL
UNION ALL SELECT 'RI-002', 'order_items', i.row_id FROM stg_order_items i
  LEFT JOIN stg_products p ON p.product_id = i.product_id
  WHERE i.product_id IS NOT NULL AND p.product_id IS NULL
UNION ALL SELECT 'RI-003', 'order_items', i.row_id FROM stg_order_items i
  LEFT JOIN stg_orders o ON o.order_id = i.order_id
  WHERE i.order_id IS NOT NULL AND o.order_id IS NULL

-- consistency
UNION ALL SELECT 'K-001', 'orders', row_id FROM stg_orders
  WHERE discount_amount IS NOT NULL AND total_amount IS NOT NULL
    AND discount_amount > total_amount
UNION ALL SELECT 'K-002', 'orders', o.row_id FROM stg_orders o
  JOIN stg_customers c ON c.customer_id = o.customer_id
  WHERE o.order_date < c.signup_date

ORDER BY rule_id, tbl, row_id;