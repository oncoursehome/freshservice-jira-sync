# Set all credentials in AWS SSM Parameter Store (FREE tier)
# Run this after terraform apply

param(
    [Parameter(Mandatory=$true)]
    [string]$JiraEmail,
    
    [Parameter(Mandatory=$true)]
    [string]$JiraApiToken,
    
    [Parameter(Mandatory=$true)]
    [string]$FreshserviceApiKey,
    
    [string]$JiraBaseUrl = "https://oncoursehome.atlassian.net",
    
    [string]$Region = "us-east-1"
)

$ErrorActionPreference = "Stop"

Write-Host "============================================" -ForegroundColor Cyan
Write-Host "  Setting Credentials in SSM Parameter Store" -ForegroundColor Cyan
Write-Host "============================================" -ForegroundColor Cyan
Write-Host ""

# Jira Email
Write-Host "1. Setting Jira email..."
aws ssm put-parameter --name "/freshservice-jira-sync/jira-email" --value $JiraEmail --type "String" --overwrite --region $Region | Out-Null

if ($LASTEXITCODE -eq 0) {
    Write-Host "   OK - Jira email set" -ForegroundColor Green
} else {
    Write-Host "   FAILED - Could not set Jira email" -ForegroundColor Red
    exit 1
}

# Jira API Token
Write-Host "2. Setting Jira API token..."
aws ssm put-parameter --name "/freshservice-jira-sync/jira-token" --value $JiraApiToken --type "SecureString" --overwrite --region $Region | Out-Null

if ($LASTEXITCODE -eq 0) {
    Write-Host "   OK - Jira token set and encrypted" -ForegroundColor Green
} else {
    Write-Host "   FAILED - Could not set Jira token" -ForegroundColor Red
    exit 1
}

# Jira Base URL
Write-Host "3. Setting Jira base URL..."
aws ssm put-parameter --name "/freshservice-jira-sync/jira-base-url" --value $JiraBaseUrl --type "String" --overwrite --region $Region | Out-Null

if ($LASTEXITCODE -eq 0) {
    Write-Host "   OK - Jira base URL set" -ForegroundColor Green
} else {
    Write-Host "   FAILED - Could not set Jira base URL" -ForegroundColor Red
    exit 1
}

# Freshservice API Key
Write-Host "4. Setting Freshservice API key..."
aws ssm put-parameter --name "/freshservice-jira-sync/freshservice-api-key" --value $FreshserviceApiKey --type "SecureString" --overwrite --region $Region | Out-Null

if ($LASTEXITCODE -eq 0) {
    Write-Host "   OK - Freshservice API key set and encrypted" -ForegroundColor Green
} else {
    Write-Host "   FAILED - Could not set Freshservice API key" -ForegroundColor Red
    exit 1
}

Write-Host ""
Write-Host "============================================" -ForegroundColor Green
Write-Host "  All credentials set successfully!" -ForegroundColor Green
Write-Host "============================================" -ForegroundColor Green
Write-Host ""
Write-Host "Cost: FREE - SSM Parameter Store Standard tier" -ForegroundColor Yellow
