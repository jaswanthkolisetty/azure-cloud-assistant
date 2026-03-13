"""
dependency_resolver.py
----------------------
Recursive DFS dependency resolution for Azure resources.

Given a target resource, builds a flat ordered delete queue where
dependencies always appear BEFORE the resources that depend on them.
(Post-order DFS = leaves first, root last)

Azure dependency rules encoded here:
  VM          → NIC(s), Disk(s)
  NIC         → VNet/Subnet, Public IP (optional)
  AKS Cluster → Node pool VMs, VNet
  App Service → App Service Plan
  SQL DB      → SQL Server
  Redis       → (standalone, no deps)
  Storage     → (standalone, no deps)
  Key Vault   → (standalone, no deps)
  VNet        → (standalone, but blocks NICs — handled by NIC dep)
"""

from __future__ import annotations
from typing import Any

# ---------------------------------------------------------------------------
# Human-readable impact descriptions per resource type
# ---------------------------------------------------------------------------

_IMPACT = {
    "Microsoft.Compute/virtualMachines": (
        "This Virtual Machine will be permanently removed. "
        "Any running workloads on it will stop immediately."
    ),
    "Microsoft.Compute/disks": (
        "This disk stores data for a Virtual Machine. "
        "Deleting it permanently destroys all data on the disk."
    ),
    "Microsoft.Network/networkInterfaces": (
        "This Network Interface connects a VM to the network. "
        "Deleting it will disconnect the VM from all network traffic."
    ),
    "Microsoft.Network/virtualNetworks": (
        "This Virtual Network is the private network your resources communicate over. "
        "Deleting it will cut network access for ALL resources using it."
    ),
    "Microsoft.Network/publicIPAddresses": (
        "This Public IP Address allows external internet access to a resource. "
        "Deleting it removes that public endpoint."
    ),
    "Microsoft.ContainerService/managedClusters": (
        "This AKS Cluster runs all your containerized applications. "
        "Deleting it stops all containerized workloads immediately."
    ),
    "Microsoft.Web/sites": (
        "This App Service hosts a web application or API. "
        "Deleting it takes the application offline permanently."
    ),
    "Microsoft.Web/serverfarms": (
        "This App Service Plan provides compute for one or more App Services. "
        "Deleting it will also affect any App Services running on this plan."
    ),
    "Microsoft.Sql/servers/databases": (
        "This SQL Database stores application data. "
        "Deleting it permanently destroys all data in this database."
    ),
    "Microsoft.Sql/servers": (
        "This SQL Server hosts one or more databases. "
        "Deleting it will delete ALL databases on this server."
    ),
    "Microsoft.Storage/storageAccounts": (
        "This Storage Account holds files, blobs, and data. "
        "Deleting it permanently removes all stored data."
    ),
    "Microsoft.KeyVault/vaults": (
        "This Key Vault stores secrets, keys, and certificates. "
        "Deleting it may break applications that rely on these secrets."
    ),
    "Microsoft.Cache/Redis": (
        "This Redis Cache stores temporary data to speed up your applications. "
        "Deleting it will clear all cached data and may slow down dependent apps."
    ),
    "Microsoft.Network/networkSecurityGroups": (
        "This Network Security Group controls traffic rules for your network. "
        "Deleting it removes firewall rules protecting your resources."
    ),
    "Microsoft.OperationalInsights/workspaces": (
        "This Log Analytics Workspace stores monitoring and diagnostic logs. "
        "Deleting it removes all historical log data."
    ),
}

_DEFAULT_IMPACT = (
    "Deleting this resource will permanently remove it from your Azure subscription."
)


def get_impact(resource_type: str) -> str:
    return _IMPACT.get(resource_type, _DEFAULT_IMPACT)


# ---------------------------------------------------------------------------
# Dependency rules
# ---------------------------------------------------------------------------

def get_dependency_ids(resource: dict[str, Any], all_resources: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """
    Return the list of resources that MUST be deleted before `resource`.
    Uses resource type rules + cross-references against all_resources list.
    """
    rtype = resource.get("type", "").lower()
    deps = []

    if rtype == "microsoft.compute/virtualmachines":
        # VMs depend on their NICs and managed disks
        vm_name = resource["name"].lower()
        for r in all_resources:
            t = r["type"].lower()
            if t == "microsoft.network/networkinterfaces":
                # NIC named after VM or in same RG
                if vm_name in r["name"].lower() or r["resource_group"] == resource["resource_group"]:
                    deps.append(r)
            if t == "microsoft.compute/disks":
                if vm_name in r["name"].lower() or r["resource_group"] == resource["resource_group"]:
                    deps.append(r)

    elif rtype == "microsoft.network/networkinterfaces":
        # NICs depend on public IPs
        nic_name = resource["name"].lower()
        for r in all_resources:
            if r["type"].lower() == "microsoft.network/publicipaddresses":
                if nic_name in r["name"].lower() or r["resource_group"] == resource["resource_group"]:
                    deps.append(r)

    elif rtype == "microsoft.containerservice/managedclusters":
        # AKS depends on its node VMs and VNet in the same RG
        for r in all_resources:
            t = r["type"].lower()
            if t in ("microsoft.compute/virtualmachines", "microsoft.network/virtualnetworks"):
                if r["resource_group"] == resource["resource_group"]:
                    deps.append(r)

    elif rtype == "microsoft.web/sites":
        # App Service depends on its App Service Plan
        for r in all_resources:
            if r["type"].lower() == "microsoft.web/serverfarms":
                if r["resource_group"] == resource["resource_group"]:
                    deps.append(r)

    elif rtype == "microsoft.sql/servers/databases":
        # SQL Database depends on its SQL Server
        server_name = resource["id"].split("/servers/")[1].split("/")[0] if "/servers/" in resource.get("id", "") else ""
        for r in all_resources:
            if r["type"].lower() == "microsoft.sql/servers" and r["name"].lower() == server_name.lower():
                deps.append(r)

    return deps


# ---------------------------------------------------------------------------
# Recursive DFS resolver
# ---------------------------------------------------------------------------

def resolve_delete_order(
    target: dict[str, Any],
    all_resources: list[dict[str, Any]],
    visited: set | None = None,
) -> list[dict[str, Any]]:
    """
    Recursively resolve the full dependency tree for `target`.
    Returns a flat ordered list where dependencies appear before dependents.
    (Post-order DFS — safe bottom-up delete order)
    """
    if visited is None:
        visited = set()

    resource_id = target.get("id") or target.get("name")
    if resource_id in visited:
        return []

    visited.add(resource_id)

    queue: list[dict[str, Any]] = []
    deps = get_dependency_ids(target, all_resources)

    for dep in deps:
        # Recurse into each dependency first
        sub_queue = resolve_delete_order(dep, all_resources, visited)
        queue.extend(sub_queue)

    # Add impact description
    enriched = dict(target)
    enriched["impact"] = get_impact(target.get("type", ""))
    queue.append(enriched)

    return queue
