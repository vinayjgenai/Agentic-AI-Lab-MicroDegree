import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal


ResponseStyle = Literal["concise", "detailed"]
MEMORY_DB_PATH = Path(__file__).resolve().parent.parent / "data" / "memory.db"


def _connect() -> sqlite3.Connection:
    MEMORY_DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(MEMORY_DB_PATH)
    try:
        connection.execute("""
            CREATE TABLE IF NOT EXISTS customer_preferences (
                customer_id TEXT PRIMARY KEY,
                response_style TEXT NOT NULL
                    CHECK (response_style IN ('concise', 'detailed')),
                updated_at TEXT NOT NULL
            )
        """)
        connection.commit()
    except Exception:
        connection.close()
        raise
    return connection


def set_response_style(customer_id: str, response_style: ResponseStyle) -> None:
    if response_style not in {"concise", "detailed"}:
        raise ValueError("Response style must be 'concise' or 'detailed'.")

    connection = _connect()
    try:
        connection.execute(
            """INSERT INTO customer_preferences
               (customer_id, response_style, updated_at)
               VALUES (?, ?, ?)
               ON CONFLICT(customer_id) DO UPDATE SET
                   response_style = excluded.response_style,
                   updated_at = excluded.updated_at""",
            (
                customer_id,
                response_style,
                datetime.now(timezone.utc).isoformat(),
            ),
        )
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def get_response_style(customer_id: str) -> ResponseStyle | None:
    connection = _connect()
    try:
        row = connection.execute(
            "SELECT response_style FROM customer_preferences WHERE customer_id = ?",
            (customer_id,),
        ).fetchone()
        if row is None:
            return None
        return row[0]
    finally:
        connection.close()


def clear_response_style(customer_id: str) -> bool:
    connection = _connect()
    try:
        cursor = connection.execute(
            "DELETE FROM customer_preferences WHERE customer_id = ?",
            (customer_id,),
        )
        connection.commit()
        return cursor.rowcount > 0
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()
