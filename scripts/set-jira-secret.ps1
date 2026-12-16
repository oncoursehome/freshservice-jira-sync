# Set Jira credentials in AWS SSM Parameter Store (FREE tier)
# Run this after terraform apply

param(
    [Parameter(Mandatory=$true)]
    [string]$Email,
    
    [Parameter(Mandatory=$true)]
    [string]$ApiToken,
    
    [string]$BaseUrl = "https://oncoursehome.atlassian.net",
    
    [string]$Region = "us-east-1"
)

$ErrorActionPreference = "Stop"

Write-Host "Setting Jira credentials in SSM Parameter Store..." -ForegroundColor Cyan
Write-Host ""

# Set email (plain text)
Write-Host "Setting jira-email..."
aws ssm put-parameter `
    --name "/freshservice-jira-sync/jira-email" `
    --value $Email `
    --type "String" `
    --overwrite `
    --region $Region | Out-Null

if ($LASTEXITCODE -eq 0) {
    Write-Host "  ✓ Email set" -ForegroundColor Green
} else {
    Write-Host "  ✗ Failed to set email" -ForegroundColor Red
    exit 1
}

# Set API token (encrypted)
Write-Host "Setting jira-token (encrypted)..."
aws ssm put-parameter `
    --name "/freshservice-jira-sync/jira-token" `
    --value $ApiToken `
    --type "SecureString" `
    --overwrite `
    --region $Region | Out-Null

if ($LASTEXITCODE -eq 0) {
    Write-Host "  ✓ Token set (encrypted)" -ForegroundColor Green
} else {
    Write-Host "  ✗ Failed to set token" -ForegroundColor Red
    exit 1
}

# Set base URL
Write-Host "Setting jira-base-url..."
aws ssm put-parameter `
    --name "/freshservice-jira-sync/jira-base-url" `
    --value $BaseUrl `
    --type "String" `
    --overwrite `
    --region $Region | Out-Null

if ($LASTEXITCODE -eq 0) {
    Write-Host "  ✓ Base URL set" -ForegroundColor Green
} else {
    Write-Host "  ✗ Failed to set base URL" -ForegroundColor Red
    exit 1
}

Write-Host ""
Write-Host "✓ All Jira credentials set successfully!" -ForegroundColor Green
Write-Host ""
Write-Host "Cost: FREE (SSM Parameter Store Standard tier)" -ForegroundColor Yellow
Write-Host ""
Write-Host "To generate a Jira API token:"
Write-Host "1. Go to https://id.atlassian.com/manage-profile/security/api-tokens"
Write-Host "2. Click 'Create API token'"
Write-Host "3. Use your Atlassian account email and the generated token"
