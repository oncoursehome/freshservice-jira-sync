# Freshservice ↔ Jira Bi-directional Sync

Real-time bi-directional synchronization between Freshservice tickets and Jira PE project.

## Features

| Feature | Direction | Description |
|---------|-----------|-------------|
| 🎫 Ticket Create | FS → Jira | Auto-create Jira issue when ticket assigned to IT Infrastructure |
| 📊 Status Sync | Jira → FS | Sync status changes back to Freshservice |
| 💬 Comment Sync | Both ways | Sync comments/notes with author attribution |
| 🔄 Loop Prevention | - | Markers prevent infinite sync loops |

## 💰 Cost-Optimized Architecture

**Estimated monthly cost: ~$1-3**

| Component | Cost |
|-----------|------|
| Lambda Function URL | **FREE** (no API Gateway) |
| SSM Parameter Store | **FREE** (Standard tier) |
| Lambda Compute | ~$1-2/mo |
| CloudWatch Logs (7 days) | ~$0.50/mo |

## Architecture

```
┌─────────────────┐                              ┌─────────────────┐
│   Freshservice  │◄──── Status + Comment ──────│      Jira       │
│                 │                              │   PE Project    │
│   Workflow      │───── Ticket Create ────────►│                 │
│   Automator     │◄──── Comment ───────────────│   Webhook       │
└─────────────────┘                              └─────────────────┘
         │                                              │
         └──────────────┐      ┌────────────────────────┘
                        ▼      ▼
                ┌─────────────────────┐
                │   Lambda Function   │
                │   (single handler)  │
                │                     │
                │  Routes by source:  │
                │  • FS webhook       │
                │  • Jira webhook     │
                └──────────┬──────────┘
                           │
                           ▼
                ┌─────────────────────┐
                │  SSM Parameter      │
                │  Store (FREE)       │
                │  - Jira credentials │
                │  - FS API key       │
                └─────────────────────┘
```

## Status Mapping

| Jira Status | → | Freshservice Status |
|-------------|---|---------------------|
| Backlog | → | Pending JIRA Ticket (11) |
| Selected for Development | → | JIRA - To Do (37) |
| In Progress | → | JIRA - In Development (27) |
| Done | → | Resolved (4) |

## Comment Sync Format

Comments are synced with author attribution:

**Jira → Freshservice:**
```
[via Jira] John Doe:

This is the comment from Jira.
```

**Freshservice → Jira:**
```
[via Freshservice] Jane Smith:

This is the note from Freshservice.
```

## Setup

### 1. Deploy Infrastructure

```powershell
.\scripts\deploy.ps1
```

### 2. Configure Credentials

```powershell
.\scripts\set-credentials.ps1 `
    -JiraEmail "your@email.com" `
    -JiraApiToken "your-jira-token" `
    -FreshserviceApiKey "your-fs-api-key"
```

**How to get credentials:**

- **Jira API Token**: https://id.atlassian.com/manage-profile/security/api-tokens
- **Freshservice API Key**: Admin → Agents → Your Profile → API Key

### 3. Configure Webhooks

| System | Documentation |
|--------|---------------|
| Freshservice | [docs/freshservice-workflow-setup.md](docs/freshservice-workflow-setup.md) |
| Jira | [docs/jira-webhook-setup.md](docs/jira-webhook-setup.md) |

Both webhooks point to the same Lambda Function URL (from `terraform output webhook_url`).

## Loop Prevention

The sync uses markers to prevent infinite loops:

- `[via Jira]` - Added to Freshservice notes synced from Jira
- `[via Freshservice]` - Added to Jira comments synced from Freshservice

Comments containing these markers are automatically skipped.

## Testing

```bash
# View logs
aws logs tail /aws/lambda/freshservice-jira-sync --follow

# Test Lambda directly
aws lambda invoke --function-name freshservice-jira-sync \
  --payload file://src/tests/sample_webhook.json output.json
```

## Interactive Diagram

Open `docs/architecture-diagram.html` in a browser to see an interactive visualization of all three sync flows:
- Freshservice → Jira (ticket create)
- Jira → Freshservice (status sync)
- Jira → Freshservice (comment sync)

## Files

```
freshservice-jira-sync/
├── src/
│   └── handler.py          # Lambda function (all sync logic)
├── infra/
│   ├── main.tf             # Terraform infrastructure
│   ├── variables.tf
│   └── outputs.tf
├── scripts/
│   ├── deploy.ps1          # Deployment script
│   └── set-credentials.ps1 # Credential setup
└── docs/
    ├── architecture-diagram.html
    ├── freshservice-workflow-setup.md
    └── jira-webhook-setup.md
```
