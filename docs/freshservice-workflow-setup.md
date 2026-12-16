# Freshservice Workflow Automator Setup

This guide explains how to configure Freshservice to automatically trigger the webhook when tickets are assigned to IT Infrastructure group.

## Prerequisites

1. Freshservice Admin access
2. Deployed Lambda function (get the webhook URL from Terraform output)

## Step 1: Create the Webhook

1. Go to **Admin** → **Workflow Automator**
2. Click **New Automator**
3. Select **Ticket** as the module

## Step 2: Configure Trigger

### Trigger Event
Select: **Ticket is created** AND **Ticket is updated**

### Trigger Conditions (use ANY of these)

**Option A: When assigned to IT Infrastructure group**
```
Group is IT Infrastructure
```

**Option B: When group changes to IT Infrastructure**  
```
Group changed from [Any Group] to [IT Infrastructure]
```

### Additional Filters (Optional)
- Status is not "Closed"
- Status is not "Resolved"

## Step 3: Configure Webhook Action

1. Click **Add Action** → **Trigger Webhook**

2. Configure the webhook:
   - **Request Type**: POST
   - **URL**: `<Your Lambda Function URL>`
     - Example: `https://abc123xyz.lambda-url.us-east-1.on.aws/`
     - Get this from: `terraform output webhook_url`
   - **Encoding**: JSON
   - **Content**: Custom

3. Set the payload:

```json
{
  "freshservice_webhook": {
    "ticket": {
      "id": {{ticket.id}},
      "subject": "{{ticket.subject}}",
      "group_id": {{ticket.group.id}},
      "priority": {{ticket.priority}},
      "status": {{ticket.status}},
      "status_name": "{{ticket.status_name}}",
      "type": "{{ticket.ticket_type}}",
      "description_text": "{{ticket.description_text | escape}}",
      "created_at": "{{ticket.created_at}}",
      "updated_at": "{{ticket.updated_at}}",
      "requester_id": {{ticket.requester.id}},
      "responder_id": {{ticket.responder.id | default: "null"}},
      "workspace_id": {{ticket.workspace.id}},
      "category": "{{ticket.category}}",
      "sub_category": "{{ticket.sub_category}}",
      "item_category": "{{ticket.item_category}}"
    }
  }
}
```

## Step 4: Set Headers (Optional)

Add these headers for better tracking:
- `Content-Type`: `application/json`
- `X-Freshservice-Event`: `ticket.assigned`

## Step 5: Test & Activate

1. Click **Preview** to see if conditions match test tickets
2. Click **Save** 
3. Toggle the workflow to **Active**

## Verification

1. Create or update a test ticket assigned to IT Infrastructure
2. Check CloudWatch logs: `/aws/lambda/freshservice-jira-sync`
3. Verify Jira issue was created in PE project with label `freshservice-sync`

## Troubleshooting

### Webhook not firing
- Verify workflow is Active
- Check trigger conditions match the ticket
- Review Freshservice Automation Logs (Admin → Workflow Automator → Logs)

### Lambda errors
- Check CloudWatch logs for detailed error messages
- Verify Jira credentials in Secrets Manager are correct
- Ensure Jira API token has permissions to create issues in PE project

### Duplicate Jira issues
- The Lambda checks for existing issues with label `fs-ticket-{id}`
- If duplicates appear, check if the label is being applied correctly

## Workflow Diagram

```
┌─────────────────────────────────────────────────────────────────┐
│                    Freshservice Workflow                        │
├─────────────────────────────────────────────────────────────────┤
│                                                                 │
│  WHEN: Ticket Created OR Ticket Updated                        │
│    └── AND: Group = "IT Infrastructure"                        │
│                                                                 │
│  THEN: Trigger Webhook                                          │
│    └── POST to Lambda Function URL                              │
│    └── With ticket JSON payload                                 │
│                                                                 │
└─────────────────────────────────────────────────────────────────┘
            │
            ▼
┌─────────────────────────────────────────────────────────────────┐
│                     AWS Lambda (Cost-Optimized)                 │
├─────────────────────────────────────────────────────────────────┤
│  1. Validate payload                                            │
│  2. Check group_id = IT Infrastructure                          │
│  3. Get credentials from SSM Parameter Store (FREE)             │
│  4. Check for existing Jira issue (prevent duplicates)          │
│  5. Create Jira issue in PE project                             │
│  6. Return success/error response                               │
└─────────────────────────────────────────────────────────────────┘

Estimated cost: ~$1-3/month
```
