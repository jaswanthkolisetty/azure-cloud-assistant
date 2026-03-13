"""
delete_agent.py
---------------
LangGraph node: multi-phase delete workflow.

Phases (stored in state["delete_phase"]):
  idle            — no active workflow
  confirm_resource — user named a resource; agent confirms identity
  show_chain       — agent shows resolved dependency tree + asks to proceed
  confirm_step     — step-by-step confirmation of each item in delete_queue
  done             — all steps complete; summary shown
"""

from datetime import datetime, timezone
from langchain_core.messages import AIMessage, HumanMessage

import azure_client
from azure_client import AzureClientError
from dependency_resolver import resolve_delete_order
from action_log import log_step, log_session
from state import AgentState

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _last_user_message(state: AgentState) -> str:
    for msg in reversed(state["messages"]):
        if isinstance(msg, HumanMessage):
            return msg.content.strip()
    return ""


def _is_yes(text: str) -> bool:
    return text.lower() in {"yes", "y", "yeah", "yep", "sure", "ok", "okay", "confirm"}


def _is_no(text: str) -> bool:
    return text.lower() in {"no", "n", "nope", "stop", "cancel", "abort", "quit", "exit"}


def _resource_summary(r: dict) -> str:
    return (
        f"**{r.get('name')}** "
        f"({r.get('type', '').split('/')[-1]}, "
        f"{r.get('resource_group', '')}, "
        f"{r.get('location', '')})"
    )


def _format_queue_preview(queue: list[dict]) -> str:
    lines = []
    for i, r in enumerate(queue, 1):
        marker = "🎯" if i == len(queue) else "🔗"
        lines.append(
            f"{marker} **Step {i}:** {r['name']} "
            f"({r.get('type','').split('/')[-1]})\n"
            f"   > {r.get('impact', '')}"
        )
    return "\n\n".join(lines)


# ---------------------------------------------------------------------------
# Phase handlers
# ---------------------------------------------------------------------------

def _phase_confirm_resource(state: AgentState) -> dict:
    """
    User named a resource. Find it and ask for identity confirmation.
    If not found, show active resource list and ask to be specific.
    """
    user_input = _last_user_message(state)

    try:
        all_resources = azure_client.get_resources()
    except AzureClientError as e:
        return {
            "messages": [AIMessage(content=f"❌ **Azure connection failed.**\n\n{e}")],
            "delete_phase": "idle",
        }

    # Find resource by name (case-insensitive)
    matches = [r for r in all_resources if r["name"].lower() in user_input.lower()]

    if len(matches) == 0:
        # Show all resources so user can pick the exact name
        resource_list = "\n".join(
            f"- **{r['name']}** ({r['type'].split('/')[-1]}, {r['resource_group']})"
            for r in all_resources
        )
        msg = (
            "🔍 I couldn't find that resource in your subscription. "
            "Please tell me the exact resource name from the list below:\n\n"
            + resource_list
        )
        return {
            "messages": [AIMessage(content=msg)],
            "delete_phase": "idle",
        }

    if len(matches) > 1:
        # Multiple matches — ask user to be more specific
        resource_list = "\n".join(
            f"- **{r['name']}** ({r['type'].split('/')[-1]}, {r['resource_group']})"
            for r in matches
        )
        msg = (
            f"🔍 I found {len(matches)} resources matching that name. "
            "Which one do you mean?\n\n" + resource_list
        )
        return {
            "messages": [AIMessage(content=msg)],
            "delete_phase": "idle",
        }

    target = matches[0]

    # For VMs — ask stop or delete
    if target["type"].lower() == "microsoft.compute/virtualmachines":
        msg = (
            f"🔍 I found **{target['name']}** "
            f"(Virtual Machine · {target['resource_group']} · {target.get('location','')})\n\n"
            "What would you like to do?\n\n"
            "1️⃣  **Stop (deallocate)** — pauses billing for compute, keeps the disk. Reversible.\n"
            "2️⃣  **Delete permanently** — removes the VM and all its dependencies. Cannot be undone.\n\n"
            "Reply **1** to stop or **2** to delete."
        )
        return {
            "messages": [AIMessage(content=msg)],
            "delete_phase": "confirm_resource",
            "delete_target": target,
        }

    # For all other resource types — only delete
    msg = (
        f"🔍 I found {_resource_summary(target)}\n\n"
        "Is this the resource you want to **permanently delete**? (yes/no)"
    )
    return {
        "messages": [AIMessage(content=msg)],
        "delete_phase": "confirm_resource",
        "delete_target": target,
    }


def _phase_handle_vm_action_choice(state: AgentState) -> dict:
    """Handle VM stop vs delete choice (reply 1 or 2)."""
    user_input = _last_user_message(state)
    target = state.get("delete_target", {})

    if "1" in user_input or "stop" in user_input.lower():
        # Stop the VM — no dependency resolution needed
        msg = (
            f"⏸️ About to **stop (deallocate)** `{target['name']}`.\n\n"
            "This will pause compute billing. The disk will remain and you'll still be billed for it.\n\n"
            "Confirm? (yes/no)"
        )
        return {
            "messages": [AIMessage(content=msg)],
            "delete_phase": "confirm_stop_vm",
        }

    if "2" in user_input or "delete" in user_input.lower():
        # Proceed to dependency resolution
        return _resolve_and_show_chain(state)

    return {
        "messages": [AIMessage(content="Please reply **1** to stop or **2** to delete.")],
        "delete_phase": "confirm_resource",
    }


def _phase_confirm_stop_vm(state: AgentState) -> dict:
    """Execute VM stop after final confirmation."""
    user_input = _last_user_message(state)
    target = state.get("delete_target", {})

    if _is_no(user_input):
        return {
            "messages": [AIMessage(content="❌ Cancelled. No changes made.")],
            "delete_phase": "idle",
            "delete_target": {},
        }

    if not _is_yes(user_input):
        return {
            "messages": [AIMessage(content="Please reply **yes** to confirm or **no** to cancel.")],
            "delete_phase": "confirm_stop_vm",
        }

    try:
        azure_client.stop_vm(target["resource_group"], target["name"])
        completed = log_step(target, "success")
        log_session(target, [target], [completed], [])
        msg = (
            f"✅ **`{target['name']}` has been stopped (deallocated).**\n\n"
            "Compute billing is now paused. Your disk is still there — "
            "you can restart this VM from the Azure Portal at any time.\n\n"
            "Action logged to `action_log.json`."
        )
    except AzureClientError as e:
        msg = f"❌ **Failed to stop `{target['name']}`.**\n\n{e}\n\nWould you like to retry? (yes/no)"
        return {
            "messages": [AIMessage(content=msg)],
            "delete_phase": "confirm_stop_vm",
        }

    return {
        "messages": [AIMessage(content=msg)],
        "delete_phase": "done",
        "delete_target": {},
        "delete_queue": [],
        "delete_completed": [],
    }


def _resolve_and_show_chain(state: AgentState) -> dict:
    """Resolve full dependency tree and show the delete plan to the user."""
    target = state.get("delete_target", {})

    try:
        all_resources = azure_client.get_resources()
    except AzureClientError as e:
        return {
            "messages": [AIMessage(content=f"❌ **Azure connection failed.**\n\n{e}")],
            "delete_phase": "idle",
        }

    queue = resolve_delete_order(target, all_resources)
    total = len(queue)

    if total == 1:
        # No dependencies — straight to confirmation
        msg = (
            f"🗑️ **`{target['name']}` has no dependencies.**\n\n"
            f"> {queue[0].get('impact','')}\n\n"
            "Delete this resource permanently? (yes/no)"
        )
        return {
            "messages": [AIMessage(content=msg)],
            "delete_phase": "confirm_step",
            "delete_queue": queue,
            "delete_completed": [],
        }

    preview = _format_queue_preview(queue)
    msg = (
        f"⚠️ **Deleting `{target['name']}` requires {total - 1} dependency(ies) to be deleted first.**\n\n"
        f"Here is the full deletion plan (in order):\n\n"
        f"{preview}\n\n"
        f"---\n"
        f"I will confirm each step with you individually, starting from the bottom up.\n\n"
        f"Shall we proceed? (yes/no)"
    )
    return {
        "messages": [AIMessage(content=msg)],
        "delete_phase": "show_chain",
        "delete_queue": queue,
        "delete_completed": [],
    }


def _phase_show_chain(state: AgentState) -> dict:
    """User replied to the chain overview. Proceed or abort."""
    user_input = _last_user_message(state)

    if _is_no(user_input):
        return {
            "messages": [AIMessage(content="❌ Cancelled. No changes made.")],
            "delete_phase": "idle",
            "delete_target": {},
            "delete_queue": [],
            "delete_completed": [],
        }

    if not _is_yes(user_input):
        return {
            "messages": [AIMessage(content="Please reply **yes** to proceed or **no** to cancel.")],
            "delete_phase": "show_chain",
        }

    # Move to step-by-step confirmation
    return _ask_next_step(state)


def _ask_next_step(state: AgentState) -> dict:
    """Ask the user to confirm the next item in the delete queue."""
    queue = state.get("delete_queue", [])
    completed = state.get("delete_completed", [])

    if not queue:
        return _phase_done(state)

    current = queue[0]
    step_num = len(completed) + 1
    total = len(completed) + len(queue)

    msg = (
        f"🔴 **Step {step_num} of {total}: Delete `{current['name']}`**\n\n"
        f"**Type:** {current.get('type','').split('/')[-1]}\n"
        f"**Resource Group:** {current.get('resource_group','')}\n"
        f"**Location:** {current.get('location','')}\n\n"
        f"⚠️ {current.get('impact','')}\n\n"
        f"Confirm deletion? (yes/no)"
    )
    return {
        "messages": [AIMessage(content=msg)],
        "delete_phase": "confirm_step",
    }


def _phase_confirm_step(state: AgentState) -> dict:
    """Execute the current step or handle NO mid-chain."""
    user_input = _last_user_message(state)
    queue = list(state.get("delete_queue", []))
    completed = list(state.get("delete_completed", []))
    target = state.get("delete_target", {})

    if not queue:
        return _phase_done(state)

    current = queue[0]

    if _is_no(user_input):
        skipped = queue[:]  # everything remaining
        if completed:
            already = ", ".join(f"`{r['name']}`" for r in completed)
            remaining = ", ".join(f"`{r['name']}`" for r in skipped)
            msg = (
                f"⚠️ **You stopped mid-chain.**\n\n"
                f"Already deleted: {already}\n"
                f"Remaining (not deleted): {remaining}\n\n"
                f"These remaining resources may now be in a broken or inconsistent state "
                f"because their dependencies were removed.\n\n"
                f"Are you sure you want to stop here? (yes/no)"
            )
            log_session(target, completed + skipped, completed, skipped)
            return {
                "messages": [AIMessage(content=msg)],
                "delete_phase": "idle",
                "delete_queue": [],
                "delete_completed": [],
                "delete_target": {},
            }
        else:
            log_session(target, queue, [], skipped)
            return {
                "messages": [AIMessage(content="❌ Cancelled. No changes made.")],
                "delete_phase": "idle",
                "delete_queue": [],
                "delete_completed": [],
                "delete_target": {},
            }

    if not _is_yes(user_input):
        return {
            "messages": [AIMessage(content="Please reply **yes** to confirm this deletion or **no** to stop.")],
            "delete_phase": "confirm_step",
        }

    # Execute the deletion
    try:
        azure_client.delete_resource(
            resource_id=current.get("id", ""),
            resource_type=current.get("type", ""),
            resource_group=current.get("resource_group", ""),
            resource_name=current.get("name", ""),
        )
        enriched = log_step(current, "success")
        completed.append(enriched)
        queue.pop(0)

        if not queue:
            # All done
            log_session(target, completed, completed, [])
            return _phase_done_with_data(completed, target)

        # Ask next step
        new_state = dict(state)
        new_state["delete_queue"] = queue
        new_state["delete_completed"] = completed
        return {**_ask_next_step(new_state), "delete_queue": queue, "delete_completed": completed}

    except AzureClientError as e:
        enriched = log_step(current, "failed", str(e))
        msg = (
            f"❌ **Failed to delete `{current['name']}`.**\n\n"
            f"Reason: {e}\n\n"
            "Would you like to retry? (yes/no)"
        )
        return {
            "messages": [AIMessage(content=msg)],
            "delete_phase": "confirm_step",
            "delete_queue": queue,
            "delete_completed": completed,
        }


def _phase_done(state: AgentState) -> dict:
    completed = state.get("delete_completed", [])
    target = state.get("delete_target", {})
    return _phase_done_with_data(completed, target)


def _phase_done_with_data(completed: list, target: dict) -> dict:
    lines = "\n".join(
        f"  ✅ `{r['name']}` ({r.get('type','').split('/')[-1]}) — deleted at {r.get('completed_at','')}"
        for r in completed
    )
    msg = (
        f"🎉 **Deletion complete!**\n\n"
        f"**Summary:**\n{lines}\n\n"
        f"All {len(completed)} resource(s) have been permanently deleted.\n"
        f"Full details saved to `action_log.json`."
    )
    return {
        "messages": [AIMessage(content=msg)],
        "delete_phase": "done",
        "delete_queue": [],
        "delete_completed": [],
        "delete_target": {},
    }


# ---------------------------------------------------------------------------
# Main node entry point
# ---------------------------------------------------------------------------

def delete_agent_node(state: AgentState) -> dict:
    """
    LangGraph node for the Delete Agent.
    Dispatches to the correct phase handler based on state["delete_phase"].
    """
    phase = state.get("delete_phase", "idle")

    if phase == "idle":
        return _phase_confirm_resource(state)

    if phase == "confirm_resource":
        target = state.get("delete_target", {})
        # VM — check if we're handling stop vs delete choice
        if target.get("type", "").lower() == "microsoft.compute/virtualmachines":
            user_input = _last_user_message(state)
            if _is_yes(user_input):
                # User confirmed the resource identity — proceed to chain
                return _resolve_and_show_chain(state)
            return _phase_handle_vm_action_choice(state)
        # Non-VM confirmed
        user_input = _last_user_message(state)
        if _is_yes(user_input):
            return _resolve_and_show_chain(state)
        if _is_no(user_input):
            return {
                "messages": [AIMessage(content="❌ Cancelled. No changes made.")],
                "delete_phase": "idle",
                "delete_target": {},
            }
        return {
            "messages": [AIMessage(content="Please reply **yes** to confirm or **no** to cancel.")],
            "delete_phase": "confirm_resource",
        }

    if phase == "confirm_stop_vm":
        return _phase_confirm_stop_vm(state)

    if phase == "show_chain":
        return _phase_show_chain(state)

    if phase == "confirm_step":
        return _phase_confirm_step(state)

    if phase == "done":
        return {
            "messages": [AIMessage(content="✅ Previous deletion is complete. What else can I help you with?")],
            "delete_phase": "idle",
        }

    return {
        "messages": [AIMessage(content="Something went wrong with the delete workflow. Please try again.")],
        "delete_phase": "idle",
    }
