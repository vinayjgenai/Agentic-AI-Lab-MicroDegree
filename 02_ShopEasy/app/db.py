import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path

DB_PATH = Path(__file__).resolve().parent.parent / "data" / "shop.db"


def init_db() -> None:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    now = datetime.now(timezone.utc)

    orders = [
        (101, "C001", "Wireless Mouse", 499, "delivered",
         (now - timedelta(days=2)).isoformat()),
        (102, "C001", "Headphones", 2499, "delivered",
         (now - timedelta(days=3)).isoformat()),
        (103, "C001", "Desk Lamp", 899, "shipped", None),
        (104, "C001", "Keyboard", 1299, "delivered",
         (now - timedelta(days=10)).isoformat()),
        (105, "C001", "Monitor", 4999, "delivered",
         (now - timedelta(days=1)).isoformat()),
        (106, "C001", "Webcam", 2499, "delivered",
         (now - timedelta(days=1)).isoformat()),
        (107, "C001", "Smartwatch", 3499, "delivered",
         (now - timedelta(days=2)).isoformat()),
        (201, "C002", "USB-C Hub", 799, "delivered",
         (now - timedelta(days=1)).isoformat()),
    ]

    connection = sqlite3.connect(DB_PATH)
    try:
        connection.execute("PRAGMA foreign_keys = ON")
        connection.executescript("""
            CREATE TABLE IF NOT EXISTS customers (
                customer_id TEXT PRIMARY KEY,
                name TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS orders (
                order_id INTEGER PRIMARY KEY,
                customer_id TEXT NOT NULL REFERENCES customers(customer_id),
                item TEXT NOT NULL,
                amount INTEGER NOT NULL CHECK (amount >= 0),
                status TEXT NOT NULL,
                delivered_at TEXT
            );

            CREATE TABLE IF NOT EXISTS refunds (
                refund_id INTEGER PRIMARY KEY AUTOINCREMENT,
                order_id INTEGER NOT NULL UNIQUE REFERENCES orders(order_id),
                amount INTEGER NOT NULL,
                status TEXT NOT NULL,
                created_at TEXT NOT NULL,
                thread_id TEXT
            );

            CREATE TABLE IF NOT EXISTS audit_log (
                audit_id INTEGER PRIMARY KEY AUTOINCREMENT,
                customer_id TEXT NOT NULL,
                action TEXT NOT NULL,
                order_id INTEGER,
                details TEXT NOT NULL,
                created_at TEXT NOT NULL
            );
        """)

        refund_columns = {
            column[1]
            for column in connection.execute("PRAGMA table_info(refunds)")
        }
        if "thread_id" not in refund_columns:
            connection.execute("ALTER TABLE refunds ADD COLUMN thread_id TEXT")

        connection.executemany(
            "INSERT OR IGNORE INTO customers (customer_id, name) VALUES (?, ?)",
            [("C001", "Alex"), ("C002", "Sam")],
        )
        connection.executemany(
            """INSERT OR IGNORE INTO orders
               (order_id, customer_id, item, amount, status, delivered_at)
               VALUES (?, ?, ?, ?, ?, ?)""",
            orders,
        )
        connection.commit()
    finally:
        connection.close()