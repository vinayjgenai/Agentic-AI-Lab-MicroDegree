from langchain_core.runnables import RunnableConfig

from app.graph import ShopState, shop_graph
from app.intent import classify_message


def handle_message(
    customer_id: str,
    message: str,
    thread_id: str,
) -> tuple[str, bool]:
    graph_config: RunnableConfig = {
        "configurable": {"thread_id": thread_id}
    }
    snapshot = shop_graph.get_state(graph_config)
    if "manager_approval" in snapshot.next:
        return "Your refund request is waiting for manager approval.", True

    classification = classify_message(message)

    if classification.intent in {"order_status", "refund"}:
        if classification.order_id is None:
            return "Please include your order number.", False

    graph_input: ShopState = {
        "customer_id": customer_id,
        "intent": classification.intent,
        "thread_id": thread_id,
    }
    if classification.order_id is not None:
        graph_input["order_id"] = classification.order_id
    if classification.response_style is not None:
        graph_input["response_style"] = classification.response_style

    result = shop_graph.invoke(
        graph_input,
        config=graph_config,
    )
    if result.get("__interrupt__"):
        return "Your refund request is waiting for manager approval.", True
    return result["message"], False