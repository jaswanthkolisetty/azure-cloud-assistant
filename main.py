"""
main.py
-------
Terminal chat loop for the Azure Cloud Assistant.
Run with:  python main.py
"""

import sys
from langchain_core.messages import HumanMessage
from langgraph.graph import StateGraph, END

from state import AgentState
from supervisor import supervisor_node, route_after_supervisor
from billing_agent import billing_agent_node
from resource_agent import resource_agent_node
from delete_agent import delete_agent_node

# ---------------------------------------------------------------------------
# Build the LangGraph
# ---------------------------------------------------------------------------

def build_graph():
    graph = StateGraph(AgentState)

    graph.add_node("supervisor", supervisor_node)
    graph.add_node("billing", billing_agent_node)
    graph.add_node("resource", resource_agent_node)
    graph.add_node("delete", delete_agent_node)

    graph.set_entry_point("supervisor")

    graph.add_conditional_edges(
        "supervisor",
        route_after_supervisor,
        {
            "billing": "billing",
            "resource": "resource",
            "delete": "delete",
            "__end__": END,
        },
    )

    graph.add_edge("billing", END)
    graph.add_edge("resource", END)
    graph.add_edge("delete", END)

    return graph.compile()


# ---------------------------------------------------------------------------
# Terminal UI helpers
# ---------------------------------------------------------------------------

WELCOME_BANNER = """
╔══════════════════════════════════════════════════════════╗
║        ☁️   Azure Cloud Assistant   ☁️                    ║
╚══════════════════════════════════════════════════════════╝

👋 Hello! I'm your Azure Cloud Assistant.

Here's what I can help you with:

  💰 BILLING
     • View last month's costs
     • Check current month spend (to date)
     • Get a forecast for this month
     • Break down costs by service, resource group, or subscription

  🗂️  RESOURCES
     • List all your Azure resources
     • See their status (running / stopped / failed)
     • Understand what each resource is

  🗑️  DELETE RESOURCES
     • Delete any Azure resource by name
     • Full dependency chain resolution — safe step-by-step deletion
     • Stop (deallocate) VMs without deleting them
     • Every action is logged to action_log.json

💡 Try asking:
     "What did I spend last month?"
     "Show me all my resources"
     "What is my forecast for this month?"
     "Delete sttestjk001"
     "Stop vm-web-prod-01"

Type  exit  or  quit  to leave.
──────────────────────────────────────────────────────────
"""


def print_response(text: str):
    print()
    print("─" * 60)
    print(text)
    print("─" * 60)
    print()


def print_loading():
    print("\n⏳ Please wait...\n")


def goodbye_message(question_count: int):
    print()
    print("╔══════════════════════════════════════════════════════════╗")
    print("║               👋  See you later!                         ║")
    print("╚══════════════════════════════════════════════════════════╝")
    print(f"\n📊 Session summary: You asked {question_count} question(s) this session.")
    print("   Stay on top of your Azure costs! ☁️\n")


# ---------------------------------------------------------------------------
# Main chat loop
# ---------------------------------------------------------------------------

def main():
    print(WELCOME_BANNER)

    app = build_graph()

    # LangGraph state — persisted in-memory across turns
    conversation_state: AgentState = {
        "messages": [],
        "last_agent": "",
        "last_response_data": {},
        "time_range": "both",
        # Delete agent state
        "delete_phase": "idle",
        "delete_target": {},
        "delete_queue": [],
        "delete_completed": [],
    }

    question_count = 0

    while True:
        try:
            user_input = input("You: ").strip()
        except (KeyboardInterrupt, EOFError):
            goodbye_message(question_count)
            sys.exit(0)

        if not user_input:
            continue

        if user_input.lower() in {"exit", "quit", "bye", "q"}:
            goodbye_message(question_count)
            sys.exit(0)

        question_count += 1

        conversation_state["messages"].append(HumanMessage(content=user_input))

        print_loading()

        result = app.invoke(conversation_state)

        conversation_state.update(result)

        # Find and print the last AI message
        last_ai_message = ""
        for msg in reversed(conversation_state["messages"]):
            if hasattr(msg, "content") and not isinstance(msg, HumanMessage):
                last_ai_message = msg.content
                break

        if last_ai_message:
            print_response(last_ai_message)


if __name__ == "__main__":
    main()
