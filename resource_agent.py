"""
resource_agent.py
-----------------
LangGraph node: fetches all Azure resources and generates a grouped, plain-English report.
"""

import json
from collections import defaultdict
from langchain_core.messages import AIMessage, SystemMessage, HumanMessage
from langchain_openai import ChatOpenAI

import azure_client
from azure_client import AzureClientError
from prompts import RESOURCE_SYSTEM_PROMPT
from state import AgentState


def resource_agent_node(state: AgentState) -> dict:
    """
    LangGraph node for the Resource Lister Agent.
    Fetches all resources, groups by type, passes to gpt-4o-mini for formatted output.
    """
    # --- 1. Fetch resources and subscription ---
    try:
        resources = azure_client.get_resources()
        subscription = azure_client.get_subscription()
    except AzureClientError as e:
        return {
            "messages": [AIMessage(content=f"❌ **Azure connection failed.**\n\n{e}")],
            "last_agent": "resource",
            "last_response_data": {},
        }

    # --- 2. Group resources by type for easier LLM processing ---
    grouped: dict[str, list] = defaultdict(list)
    for r in resources:
        grouped[r["type"]].append(r)

    summary = {
        "subscription": subscription,
        "total_resource_count": len(resources),
        "resource_group_count": len({r["resource_group"] for r in resources}),
        "resource_groups": list({r["resource_group"] for r in resources}),
        "resources_by_type": {k: v for k, v in grouped.items()},
    }

    # --- 3. Get last user message ---
    user_message = ""
    for msg in reversed(state["messages"]):
        if isinstance(msg, HumanMessage):
            user_message = msg.content
            break

    # --- 4. Call gpt-4o-mini ---
    llm = ChatOpenAI(model="gpt-4o-mini", temperature=0.3)

    prompt_messages = [
        SystemMessage(content=RESOURCE_SYSTEM_PROMPT),
        HumanMessage(
            content=(
                f"User asked: {user_message}\n\n"
                f"Here is the Azure resource data in JSON:\n\n"
                f"```json\n{json.dumps(summary, indent=2)}\n```\n\n"
                "Generate a complete resource overview report following the format in your instructions."
            )
        ),
    ]

    response = llm.invoke(prompt_messages)
    report_text = response.content

    return {
        "messages": [AIMessage(content=report_text)],
        "last_agent": "resource",
        "last_response_data": summary,
    }
