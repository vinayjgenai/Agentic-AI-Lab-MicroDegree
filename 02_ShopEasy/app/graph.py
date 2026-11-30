import sqlite3
from pathlib import Path
from typing import TypedDict

from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import interrupt

from app.memory import (
    ResponseStyle,
    clear_response_style,
    get_response_style,
    set_response_style,
)
from app.refunds import decide_refund, request_refund
from app.tools import get_customer_order


class ShopState(TypedDict, total=False):
    customer_id: str
    order_id: int
    intent: str
    message: str
    thread_id: str
    refund_id: int
    refund_amount: int
    refund_status: str
    refund_reason: str
    manager_decision: str
    response_style: ResponseStyle


def require_order_context(state: ShopState) -> tuple[str, int]:
    customer_id = state.get("customer_id")
    order_id = state.get("order_id")
    if customer_id is None or order_id is None:
        raise ValueError("Order requests require a customer ID and order ID.")
    return customer_id, order_id


def order_status_node(state: ShopState) -> dict:
    customer_id, order_id = require_order_context(state)
    order = get_customer_order(customer_id, order_id)

    if order is None:
        return {"message": "I couldn't find that order."}

    return {
        "message": (
            f"Order {order['order_id']} ({order['item']}) "
            f"is {order['status']}."
        )
    }


def refund_node(state: ShopState) -> ShopState:
    customer_id, order_id = require_order_context(state)
    thread_id = state.get("thread_id")
    if thread_id is None:
        raise ValueError("Refund requests require a graph thread ID.")

    result = request_refund(customer_id, order_id, thread_id)
    updates: ShopState = {"refund_status": result["status"]}
    if "refund_id" in result:
        updates["refund_id"] = result["refund_id"]
    if "amount" in result:
        updates["refund_amount"] = result["amount"]
    if "reason" in result:
        updates["refund_reason"] = result["reason"]
    return updates


def route_after_refund(state: ShopState) -> str:
    if state.get("refund_status") == "pending_approval":
        return "manager_approval"
    return "refund_response"


def manager_approval_node(state: ShopState) -> dict:
    refund_id = state.get("refund_id")
    amount = state.get("refund_amount")
    order_id = state.get("order_id")
    customer_id = state.get("customer_id")
    if None in (refund_id, amount, order_id, customer_id):
        raise ValueError("Pending refund is missing approval details.")

    decision = interrupt({
        "type": "refund_approval",
        "refund_id": refund_id,
        "order_id": order_id,
        "amount": amount,
        "customer_id": customer_id,
    })
    if not isinstance(decision, str) or decision not in {"approve", "reject"}:
        raise ValueError("Manager decision must be 'approve' or 'reject'.")
    return {"manager_decision": decision}


def apply_manager_decision_node(state: ShopState) -> dict:
    refund_id = state.get("refund_id")
    decision = state.get("manager_decision")
    if refund_id is None:
        raise ValueError("Refund approval state is incomplete.")

    if decision == "approve":
        status = decide_refund(refund_id, "approve")
    elif decision == "reject":
        status = decide_refund(refund_id, "reject")
    else:
        raise ValueError("Refund approval state is incomplete.")
    return {"refund_status": status}


def refund_response_node(state: ShopState) -> dict:
    status = state.get("refund_status")
    amount = state.get("refund_amount")

    if status == "approved" and amount is not None:
        if state.get("manager_decision") == "approve":
            message = f"Your simulated refund of ₹{amount} was approved by a manager."
        else:
            message = f"Your simulated refund of ₹{amount} was approved."
    elif status == "rejected":
        message = "Your refund request was rejected by a manager."
    elif status == "pending_approval" and amount is not None:
        message = f"Your simulated refund of ₹{amount} is waiting for manager approval."
    else:
        reason = state.get("refund_reason", "unknown")
        message = f"Refund not processed: {reason}."

    return {"message": message}


def remember_preference_node(state: ShopState) -> dict:
    customer_id = state.get("customer_id")
    response_style = state.get("response_style")
    if customer_id is None:
        raise ValueError("Preference updates require a customer ID.")

    if response_style == "concise":
        set_response_style(customer_id, "concise")
        message = "I’ll keep my replies concise."
    elif response_style == "detailed":
        set_response_style(customer_id, "detailed")
        message = "I’ll provide more detailed replies."
    else:
        message = "I can remember concise or detailed replies. Which do you prefer?"

    return {"message": message}


def forget_preference_node(state: ShopState) -> dict:
    customer_id = state.get("customer_id")
    if customer_id is None:
        raise ValueError("Preference requests require a customer ID.")

    if clear_response_style(customer_id):
        message = "I cleared your saved reply-style preference."
    else:
        message = "There is no saved reply-style preference to clear."
    return {"message": message}


def show_preferences_node(state: ShopState) -> dict:
    customer_id = state.get("customer_id")
    if customer_id is None:
        raise ValueError("Preference requests require a customer ID.")

    response_style = get_response_style(customer_id)
    if response_style is None:
        message = "I don't have a saved reply-style preference for you."
    else:
        message = f"Your saved reply-style preference is {response_style}."
    return {"message": message}


def policy_node(state: ShopState) -> dict:
    customer_id = state.get("customer_id")
    if customer_id is not None and get_response_style(customer_id) == "concise":
        return {
            "message": (
                "Refunds are eligible within 7 days of delivery. "
                "Under ₹1,000: auto-approved; ₹1,000 or more: manager approval."
            )
        }

    return {
        "message": (
            "Refund requests must be made within 7 days of delivery. "
            "Eligible refunds below ₹1,000 are auto-approved; "
            "refunds of ₹1,000 or more need manager approval."
        )
    }


def fallback_node(state: ShopState) -> dict:
    return {"message": "I can help with order status, refunds, or refund policy."}


def route(state: ShopState) -> str:
    intent = state.get("intent", "")
    if intent in {
        "order_status",
        "refund",
        "policy",
        "remember_preference",
        "forget_preference",
        "show_preferences",
    }:
        return intent
    return "fallback"


builder = StateGraph(ShopState)
builder.add_node("order_status", order_status_node)
builder.add_node("refund_request", refund_node)
builder.add_node("manager_approval", manager_approval_node)
builder.add_node("apply_manager_decision", apply_manager_decision_node)
builder.add_node("refund_response", refund_response_node)
builder.add_node("policy", policy_node)
builder.add_node("remember_preference", remember_preference_node)
builder.add_node("forget_preference", forget_preference_node)
builder.add_node("show_preferences", show_preferences_node)
builder.add_node("fallback", fallback_node)

builder.add_conditional_edges(
    START,
    route,
    {
        "order_status": "order_status",
        "refund": "refund_request",
        "policy": "policy",
        "remember_preference": "remember_preference",
        "forget_preference": "forget_preference",
        "show_preferences": "show_preferences",
        "fallback": "fallback",
    },
)

builder.add_conditional_edges(
    "refund_request",
    route_after_refund,
    {
        "manager_approval": "manager_approval",
        "refund_response": "refund_response",
    },
)
builder.add_edge("manager_approval", "apply_manager_decision")
builder.add_edge("apply_manager_decision", "refund_response")
builder.add_edge("refund_response", END)
builder.add_edge("order_status", END)
builder.add_edge("policy", END)
builder.add_edge("remember_preference", END)
builder.add_edge("forget_preference", END)
builder.add_edge("show_preferences", END)
builder.add_edge("fallback", END)

CHECKPOINT_DB = Path(__file__).resolve().parent.parent / "data" / "checkpoints.db"
CHECKPOINT_DB.parent.mkdir(parents=True, exist_ok=True)

_checkpoint_connection = sqlite3.connect(
    CHECKPOINT_DB,
    check_same_thread=False,
)
checkpointer = SqliteSaver(_checkpoint_connection)
checkpointer.setup()

shop_graph = builder.compile(checkpointer=checkpointer)