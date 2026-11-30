import sqlite3
from typing import Literal

from langgraph.types import Command

from app.db import DB_PATH
from app.graph import shop_graph


def list_pending_refunds() -> list[sqlite3.Row]:
    connection = sqlite3.connect(DB_PATH)
    connection.row_factory = sqlite3.Row
    try:
        return connection.execute(
            """SELECT r.refund_id, r.order_id, r.amount, r.created_at,
                      r.thread_id, o.customer_id, o.item
               FROM refunds AS r
               JOIN orders AS o ON o.order_id = r.order_id
               WHERE r.status = 'pending_approval'
               ORDER BY r.created_at"""
        ).fetchall()
    finally:
        connection.close()


def resume_refund(
    refund_id: int,
    decision: Literal["approve", "reject"],
) -> str:
    if decision not in {"approve", "reject"}:
        raise ValueError("Decision must be 'approve' or 'reject'.")

    connection = sqlite3.connect(DB_PATH)
    connection.row_factory = sqlite3.Row

    try:
        row = connection.execute(
            """SELECT r.status, r.thread_id
               FROM refunds AS r
               WHERE r.refund_id = ?""",
            (refund_id,),
        ).fetchone()
    finally:
        connection.close()

    if row is None:
        raise LookupError(f"Refund {refund_id} was not found.")
    if row["status"] != "pending_approval":
        raise ValueError(f"Refund {refund_id} is already {row['status']}.")
    thread_id = row["thread_id"]
    if not thread_id:
        raise ValueError(f"Refund {refund_id} has no saved conversation thread.")

    result = shop_graph.invoke(
        Command(resume=decision),
        config={"configurable": {"thread_id": thread_id}},
    )
    message = result.get("message")
    if not message:
        raise RuntimeError(f"Resuming refund {refund_id} produced no response.")
    return message