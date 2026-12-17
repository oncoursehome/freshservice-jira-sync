terraform {
  required_version = ">= 1.0"
  
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 5.0"
    }
    archive = {
      source  = "hashicorp/archive"
      version = "~> 2.0"
    }
    null = {
      source  = "hashicorp/null"
      version = "~> 3.0"
    }
  }
  
  # Using local state - change to S3 backend for production
  # backend "s3" {
  #   bucket         = "ohs-terraform-state"
  #   key            = "freshservice-jira-sync/terraform.tfstate"
  #   region         = "us-east-1"
  #   dynamodb_table = "terraform-state-lock"
  #   encrypt        = true
  # }
}

provider "aws" {
  region = var.aws_region
  
  default_tags {
    tags = {
      Project     = "freshservice-jira-sync"
      Environment = var.environment
      ManagedBy   = "terraform"
    }
  }
}

# Data sources
data "aws_caller_identity" "current" {}
data "aws_region" "current" {}

# ============================================================================
# COST-OPTIMIZED ARCHITECTURE
# - Lambda Function URL instead of API Gateway (FREE vs ~$3.50/million requests)
# - SSM Parameter Store instead of Secrets Manager (FREE vs ~$0.40/secret/month)
# - 7-day log retention instead of 30 days
# Estimated monthly cost: ~$1-3 (down from ~$4-12)
# ============================================================================

# SSM Parameter Store for Jira credentials (FREE - Standard tier)
resource "aws_ssm_parameter" "jira_email" {
  name        = "/freshservice-jira-sync/jira-email"
  description = "Jira account email for Freshservice sync"
  type        = "String"
  value       = "PLACEHOLDER_SET_VIA_CLI"
  
  lifecycle {
    ignore_changes = [value]
  }
  
  tags = {
    Name = "freshservice-jira-sync-jira-email"
  }
}

resource "aws_ssm_parameter" "jira_token" {
  name        = "/freshservice-jira-sync/jira-token"
  description = "Jira API token for Freshservice sync"
  type        = "SecureString"
  value       = "PLACEHOLDER_SET_VIA_CLI"
  
  lifecycle {
    ignore_changes = [value]
  }
  
  tags = {
    Name = "freshservice-jira-sync-jira-token"
  }
}

resource "aws_ssm_parameter" "jira_base_url" {
  name        = "/freshservice-jira-sync/jira-base-url"
  description = "Jira base URL for Freshservice sync"
  type        = "String"
  value       = "https://oncoursehome.atlassian.net"
  
  tags = {
    Name = "freshservice-jira-sync-jira-base-url"
  }
}

resource "aws_ssm_parameter" "freshservice_api_key" {
  name        = "/freshservice-jira-sync/freshservice-api-key"
  description = "Freshservice API key for bi-directional sync"
  type        = "SecureString"
  value       = "PLACEHOLDER_SET_VIA_CLI"
  
  lifecycle {
    ignore_changes = [value]
  }
  
  tags = {
    Name = "freshservice-jira-sync-freshservice-api-key"
  }
}

# Webhook Secrets for Signature Validation
resource "aws_ssm_parameter" "jira_webhook_secret" {
  name        = "/freshservice-jira-sync/jira-webhook-secret"
  description = "HMAC secret for validating Jira webhook signatures"
  type        = "SecureString"
  value       = "PLACEHOLDER_SET_VIA_CLI"
  
  lifecycle {
    ignore_changes = [value]
  }
  
  tags = {
    Name = "freshservice-jira-sync-jira-webhook-secret"
  }
}

resource "aws_ssm_parameter" "freshservice_webhook_secret" {
  name        = "/freshservice-jira-sync/freshservice-webhook-secret"
  description = "Secret token for validating Freshservice webhook requests"
  type        = "SecureString"
  value       = "PLACEHOLDER_SET_VIA_CLI"
  
  lifecycle {
    ignore_changes = [value]
  }
  
  tags = {
    Name = "freshservice-jira-sync-freshservice-webhook-secret"
  }
}

# IAM Role for Lambda
resource "aws_iam_role" "lambda_role" {
  name = "freshservice-jira-sync-lambda-role"
  
  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Action = "sts:AssumeRole"
        Effect = "Allow"
        Principal = {
          Service = "lambda.amazonaws.com"
        }
      }
    ]
  })
}

# IAM Policy for Lambda (SSM instead of Secrets Manager)
resource "aws_iam_role_policy" "lambda_policy" {
  name = "freshservice-jira-sync-lambda-policy"
  role = aws_iam_role.lambda_role.id
  
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Effect = "Allow"
        Action = [
          "logs:CreateLogGroup",
          "logs:CreateLogStream",
          "logs:PutLogEvents"
        ]
        Resource = "arn:aws:logs:${data.aws_region.current.name}:${data.aws_caller_identity.current.account_id}:log-group:/aws/lambda/freshservice-jira-sync:*"
      },
      {
        Effect = "Allow"
        Action = [
          "ssm:GetParameter",
          "ssm:GetParameters"
        ]
        Resource = "arn:aws:ssm:${data.aws_region.current.name}:${data.aws_caller_identity.current.account_id}:parameter/freshservice-jira-sync/*"
      },
      {
        Effect = "Allow"
        Action = [
          "kms:Decrypt"
        ]
        Resource = "*"
        Condition = {
          StringEquals = {
            "kms:ViaService" = "ssm.${data.aws_region.current.name}.amazonaws.com"
          }
        }
      }
    ]
  })
}

# Lambda Layer for dependencies
resource "null_resource" "pip_install" {
  triggers = {
    requirements = filemd5("${path.module}/../src/requirements.txt")
  }
  
  provisioner "local-exec" {
    command = <<-EOT
      pip install -r ${path.module}/../src/requirements.txt -t ${path.module}/layer/python --upgrade
    EOT
  }
}

data "archive_file" "lambda_layer" {
  type        = "zip"
  source_dir  = "${path.module}/layer"
  output_path = "${path.module}/layer.zip"
  
  depends_on = [null_resource.pip_install]
}

resource "aws_lambda_layer_version" "dependencies" {
  filename            = data.archive_file.lambda_layer.output_path
  layer_name          = "freshservice-jira-sync-deps"
  compatible_runtimes = ["python3.11"]
  source_code_hash    = data.archive_file.lambda_layer.output_base64sha256
  
  description = "Dependencies for Freshservice Jira Sync Lambda"
}

# Lambda Function
data "archive_file" "lambda_code" {
  type        = "zip"
  source_file = "${path.module}/../src/handler.py"
  output_path = "${path.module}/lambda.zip"
}

resource "aws_lambda_function" "sync_function" {
  filename         = data.archive_file.lambda_code.output_path
  function_name    = "freshservice-jira-sync"
  role             = aws_iam_role.lambda_role.arn
  handler          = "handler.handler"
  runtime          = "python3.11"
  timeout          = 30
  memory_size      = 128  # Reduced from 256MB - sufficient for this workload
  source_code_hash = data.archive_file.lambda_code.output_base64sha256
  
  layers = [aws_lambda_layer_version.dependencies.arn]
  
  environment {
    variables = {
      SSM_PARAM_PREFIX             = "/freshservice-jira-sync"
      JIRA_PROJECT_KEY             = var.jira_project_key
      FRESHSERVICE_BASE_URL        = var.freshservice_base_url
      ENABLE_SIGNATURE_VALIDATION  = var.enable_signature_validation ? "true" : "false"
    }
  }
  
  tags = {
    Name = "freshservice-jira-sync"
  }
}

# Lambda Function URL (FREE - replaces API Gateway)
resource "aws_lambda_function_url" "webhook" {
  function_name      = aws_lambda_function.sync_function.function_name
  authorization_type = "NONE"  # Freshservice webhook - validated in code
  
  cors {
    allow_origins = ["*"]
    allow_methods = ["POST"]
    allow_headers = ["content-type"]
    max_age       = 86400
  }
}

# CloudWatch Log Group (7 days retention to save costs)
resource "aws_cloudwatch_log_group" "lambda_logs" {
  name              = "/aws/lambda/${aws_lambda_function.sync_function.function_name}"
  retention_in_days = 7  # Reduced from 30 days
}

# CloudWatch Alarm for Lambda Errors (optional - no additional cost)
resource "aws_cloudwatch_metric_alarm" "lambda_errors" {
  count               = var.alarm_sns_topic_arn != "" ? 1 : 0
  alarm_name          = "freshservice-jira-sync-errors"
  comparison_operator = "GreaterThanThreshold"
  evaluation_periods  = 1
  metric_name         = "Errors"
  namespace           = "AWS/Lambda"
  period              = 300
  statistic           = "Sum"
  threshold           = 5
  alarm_description   = "Alert when Freshservice Jira sync Lambda has errors"
  
  dimensions = {
    FunctionName = aws_lambda_function.sync_function.function_name
  }
  
  alarm_actions = [var.alarm_sns_topic_arn]
}
