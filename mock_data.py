"""
mock_data.py
------------
Realistic mock data that mirrors the exact schema returned by:
  - azure-mgmt-resource  (ResourceClient.resources.list())
  - azure-mgmt-costmanagement  (CostManagementClient.query.usage())

Swap azure_client.py to use real SDK without changing anything else.
"""

from datetime import datetime, timezone

# ---------------------------------------------------------------------------
# Subscription
# ---------------------------------------------------------------------------

MOCK_SUBSCRIPTION = {
    "subscription_id": "sub-mock-001",
    "display_name": "Mock Corp Azure",
    "state": "Enabled",
    "tenant_id": "tenant-mock-001",
}

# ---------------------------------------------------------------------------
# Resources  (mirrors azure-mgmt-resource GenericResourceExpanded schema)
# ---------------------------------------------------------------------------

MOCK_RESOURCES = [
    # --- VMs ---
    {
        "id": "/subscriptions/sub-mock-001/resourceGroups/rg-production/providers/Microsoft.Compute/virtualMachines/vm-web-prod-01",
        "name": "vm-web-prod-01",
        "type": "Microsoft.Compute/virtualMachines",
        "location": "eastus",
        "resource_group": "rg-production",
        "provisioning_state": "Succeeded",
        "power_state": "running",
        "sku": {"name": "Standard_D2s_v3"},
        "tags": {"env": "production", "team": "backend"},
    },
    {
        "id": "/subscriptions/sub-mock-001/resourceGroups/rg-production/providers/Microsoft.Compute/virtualMachines/vm-web-prod-02",
        "name": "vm-web-prod-02",
        "type": "Microsoft.Compute/virtualMachines",
        "location": "eastus",
        "resource_group": "rg-production",
        "provisioning_state": "Succeeded",
        "power_state": "running",
        "sku": {"name": "Standard_D2s_v3"},
        "tags": {"env": "production", "team": "backend"},
    },
    {
        "id": "/subscriptions/sub-mock-001/resourceGroups/rg-staging/providers/Microsoft.Compute/virtualMachines/vm-web-staging-01",
        "name": "vm-web-staging-01",
        "type": "Microsoft.Compute/virtualMachines",
        "location": "westus2",
        "resource_group": "rg-staging",
        "provisioning_state": "Succeeded",
        "power_state": "stopped",
        "sku": {"name": "Standard_B2s"},
        "tags": {"env": "staging", "team": "backend"},
    },
    # --- Storage Accounts ---
    {
        "id": "/subscriptions/sub-mock-001/resourceGroups/rg-production/providers/Microsoft.Storage/storageAccounts/stprodmockcorp001",
        "name": "stprodmockcorp001",
        "type": "Microsoft.Storage/storageAccounts",
        "location": "eastus",
        "resource_group": "rg-production",
        "provisioning_state": "Succeeded",
        "power_state": "N/A",
        "sku": {"name": "Standard_LRS"},
        "tags": {"env": "production"},
    },
    {
        "id": "/subscriptions/sub-mock-001/resourceGroups/rg-data/providers/Microsoft.Storage/storageAccounts/stdatamockcorp001",
        "name": "stdatamockcorp001",
        "type": "Microsoft.Storage/storageAccounts",
        "location": "eastus",
        "resource_group": "rg-data",
        "provisioning_state": "Succeeded",
        "power_state": "N/A",
        "sku": {"name": "Standard_GRS"},
        "tags": {"env": "production", "team": "data"},
    },
    # --- AKS Cluster ---
    {
        "id": "/subscriptions/sub-mock-001/resourceGroups/rg-production/providers/Microsoft.ContainerService/managedClusters/aks-prod-cluster",
        "name": "aks-prod-cluster",
        "type": "Microsoft.ContainerService/managedClusters",
        "location": "eastus",
        "resource_group": "rg-production",
        "provisioning_state": "Succeeded",
        "power_state": "running",
        "sku": {"name": "Base", "tier": "Standard"},
        "tags": {"env": "production", "team": "platform"},
    },
    # --- SQL Databases ---
    {
        "id": "/subscriptions/sub-mock-001/resourceGroups/rg-production/providers/Microsoft.Sql/servers/sql-prod-server/databases/db-app-prod",
        "name": "db-app-prod",
        "type": "Microsoft.Sql/servers/databases",
        "location": "eastus",
        "resource_group": "rg-production",
        "provisioning_state": "Succeeded",
        "power_state": "running",
        "sku": {"name": "GP_Gen5_4", "tier": "GeneralPurpose"},
        "tags": {"env": "production", "team": "backend"},
    },
    {
        "id": "/subscriptions/sub-mock-001/resourceGroups/rg-staging/providers/Microsoft.Sql/servers/sql-staging-server/databases/db-app-staging",
        "name": "db-app-staging",
        "type": "Microsoft.Sql/servers/databases",
        "location": "westus2",
        "resource_group": "rg-staging",
        "provisioning_state": "Succeeded",
        "power_state": "running",
        "sku": {"name": "GP_Gen5_2", "tier": "GeneralPurpose"},
        "tags": {"env": "staging", "team": "backend"},
    },
    # --- Key Vault ---
    {
        "id": "/subscriptions/sub-mock-001/resourceGroups/rg-production/providers/Microsoft.KeyVault/vaults/kv-prod-mockcorp",
        "name": "kv-prod-mockcorp",
        "type": "Microsoft.KeyVault/vaults",
        "location": "eastus",
        "resource_group": "rg-production",
        "provisioning_state": "Succeeded",
        "power_state": "N/A",
        "sku": {"name": "standard"},
        "tags": {"env": "production", "team": "security"},
    },
    # --- App Service ---
    {
        "id": "/subscriptions/sub-mock-001/resourceGroups/rg-production/providers/Microsoft.Web/sites/app-api-prod",
        "name": "app-api-prod",
        "type": "Microsoft.Web/sites",
        "location": "eastus",
        "resource_group": "rg-production",
        "provisioning_state": "Succeeded",
        "power_state": "running",
        "sku": {"name": "P2v3"},
        "tags": {"env": "production", "team": "backend"},
    },
    {
        "id": "/subscriptions/sub-mock-001/resourceGroups/rg-staging/providers/Microsoft.Web/sites/app-api-staging",
        "name": "app-api-staging",
        "type": "Microsoft.Web/sites",
        "location": "westus2",
        "resource_group": "rg-staging",
        "provisioning_state": "Succeeded",
        "power_state": "stopped",
        "sku": {"name": "B1"},
        "tags": {"env": "staging", "team": "backend"},
    },
    # --- Redis Cache ---
    {
        "id": "/subscriptions/sub-mock-001/resourceGroups/rg-production/providers/Microsoft.Cache/Redis/redis-prod-cache",
        "name": "redis-prod-cache",
        "type": "Microsoft.Cache/Redis",
        "location": "eastus",
        "resource_group": "rg-production",
        "provisioning_state": "Succeeded",
        "power_state": "running",
        "sku": {"name": "Standard", "capacity": 2},
        "tags": {"env": "production", "team": "backend"},
    },
    # --- Virtual Network ---
    {
        "id": "/subscriptions/sub-mock-001/resourceGroups/rg-production/providers/Microsoft.Network/virtualNetworks/vnet-prod",
        "name": "vnet-prod",
        "type": "Microsoft.Network/virtualNetworks",
        "location": "eastus",
        "resource_group": "rg-production",
        "provisioning_state": "Succeeded",
        "power_state": "N/A",
        "sku": None,
        "tags": {"env": "production", "team": "platform"},
    },
    # --- Log Analytics Workspace ---
    {
        "id": "/subscriptions/sub-mock-001/resourceGroups/rg-data/providers/Microsoft.OperationalInsights/workspaces/log-mockcorp-prod",
        "name": "log-mockcorp-prod",
        "type": "Microsoft.OperationalInsights/workspaces",
        "location": "eastus",
        "resource_group": "rg-data",
        "provisioning_state": "Succeeded",
        "power_state": "N/A",
        "sku": {"name": "PerGB2018"},
        "tags": {"env": "production", "team": "platform"},
    },
]

# ---------------------------------------------------------------------------
# Costs  (mirrors azure-mgmt-costmanagement QueryResult schema)
# ---------------------------------------------------------------------------

MOCK_COSTS = {
    "last_month": {
        "period": "February 2025",
        "total_usd": 3847.52,
        "by_service": [
            {"service": "Azure Kubernetes Service", "cost_usd": 1124.80},
            {"service": "Virtual Machines", "cost_usd": 987.40},
            {"service": "Azure SQL Database", "cost_usd": 643.20},
            {"service": "App Service", "cost_usd": 398.60},
            {"service": "Azure Cache for Redis", "cost_usd": 287.30},
            {"service": "Storage", "cost_usd": 198.72},
            {"service": "Key Vault", "cost_usd": 87.50},
            {"service": "Bandwidth / Networking", "cost_usd": 120.00},
        ],
        "by_resource_group": [
            {"resource_group": "rg-production", "cost_usd": 3124.18},
            {"resource_group": "rg-data", "cost_usd": 489.64},
            {"resource_group": "rg-staging", "cost_usd": 233.70},
        ],
        "by_subscription": [
            {"subscription": "Mock Corp Azure", "cost_usd": 3847.52},
        ],
    },
    "current_month": {
        "period": "March 2025 (to date)",
        "days_elapsed": 12,
        "days_in_month": 31,
        "total_usd": 1489.34,
        "by_service": [
            {"service": "Azure Kubernetes Service", "cost_usd": 435.60},
            {"service": "Virtual Machines", "cost_usd": 382.10},
            {"service": "Azure SQL Database", "cost_usd": 249.00},
            {"service": "App Service", "cost_usd": 154.30},
            {"service": "Azure Cache for Redis", "cost_usd": 111.20},
            {"service": "Storage", "cost_usd": 76.94},
            {"service": "Key Vault", "cost_usd": 33.80},
            {"service": "Bandwidth / Networking", "cost_usd": 46.40},
        ],
        "by_resource_group": [
            {"resource_group": "rg-production", "cost_usd": 1209.40},
            {"resource_group": "rg-data", "cost_usd": 189.54},
            {"resource_group": "rg-staging", "cost_usd": 90.40},
        ],
        "by_subscription": [
            {"subscription": "Mock Corp Azure", "cost_usd": 1489.34},
        ],
    },
    "forecast": {
        "period": "March 2025 (full month forecast)",
        "forecast_usd": 3847.20,
        "method": "linear projection based on 12/31 days elapsed",
        "vs_last_month_delta_usd": -0.32,
        "vs_last_month_pct": -0.01,
    },
}

# ---------------------------------------------------------------------------
# Resource Groups
# ---------------------------------------------------------------------------

MOCK_RESOURCE_GROUPS = [
    {
        "name": "rg-production",
        "location": "eastus",
        "provisioning_state": "Succeeded",
        "tags": {"env": "production"},
    },
    {
        "name": "rg-staging",
        "location": "westus2",
        "provisioning_state": "Succeeded",
        "tags": {"env": "staging"},
    },
    {
        "name": "rg-data",
        "location": "eastus",
        "provisioning_state": "Succeeded",
        "tags": {"env": "production", "team": "data"},
    },
]
