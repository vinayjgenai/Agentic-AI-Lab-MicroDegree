from app.db import init_db
from app.manager import list_pending_refunds, resume_refund


init_db()
print("ShopEasy manager demo — type 'exit' to quit.")

while True:
    pending = list_pending_refunds()
    if pending:
        print("\nPending refunds:")
        for refund in pending:
            print(
                f"ID {refund['refund_id']}: order {refund['order_id']} "
                f"({refund['item']}), ₹{refund['amount']}, "
                f"customer {refund['customer_id']}"
            )
    else:
        print("\nNo refunds are awaiting approval.")

    choice = input("Refund ID to review, or 'exit': ").strip()
    if choice.lower() == "exit":
        break

    try:
        refund_id = int(choice)
    except ValueError:
        print("Enter a numeric refund ID or 'exit'.")
        continue

    decision = input("Approve or reject? [a/r]: ").strip().lower()
    if decision not in {"a", "r"}:
        print("Enter 'a' to approve or 'r' to reject.")
        continue

    try:
        message = resume_refund(
            refund_id,
            "approve" if decision == "a" else "reject",
        )
    except (LookupError, ValueError) as error:
        print(error)
    else:
        print(f"Refund {refund_id}: {message}")