import sqlite3
from datetime import datetime, timedelta, timezone
from typing import Literal

from app.db import DB_PATH


def request_refund(customer_id: str, order_id: int, thread_id: str) -> dict:
    connection = sqlite3.connect(DB_PATH)
    connection.row_factory = sqlite3.Row

    try:
        # Serialize refund requests so concurrent calls cannot create duplicates.
        connection.execute("BEGIN IMMEDIATE")

        order = connection.execute(
            """SELECT order_id, amount, status, delivered_at
               FROM orders
               WHERE order_id = ? AND customer_id = ?""",
            (order_id, customer_id),
        ).fetchone()

        if order is None:
            result = {"status": "denied", "reason": "order_not_found"}
        elif order["status"] != "delivered":
            result = {"status": "denied", "reason": "not_delivered"}
        else:
            existing = connection.execute(
                "SELECT status FROM refunds WHERE order_id = ?",
                (order_id,),
            ).fetchone()

            if existing:
                existing_status = existing["status"]
                if existing_status == "pending_approval":
                    reason = "already_requested"
                elif existing_status == "rejected":
                    reason = "previously_rejected"
                else:
                    reason = "already_refunded"
                result = {"status": "denied", "reason": reason}
            elif order["delivered_at"] is None:
                raise ValueError(f"Delivered order {order_id} has no delivery date")
            else:
                delivered_at = datetime.fromisoformat(order["delivered_at"])
                if delivered_at.tzinfo is None:
                    delivered_at = delivered_at.replace(tzinfo=timezone.utc)

                age = datetime.now(timezone.utc) - delivered_at
                if age < timedelta(0) or age > timedelta(days=7):
                    result = {
                        "status": "denied",
                        "reason": "outside_return_window",
                    }
                else:
                    amount = int(order["amount"])
                    status = "approved" if amount < 1000 else "pending_approval"

                    cursor = connection.execute(
                        """INSERT INTO refunds
                           (order_id, amount, status, created_at, thread_id)
                           VALUES (?, ?, ?, ?, ?)""",
                        (
                            order_id,
                            amount,
                            status,
                            datetime.now(timezone.utc).isoformat(),
                            thread_id,
                        ),
                    )
                    result = {
                        "status": status,
                        "amount": amount,
                        "refund_id": cursor.lastrowid,
                    }

        details = result.get("reason", f"amount={result.get('amount')}")
        connection.execute(
            """INSERT INTO audit_log
               (customer_id, action, order_id, details, created_at)
               VALUES (?, ?, ?, ?, ?)""",
            (
                customer_id,
                f"refund_request_{result['status']}",
                order_id,
                details,
                datetime.now(timezone.utc).isoformat(),
            ),
        )
        connection.commit()
        return result
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def decide_refund(
    refund_id: int,
    decision: Literal["approve", "reject"],
) -> str:
    if decision not in {"approve", "reject"}:
        raise ValueError("Decision must be 'approve' or 'reject'.")

    new_status = "approved" if decision == "approve" else "rejected"
    connection = sqlite3.connect(DB_PATH)
    connection.row_factory = sqlite3.Row

    try:
        connection.execute("BEGIN IMMEDIATE")
        row = connection.execute(
            """SELECT r.status, r.order_id, o.customer_id
               FROM refunds AS r
               JOIN orders AS o ON o.order_id = r.order_id
               WHERE r.refund_id = ?""",
            (refund_id,),
        ).fetchone()

        if row is None:
            raise LookupError(f"Refund {refund_id} was not found.")
        if row["status"] == new_status:
            connection.commit()
            return new_status
        if row["status"] != "pending_approval":
            raise ValueError(f"Refund {refund_id} is already {row['status']}.")

        connection.execute(
            """UPDATE refunds SET status = ?
               WHERE refund_id = ? AND status = 'pending_approval'""",
            (new_status, refund_id),
        )
        connection.execute(
            """INSERT INTO audit_log
               (customer_id, action, order_id, details, created_at)
               VALUES (?, ?, ?, ?, ?)""",
            (
                row["customer_id"],
                f"manager_refund_{new_status}",
                row["order_id"],
                f"refund_id={refund_id}",
                datetime.now(timezone.utc).isoformat(),
            ),
        )
        connection.commit()
        return new_status
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()