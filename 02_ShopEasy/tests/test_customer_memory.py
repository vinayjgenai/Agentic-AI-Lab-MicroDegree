import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

from langchain_core.runnables import RunnableConfig

import app.memory
from app.graph import checkpointer, shop_graph


class CustomerMemoryTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.thread_id = f"memory-test-{uuid4()}"
        self.memory_db = Path(self.temp_dir.name) / "memory.db"
        self.memory_path_patcher = patch(
            "app.memory.MEMORY_DB_PATH",
            self.memory_db,
        )
        self.memory_path_patcher.start()

    def tearDown(self) -> None:
        checkpointer.delete_thread(self.thread_id)
        self.memory_path_patcher.stop()
        self.temp_dir.cleanup()

    def test_preference_is_scoped_to_customer(self) -> None:
        app.memory.set_response_style("C001", "concise")

        self.assertEqual(app.memory.get_response_style("C001"), "concise")
        self.assertIsNone(app.memory.get_response_style("C002"))

    def test_preference_is_saved_and_used_by_graph(self) -> None:
        config: RunnableConfig = {
            "configurable": {"thread_id": self.thread_id}
        }
        saved = shop_graph.invoke(
            {
                "customer_id": "C001",
                "intent": "remember_preference",
                "response_style": "concise",
                "thread_id": self.thread_id,
            },
            config,
        )
        policy = shop_graph.invoke(
            {
                "customer_id": "C001",
                "intent": "policy",
                "thread_id": self.thread_id,
            },
            config,
        )

        self.assertIn("keep my replies concise", saved["message"])
        self.assertIn("Under ₹1,000: auto-approved", policy["message"])
        self.assertEqual(app.memory.get_response_style("C001"), "concise")

    def test_customer_can_forget_saved_preference(self) -> None:
        app.memory.set_response_style("C001", "detailed")
        config: RunnableConfig = {
            "configurable": {"thread_id": self.thread_id}
        }

        result = shop_graph.invoke(
            {
                "customer_id": "C001",
                "intent": "forget_preference",
                "thread_id": self.thread_id,
            },
            config,
        )

        self.assertIn("cleared your saved", result["message"])
        self.assertIsNone(app.memory.get_response_style("C001"))


if __name__ == "__main__":
    unittest.main()
