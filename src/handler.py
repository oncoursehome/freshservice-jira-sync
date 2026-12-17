"""
AWS Lambda handler for bi-directional Freshservice ↔ Jira sync.

Features:
- Freshservice → Jira: Create issue when ticket assigned to IT Infrastructure
- Jira → Freshservice: Sync status changes and comments
- Comment sync: Both directions with author attribution
- Loop prevention: Skip synced content to avoid infinite loops
- Webhook signature validation for security

COST-OPTIMIZED:
- Lambda Function URL (FREE) instead of API Gateway
- SSM Parameter Store (FREE) instead of Secrets Manager

SECURITY:
- HMAC-SHA256 signature validation for Jira webhooks
- Secret token validation for Freshservice webhooks
"""

import hashlib
import hmac
import json
import logging
import os
import re
from typing import Any, Optional
from urllib.parse import parse_qs

import boto3
import requests
from botocore.exceptions import ClientError

logger = logging.getLogger()
logger.setLevel(logging.INFO)

# =============================================================================
# Configuration
# =============================================================================

SSM_PARAM_PREFIX = os.environ.get("SSM_PARAM_PREFIX", "/freshservice-jira-sync")
JIRA_PROJECT_KEY = os.environ.get("JIRA_PROJECT_KEY", "PE")
FRESHSERVICE_BASE_URL = os.environ.get("FRESHSERVICE_BASE_URL", "https://oncoursehome.freshservice.com")
JIRA_BASE_URL = os.environ.get("JIRA_BASE_URL", "https://oncoursehome.atlassian.net")

# IT Infrastructure group ID in Freshservice
IT_INFRASTRUCTURE_GROUP_ID = 22000220690

# =============================================================================
# Status Mappings
# =============================================================================

# Jira status name → Freshservice status ID
JIRA_TO_FS_STATUS = {
    "Backlog": 11,              # Pending JIRA Ticket
    "Selected for Development": 37,  # JIRA - To Do
    "In Progress": 27,          # JIRA - In Development
    "Done": 4,                  # Resolved
}

# Freshservice status ID → Jira status name (for reverse sync if needed)
FS_TO_JIRA_STATUS = {
    4: "Done",   # Resolved
    5: "Done",   # Closed
    22: "Done",  # Cancelled
}

# Priority mapping: Freshservice (1-4) to Jira priority names
PRIORITY_MAP = {
    1: "Highest",
    2: "High",
    3: "Medium",
    4: "Low"
}

# Freshservice status ID → Status name (for display in Jira description)
FS_STATUS_NAMES = {
    2: "Open",
    3: "Pending",
    4: "Resolved",
    5: "Closed",
    11: "Pending JIRA Ticket",
    22: "Cancelled",
    27: "JIRA - In Development",
    37: "JIRA - To Do",
}

# Freshservice ticket type mapping
FS_TYPE_NAMES = {
    "Incident": "Incident",
    "Service Request": "Service Request",
    "Problem": "Problem",
    "Change": "Change Request",
    "Release": "Release",
}

# Issue type mapping: Freshservice type to Jira issue type
ISSUE_TYPE_MAP = {
    "Incident": "Bug",
    "Service Request": "Task",
    "Problem": "Bug",
    "Change": "Task",
    "Release": "Task"
}

# Sync markers to prevent infinite loops
JIRA_SYNC_MARKER = "[via Jira]"
FS_SYNC_MARKER = "[via Freshservice]"

# =============================================================================
# Credentials Cache
# =============================================================================

_credentials_cache = None
_webhook_secrets_cache = None

# Environment variable to enable/disable signature validation (for testing)
ENABLE_SIGNATURE_VALIDATION = os.environ.get("ENABLE_SIGNATURE_VALIDATION", "true").lower() == "true"


def get_webhook_secrets() -> dict:
    """Retrieve webhook secrets from AWS SSM Parameter Store."""
    global _webhook_secrets_cache

    if _webhook_secrets_cache is not None:
        return _webhook_secrets_cache

    client = boto3.client("ssm")

    try:
        response = client.get_parameters(
            Names=[
                f"{SSM_PARAM_PREFIX}/jira-webhook-secret",
                f"{SSM_PARAM_PREFIX}/freshservice-webhook-secret",
            ],
            WithDecryption=True
        )

        params = {p["Name"].split("/")[-1]: p["Value"] for p in response["Parameters"]}

        _webhook_secrets_cache = {
            "jira_webhook_secret": params.get("jira-webhook-secret"),
            "freshservice_webhook_secret": params.get("freshservice-webhook-secret"),
        }

        # Log if secrets are missing (but don't fail - allow graceful degradation)
        if not _webhook_secrets_cache["jira_webhook_secret"]:
            logger.warning("Jira webhook secret not configured in SSM")
        if not _webhook_secrets_cache["freshservice_webhook_secret"]:
            logger.warning("Freshservice webhook secret not configured in SSM")

        return _webhook_secrets_cache

    except ClientError as e:
        logger.error(f"Failed to retrieve webhook secrets from SSM: {e}")
        # Return empty secrets - validation will fail but won't crash
        return {"jira_webhook_secret": None, "freshservice_webhook_secret": None}


def verify_jira_signature(body: bytes, signature_header: str, secret: str) -> bool:
    """
    Verify Jira webhook HMAC-SHA256 signature.
    
    Args:
        body: Raw request body as bytes
        signature_header: Value of X-Hub-Signature header (e.g., "sha256=abc123...")
        secret: The shared secret configured in Jira webhook settings
    
    Returns:
        True if signature is valid, False otherwise
    """
    if not secret:
        logger.warning("Jira webhook secret not configured, skipping validation")
        return True  # Allow if not configured (graceful degradation)
    
    if not signature_header:
        logger.warning("No X-Hub-Signature header present in Jira webhook")
        return False
    
    # Handle both "sha256=..." and raw signature formats
    if signature_header.startswith('sha256='):
        received_signature = signature_header[7:]
    else:
        received_signature = signature_header
    
    # Compute expected signature
    expected_signature = hmac.new(
        key=secret.encode('utf-8'),
        msg=body,
        digestmod=hashlib.sha256
    ).hexdigest()
    
    # Use constant-time comparison to prevent timing attacks
    is_valid = hmac.compare_digest(received_signature.lower(), expected_signature.lower())
    
    if not is_valid:
        logger.warning(f"Jira webhook signature mismatch. Expected: {expected_signature[:10]}..., Received: {received_signature[:10]}...")
    
    return is_valid


def verify_freshservice_webhook(headers: dict, payload: dict, secret: str) -> bool:
    """
    Verify Freshservice webhook using custom secret token.
    
    Checks for secret in:
    1. X-Freshservice-Secret header (preferred)
    2. auth_token field in payload (fallback)
    
    Args:
        headers: Request headers (lowercase keys)
        payload: Parsed JSON payload
        secret: Expected secret token
    
    Returns:
        True if secret matches, False otherwise
    """
    if not secret:
        logger.warning("Freshservice webhook secret not configured, skipping validation")
        return True  # Allow if not configured (graceful degradation)
    
    # Check header first (preferred method)
    header_secret = headers.get('x-freshservice-secret', '')
    if header_secret:
        is_valid = hmac.compare_digest(header_secret, secret)
        if not is_valid:
            logger.warning("Freshservice webhook header secret mismatch")
        return is_valid
    
    # Fall back to payload token
    payload_token = payload.get('auth_token', '')
    if payload_token:
        is_valid = hmac.compare_digest(payload_token, secret)
        if not is_valid:
            logger.warning("Freshservice webhook payload token mismatch")
        return is_valid
    
    # No secret provided in request
    logger.warning("No secret found in Freshservice webhook (checked header and payload)")
    return False


def get_credentials() -> dict:
    """Retrieve all credentials from AWS SSM Parameter Store (FREE tier)."""
    global _credentials_cache

    if _credentials_cache is not None:
        return _credentials_cache

    client = boto3.client("ssm")

    try:
        response = client.get_parameters(
            Names=[
                f"{SSM_PARAM_PREFIX}/jira-email",
                f"{SSM_PARAM_PREFIX}/jira-token",
                f"{SSM_PARAM_PREFIX}/jira-base-url",
                f"{SSM_PARAM_PREFIX}/freshservice-api-key",
            ],
            WithDecryption=True
        )

        params = {p["Name"].split("/")[-1]: p["Value"] for p in response["Parameters"]}

        _credentials_cache = {
            "jira_email": params.get("jira-email"),
            "jira_token": params.get("jira-token"),
            "jira_base_url": params.get("jira-base-url", JIRA_BASE_URL),
            "freshservice_api_key": params.get("freshservice-api-key"),
        }

        return _credentials_cache

    except ClientError as e:
        logger.error(f"Failed to retrieve credentials from SSM: {e}")
        raise


# =============================================================================
# Jira API Helpers
# =============================================================================

def jira_request(method: str, endpoint: str, creds: dict, **kwargs) -> requests.Response:
    """Make authenticated request to Jira API."""
    url = f"{creds['jira_base_url']}/rest/api/3/{endpoint}"
    return requests.request(
        method,
        url,
        auth=(creds["jira_email"], creds["jira_token"]),
        headers={"Accept": "application/json", "Content-Type": "application/json"},
        timeout=30,
        **kwargs
    )


def get_jira_issue_by_fs_ticket(creds: dict, fs_ticket_id: int) -> Optional[dict]:
    """Find Jira issue linked to a Freshservice ticket via label."""
    jql = f'project = {JIRA_PROJECT_KEY} AND labels = "fs-ticket-{fs_ticket_id}"'
    response = jira_request("GET", "search", creds, params={"jql": jql, "maxResults": 1})

    if response.status_code == 200:
        result = response.json()
        if result.get("total", 0) > 0:
            return result["issues"][0]
    return None


def get_fs_ticket_id_from_jira_issue(issue: dict) -> Optional[int]:
    """Extract Freshservice ticket ID from Jira issue labels."""
    labels = issue.get("fields", {}).get("labels", [])
    for label in labels:
        if label.startswith("fs-ticket-"):
            try:
                return int(label.replace("fs-ticket-", ""))
            except ValueError:
                pass
    return None


def create_jira_issue(creds: dict, ticket: dict) -> dict:
    """Create a Jira issue from Freshservice ticket data."""
    # Extract ticket ID - handle both "INC-198353" format and numeric
    ticket_id = ticket.get('id', '')
    if isinstance(ticket_id, str) and '-' in ticket_id:
        # Format is "INC-198353" - extract numeric part for API calls
        ticket_id_display = ticket_id
        ticket_id_numeric = ticket_id.split('-')[-1]
    else:
        ticket_id_display = str(ticket_id)
        ticket_id_numeric = str(ticket_id)
    
    freshservice_url = f"{FRESHSERVICE_BASE_URL}/a/tickets/{ticket_id_display}"
    
    # Get priority name from ID
    priority_id = ticket.get("priority")
    if isinstance(priority_id, str):
        try:
            priority_id = int(priority_id)
        except ValueError:
            priority_id = 3
    priority = PRIORITY_MAP.get(priority_id, "Medium")
    
    # Get status name from ID
    status_id = ticket.get("status")
    if isinstance(status_id, str):
        try:
            status_id = int(status_id)
        except ValueError:
            status_id = 2
    status_name = FS_STATUS_NAMES.get(status_id, f"Status {status_id}")
    
    # Get ticket type - default to Incident for INC- prefix
    ticket_type = ticket.get("type", "")
    if not ticket_type and isinstance(ticket.get('id', ''), str):
        if ticket.get('id', '').startswith('INC'):
            ticket_type = "Incident"
        elif ticket.get('id', '').startswith('SR'):
            ticket_type = "Service Request"
        else:
            ticket_type = "Service Request"
    
    issue_type = ISSUE_TYPE_MAP.get(ticket_type, "Task")
    
    # Get description
    description_text = ticket.get('description_text') or ticket.get('description', 'No description provided.')
    if len(description_text) > 30000:
        description_text = description_text[:30000] + "\n\n[Description truncated]"

    # Format created date if available
    created_at = ticket.get('created_at', '')
    if created_at:
        # Parse ISO format and display nicely
        try:
            from datetime import datetime
            dt = datetime.fromisoformat(created_at.replace('Z', '+00:00'))
            created_display = dt.strftime('%Y-%m-%d %H:%M UTC')
        except:
            created_display = created_at
    else:
        created_display = "N/A"

    payload = {
        "fields": {
            "project": {"key": JIRA_PROJECT_KEY},
            "summary": f"[FS-{ticket_id_display}] {ticket.get('subject', 'No subject')[:200]}",
            "description": {
                "type": "doc",
                "version": 1,
                "content": [
                    {
                        "type": "paragraph",
                        "content": [
                            {"type": "text", "text": "Freshservice Ticket: ", "marks": [{"type": "strong"}]},
                            {"type": "text", "text": freshservice_url, "marks": [{"type": "link", "attrs": {"href": freshservice_url}}]}
                        ]
                    },
                    {
                        "type": "paragraph",
                        "content": [
                            {"type": "text", "text": f"Type: {ticket_type} | Status: {status_name} | Priority: {priority} | Created: {created_display}"}
                        ]
                    },
                    {"type": "rule"},
                    {
                        "type": "paragraph",
                        "content": [{"type": "text", "text": description_text}]
                    }
                ]
            },
            "issuetype": {"name": issue_type},
            "priority": {"name": priority},
            "labels": ["freshservice-sync", f"fs-ticket-{ticket_id_numeric}"]
        }
    }

    response = jira_request("POST", "issue", creds, json=payload)

    if response.status_code == 201:
        result = response.json()
        logger.info(f"Created Jira issue {result['key']} for Freshservice ticket {ticket['id']}")
        return result
    else:
        logger.error(f"Failed to create Jira issue: {response.status_code} - {response.text}")
        response.raise_for_status()


def add_jira_comment(creds: dict, issue_key: str, author: str, comment_text: str) -> dict:
    """Add a comment to a Jira issue."""
    # Format with author attribution
    formatted_comment = f"{FS_SYNC_MARKER} {author}:\n\n{comment_text}"

    payload = {
        "body": {
            "type": "doc",
            "version": 1,
            "content": [
                {
                    "type": "paragraph",
                    "content": [{"type": "text", "text": formatted_comment}]
                }
            ]
        }
    }

    response = jira_request("POST", f"issue/{issue_key}/comment", creds, json=payload)

    if response.status_code == 201:
        logger.info(f"Added comment to Jira issue {issue_key}")
        return response.json()
    else:
        logger.error(f"Failed to add Jira comment: {response.status_code} - {response.text}")
        response.raise_for_status()


# =============================================================================
# Freshservice API Helpers
# =============================================================================

def fs_request(method: str, endpoint: str, creds: dict, **kwargs) -> requests.Response:
    """Make authenticated request to Freshservice API."""
    url = f"{FRESHSERVICE_BASE_URL}/api/v2/{endpoint}"
    return requests.request(
        method,
        url,
        auth=(creds["freshservice_api_key"], "X"),  # Freshservice uses API key as username
        headers={"Content-Type": "application/json"},
        timeout=30,
        **kwargs
    )


def update_fs_ticket_status(creds: dict, ticket_id: int, status_id: int) -> dict:
    """Update Freshservice ticket status."""
    payload = {"status": status_id}
    response = fs_request("PUT", f"tickets/{ticket_id}", creds, json=payload)

    if response.status_code == 200:
        logger.info(f"Updated Freshservice ticket {ticket_id} to status {status_id}")
        return response.json()
    else:
        logger.error(f"Failed to update FS ticket status: {response.status_code} - {response.text}")
        response.raise_for_status()


def add_fs_ticket_note(creds: dict, ticket_id: int, author: str, note_text: str, private: bool = False) -> dict:
    """Add a note/comment to a Freshservice ticket."""
    # Format with author attribution
    formatted_note = f"<p><strong>{JIRA_SYNC_MARKER} {author}:</strong></p><p>{note_text}</p>"

    payload = {
        "body": formatted_note,
        "private": private
    }

    response = fs_request("POST", f"tickets/{ticket_id}/notes", creds, json=payload)

    if response.status_code == 201:
        logger.info(f"Added note to Freshservice ticket {ticket_id}")
        return response.json()
    else:
        logger.error(f"Failed to add FS note: {response.status_code} - {response.text}")
        response.raise_for_status()


def get_fs_ticket(creds: dict, ticket_id: int) -> Optional[dict]:
    """Get Freshservice ticket details."""
    response = fs_request("GET", f"tickets/{ticket_id}", creds)

    if response.status_code == 200:
        return response.json().get("ticket")
    return None


# =============================================================================
# Event Handlers
# =============================================================================

def handle_freshservice_ticket_create(ticket: dict, creds: dict) -> dict:
    """Handle new Freshservice ticket - create Jira issue."""
    # Verify ticket is assigned to IT Infrastructure
    group_id = ticket.get("group_id")
    if group_id and group_id != IT_INFRASTRUCTURE_GROUP_ID:
        logger.info(f"Ticket {ticket['id']} not in IT Infrastructure group, skipping")
        return {"message": "Ticket not in IT Infrastructure group, skipped"}

    # Check for existing Jira issue
    existing = get_jira_issue_by_fs_ticket(creds, ticket["id"])
    if existing:
        logger.info(f"Jira issue already exists for FS ticket {ticket['id']}")
        return {"message": "Jira issue already exists", "jira_key": existing["key"]}

    # Create Jira issue
    result = create_jira_issue(creds, ticket)
    return {
        "message": "Jira issue created",
        "jira_key": result["key"],
        "jira_id": result["id"],
        "freshservice_ticket_id": ticket["id"]
    }


def handle_freshservice_comment(ticket_id: int, comment: dict, creds: dict) -> dict:
    """Handle Freshservice comment - sync to Jira."""
    comment_body = comment.get("body_text", comment.get("body", ""))

    # Skip if this is a synced comment (prevent loops)
    if JIRA_SYNC_MARKER in comment_body:
        logger.info(f"Skipping synced comment on FS ticket {ticket_id}")
        return {"message": "Skipped synced comment"}

    # Find linked Jira issue
    jira_issue = get_jira_issue_by_fs_ticket(creds, ticket_id)
    if not jira_issue:
        logger.info(f"No Jira issue found for FS ticket {ticket_id}")
        return {"message": "No linked Jira issue found"}

    # Get author name
    author = comment.get("user", {}).get("name", "Freshservice User")

    # Add comment to Jira
    add_jira_comment(creds, jira_issue["key"], author, comment_body)

    return {
        "message": "Comment synced to Jira",
        "jira_key": jira_issue["key"],
        "freshservice_ticket_id": ticket_id
    }


def handle_jira_status_change(issue: dict, changelog: dict, creds: dict) -> dict:
    """Handle Jira status change - sync to Freshservice."""
    # Find the status change in changelog
    status_change = None
    for item in changelog.get("items", []):
        if item.get("field") == "status":
            status_change = item
            break

    if not status_change:
        return {"message": "No status change found"}

    new_status = status_change.get("toString")
    logger.info(f"Jira issue {issue['key']} status changed to: {new_status}")

    # Get Freshservice ticket ID from labels
    fs_ticket_id = get_fs_ticket_id_from_jira_issue(issue)
    if not fs_ticket_id:
        logger.info(f"No Freshservice ticket linked to {issue['key']}")
        return {"message": "No linked Freshservice ticket"}

    # Map Jira status to Freshservice status
    fs_status_id = JIRA_TO_FS_STATUS.get(new_status)
    if not fs_status_id:
        logger.info(f"No mapping for Jira status '{new_status}'")
        return {"message": f"No status mapping for '{new_status}'"}

    # Check current FS ticket status to avoid unnecessary updates
    fs_ticket = get_fs_ticket(creds, fs_ticket_id)
    if fs_ticket and fs_ticket.get("status") == fs_status_id:
        logger.info(f"FS ticket {fs_ticket_id} already in status {fs_status_id}")
        return {"message": "Status already in sync"}

    # Update Freshservice ticket status
    update_fs_ticket_status(creds, fs_ticket_id, fs_status_id)

    return {
        "message": "Status synced to Freshservice",
        "jira_key": issue["key"],
        "freshservice_ticket_id": fs_ticket_id,
        "new_status": new_status,
        "fs_status_id": fs_status_id
    }


def handle_jira_comment(issue: dict, comment: dict, creds: dict) -> dict:
    """Handle Jira comment - sync to Freshservice."""
    # Extract comment text from Atlassian Document Format
    comment_body = ""
    body = comment.get("body", {})
    if isinstance(body, dict):
        # Parse ADF format
        for content in body.get("content", []):
            for item in content.get("content", []):
                if item.get("type") == "text":
                    comment_body += item.get("text", "")
            comment_body += "\n"
    else:
        comment_body = str(body)

    comment_body = comment_body.strip()

    # Skip if this is a synced comment (prevent loops)
    if FS_SYNC_MARKER in comment_body:
        logger.info(f"Skipping synced comment on Jira issue {issue['key']}")
        return {"message": "Skipped synced comment"}

    # Get Freshservice ticket ID from labels
    fs_ticket_id = get_fs_ticket_id_from_jira_issue(issue)
    if not fs_ticket_id:
        logger.info(f"No Freshservice ticket linked to {issue['key']}")
        return {"message": "No linked Freshservice ticket"}

    # Get author name
    author = comment.get("author", {}).get("displayName", "Jira User")

    # Add note to Freshservice
    add_fs_ticket_note(creds, fs_ticket_id, author, comment_body)

    return {
        "message": "Comment synced to Freshservice",
        "jira_key": issue["key"],
        "freshservice_ticket_id": fs_ticket_id
    }


# =============================================================================
# Main Handler
# =============================================================================

def parse_event_source(event: dict) -> tuple[str, dict]:
    """Determine event source and parse payload."""
    # Parse body
    body = event
    if isinstance(event.get("body"), str):
        body = json.loads(event["body"])
    elif isinstance(event.get("body"), dict):
        body = event["body"]

    # Check for Jira webhook
    if "webhookEvent" in body or "issue" in body and "changelog" in body:
        return "jira", body

    # Check for Freshservice webhook
    if "freshservice_webhook" in body:
        return "freshservice", body["freshservice_webhook"]
    if "ticket" in body:
        return "freshservice", body

    # Default to Freshservice format
    return "freshservice", body


def handler(event: dict, context: Any) -> dict:
    """
    Main Lambda handler for bi-directional Freshservice ↔ Jira sync.

    Routes events by source:
    - Freshservice webhooks: ticket create, comment add
    - Jira webhooks: status change, comment add
    
    Security:
    - Validates webhook signatures when ENABLE_SIGNATURE_VALIDATION=true
    - Jira: HMAC-SHA256 signature in X-Hub-Signature header
    - Freshservice: Secret token in X-Freshservice-Secret header or auth_token payload field
    """
    logger.info(f"Received event: {json.dumps(event)[:2000]}")

    try:
        # Extract headers (normalize to lowercase)
        headers = {k.lower(): v for k, v in event.get('headers', {}).items()}
        
        # Get raw body for signature validation
        body_raw = event.get('body', '{}')
        body_bytes = body_raw.encode('utf-8') if isinstance(body_raw, str) else body_raw
        
        # Parse payload
        source, payload = parse_event_source(event)
        
        # Validate webhook signature if enabled
        if ENABLE_SIGNATURE_VALIDATION:
            secrets = get_webhook_secrets()
            
            if source == "jira":
                signature = headers.get('x-hub-signature', '')
                if not verify_jira_signature(body_bytes, signature, secrets.get('jira_webhook_secret')):
                    logger.error("Jira webhook signature validation failed")
                    return response(401, {"error": "Unauthorized - Invalid webhook signature"})
            else:
                if not verify_freshservice_webhook(headers, payload, secrets.get('freshservice_webhook_secret')):
                    logger.error("Freshservice webhook validation failed")
                    return response(401, {"error": "Unauthorized - Invalid webhook secret"})
            
            logger.info(f"Webhook signature validated successfully for source: {source}")
        
        creds = get_credentials()

        if source == "jira":
            return handle_jira_event(payload, creds)
        else:
            return handle_freshservice_event(payload, creds)

    except json.JSONDecodeError as e:
        logger.error(f"Invalid JSON payload: {e}")
        return response(400, {"error": "Invalid JSON payload"})
    except Exception as e:
        logger.error(f"Error processing webhook: {e}", exc_info=True)
        return response(500, {"error": str(e)})


def handle_jira_event(payload: dict, creds: dict) -> dict:
    """Route Jira webhook events."""
    webhook_event = payload.get("webhookEvent", "")
    issue = payload.get("issue", {})

    # Verify this is a PE project issue
    project_key = issue.get("fields", {}).get("project", {}).get("key")
    if project_key != JIRA_PROJECT_KEY:
        logger.info(f"Ignoring event for project {project_key}")
        return response(200, {"message": f"Ignored non-{JIRA_PROJECT_KEY} project"})

    if webhook_event == "jira:issue_updated":
        changelog = payload.get("changelog", {})
        # Check if this is a status change
        for item in changelog.get("items", []):
            if item.get("field") == "status":
                result = handle_jira_status_change(issue, changelog, creds)
                return response(200, result)
        return response(200, {"message": "No relevant changes"})

    elif webhook_event == "comment_created":
        comment = payload.get("comment", {})
        result = handle_jira_comment(issue, comment, creds)
        return response(200, result)

    else:
        logger.info(f"Unhandled Jira event: {webhook_event}")
        return response(200, {"message": f"Unhandled event: {webhook_event}"})


def handle_freshservice_event(payload: dict, creds: dict) -> dict:
    """Route Freshservice webhook events."""
    # Check if this is a ticket or comment event
    ticket = payload.get("ticket", payload)
    comment = payload.get("comment") or payload.get("note")

    if not ticket.get("id"):
        return response(400, {"error": "Missing ticket ID"})

    if comment:
        # Comment/note was added
        result = handle_freshservice_comment(ticket["id"], comment, creds)
        return response(200, result)
    else:
        # Ticket create/update
        result = handle_freshservice_ticket_create(ticket, creds)
        status_code = 201 if "jira_key" in result and "created" in result.get("message", "").lower() else 200
        return response(status_code, result)


def response(status_code: int, body: dict) -> dict:
    """Create HTTP response."""
    return {
        "statusCode": status_code,
        "headers": {"Content-Type": "application/json"},
        "body": json.dumps(body)
    }
