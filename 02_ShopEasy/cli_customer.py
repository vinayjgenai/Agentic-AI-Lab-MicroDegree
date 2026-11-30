import os

from dotenv import load_dotenv

from app.assistant import handle_message
from app.db import init_db


load_dotenv()
customer_id = os.getenv("DEMO_CUSTOMER_ID")
if not customer_id:
    raise RuntimeError("DEMO_CUSTOMER_ID is missing from .env.")

thread_id = os.getenv("DEMO_THREAD_ID")
if not thread_id:
    raise RuntimeError("DEMO_THREAD_ID is missing from .env.")

init_db()
print("ShopEasy demo — type 'exit' to quit.")
while True:
    message = input("You: ").strip()
    if message.lower() == "exit":
        break
    if not message:
        continue

    response, approval_pending = handle_message(customer_id, message, thread_id)
    print("ShopEasy:", response)
    if approval_pending:
        print("End this session while the manager reviews the request.")
        break