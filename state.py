"""
state.py
--------
LangGraph TypedDict state shared across all nodes.
"""

from typing import Annotated, Any
from typing_extensions import TypedDict
from langchain_core.messages import BaseMessage
from langgraph.graph.message import add_messages


class AgentState(TypedDict):
    # Full conversation history — LangGraph manages appending via add_messages
    messages: Annotated[list[BaseMessage], add_messages]

    # Which agent handled the last turn: "billing" | "resource" | "delete" | "supervisor"
    last_agent: str

    # Raw structured data from the last agent response (for follow-up resolution)
    last_response_data: dict[str, Any]

    # Time range for billing queries
    time_range: str

    # ---------------------------------------------------------------------------
    # Delete Agent state — multi-turn confirmation workflow
    # ---------------------------------------------------------------------------

    # Current phase of the delete workflow
    # "idle" | "confirm_resource" | "show_chain" | "confirm_step" | "done"
    delete_phase: str

    # The resource the user originally asked to delete
    delete_target: dict[str, Any]

    # Flat ordered delete queue produced by DFS (leaves first, target last)
    # Each item: {"name": str, "type": str, "resource_group": str, "id": str, "impact": str}
    delete_queue: list[dict[str, Any]]

    # Resources already successfully deleted this session
    delete_completed: list[dict[str, Any]]
