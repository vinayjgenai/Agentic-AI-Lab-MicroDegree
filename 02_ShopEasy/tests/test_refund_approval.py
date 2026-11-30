import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

from langchain_core.runnables import RunnableConfig

import app.assistant
import app.db
import app.manager
from app.graph import checkpointer, shop_graph


class RefundApprovalTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.database_path = Path(self.temp_dir.name) / "shop.db"
        self.thread_id = f"approval-test-{uuid4()}"
        self.patchers = [
            patch("app.db.DB_PATH", self.database_path),
            patch("app.refunds.DB_PATH", self.database_path),
            patch("app.manager.DB_PATH", self.database_path),
        ]
        for patcher in self.patchers:
            patcher.start()
        app.db.init_db()

    def tearDown(self) -> None:
        checkpointer.delete_thread(self.thread_id)
        for patcher in reversed(self.patchers):
            patcher.stop()
        self.temp_dir.cleanup()

    def test_manager_approval_resumes_graph_and_updates_refund(self) -> None:
        refund_id = self._start_pending_refund(106)

        message = app.manager.resume_refund(refund_id, "approve")

        self.assertIn("approved by a manager", message)
        self.assertEqual(self._refund_status(refund_id), "approved")

    def test_manager_rejection_resumes_graph_and_updates_refund(self) -> None:
        refund_id = self._start_pending_refund(102)

        message = app.manager.resume_refund(refund_id, "reject")

        self.assertIn("rejected by a manager", message)
        self.assertEqual(self._refund_status(refund_id), "rejected")

    def test_customer_thread_waits_for_manager_before_accepting_more_messages(self) -> None:
        self._start_pending_refund(105)

        with patch("app.assistant.classify_message") as classify_message:
            response, approval_pending = app.assistant.handle_message(
                "C001",
                "Where is my other order?",
                self.thread_id,
            )

        self.assertTrue(approval_pending)
        self.assertIn("waiting for manager approval", response)
        classify_message.assert_not_called()

    def _start_pending_refund(self, order_id: int) -> int:
        config: RunnableConfig = {
            "configurable": {"thread_id": self.thread_id}
        }
        result = shop_graph.invoke(
            {
                "customer_id": "C001",
                "order_id": order_id,
                "intent": "refund",
                "thread_id": self.thread_id,
            },
            config,
        )
        self.assertIn("__interrupt__", result)

        pending = app.manager.list_pending_refunds()
        self.assertEqual(len(pending), 1)
        self.assertEqual(pending[0]["thread_id"], self.thread_id)
        return pending[0]["refund_id"]

    def _refund_status(self, refund_id: int) -> str:
        connection = sqlite3.connect(self.database_path)
        try:
            row = connection.execute(
                "SELECT status FROM refunds WHERE refund_id = ?",
                (refund_id,),
            ).fetchone()
        finally:
            connection.close()

        self.assertIsNotNone(row)
        return row[0]


if __name__ == "__main__":
    unittest.main()
