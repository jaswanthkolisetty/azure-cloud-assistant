"""
supervisor.py
-------------
LangGraph node: classifies user intent and routes to the correct agent.
Uses pure LLM-based intent classification with forced JSON output — no keywords.

Short-circuit: if a delete workflow is in progress (delete_phase != "idle"),
skip LLM routing and go straight to the delete agent.
"""

from langchain_core.messages import AIMessage, SystemMessage, HumanMessage
from langchain_openai import ChatOpenAI
from pydantic import BaseModel, Field
from typing import Literal

from prompts import SUPERVISOR_SYSTEM_PROMPT, OUT_OF_SCOPE_MESSAGE
from state import AgentState


# ---------------------------------------------------------------------------
# Structured output schema
# ---------------------------------------------------------------------------

class RouteDecision(BaseModel):
    route: Literal["billing", "resource", "delete", "clarify", "out_of_scope"] = Field(
        description="Which agent should handle this request"
    )
    question: str | None = Field(
        default=None,
        description="Clarifying question — only set when route is 'clarify'"
    )
    time_range: Literal["current_month", "last_month", "both"] = Field(
        default="both",
        description=(
            "Time range for billing queries. "
            "'current_month' = this month so far, "
            "'last_month' = previous month, "
            "'both' = show all including forecast. "
            "Default to 'both' when not specified."
        )
    )


# ---------------------------------------------------------------------------
# Supervisor node
# ---------------------------------------------------------------------------

def supervisor_node(state: AgentState) -> dict:
    """
    LangGraph node for the Supervisor Agent.

    Short-circuits to delete agent if a delete workflow is already in progress.
    Otherwise uses LLM structured output to classify intent.
    """
    # --- 1. Short-circuit: active delete workflow takes priority ---
    delete_phase = state.get("delete_phase", "idle")
    if delete_phase not in ("idle", "done", ""):
        return {"last_agent": "delete"}

    # --- 2. Get last user message ---
    user_message = ""
    for msg in reversed(state["messages"]):
        if isinstance(msg, HumanMessage):
            user_message = msg.content
            break

    # --- 3. LLM classification with structured output ---
    llm = ChatOpenAI(model="gpt-4o-mini", temperature=0)
    structured_llm = llm.with_structured_output(RouteDecision)

    decision: RouteDecision = structured_llm.invoke([
        SystemMessage(content=SUPERVISOR_SYSTEM_PROMPT),
        HumanMessage(content=user_message),
    ])

    # --- 4. Handle out-of-scope ---
    if decision.route == "out_of_scope":
        return {
            "messages": [AIMessage(content=OUT_OF_SCOPE_MESSAGE)],
            "last_agent": "supervisor",
        }

    # --- 5. Handle clarify ---
    if decision.route == "clarify":
        question = decision.question or "Could you clarify — are you asking about costs, resources, or a deletion?"
        return {
            "messages": [AIMessage(content=f"🤔 {question}")],
            "last_agent": "supervisor",
        }

    # --- 6. Route to the right agent ---
    result = {"last_agent": decision.route}
    if decision.route == "billing":
        result["time_range"] = decision.time_range
    return result


def route_after_supervisor(state: AgentState) -> str:
    """
    Conditional edge function for LangGraph.
    Reads last_agent to decide which node to call next.
    """
    last = state.get("last_agent", "supervisor")
    if last == "billing":
        return "billing"
    if last == "resource":
        return "resource"
    if last == "delete":
        return "delete"
    return "__end__"
