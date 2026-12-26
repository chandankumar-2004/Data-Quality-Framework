"""Deterministic synthetic ecommerce dataset generator.

The data is SYNTHETIC. It is not real customer or order data and must be
described that way in the README and in interviews. Fixed seed means every run
produces byte-identical data, so a results file is always reproducible.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

SEED = 20270101
N_CUSTOMERS = 2500
N_ORDERS = 10000
N_PRODUCTS = 400

COUNTRIES = ["IN", "US", "GB", "DE", "FR", "CA", "AU", "JP", "BR", "ZA",
             "NG", "PK", "BD", "NL", "SE", "EG", "AE", "SG", "MY", "PH"]
CATEGORIES = ["Electronics", "Home", "Apparel", "Beauty", "Sports", "Books"]
PAYMENTS = ["Card", "UPI", "NetBanking", "COD"]
CHANNELS = ["Web", "Mobile", "Store"]
STATUSES = ["Completed", "Shipped", "Pending", "Cancelled", "Returned"]

def _rng() -> np.random.Generator:
    return np.random.default_rng(SEED)

def _customers(rng: np.random.Generator) -> pd.DataFrame:
    start = pd.Timestamp("2022-01-01")
    last = pd.Timestamp("2023-12-31")
    signup = start + pd.to_timedelta(rng.integers(0, 1000, N_CUSTOMERS), unit="D")
    signup = signup.where(signup < last, last - pd.Timedelta(days=30))

    city_null = rng.random(N_CUSTOMERS) < 0.01
    points_null = rng.random(N_CUSTOMERS) < 0.01

    return pd.DataFrame({
        "customer_id": [f"CUST{i:05d}" for i in range(1, N_CUSTOMERS + 1)],
        "email": [f"user{i:05d}@example.com" for i in range(1, N_CUSTOMERS + 1)],
        "signup_date": signup.strftime("%Y-%m-%d"),
        "country": rng.choice(COUNTRIES, N_CUSTOMERS),
        # natural messiness no rule covers on purpose: sparse city and points
        "city": [None if flag else f"City{i:04d}" for i, flag in enumerate(city_null)],
        "customer_segment": rng.choice(["New", "Returning", "VIP"], N_CUSTOMERS, p=[0.6, 0.3, 0.1]),
        "loyalty_points": [
            None if flag else int(value)
            for flag, value in zip(points_null, rng.integers(0, 200000, N_CUSTOMERS))
        ],
    })

def _products(rng: np.random.Generator) -> pd.DataFrame:
    return pd.DataFrame({
        "product_id": [f"PRD{i:05d}" for i in range(1, N_PRODUCTS + 1)],
        "product_name": [f"Product {i:04d}" for i in range(1, N_PRODUCTS + 1)],
        "category": rng.choice(CATEGORIES, N_PRODUCTS),
        "unit_price": np.round(rng.uniform(5, 800, N_PRODUCTS), 2),
        "is_active": rng.choice([0, 1], N_PRODUCTS, p=[0.05, 0.95]),
    })

def _orders(rng: np.random.Generator, customers: pd.DataFrame) -> pd.DataFrame:
    # order_date is drawn AFTER the chosen customer's signup_date, otherwise
    # clean data would fail K-002 (order_after_signup) by construction
    customer_idx = rng.integers(0, len(customers), N_ORDERS)
    chosen = customers.iloc[customer_idx]
    signup = pd.to_datetime(chosen["signup_date"].to_numpy())
    order_date = signup + pd.to_timedelta(rng.integers(0, 700, N_ORDERS), unit="D")
    return pd.DataFrame({
        "order_id": [f"ORD{i:07d}" for i in range(1, N_ORDERS + 1)],
        "customer_id": chosen["customer_id"].to_numpy(),
        "order_date": order_date.strftime("%Y-%m-%d"),
        "status": rng.choice(STATUSES, N_ORDERS, p=[0.72, 0.16, 0.07, 0.04, 0.01]),
        "channel": rng.choice(CHANNELS, N_ORDERS, p=[0.55, 0.38, 0.07]),
        "payment_method": rng.choice(PAYMENTS, N_ORDERS),
        "discount_amount": np.round(rng.choice([0.0, 0.0, 0.0, 5.0, 12.5], N_ORDERS), 2),
    })

def _order_items(
    rng: np.random.Generator, orders: pd.DataFrame, products: pd.DataFrame
) -> pd.DataFrame:
    rows: list[dict] = []
    item_no = 1
    for order_id in orders["order_id"]:
        for _ in range(int(rng.integers(1, 4))):
            product = products.iloc[rng.integers(0, len(products))]
            quantity = int(rng.integers(1, 5))
            unit_price = round(float(product["unit_price"]) * float(rng.uniform(0.9, 1.1)), 2)
            rows.append({
                "item_id": f"ITM{item_no:07d}",
                "order_id": order_id,
                "product_id": product["product_id"],
                "quantity": quantity,
                "unit_price": unit_price,
                "line_total": round(quantity * unit_price, 2),
            })
            item_no += 1
    return pd.DataFrame(rows)

def build_tables(output_dir: str | Path) -> dict[str, pd.DataFrame]:
    """Generate all four tables, write them to <output_dir>/raw, return them."""
    output_dir = Path(output_dir)
    raw = output_dir / "raw"
    raw.mkdir(parents=True, exist_ok=True)

    rng = _rng()
    customers = _customers(rng)
    products = _products(rng)
    orders = _orders(rng, customers)

    items = _order_items(rng, orders, products)
    # derived totals so discount <= total and total >= 0 hold on clean data:
    # cap the discount at half the subtotal before subtracting it
    sums = items.groupby("order_id").agg(subtotal=("line_total", "sum"), n_lines=("item_id", "size"))
    orders = orders.merge(sums, left_on="order_id", right_index=True, how="left")
    orders["discount_amount"] = np.minimum(
        orders["discount_amount"], np.round(orders["subtotal"] * 0.5, 2)
    )
    orders["total_amount"] = np.round(orders["subtotal"] - orders["discount_amount"], 2)
    orders = orders.drop(columns=["subtotal", "n_lines"])

    # surrogate load key: stable and unique per table. The business keys are
    # deliberately unconstrained so duplicates can exist and be detected.
    for name, frame in (("customers", customers), ("products", products),
                        ("orders", orders), ("order_items", items)):
        frame.insert(0, "row_id", np.arange(1, len(frame) + 1))
        frame.to_csv(raw / f"{name}.csv", index=False)

    return {
        "customers": customers,
        "products": products,
        "orders": orders,
        "order_items": items,
    }