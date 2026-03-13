# Azure Cloud Assistant

A conversational, terminal-based AI agent that interfaces directly with your Azure subscription.
Supports natural language queries for cost analysis, resource inventory, and safe multi-step resource deletion.

**Stack:** LangGraph (multi-agent orchestration) + OpenAI gpt-4o-mini + Azure Python SDK

> **Status:** Production-ready for single-subscription deployments. Multi-subscription and Slack/Web UI delivery are on the roadmap.

---

## Table of Contents

- [Capabilities](#capabilities)
- [How it works](#how-it-works)
- [Architecture](#architecture)
- [File structure](#file-structure)
- [Setup](#setup)
- [Usage](#usage)
- [Delete workflow walkthrough](#delete-workflow-walkthrough)
- [Audit log schema](#audit-log-schema)
- [Roadmap](#roadmap)
- [Extending the system](#extending-the-system)
- [Design decisions](#design-decisions)
- [Dependencies](#dependencies)

---

## Capabilities

### Billing Agent

Queries Azure Cost Management and returns structured spending analysis in plain English.

- Last month total spend, broken down by service and resource group
- Current month spend to date
- Full-month linear forecast based on days elapsed
- Top cost drivers with explanations
- Cloud pricing term explanations for non-specialist users (compute hours, egress, LRS/ZRS replication)

```
"What did I spend last month?"
"How much have I spent this month so far?"
"What is my forecast for the rest of the month?"
"Which resource group is costing the most?"
"Why is my storage bill so high?"
```

---

### Resource Lister Agent

Retrieves every resource in the subscription and returns a grouped, human-readable inventory.

- Resources grouped by type (VMs, Storage, Databases, Networking, etc.)
- Name, location, resource group, and provisioning state per resource
- Plain-English description of each resource type for non-technical users
- Surfaces resources in Failed or Stopped states

```
"List all my resources"
"Show me everything running in Azure"
"What VMs do I have?"
"Are there any resources in a failed state?"
"What is in my rg-production resource group?"
```

---

### Delete Agent

A safety-first, multi-turn deletion workflow that handles full dependency chain resolution before touching anything.

- Resolves the complete dependency tree before executing (e.g. deleting a VM resolves NIC, Public IP, Disk in correct order)
- Shows the full deletion plan upfront and requires explicit confirmation at each step
- Supports stop (deallocate) for VMs: pauses compute billing without data loss
- Every action appended to `action_log.json` for auditability

```
"Delete sttestjk001"       ->  deletes storage account after single confirmation
"Stop vm-web-prod-01"      ->  deallocates VM, pauses billing, preserves disk
"Delete vm-web-prod-01"    ->  resolves [Public IP -> NIC -> Disk -> VM], confirms each step
```

---

## How it works

Every user message is processed by a LangGraph `StateGraph`. All conversation history and workflow state live in a single in-memory `TypedDict` that is passed through each node on every invocation.

```
User input
    |
    v
+------------------------------------------------------+
|                   SUPERVISOR NODE                    |
|                                                      |
|  gpt-4o-mini classifies intent via structured output:|
|    billing      -> cost / spend / forecast           |
|    resource     -> list / view / check resources     |
|    delete       -> delete / stop a named resource    |
|    clarify      -> ambiguous, asks follow-up         |
|    out_of_scope -> unrelated to Azure                |
|                                                      |
|  Short-circuit: if delete_phase != "idle",           |
|  skips LLM and routes directly to Delete Agent       |
|  to continue the active multi-turn workflow.         |
+---------------------+--------------------------------+
                      |
          +-----------+-----------+
          |           |           |
          v           v           v
       Billing     Resource    Delete
        Agent       Agent       Agent
          |           |           |
          +-----------+-----------+
                      |
              Azure SDK calls
                      |
              gpt-4o-mini formats
              response as markdown
                      |
              Printed to terminal
```

---

## Architecture

### LangGraph StateGraph

```
[Entry] -> supervisor -> billing  -> [END]
                     -> resource -> [END]
                     -> delete   -> [END]
```

The supervisor uses **conditional edges**: the target node is resolved at runtime from the LLM classification result. If no routing match, the graph terminates and the supervisor's reply is shown directly (for `clarify` and `out_of_scope` cases).

### Delete agent state machine

The delete agent is a 5-phase workflow. `delete_phase` in state drives which handler runs each turn.

```
idle
 |  (user names a resource)
 v
confirm_resource     <- agent looks up the resource, presents it, asks to confirm
 |  (user confirms)
 v
show_chain           <- dependency tree resolved, full deletion plan shown
 |  (user approves plan)
 v
confirm_step         <- executes one deletion per turn, asks before each
 |  (all steps complete)
 v
done                 <- summary displayed, audit log written
 |
 v
idle
```

VM-specific branch after `confirm_resource`:

```
confirm_resource
 |  (VM detected)
 v
stop or delete?
 |-- stop   -> confirm_stop_vm -> execute -> done
 |-- delete -> show_chain -> confirm_step -> done
```

### Dependency resolver

`dependency_resolver.py` runs a recursive **post-order DFS** to produce a bottom-up delete queue.

```
VM (target)
+-- NIC (dependency)
|    +-- Public IP (dependency of NIC)
+-- Disk (dependency)

Resolved queue: [Public IP, NIC, Disk, VM]
```

Post-order traversal guarantees dependents are always deleted before the resources that depend on them. This prevents Azure ARM from rejecting delete calls with dependency constraint errors.

---

## File structure

```
azure_assistant/
|
+-- main.py                  Terminal chat loop and LangGraph graph builder.
|                            Wires all nodes, initializes state, manages terminal UI.
|
+-- state.py                 AgentState TypedDict shared across all nodes.
|                            Holds messages, last_agent, and full delete workflow state.
|
+-- supervisor.py            LLM-based intent classifier and router.
|                            Uses gpt-4o-mini with_structured_output(RouteDecision).
|                            Short-circuits to delete agent if a workflow is in progress.
|
+-- billing_agent.py         Queries Azure Cost Management API.
|                            Passes structured JSON to gpt-4o-mini for formatted report.
|
+-- resource_agent.py        Queries Azure Resource Management API.
|                            Groups resources by type, passes to gpt-4o-mini for report.
|
+-- delete_agent.py          Five-phase multi-turn delete and stop workflow.
|                            Dispatches to phase handlers: idle / confirm_resource /
|                            show_chain / confirm_step / done.
|
+-- dependency_resolver.py   Recursive post-order DFS for safe delete order resolution.
|                            Encodes Azure dependency rules per resource type.
|                            Returns a flat ordered queue: leaves first, target last.
|
+-- azure_client.py          All Azure SDK calls isolated in one module.
|                            Raises AzureClientError on any failure.
|                            No mock fallback: real errors surfaced directly to user.
|
+-- action_log.py            Appends delete and stop events to action_log.json.
|                            Schema: timestamp, target, resolved queue, steps, skipped.
|
+-- prompts.py               All LLM system prompts centralized.
|                            Edit here to change agent tone, format, or routing rules
|                            without modifying agent logic.
|
+-- mock_data.py             15 realistic resources across 3 resource groups.
|                            Mirrors exact Azure SDK response schema for local dev.
|
+-- requirements.txt         Python package dependencies.
+-- .env                     Credentials. Excluded from git.
+-- .env.example             Safe template to commit.
+-- .gitignore               Excludes .env, venv/, action_log.json, __pycache__.
```

---

## Setup

### 1. Clone and create a virtual environment

```bash
git clone <your-repo-url>
cd azure_assistant

python3 -m venv venv
source venv/bin/activate       # macOS / Linux
# venv\Scripts\activate        # Windows
```

### 2. Install dependencies

```bash
pip install -r requirements.txt
```

### 3. Configure credentials

```bash
cp .env.example .env
```

Open `.env` and fill in your values:

```env
OPENAI_API_KEY=sk-...

AZURE_TENANT_ID=xxxxxxxx-xxxx-xxxx-xxxx-xxxxxxxxxxxx
AZURE_CLIENT_ID=xxxxxxxx-xxxx-xxxx-xxxx-xxxxxxxxxxxx
AZURE_CLIENT_SECRET=your-client-secret
AZURE_SUBSCRIPTION_ID=xxxxxxxx-xxxx-xxxx-xxxx-xxxxxxxxxxxx
```

### 4. Create an Azure Service Principal

```bash
az login

az ad sp create-for-rbac \
  --name "azure-assistant-app" \
  --role Contributor \
  --scopes /subscriptions/<YOUR_SUBSCRIPTION_ID>
```

Map the output fields to `.env`:
- `appId` -> `AZURE_CLIENT_ID`
- `password` -> `AZURE_CLIENT_SECRET`
- `tenant` -> `AZURE_TENANT_ID`

**Minimum required roles:**
- `Reader`: billing queries and resource listing only
- `Contributor`: required for delete and stop operations

### 5. Run

```bash
python main.py
```

---

## Usage

### Billing queries

```
You: What did I spend last month?
You: Show me this month's costs broken down by service
You: Which resource group is most expensive?
You: Give me a full forecast for this month
You: Why is my network egress so high?
```

### Resource queries

```
You: List all my resources
You: What VMs do I have?
You: Show me everything in rg-production
You: Are there any resources in a failed state?
You: What databases am I running?
```

### Delete and stop

```
You: Delete sttestjk001
You: Stop vm-web-prod-01
You: Delete my test storage account
You: Remove the staging VM
```

---

## Delete workflow walkthrough

Input: `"Delete vm-web-prod-01"`

**Phase 1: Resource identification**
```
Agent: I found vm-web-prod-01 (Virtual Machine, rg-production, eastus)
       What would you like to do?
       1 - Stop (deallocate): pauses billing, keeps disk. Reversible.
       2 - Delete permanently: removes VM and all dependencies. Cannot be undone.

You: 2
```

**Phase 2: Dependency resolution and plan**
```
Agent: Deleting vm-web-prod-01 requires 3 dependency(ies) to be deleted first.

       Full deletion plan:

       Step 1: vm-web-prod-01-ip    (PublicIPAddress)
               This Public IP Address allows external internet access...

       Step 2: vm-web-prod-01-nic   (NetworkInterface)
               This Network Interface connects a VM to the network...

       Step 3: vm-web-prod-01-disk  (Disk)
               This disk stores data for the VM...

       Step 4: vm-web-prod-01       (VirtualMachine)
               This VM will be permanently removed...

       Shall we proceed? (yes/no)

You: yes
```

**Phase 3: Step-by-step confirmation and execution**
```
Agent: Step 1 of 4 - Delete vm-web-prod-01-ip
       Confirm deletion? (yes/no)

You: yes

Agent: Deleted. Step 2 of 4 - Delete vm-web-prod-01-nic
       Confirm deletion? (yes/no)

You: yes
...
```

**Phase 4: Summary**
```
Agent: Deletion complete.

       vm-web-prod-01-ip   deleted at 2025-01-15T10:31:02Z
       vm-web-prod-01-nic  deleted at 2025-01-15T10:31:18Z
       vm-web-prod-01-disk deleted at 2025-01-15T10:31:35Z
       vm-web-prod-01      deleted at 2025-01-15T10:31:52Z

       Full session written to action_log.json.
```

---

## Audit log schema

Every delete and stop operation is appended to `action_log.json`. The file is append-only and never overwritten across sessions.

```json
{
  "timestamp": "2025-01-15T10:30:00Z",
  "target_resource": {
    "name": "vm-web-prod-01",
    "type": "Microsoft.Compute/virtualMachines",
    "resource_group": "rg-production",
    "id": "/subscriptions/.../vm-web-prod-01"
  },
  "delete_queue_resolved": [
    "vm-web-prod-01-ip",
    "vm-web-prod-01-nic",
    "vm-web-prod-01-disk",
    "vm-web-prod-01"
  ],
  "steps": [
    { "resource": "vm-web-prod-01-ip",   "result": "success", "time": "2025-01-15T10:31:02Z", "error": null },
    { "resource": "vm-web-prod-01-nic",  "result": "success", "time": "2025-01-15T10:31:18Z", "error": null },
    { "resource": "vm-web-prod-01-disk", "result": "success", "time": "2025-01-15T10:31:35Z", "error": null },
    { "resource": "vm-web-prod-01",      "result": "success", "time": "2025-01-15T10:31:52Z", "error": null }
  ],
  "skipped": [],
  "total_deleted": 4,
  "total_skipped": 0
}
```

`action_log.json` is excluded from git via `.gitignore` because it contains real resource names, IDs, and subscription paths.

---

## Roadmap

The current system handles billing analysis, resource listing, and safe deletion for a single subscription. The LangGraph architecture is intentionally modular to support the additions below.

### Near-term agent additions

**Budget Alert Agent**
Monitor a configured cost threshold and surface alerts inline during billing queries.
- Read budget from config or environment variable
- Compare real-time spend against threshold on every billing query
- Respond to "Am I over budget?" without a full cost fetch

**Idle Resource Agent**
Identify resources that are provisioned but not in active use, and quantify the waste.
- VMs stopped (deallocated) for more than N days
- Storage accounts with zero containers or zero bytes used
- App Service Plans with no App Services attached
- NICs not associated with any VM
- Output a prioritized cost-saving report with one-click delete suggestions

**Cost Anomaly Agent**
Detect unexpected week-over-week or day-over-day cost spikes before the bill arrives.
- Compare daily spend rate against the prior period rolling average
- Flag any service with greater than 50% week-over-week increase
- Correlate spikes against recent resource creation events

**Tag Compliance Agent**
Enforce organizational tagging policies across the subscription.
- Required tag keys (e.g. `env`, `owner`, `cost-center`) defined in config
- Report all resources missing required tags
- Optionally apply a default tag set via the Azure SDK for bulk remediation

**Resource Creator Agent**
Provision new resources through conversation with full confirmation gates.
- "Create a storage account named logs-archive in eastus"
- "Deploy a Standard_B2s VM named test-vm-01 in rg-staging"
- Validates required parameters before any API call
- Logs every creation to `action_log.json`

**Scheduler Agent**
Schedule VM start and stop operations on a recurring trigger to reduce idle compute spend.
- "Stop all VMs tagged env=dev at 7pm every weekday"
- Persist schedules to a local JSON file
- Background thread polls schedule on a configurable interval
- Particularly effective for dev and staging environments that do not need to run 24/7

---

### Platform and delivery

**Slack Bot**
Surface the assistant to the entire team without requiring terminal access.
- Slack Bolt app replaces the terminal loop as the I/O layer
- Any team member can query costs and resources in a shared channel
- Destructive operations require an approval reply from a second team member before execution
- Delete confirmation threads remain per-user to prevent cross-user interference

**Web UI (FastAPI + React)**
Browser-based chat for non-technical stakeholders.
- FastAPI WebSocket backend streams LLM tokens as they are generated
- React frontend renders markdown reports with full formatting
- Role-based access control: read-only users cannot trigger deletions
- Shareable deep links to specific billing period reports

**Multi-subscription support**
The current implementation is scoped to a single `AZURE_SUBSCRIPTION_ID`. Extending to multiple subscriptions requires:
- `AZURE_SUBSCRIPTION_IDS` as a comma-separated list in `.env`
- Supervisor updated to parse subscription context from the user message
- Billing agent aggregates costs across all subscriptions with per-subscription breakdown
- Resource agent merges inventory lists with subscription labels attached

**CI/CD integration (Azure DevOps / GitHub Actions)**
Embed cost awareness into the deployment pipeline.
- On every PR, comment with estimated monthly cost delta for the planned changes
- Nightly billing digest posted to Slack or email via a scheduled workflow
- Optional: gate deployments that exceed a configured monthly cost threshold

---

### Intelligence and reasoning upgrades

**Cross-session memory**
Currently, the assistant has no memory of prior sessions. State is in-process only and lost on restart.
- Persist conversation history and key resource references to SQLite or Redis
- Recall prior context: "You asked about sttestjk001 last week. It is still running and has accrued $12 since then."
- Store user preferences (preferred time range for billing, default resource group filter)

**Proactive cost recommendations**
Shift from purely reactive Q&A to surfacing actionable insights automatically.
- After every billing query, append the top 3 cost optimization opportunities
- "vm-dev-02 has been stopped for 47 days. Deleting it saves approximately $23/month."
- "Your storage account uses LRS. Switching to GRS costs $4/month more but provides geo-redundancy."

**Azure Resource Graph (ARG) query translation**
Allow more expressive resource filtering by translating natural language to ARG KQL queries.
- "Show me all VMs in eastus that are currently stopped"
- "List every resource created in the last 7 days"
- "Which resources are missing an owner tag?"
- Translates to Kusto queries executed against `resourcecontainers` and `resources` tables

**Cost attribution by team**
Answer cross-team cost questions by joining billing data against resource tags.
- Group spend by `cost-center`, `team`, or `project` tag values
- Generate per-team monthly spend reports with month-over-month delta
- Track budget burn rate per team to catch overruns early

---

### Operational improvements

**Retry and circuit breaker**
Azure SDK calls fail transiently under throttling or network partition. The current implementation surfaces these errors immediately. A retry layer with exponential backoff and jitter would make the assistant resilient to transient failures without user intervention.

**Streaming responses**
Currently, the full LLM response is buffered before printing. Streaming tokens from gpt-4o-mini to the terminal as they are generated eliminates the `Please wait...` pause and makes long billing reports feel immediate.

**Event-driven mode via Azure Monitor webhooks**
Allow external Azure alerts to trigger the assistant automatically rather than waiting for user input.
- Azure Monitor alert fires -> HTTP POST to a local webhook listener
- Assistant processes the alert and pushes a formatted notification to Slack
- Example: "Storage account crossed 1TB. Estimated overage this month: $18."

---

## Extending the system

### Adding a new agent

1. Create `your_agent.py` with a single `your_agent_node(state: AgentState) -> dict` function that reads from state and returns a dict of state updates.
2. Register the node and edge in `main.py`:
   ```python
   graph.add_node("your_agent", your_agent_node)
   graph.add_edge("your_agent", END)
   ```
3. Add a routing case to `route_after_supervisor()` in `supervisor.py`.
4. Add routing examples to `SUPERVISOR_SYSTEM_PROMPT` in `prompts.py` so the LLM knows when to classify to the new route.

### Adding a new deletable resource type

In `dependency_resolver.py`:
1. Add an entry to `_IMPACT` mapping the resource type string to a human-readable impact description.
2. Add dependency rules to `get_dependency_ids()` for any resources that must be deleted before this one.

In `azure_client.py`:
1. Add an `elif rtype == "microsoft.xxx/yyy":` branch to `delete_resource()` using the appropriate SDK client class and method.

### Modifying LLM behavior

All system prompts are in `prompts.py`. No agent logic needs to change to:
- Adjust tone or verbosity of billing or resource reports
- Add new routing examples to the supervisor
- Change the markdown output structure
- Expand or restrict what the supervisor considers in-scope

---

## Design decisions

**Why LangGraph instead of a simple if/else router?**

The delete agent requires multi-turn conversational state that persists across user messages within a session. With a plain function call approach, that state would need to be manually threaded through every call site. LangGraph's TypedDict state is passed automatically into every node on every invocation. The supervisor can inspect `delete_phase` in a single line and short-circuit without any additional plumbing.

**Why gpt-4o-mini instead of gpt-4o?**

The supervisor does intent classification over short messages. The billing and resource agents format data that is already fully structured JSON. Neither task requires deep reasoning. gpt-4o-mini handles both accurately at significantly lower token cost. Upgrading to gpt-4o or switching to Claude requires changing only the model name string in `supervisor.py`, `billing_agent.py`, and `resource_agent.py`.

**Why Pydantic structured output for routing instead of keyword matching?**

Keyword matching is brittle under paraphrasing. "What is the damage this month?" is billing. "What am I running?" is a resource query. Neither contains the keywords "cost" or "resource". Using `with_structured_output(RouteDecision)` delegates classification to the LLM, which handles paraphrasing and implicit intent reliably without maintaining a growing keyword list.

**Why raise AzureClientError rather than fall back to mock data?**

Silently falling back to mock data when credentials fail hides the real problem from the user. If the subscription is empty or credentials are misconfigured, the user needs an actionable error message, not a response that appears to work but is fabricated. Every failure path in `azure_client.py` raises `AzureClientError` with a message that either explains the root cause or provides specific remediation steps.

**Why post-order DFS for delete ordering?**

Azure ARM rejects delete calls when dependent resources still exist. For example, you cannot delete a NIC while it is attached to a VM, and you cannot delete a Public IP while it is associated with a NIC. Post-order DFS (process children before the parent) guarantees that the dependency graph is always unwound from the leaves upward, producing a delete sequence that ARM will accept without any manual ordering by the user.

---

## Dependencies

| Package | Purpose |
|---|---|
| `langgraph` | Multi-agent state graph orchestration |
| `langchain-openai` | OpenAI LLM client integration |
| `langchain-core` | BaseMessage types, graph primitives |
| `openai` | OpenAI API client |
| `azure-identity` | Service Principal auth via ClientSecretCredential |
| `azure-mgmt-resource` | Resource listing and generic delete by resource ID |
| `azure-mgmt-subscription` | Subscription metadata (name, state, tenant) |
| `azure-mgmt-costmanagement` | Cost and billing query API |
| `azure-mgmt-compute` | VM stop/delete and managed disk delete |
| `azure-mgmt-network` | NIC, VNet, Public IP delete |
| `azure-mgmt-storage` | Storage account delete |
| `azure-mgmt-web` | App Service and App Service Plan delete |
| `azure-mgmt-sql` | SQL Server and Database delete |
| `azure-mgmt-keyvault` | Key Vault delete |
| `azure-mgmt-redis` | Redis Cache delete |
| `python-dotenv` | Loads credentials from `.env` into the process environment |

---

## License

MIT
