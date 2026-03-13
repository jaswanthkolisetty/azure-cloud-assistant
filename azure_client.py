"""
azure_client.py
---------------
Wraps real Azure SDK calls.
Raises AzureClientError on any failure — callers show the error to the user.
No mock data fallback here.

Real auth uses Service Principal via environment variables:
    AZURE_TENANT_ID
    AZURE_CLIENT_ID
    AZURE_CLIENT_SECRET
    AZURE_SUBSCRIPTION_ID
"""

import os
from typing import Any
from dotenv import load_dotenv

load_dotenv()


class AzureClientError(Exception):
    """Raised when any Azure SDK call fails. Message is shown directly to the user."""
    pass


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

def _get_credentials():
    tenant_id = os.getenv("AZURE_TENANT_ID")
    client_id = os.getenv("AZURE_CLIENT_ID")
    client_secret = os.getenv("AZURE_CLIENT_SECRET")

    if not all([tenant_id, client_id, client_secret]):
        raise AzureClientError(
            "Azure credentials are not configured. "
            "Please set AZURE_TENANT_ID, AZURE_CLIENT_ID, AZURE_CLIENT_SECRET, "
            "and AZURE_SUBSCRIPTION_ID in your .env file."
        )

    try:
        from azure.identity import ClientSecretCredential
        return ClientSecretCredential(
            tenant_id=tenant_id,
            client_id=client_id,
            client_secret=client_secret,
        )
    except Exception as e:
        raise AzureClientError(f"Failed to create Azure credentials: {e}")


def _get_subscription_id() -> str:
    sub_id = os.getenv("AZURE_SUBSCRIPTION_ID")
    if not sub_id:
        raise AzureClientError("AZURE_SUBSCRIPTION_ID is not set in your .env file.")
    return sub_id


# ---------------------------------------------------------------------------
# Public API — each function returns data directly or raises AzureClientError
# ---------------------------------------------------------------------------

def get_resources() -> list[dict[str, Any]]:
    """Fetch all resources across the subscription."""
    creds = _get_credentials()
    sub_id = _get_subscription_id()

    try:
        from azure.mgmt.resource import ResourceManagementClient
        client = ResourceManagementClient(creds, sub_id)
        raw = list(client.resources.list(expand="provisioningState"))
    except AzureClientError:
        raise
    except Exception as e:
        raise AzureClientError(f"Failed to fetch resources from Azure: {e}")

    resources = []
    for r in raw:
        resources.append({
            "id": r.id,
            "name": r.name,
            "type": r.type,
            "location": r.location,
            "resource_group": r.id.split("/resourceGroups/")[1].split("/")[0] if r.id else "",
            "provisioning_state": r.provisioning_state or "Unknown",
            "power_state": "Unknown",
            "sku": {"name": r.sku.name} if r.sku else None,
            "tags": r.tags or {},
        })

    return resources


def get_costs(time_range: str = "both") -> dict[str, Any]:
    """Fetch cost data for the given time_range."""
    creds = _get_credentials()
    sub_id = _get_subscription_id()

    try:
        from azure.mgmt.costmanagement import CostManagementClient
        from azure.mgmt.costmanagement.models import (
            QueryDefinition, QueryTimePeriod, QueryDataset,
            QueryAggregation, QueryGrouping, TimeframeType,
        )
        import datetime

        cost_client = CostManagementClient(creds)
        scope = f"/subscriptions/{sub_id}"

        now = datetime.datetime.utcnow()
        first_of_month = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        last_month_start = (first_of_month - datetime.timedelta(days=1)).replace(day=1)
        last_month_end = first_of_month - datetime.timedelta(seconds=1)

        def _query(start, end):
            return cost_client.query.usage(
                scope=scope,
                parameters=QueryDefinition(
                    type="ActualCost",
                    timeframe=TimeframeType.CUSTOM,
                    time_period=QueryTimePeriod(from_property=start, to=end),
                    dataset=QueryDataset(
                        granularity="None",
                        aggregation={"totalCost": QueryAggregation(name="Cost", function="Sum")},
                        grouping=[
                            QueryGrouping(type="Dimension", name="ServiceName"),
                            QueryGrouping(type="Dimension", name="ResourceGroupName"),
                        ],
                    ),
                ),
            )

        def _parse(result, label):
            rows = result.rows or []
            total = sum(r[0] for r in rows if r)
            return {"period": label, "total_usd": round(total, 2), "raw_rows": rows}

        current = _query(first_of_month, now)
        last = _query(last_month_start, last_month_end)

        return {
            "last_month": _parse(last, last_month_start.strftime("%B %Y")),
            "current_month": _parse(current, f"{now.strftime('%B %Y')} (to date)"),
            "forecast": {
                "period": f"{now.strftime('%B %Y')} (full month forecast)",
                "forecast_usd": round(_parse(current, "")["total_usd"] / now.day * 30, 2),
                "method": f"linear projection based on {now.day}/30 days elapsed",
            },
        }

    except AzureClientError:
        raise
    except Exception as e:
        raise AzureClientError(f"Failed to fetch cost data from Azure: {e}")


def stop_vm(resource_group: str, vm_name: str) -> None:
    """
    Deallocate (stop) a Virtual Machine.
    Pauses compute billing but keeps the disk — reversible.
    Raises AzureClientError on failure.
    """
    creds = _get_credentials()
    sub_id = _get_subscription_id()
    try:
        from azure.mgmt.compute import ComputeManagementClient
        client = ComputeManagementClient(creds, sub_id)
        poller = client.virtual_machines.begin_deallocate(resource_group, vm_name)
        poller.result()  # block until complete
    except AzureClientError:
        raise
    except Exception as e:
        raise AzureClientError(f"Failed to stop VM '{vm_name}': {e}")


def delete_resource(resource_id: str, resource_type: str, resource_group: str, resource_name: str) -> None:
    """
    Delete any Azure resource by its full resource ID.
    Uses the generic ResourceManagementClient for most types,
    with type-specific clients for VMs and NICs for reliability.
    Raises AzureClientError on failure.
    """
    creds = _get_credentials()
    sub_id = _get_subscription_id()
    rtype = resource_type.lower()

    try:
        if rtype == "microsoft.compute/virtualmachines":
            from azure.mgmt.compute import ComputeManagementClient
            client = ComputeManagementClient(creds, sub_id)
            poller = client.virtual_machines.begin_delete(resource_group, resource_name)
            poller.result()

        elif rtype == "microsoft.compute/disks":
            from azure.mgmt.compute import ComputeManagementClient
            client = ComputeManagementClient(creds, sub_id)
            poller = client.disks.begin_delete(resource_group, resource_name)
            poller.result()

        elif rtype == "microsoft.network/networkinterfaces":
            from azure.mgmt.network import NetworkManagementClient
            client = NetworkManagementClient(creds, sub_id)
            poller = client.network_interfaces.begin_delete(resource_group, resource_name)
            poller.result()

        elif rtype == "microsoft.network/virtualnetworks":
            from azure.mgmt.network import NetworkManagementClient
            client = NetworkManagementClient(creds, sub_id)
            poller = client.virtual_networks.begin_delete(resource_group, resource_name)
            poller.result()

        elif rtype == "microsoft.network/publicipaddresses":
            from azure.mgmt.network import NetworkManagementClient
            client = NetworkManagementClient(creds, sub_id)
            poller = client.public_ip_addresses.begin_delete(resource_group, resource_name)
            poller.result()

        elif rtype == "microsoft.storage/storageaccounts":
            from azure.mgmt.storage import StorageManagementClient
            client = StorageManagementClient(creds, sub_id)
            client.storage_accounts.delete(resource_group, resource_name)

        elif rtype == "microsoft.web/sites":
            from azure.mgmt.web import WebSiteManagementClient
            client = WebSiteManagementClient(creds, sub_id)
            client.web_apps.delete(resource_group, resource_name)

        elif rtype == "microsoft.sql/servers/databases":
            from azure.mgmt.sql import SqlManagementClient
            client = SqlManagementClient(creds, sub_id)
            server_name = resource_id.split("/servers/")[1].split("/")[0]
            poller = client.databases.begin_delete(resource_group, server_name, resource_name)
            poller.result()

        elif rtype == "microsoft.keyvault/vaults":
            from azure.mgmt.keyvault import KeyVaultManagementClient
            client = KeyVaultManagementClient(creds, sub_id)
            client.vaults.delete(resource_group, resource_name)

        elif rtype == "microsoft.cache/redis":
            from azure.mgmt.redis import RedisManagementClient
            client = RedisManagementClient(creds, sub_id)
            poller = client.redis.begin_delete(resource_group, resource_name)
            poller.result()

        else:
            # Generic fallback for any other resource type
            from azure.mgmt.resource import ResourceManagementClient
            rc = ResourceManagementClient(creds, sub_id)
            # Parse provider and type from resource_type string
            parts = resource_type.split("/")
            provider = parts[0]
            res_type = "/".join(parts[1:])
            poller = rc.resources.begin_delete_by_id(resource_id, api_version="2021-04-01")
            poller.result()

    except AzureClientError:
        raise
    except Exception as e:
        err = str(e)
        if "AuthorizationFailed" in err or "does not have authorization" in err:
            raise AzureClientError(
                f"**Permission denied** — your Azure app (`{resource_name}`) does not have delete rights.\n\n"
                "To fix this, you need to upgrade your Service Principal role from **Reader** to **Contributor**:\n\n"
                "1. Go to [portal.azure.com](https://portal.azure.com)\n"
                "2. Search **Subscriptions** → click your subscription\n"
                "3. Click **Access control (IAM)** in the left menu\n"
                "4. Click **Role assignments** tab\n"
                "5. Find `azure-assistant-app` → click the **...** → **Remove**\n"
                "6. Click **+ Add** → **Add role assignment**\n"
                "7. Select **Contributor** → Next → select `azure-assistant-app` → Review + assign\n\n"
                "Once done, restart the app and try again."
            )
        raise AzureClientError(f"Failed to delete '{resource_name}': {e}")


def get_subscription() -> dict[str, Any]:
    """Return subscription info."""
    creds = _get_credentials()
    sub_id = _get_subscription_id()

    try:
        from azure.mgmt.subscription import SubscriptionClient
        sub_client = SubscriptionClient(creds)
        sub = sub_client.subscriptions.get(sub_id)
        return {
            "subscription_id": sub.subscription_id,
            "display_name": sub.display_name,
            "state": str(sub.state),
            "tenant_id": getattr(sub, "tenant_id", os.getenv("AZURE_TENANT_ID")),
        }
    except AzureClientError:
        raise
    except Exception as e:
        raise AzureClientError(f"Failed to fetch subscription info from Azure: {e}")
