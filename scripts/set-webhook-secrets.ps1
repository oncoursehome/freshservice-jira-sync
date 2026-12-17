# Set Webhook Secrets for Signature Validation
# 
# This script generates and stores secrets used to validate webhook requests
# from Jira and Freshservice, preventing unauthorized API calls.
#
# USAGE:
#   .\scripts\set-webhook-secrets.ps1
#
# After running this script:
# 1. Copy the Jira secret and add it to your Jira webhook configuration
# 2. Copy the Freshservice secret and add it to your Freshservice webhook 
#    as a custom header: X-Freshservice-Secret

param(
    [string]$JiraSecret,
    [string]$FreshserviceSecret,
    [switch]$GenerateNew
)

# Generate random secrets if not provided
function New-RandomSecret {
    param([int]$Length = 32)
    $chars = 'ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789'
    -join ((1..$Length) | ForEach-Object { $chars[(Get-Random -Maximum $chars.Length)] })
}

Write-Host "================================================" -ForegroundColor Cyan
Write-Host "  Webhook Secret Configuration" -ForegroundColor Cyan
Write-Host "================================================" -ForegroundColor Cyan
Write-Host ""

# Generate or use provided secrets
if ([string]::IsNullOrEmpty($JiraSecret) -or $GenerateNew) {
    $JiraSecret = New-RandomSecret
    Write-Host "Generated new Jira webhook secret" -ForegroundColor Yellow
}

if ([string]::IsNullOrEmpty($FreshserviceSecret) -or $GenerateNew) {
    $FreshserviceSecret = New-RandomSecret
    Write-Host "Generated new Freshservice webhook secret" -ForegroundColor Yellow
}

Write-Host ""
Write-Host "Storing secrets in AWS SSM Parameter Store..." -ForegroundColor Green

# Store Jira webhook secret
try {
    aws ssm put-parameter `
        --name "/freshservice-jira-sync/jira-webhook-secret" `
        --value $JiraSecret `
        --type SecureString `
        --overwrite | Out-Null
    Write-Host "  [OK] Jira webhook secret stored" -ForegroundColor Green
} catch {
    Write-Host "  [ERROR] Failed to store Jira webhook secret: $_" -ForegroundColor Red
    exit 1
}

# Store Freshservice webhook secret
try {
    aws ssm put-parameter `
        --name "/freshservice-jira-sync/freshservice-webhook-secret" `
        --value $FreshserviceSecret `
        --type SecureString `
        --overwrite | Out-Null
    Write-Host "  [OK] Freshservice webhook secret stored" -ForegroundColor Green
} catch {
    Write-Host "  [ERROR] Failed to store Freshservice webhook secret: $_" -ForegroundColor Red
    exit 1
}

Write-Host ""
Write-Host "================================================" -ForegroundColor Cyan
Write-Host "  CONFIGURATION INSTRUCTIONS" -ForegroundColor Cyan
Write-Host "================================================" -ForegroundColor Cyan
Write-Host ""

Write-Host "1. JIRA WEBHOOK CONFIGURATION" -ForegroundColor Yellow
Write-Host "   Go to: Jira Settings > System > Webhooks" -ForegroundColor White
Write-Host "   Edit the 'Freshservice Sync' webhook" -ForegroundColor White
Write-Host "   Add this secret to the 'Secret' field:" -ForegroundColor White
Write-Host ""
Write-Host "   $JiraSecret" -ForegroundColor Cyan
Write-Host ""

Write-Host "2. FRESHSERVICE WEBHOOK CONFIGURATION" -ForegroundColor Yellow
Write-Host "   Go to: Admin > Workflow Automator" -ForegroundColor White
Write-Host "   Edit the webhook action" -ForegroundColor White
Write-Host "   Add a custom header:" -ForegroundColor White
Write-Host ""
Write-Host "   Header Name:  X-Freshservice-Secret" -ForegroundColor White
Write-Host "   Header Value: $FreshserviceSecret" -ForegroundColor Cyan
Write-Host ""

Write-Host "   OR add auth_token to the JSON payload:" -ForegroundColor White
Write-Host '   {"source": "freshservice", "auth_token": "' -NoNewline -ForegroundColor White
Write-Host $FreshserviceSecret -NoNewline -ForegroundColor Cyan
Write-Host '", ...}' -ForegroundColor White
Write-Host ""

Write-Host "3. DEPLOY UPDATED LAMBDA" -ForegroundColor Yellow
Write-Host "   cd infra" -ForegroundColor White
Write-Host "   terraform apply" -ForegroundColor White
Write-Host ""
Write-Host "   Or deploy code only:" -ForegroundColor White
Write-Host "   cd ..\src" -ForegroundColor White
Write-Host "   Compress-Archive -Path handler.py -DestinationPath handler.zip -Force" -ForegroundColor White
Write-Host "   aws lambda update-function-code --function-name freshservice-jira-sync --zip-file fileb://handler.zip" -ForegroundColor White
Write-Host ""

Write-Host "================================================" -ForegroundColor Cyan
Write-Host "  TESTING" -ForegroundColor Cyan
Write-Host "================================================" -ForegroundColor Cyan
Write-Host ""
Write-Host "To test without signature validation (not recommended for production):" -ForegroundColor Yellow
Write-Host "Set environment variable: ENABLE_SIGNATURE_VALIDATION=false" -ForegroundColor White
Write-Host ""
Write-Host "To verify secrets are stored:" -ForegroundColor Yellow
Write-Host "aws ssm get-parameter --name '/freshservice-jira-sync/jira-webhook-secret' --with-decryption" -ForegroundColor White
Write-Host "aws ssm get-parameter --name '/freshservice-jira-sync/freshservice-webhook-secret' --with-decryption" -ForegroundColor White
Write-Host ""
