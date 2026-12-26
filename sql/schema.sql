-- Validated TARGET schema. Apply AFTER remediation, never to raw staging.
-- Deliberately different from the staging layer: PK/UNIQUE/FK/CHECK here encode
-- the rules the DQ engine reports on. That contrast is the whole point:
-- constraints are row-local and single-table, so they cannot catch
-- K-002 (order before signup, cross-table) or a total that disagrees with its
-- line items (cross-row).


CREATE TABLE customers (
    customer_id      TEXT PRIMARY KEY,
    email            TEXT NOT NULL UNIQUE CHECK (email LIKE '%_@_%._%'),
    signup_date      TEXT NOT NULL,             -- ISO-8601 YYYY-MM-DD
    country          TEXT NOT NULL CHECK (country IN
        ('IN','US','GB','DE','FR','CA','AU','JP','BR','ZA',
         'NG','PK','BD','NL','SE','EG','AE','SG','MY','PH')),
    city             TEXT,
    customer_segment TEXT NOT NULL,
    -- nullable on purpose: sparse loyalty points are natural noise, not a defect
    loyalty_points   INTEGER DEFAULT 0 CHECK (loyalty_points >= 0)
);

CREATE TABLE products (
    product_id   TEXT PRIMARY KEY,
    product_name TEXT NOT NULL,
    category     TEXT NOT NULL,
    unit_price   REAL NOT NULL CHECK (unit_price > 0),
    is_active    INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0, 1))
);

CREATE TABLE orders (
    order_id         TEXT PRIMARY KEY,
    customer_id      TEXT NOT NULL REFERENCES customers(customer_id),
    order_date       TEXT NOT NULL,
    status           TEXT NOT NULL CHECK (status IN ('Completed','Shipped','Pending','Cancelled','Returned')),
    channel          TEXT NOT NULL CHECK (channel IN ('Web','Mobile','Store')),
    payment_method   TEXT NOT NULL CHECK (payment_method IN ('Card','UPI','NetBanking','COD')),
    total_amount     REAL NOT NULL CHECK (total_amount >= 0),
    discount_amount  REAL NOT NULL DEFAULT 0 CHECK (discount_amount >= 0),
    CHECK (discount_amount <= total_amount)
);

CREATE TABLE order_items (
    item_id    TEXT PRIMARY KEY,
    order_id   TEXT NOT NULL REFERENCES orders(order_id),
    product_id TEXT NOT NULL REFERENCES products(product_id),
    quantity   INTEGER NOT NULL CHECK (quantity >= 1),
    unit_price REAL NOT NULL CHECK (unit_price > 0),
    line_total REAL NOT NULL CHECK (line_total >= 0)
);

CREATE INDEX idx_orders_customer ON orders(customer_id);
CREATE INDEX idx_items_order ON order_items(order_id);
CREATE INDEX idx_items_product ON order_items(product_id);