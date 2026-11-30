import sqlite3
from datetime import datetime, timedelta, timezone

from app.db import DB_PATH


def get_customer_order(customer_id: str, order_id: int) -> dict | None:
    connection = sqlite3.connect(DB_PATH)
    connection.row_factory = sqlite3.Row
    try:
        row = connection.execute(
            """SELECT order_id, customer_id, item, amount, status, delivered_at
               FROM orders
               WHERE order_id = ? AND customer_id = ?""",
            (order_id, customer_id),
        ).fetchone()
        return dict(row) if row else None
    finally:
        connection.close()


def check_refund_eligibility(customer_id: str, order_id: int) -> dict:
    order = get_customer_order(customer_id, order_id)

    # Don't reveal whether an order exists if it belongs to another customer.
    if order is None:
        return {"eligible": False, "reason": "order_not_found"}

    if order["status"] != "delivered":
        return {"eligible": False, "reason": "not_delivered"}

    if order["delivered_at"] is None:
        raise ValueError(f"Delivered order {order_id} has no delivery date")

    delivered_at = datetime.fromisoformat(order["delivered_at"])
    if delivered_at.tzinfo is None:
        delivered_at = delivered_at.replace(tzinfo=timezone.utc)

    age = datetime.now(timezone.utc) - delivered_at
    if age < timedelta(0) or age > timedelta(days=7):
        return {"eligible": False, "reason": "outside_return_window"}

    connection = sqlite3.connect(DB_PATH)
    try:
        refund = connection.execute(
            "SELECT 1 FROM refunds WHERE order_id = ?",
            (order_id,),
        ).fetchone()
    finally:
        connection.close()

    if refund:
        return {"eligible": False, "reason": "already_refunded"}

    return {
        "eligible": True,
        "reason": "eligible",
        "amount": order["amount"],
    }