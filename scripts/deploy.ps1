# Deploy the Freshservice-Jira sync infrastructure
# Prerequisites: AWS CLI configured, Terraform installed

$ErrorActionPreference = "Stop"
$ProjectRoot = Split-Path -Parent $PSScriptRoot
$InfraDir = Join-Path $ProjectRoot "infra"

Write-Host "=== Freshservice-Jira Sync Deployment ===" -ForegroundColor Cyan
Write-Host ""

# Check prerequisites
Write-Host "Checking prerequisites..."

$awsVersion = aws --version 2>&1
if ($LASTEXITCODE -ne 0) {
    Write-Host "✗ AWS CLI not found. Please install it first." -ForegroundColor Red
    exit 1
}
Write-Host "✓ AWS CLI: $awsVersion" -ForegroundColor Green

$tfVersion = terraform version -json 2>&1 | ConvertFrom-Json
if ($LASTEXITCODE -ne 0) {
    Write-Host "✗ Terraform not found. Please install it first." -ForegroundColor Red
    exit 1
}
Write-Host "✓ Terraform: $($tfVersion.terraform_version)" -ForegroundColor Green

# Check AWS credentials
$callerIdentity = aws sts get-caller-identity 2>&1 | ConvertFrom-Json
if ($LASTEXITCODE -ne 0) {
    Write-Host "✗ AWS credentials not configured. Run 'aws configure' first." -ForegroundColor Red
    exit 1
}
Write-Host "✓ AWS Account: $($callerIdentity.Account)" -ForegroundColor Green
Write-Host ""

# Navigate to infra directory
Push-Location $InfraDir

try {
    # Create layer directory for dependencies
    $layerDir = Join-Path $InfraDir "layer\python"
    if (-not (Test-Path $layerDir)) {
        New-Item -ItemType Directory -Path $layerDir -Force | Out-Null
    }

    # Install Python dependencies for Lambda layer
    Write-Host "Installing Python dependencies..."
    pip install -r "$ProjectRoot\src\requirements.txt" -t $layerDir --upgrade --quiet
    Write-Host "✓ Dependencies installed" -ForegroundColor Green
    Write-Host ""

    # Terraform init
    Write-Host "Initializing Terraform..."
    terraform init
    if ($LASTEXITCODE -ne 0) {
        Write-Host "✗ Terraform init failed" -ForegroundColor Red
        exit 1
    }
    Write-Host "✓ Terraform initialized" -ForegroundColor Green
    Write-Host ""

    # Terraform plan
    Write-Host "Planning infrastructure changes..."
    terraform plan -out=tfplan
    if ($LASTEXITCODE -ne 0) {
        Write-Host "✗ Terraform plan failed" -ForegroundColor Red
        exit 1
    }
    Write-Host ""

    # Confirm apply
    $confirm = Read-Host "Apply these changes? (yes/no)"
    if ($confirm -ne "yes") {
        Write-Host "Deployment cancelled." -ForegroundColor Yellow
        exit 0
    }

    # Terraform apply
    Write-Host "Applying infrastructure..."
    terraform apply tfplan
    if ($LASTEXITCODE -ne 0) {
        Write-Host "✗ Terraform apply failed" -ForegroundColor Red
        exit 1
    }
    Write-Host ""
    Write-Host "✓ Infrastructure deployed successfully!" -ForegroundColor Green
    Write-Host ""

    # Get outputs
    Write-Host "=== Deployment Outputs ===" -ForegroundColor Cyan
    terraform output

    Write-Host ""
    Write-Host "=== Next Steps ===" -ForegroundColor Cyan
    Write-Host "1. Set Jira credentials (FREE - SSM Parameter Store):"
    Write-Host "   .\scripts\set-jira-secret.ps1 -Email 'your@email.com' -ApiToken 'your-api-token'"
    Write-Host ""
    Write-Host "2. Configure Freshservice Workflow Automator:"
    Write-Host "   See docs\freshservice-workflow-setup.md"
    Write-Host ""
    Write-Host "3. Use this webhook URL in Freshservice:"
    $webhookUrl = terraform output -raw webhook_url
    Write-Host "   $webhookUrl" -ForegroundColor Yellow
    Write-Host ""
    Write-Host "=== Cost Summary ===" -ForegroundColor Green
    Write-Host "Estimated monthly cost: ~`$1-3"
    Write-Host "  - Lambda Function URL: FREE"
    Write-Host "  - SSM Parameter Store: FREE"
    Write-Host "  - Lambda compute: ~`$1-2"
    Write-Host "  - CloudWatch Logs (7 days): ~`$0.50"

} finally {
    Pop-Location
    # Cleanup plan file
    if (Test-Path "$InfraDir\tfplan") {
        Remove-Item "$InfraDir\tfplan" -Force
    }
}
