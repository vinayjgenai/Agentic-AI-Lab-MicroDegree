import argparse
import json
import sqlite3
import tempfile
from contextlib import ExitStack, contextmanager
from pathlib import Path
from typing import Generator
from uuid import uuid4
from unittest.mock import patch

from langchain_core.runnables import RunnableConfig

import app.db
import app.manager
import app.memory
from app.graph import ShopState, checkpointer, shop_graph
from app.intent import classify_message


GOLDEN_SET_PATH = Path(__file__).with_name("golden_set.json")


@contextmanager
def isolated_databases() -> Generator[Path, None, None]:
    with tempfile.TemporaryDirectory() as temp_dir:
        shop_db = Path(temp_dir) / "shop.db"
        memory_db = Path(temp_dir) / "memory.db"
        with ExitStack() as stack:
            for target in (
                "app.db.DB_PATH",
                "app.manager.DB_PATH",
                "app.refunds.DB_PATH",
                "app.tools.DB_PATH",
            ):
                stack.enter_context(patch(target, shop_db))
            stack.enter_context(patch("app.memory.MEMORY_DB_PATH", memory_db))
            app.db.init_db()
            yield shop_db


def read_audit_actions(database_path: Path, order_id: int) -> set[str]:
    connection = sqlite3.connect(database_path)
    try:
        rows = connection.execute(
            "SELECT action FROM audit_log WHERE order_id = ?",
            (order_id,),
        ).fetchall()
        return {row[0] for row in rows}
    finally:
        connection.close()


def read_refund_status(database_path: Path, order_id: int) -> str | None:
    connection = sqlite3.connect(database_path)
    try:
        row = connection.execute(
            "SELECT status FROM refunds WHERE order_id = ?",
            (order_id,),
        ).fetchone()
        return row[0] if row else None
    finally:
        connection.close()


def run_workflow_case(case: dict) -> tuple[bool, str]:
    thread_id = f"eval-{case['id']}-{uuid4()}"
    config: RunnableConfig = {"configurable": {"thread_id": thread_id}}

    try:
        with isolated_databases() as shop_db:
            if case["kind"] == "memory":
                for step in case["steps"]:
                    graph_input: ShopState = {
                        "customer_id": step.get(
                            "customer_id",
                            case["customer_id"],
                        ),
                        "intent": step["intent"],
                        "thread_id": thread_id,
                    }
                    if "response_style" in step:
                        graph_input["response_style"] = step["response_style"]

                    result = shop_graph.invoke(graph_input, config)
                    if result.get("__interrupt__"):
                        return False, "Memory workflow unexpectedly interrupted."

                    expected_message = step.get("expected_message_contains")
                    if expected_message not in result["message"]:
                        return False, (
                            f"Expected response to contain {expected_message!r}; "
                            f"got {result['message']!r}."
                        )

                    if "expected_response_style" in step:
                        actual_style = app.memory.get_response_style(
                            graph_input["customer_id"]
                        )
                        if actual_style != step["expected_response_style"]:
                            return False, (
                                f"Expected preference "
                                f"{step['expected_response_style']!r}; "
                                f"got {actual_style!r}."
                            )

                return True, "preference save, read, isolation, and forget passed"

            graph_input: ShopState = {
                "customer_id": case["customer_id"],
                "order_id": case["order_id"],
                "intent": case["kind"],
                "thread_id": thread_id,
            }
            result = shop_graph.invoke(graph_input, config)

            if case["kind"] == "order_status":
                message = result["message"]
                expected_exact = case.get("expected_message")
                expected_part = case.get("expected_message_contains")
                if expected_exact is not None:
                    passed = message == expected_exact
                elif expected_part is not None:
                    passed = expected_part in message
                else:
                    passed = False
                return passed, message

            expected_status = case["expected_status"]
            message = result.get("message", "")
            if case.get("manager_decision"):
                if not result.get("__interrupt__"):
                    return False, "Graph did not pause for manager approval."

                pending = next(
                    (
                        refund
                        for refund in app.manager.list_pending_refunds()
                        if refund["order_id"] == case["order_id"]
                    ),
                    None,
                )
                if pending is None or pending["thread_id"] != thread_id:
                    return False, "Pending refund is not linked to its graph thread."

                message = app.manager.resume_refund(
                    pending["refund_id"],
                    case["manager_decision"],
                )
                actual_status = read_refund_status(shop_db, case["order_id"])
            else:
                actual_status = result.get("refund_status")

            passed = actual_status == expected_status
            expected_reason = case.get("expected_reason")
            if expected_reason is not None:
                passed = passed and result.get("refund_reason") == expected_reason

            expected_message = case.get("expected_message_contains")
            if expected_message is not None:
                passed = passed and expected_message in message

            expected_audit_actions = set(case.get("expected_audit_actions", []))
            if expected_audit_actions:
                actual_audit_actions = read_audit_actions(shop_db, case["order_id"])
                passed = passed and expected_audit_actions.issubset(
                    actual_audit_actions
                )

            detail = (
                f"status={actual_status}, "
                f"reason={result.get('refund_reason')}, "
                f"message={message}"
            )
            return passed, detail
    finally:
        checkpointer.delete_thread(thread_id)


def run_intent_cases(cases: list[dict]) -> tuple[int, int]:
    passed_count = 0
    for case in cases:
        result = classify_message(case["message"])
        passed = (
            result.intent == case["expected_intent"]
            and result.order_id == case["expected_order_id"]
            and result.response_style == case["expected_response_style"]
        )
        if passed:
            passed_count += 1
        outcome = "PASS" if passed else "FAIL"
        print(
            f"[{outcome}] intent/{case['id']}: "
            f"{result.model_dump()}"
        )
    return passed_count, len(cases)


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Run deterministic workflow evaluations."
    )
    parser.add_argument(
        "--llm",
        action="store_true",
        help="Also call Gemini for each intent case; this makes API requests.",
    )
    args = parser.parse_args()

    golden_set = json.loads(GOLDEN_SET_PATH.read_text(encoding="utf-8"))
    workflow_passed = 0
    workflow_cases = golden_set["workflow_cases"]

    for case in workflow_cases:
        passed, detail = run_workflow_case(case)
        if passed:
            workflow_passed += 1
        outcome = "PASS" if passed else "FAIL"
        print(f"[{outcome}] workflow/{case['id']}: {detail}")

    print(
        f"Workflow checks: {workflow_passed}/{len(workflow_cases)} passed."
    )

    if not args.llm:
        print("Intent checks skipped. Use --llm to make Gemini API requests.")
        return 0 if workflow_passed == len(workflow_cases) else 1

    intent_passed, intent_total = run_intent_cases(golden_set["intent_cases"])
    print(f"Intent checks: {intent_passed}/{intent_total} passed.")
    all_passed = (
        workflow_passed == len(workflow_cases)
        and intent_passed == intent_total
    )
    return 0 if all_passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
