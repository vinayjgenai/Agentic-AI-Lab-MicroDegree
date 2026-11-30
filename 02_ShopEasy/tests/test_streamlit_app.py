import os
import unittest
from pathlib import Path
from unittest.mock import patch

from streamlit.testing.v1 import AppTest


class ShopEasyStreamlitTests(unittest.TestCase):
    def test_chat_page_renders_without_calling_gemini(self) -> None:
        with patch.dict(os.environ, {"DEMO_CUSTOMER_ID": "C001"}):
            app = AppTest.from_file(
                str(Path(__file__).resolve().parents[1] / "streamlit_app.py")
            ).run()

        self.assertFalse(app.exception)
        self.assertEqual(app.title[0].value, "ShopEasy support")
        self.assertEqual(len(app.chat_input), 1)


if __name__ == "__main__":
    unittest.main()
