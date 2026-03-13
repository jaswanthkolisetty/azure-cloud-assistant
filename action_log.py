"""
action_log.py
-------------
Writes every delete/stop action to action_log.json.
Appends — never overwrites existing log entries.
"""

import json
import os
from datetime import datetime, timezone
from typing import Any

LOG_FILE = os.path.join(os.path.dirname(__file__), "action_log.json")


def _load() -> list:
    if not os.path.exists(LOG_FILE):
        return []
    try:
        with open(LOG_FILE, "r") as f:
            return json.load(f)
    except (json.JSONDecodeError, OSError):
        return []


def _save(entries: list) -> None:
    with open(LOG_FILE, "w") as f:
        json.dump(entries, f, indent=2, default=str)


def log_session(
    target_resource: dict[str, Any],
    delete_queue: list[dict[str, Any]],
    completed: list[dict[str, Any]],
    skipped: list[dict[str, Any]],
) -> None:
    """
    Append one session entry to action_log.json.

    Args:
        target_resource: the resource the user originally asked to delete
        delete_queue:    full resolved order (all resources including deps)
        completed:       resources successfully deleted
        skipped:         resources user said NO to or were not reached
    """
    entry = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "target_resource": {
            "name": target_resource.get("name"),
            "type": target_resource.get("type"),
            "resource_group": target_resource.get("resource_group"),
            "id": target_resource.get("id"),
        },
        "delete_queue_resolved": [r.get("name") for r in delete_queue],
        "steps": [
            {
                "resource": r.get("name"),
                "type": r.get("type"),
                "resource_group": r.get("resource_group"),
                "action": r.get("action", "delete"),
                "result": r.get("result", "success"),
                "time": r.get("completed_at", datetime.now(timezone.utc).isoformat()),
                "error": r.get("error"),
            }
            for r in completed
        ],
        "skipped": [
            {"resource": r.get("name"), "reason": r.get("skip_reason", "user declined")}
            for r in skipped
        ],
        "total_deleted": len(completed),
        "total_skipped": len(skipped),
    }

    entries = _load()
    entries.append(entry)
    _save(entries)


def log_step(resource: dict[str, Any], result: str, error: str | None = None) -> dict[str, Any]:
    """
    Enrich a resource dict with result metadata (used before calling log_session).
    Returns the enriched dict.
    """
    enriched = dict(resource)
    enriched["result"] = result
    enriched["completed_at"] = datetime.now(timezone.utc).isoformat()
    if error:
        enriched["error"] = error
    return enriched
