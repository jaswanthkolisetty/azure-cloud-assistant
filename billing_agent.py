"""
billing_agent.py
----------------
LangGraph node: fetches cost data and generates a plain-English billing report.
"""

import json
from langchain_core.messages import AIMessage, SystemMessage, HumanMessage
from langchain_openai import ChatOpenAI

import azure_client
from azure_client import AzureClientError
from prompts import BILLING_SYSTEM_PROMPT
from state import AgentState


def billing_agent_node(state: AgentState) -> dict:
    """
    LangGraph node for the Billing Agent.
    Fetches cost data, passes it to gpt-4o-mini, returns formatted markdown report.
    """
    # --- 1. Determine time range from state (set by supervisor) ---
    time_range = state.get("time_range", "both")

    # --- 2. Fetch cost data ---
    try:
        costs = azure_client.get_costs(time_range)
        subscription = azure_client.get_subscription()
    except AzureClientError as e:
        return {
            "messages": [AIMessage(content=f"❌ **Azure connection failed.**\n\n{e}")],
            "last_agent": "billing",
            "last_response_data": {},
        }

    # --- 3. Build the data payload for the LLM ---
    data_payload = {"subscription": subscription, "costs": costs, "time_range_requested": time_range}

    # --- 4. Get the last user message ---
    user_message = ""
    for msg in reversed(state["messages"]):
        if isinstance(msg, HumanMessage):
            user_message = msg.content
            break

    # --- 5. Call gpt-4o-mini ---
    llm = ChatOpenAI(model="gpt-4o-mini", temperature=0.3)

    prompt_messages = [
        SystemMessage(content=BILLING_SYSTEM_PROMPT),
        HumanMessage(
            content=(
                f"User asked: {user_message}\n\n"
                f"Here is the Azure cost data in JSON:\n\n"
                f"```json\n{json.dumps(data_payload, indent=2)}\n```\n\n"
                "Generate a complete billing report following the format in your instructions."
            )
        ),
    ]

    response = llm.invoke(prompt_messages)
    report_text = response.content

    return {
        "messages": [AIMessage(content=report_text)],
        "last_agent": "billing",
        "last_response_data": data_payload,
    }
