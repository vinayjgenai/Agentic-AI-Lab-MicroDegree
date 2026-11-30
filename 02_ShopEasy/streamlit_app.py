import os
from uuid import uuid4

import streamlit as st
from dotenv import load_dotenv

from app.assistant import handle_message
from app.db import init_db
from app.graph import shop_graph


st.set_page_config(
    page_title="ShopEasy support",
    page_icon=":material/storefront:",
)

load_dotenv()
customer_id = os.getenv("DEMO_CUSTOMER_ID")
if not customer_id:
    st.error("DEMO_CUSTOMER_ID is missing from .env.")
    st.stop()

st.session_state.setdefault("thread_id", str(uuid4()))
st.session_state.setdefault("messages", [])
st.session_state.setdefault("approval_pending", False)

st.title("ShopEasy support")
st.caption("Ask about an order, refund, or store policy.")

with st.sidebar:
    st.subheader("Demo account")
    st.caption(f"Customer: {customer_id}")
    st.warning(
        "Local demo only. The customer ID comes from .env; this is not "
        "production authentication."
    )
    st.caption("Managers review pending refunds with `python cli_manager.py`.")

    if st.button(
        "Start a new chat",
        key="new_chat",
        disabled=st.session_state["approval_pending"],
    ):
        st.session_state["thread_id"] = str(uuid4())
        st.session_state["messages"] = []
        st.rerun()

for message in st.session_state["messages"]:
    with st.chat_message(message["role"]):
        st.write(message["content"])

if st.session_state["approval_pending"]:
    st.info("This conversation is paused while a manager reviews the refund.")
    if st.button("Check approval status", key="check_approval"):
        config = {
            "configurable": {
                "thread_id": st.session_state["thread_id"],
            }
        }
        snapshot = shop_graph.get_state(config)
        if "manager_approval" in snapshot.next:
            st.info("The refund is still waiting for a manager.")
        else:
            response = snapshot.values.get("message")
            if not isinstance(response, str) or not response:
                raise RuntimeError("The resumed conversation has no final response.")
            st.session_state["messages"].append({
                "role": "assistant",
                "content": response,
            })
            st.session_state["approval_pending"] = False
            st.rerun()
else:
    prompt = st.chat_input(
        "Message ShopEasy",
        key="customer_chat",
        submit_mode="disable",
    )
    if prompt:
        st.session_state["messages"].append({
            "role": "user",
            "content": prompt,
        })
        with st.chat_message("user"):
            st.write(prompt)
        with st.chat_message("assistant"):
            with st.spinner("Checking your request..."):
                init_db()
                response, approval_pending = handle_message(
                    customer_id,
                    prompt,
                    st.session_state["thread_id"],
                )
            st.write(response)

        st.session_state["messages"].append({
            "role": "assistant",
            "content": response,
        })
        st.session_state["approval_pending"] = approval_pending
        if approval_pending:
            st.rerun()
