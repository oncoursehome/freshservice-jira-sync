# Jira Webhook Setup for Bi-directional Sync

This guide explains how to configure Jira webhooks to sync status changes and comments back to Freshservice.

## Prerequisites

1. Jira Admin access to the PE project
2. Deployed Lambda function (get the webhook URL from Terraform output)

## Step 1: Access Jira Webhooks

1. Go to **Jira Settings** (gear icon) → **System**
2. Under **Advanced**, click **Webhooks**
3. Click **Create a webhook**

## Step 2: Configure the Webhook

### Basic Settings

| Field | Value |
|-------|-------|
| Name | `Freshservice Sync` |
| Status | `Enabled` |
| URL | Your Lambda Function URL (from `terraform output webhook_url`) |

Example URL: `https://abc123xyz.lambda-url.us-east-1.on.aws/`

### Events to Subscribe

Select these events:

#### Issue Events
- [x] **Issue updated** - For status changes

#### Comment Events  
- [x] **Comment created** - For new comments

### JQL Filter (Important!)

Add this JQL to only trigger for PE project issues with Freshservice links:

```
project = PE AND labels = "freshservice-sync"
```

This ensures the webhook only fires for issues created by the sync, not all PE issues.

## Step 3: Webhook Payload

Jira sends these payload formats:

### Issue Updated (Status Change)
```json
{
  "webhookEvent": "jira:issue_updated",
  "issue": {
    "key": "PE-12345",
    "fields": {
      "project": {"key": "PE"},
      "status": {"name": "Done"},
      "labels": ["freshservice-sync", "fs-ticket-198254"]
    }
  },
  "changelog": {
    "items": [
      {
        "field": "status",
        "fromString": "In Progress",
        "toString": "Done"
      }
    ]
  }
}
```

### Comment Created
```json
{
  "webhookEvent": "comment_created",
  "issue": {
    "key": "PE-12345",
    "fields": {
      "project": {"key": "PE"},
      "labels": ["freshservice-sync", "fs-ticket-198254"]
    }
  },
  "comment": {
    "author": {
      "displayName": "John Doe"
    },
    "body": {
      "type": "doc",
      "version": 1,
      "content": [...]
    }
  }
}
```

## Step 4: Test the Webhook

1. Find a PE issue with label `freshservice-sync`
2. Change its status (e.g., Backlog → In Progress)
3. Check CloudWatch logs: `/aws/lambda/freshservice-jira-sync`
4. Verify Freshservice ticket status updated

## Status Mapping

| Jira Status | Freshservice Status |
|-------------|---------------------|
| Backlog | Pending JIRA Ticket (11) |
| Selected for Development | JIRA - To Do (37) |
| In Progress | JIRA - In Development (27) |
| Done | Resolved (4) |

## Comment Sync

Comments added in Jira will appear in Freshservice as:

```
[via Jira] John Doe:

This is the comment text from Jira.
```

Comments with `[via Freshservice]` prefix are ignored to prevent infinite loops.

## Troubleshooting

### Webhook not firing
- Verify webhook is enabled
- Check JQL filter matches the issue
- Review Jira webhook logs (System → Webhooks → View logs)

### Status not updating in Freshservice
- Check CloudWatch logs for errors
- Verify Freshservice API key has permission to update tickets
- Confirm status mapping exists for the Jira status

### Comments not syncing
- Check if comment contains `[via Freshservice]` (would be skipped)
- Verify the issue has `fs-ticket-{id}` label
- Check Freshservice API permissions

## Security Considerations

1. **Webhook URL**: The Lambda Function URL is public but validates:
   - Project must be PE
   - Issue must have `freshservice-sync` label

2. **For additional security**, consider:
   - Adding a shared secret header validation
   - IP allowlisting (Jira Cloud IPs)
   - Request signing

## Architecture Flow

```
┌─────────────┐     Status Change      ┌─────────────────┐
│    Jira     │ ─────────────────────► │     Lambda      │
│  PE Project │     or Comment         │  Function URL   │
└─────────────┘                        └────────┬────────┘
                                                │
                                                ▼
                                       ┌─────────────────┐
                                       │  Freshservice   │
                                       │  Update Ticket  │
                                       └─────────────────┘
```
