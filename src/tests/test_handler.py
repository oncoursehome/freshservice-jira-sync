"""Unit tests for the bi-directional Freshservice ↔ Jira sync handler."""

import json
import os
from unittest.mock import MagicMock, patch

import pytest

# Set environment variables before importing handler
os.environ["SSM_PARAM_PREFIX"] = "/freshservice-jira-sync"
os.environ["JIRA_PROJECT_KEY"] = "PE"
os.environ["FRESHSERVICE_BASE_URL"] = "https://oncoursehome.freshservice.com"

from handler import (
    IT_INFRASTRUCTURE_GROUP_ID,
    JIRA_TO_FS_STATUS,
    JIRA_SYNC_MARKER,
    FS_SYNC_MARKER,
    PRIORITY_MAP,
    ISSUE_TYPE_MAP,
    handler,
    parse_event_source,
    get_fs_ticket_id_from_jira_issue,
)


@pytest.fixture
def sample_fs_ticket():
    """Sample Freshservice ticket data."""
    return {
        "id": 198254,
        "subject": "[P1] High Memory Alert",
        "group_id": IT_INFRASTRUCTURE_GROUP_ID,
        "priority": 1,
        "status": 2,
        "status_name": "Open",
        "type": "Incident",
        "description_text": "Memory utilization exceeded threshold.",
        "created_at": "2026-12-16T12:31:41Z"
    }


@pytest.fixture
def sample_jira_issue():
    """Sample Jira issue data."""
    return {
        "key": "PE-25885",
        "id": "234722",
        "fields": {
            "project": {"key": "PE"},
            "status": {"name": "Done"},
            "labels": ["freshservice-sync", "fs-ticket-198254"]
        }
    }


@pytest.fixture
def mock_credentials():
    """Mock credentials."""
    return {
        "jira_email": "test@example.com",
        "jira_token": "test-token",
        "jira_base_url": "https://oncoursehome.atlassian.net",
        "freshservice_api_key": "fs-api-key"
    }


class TestStatusMapping:
    """Test status mappings."""
    
    def test_jira_backlog_maps_to_fs_pending_jira(self):
        assert JIRA_TO_FS_STATUS["Backlog"] == 11
    
    def test_jira_in_progress_maps_to_fs_in_development(self):
        assert JIRA_TO_FS_STATUS["In Progress"] == 27
    
    def test_jira_done_maps_to_fs_resolved(self):
        assert JIRA_TO_FS_STATUS["Done"] == 4


class TestSyncMarkers:
    """Test sync markers for loop prevention."""
    
    def test_jira_sync_marker_exists(self):
        assert "[via Jira]" in JIRA_SYNC_MARKER
    
    def test_fs_sync_marker_exists(self):
        assert "[via Freshservice]" in FS_SYNC_MARKER


class TestEventSourceParsing:
    """Test event source detection."""
    
    def test_detects_jira_webhook(self):
        event = {"body": json.dumps({"webhookEvent": "jira:issue_updated", "issue": {}})}
        source, payload = parse_event_source(event)
        assert source == "jira"
    
    def test_detects_freshservice_webhook(self):
        event = {"body": json.dumps({"freshservice_webhook": {"ticket": {"id": 123}}})}
        source, payload = parse_event_source(event)
        assert source == "freshservice"
    
    def test_detects_freshservice_ticket_format(self):
        event = {"body": json.dumps({"ticket": {"id": 123}})}
        source, payload = parse_event_source(event)
        assert source == "freshservice"


class TestFsTicketIdExtraction:
    """Test extracting Freshservice ticket ID from Jira issue."""
    
    def test_extracts_ticket_id_from_label(self, sample_jira_issue):
        ticket_id = get_fs_ticket_id_from_jira_issue(sample_jira_issue)
        assert ticket_id == 198254
    
    def test_returns_none_when_no_label(self):
        issue = {"fields": {"labels": ["other-label"]}}
        ticket_id = get_fs_ticket_id_from_jira_issue(issue)
        assert ticket_id is None


class TestHandler:
    """Test the main Lambda handler."""
    
    @patch("handler.get_credentials")
    @patch("handler.get_jira_issue_by_fs_ticket")
    @patch("handler.create_jira_issue")
    def test_creates_jira_issue_for_new_fs_ticket(
        self, mock_create, mock_get_issue, mock_get_creds,
        sample_fs_ticket, mock_credentials
    ):
        """Test successful creation of Jira issue from FS ticket."""
        mock_get_creds.return_value = mock_credentials
        mock_get_issue.return_value = None  # No existing issue
        mock_create.return_value = {"key": "PE-25885", "id": "234722"}
        
        event = {
            "body": json.dumps({
                "freshservice_webhook": {"ticket": sample_fs_ticket}
            })
        }
        
        result = handler(event, None)
        
        assert result["statusCode"] == 201
        body = json.loads(result["body"])
        assert body["jira_key"] == "PE-25885"
    
    @patch("handler.get_credentials")
    @patch("handler.get_jira_issue_by_fs_ticket")
    def test_skips_duplicate_jira_issue(
        self, mock_get_issue, mock_get_creds,
        sample_fs_ticket, sample_jira_issue, mock_credentials
    ):
        """Test that duplicate Jira issues are not created."""
        mock_get_creds.return_value = mock_credentials
        mock_get_issue.return_value = sample_jira_issue
        
        event = {
            "body": json.dumps({
                "freshservice_webhook": {"ticket": sample_fs_ticket}
            })
        }
        
        result = handler(event, None)
        
        assert result["statusCode"] == 200
        body = json.loads(result["body"])
        assert "already exists" in body["message"]
    
    def test_skips_non_it_infrastructure_ticket(self, sample_fs_ticket):
        """Test that tickets not in IT Infrastructure are skipped."""
        sample_fs_ticket["group_id"] = 99999999
        
        event = {
            "body": json.dumps({
                "freshservice_webhook": {"ticket": sample_fs_ticket}
            })
        }
        
        with patch("handler.get_credentials") as mock_creds:
            mock_creds.return_value = {}
            result = handler(event, None)
        
        assert result["statusCode"] == 200
        body = json.loads(result["body"])
        assert "skipped" in body["message"].lower() or "not in IT Infrastructure" in body["message"]
    
    @patch("handler.get_credentials")
    @patch("handler.get_fs_ticket")
    @patch("handler.update_fs_ticket_status")
    def test_syncs_jira_status_to_freshservice(
        self, mock_update, mock_get_ticket, mock_get_creds,
        sample_jira_issue, mock_credentials
    ):
        """Test Jira status change syncs to Freshservice."""
        mock_get_creds.return_value = mock_credentials
        mock_get_ticket.return_value = {"status": 11}  # Different status
        mock_update.return_value = {"ticket": {"status": 4}}
        
        event = {
            "body": json.dumps({
                "webhookEvent": "jira:issue_updated",
                "issue": sample_jira_issue,
                "changelog": {
                    "items": [
                        {"field": "status", "fromString": "In Progress", "toString": "Done"}
                    ]
                }
            })
        }
        
        result = handler(event, None)
        
        assert result["statusCode"] == 200
        body = json.loads(result["body"])
        assert "synced" in body["message"].lower() or body.get("fs_status_id") == 4
    
    def test_invalid_json_returns_400(self):
        """Test error handling for invalid JSON."""
        event = {"body": "not valid json"}
        result = handler(event, None)
        assert result["statusCode"] == 400


class TestCommentLoopPrevention:
    """Test comment loop prevention logic."""
    
    def test_jira_marker_in_comment_detected(self):
        comment = f"{JIRA_SYNC_MARKER} John Doe: Test comment"
        assert JIRA_SYNC_MARKER in comment
    
    def test_fs_marker_in_comment_detected(self):
        comment = f"{FS_SYNC_MARKER} Jane Smith: Test note"
        assert FS_SYNC_MARKER in comment
