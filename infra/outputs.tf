output "webhook_url" {
  description = "URL to configure in Freshservice Workflow Automator"
  value       = aws_lambda_function_url.webhook.function_url
}

output "lambda_function_name" {
  description = "Name of the Lambda function"
  value       = aws_lambda_function.sync_function.function_name
}

output "lambda_function_arn" {
  description = "ARN of the Lambda function"
  value       = aws_lambda_function.sync_function.arn
}

output "ssm_parameters" {
  description = "SSM Parameter paths for credentials"
  value = {
    jira_email           = aws_ssm_parameter.jira_email.name
    jira_token           = aws_ssm_parameter.jira_token.name
    jira_base_url        = aws_ssm_parameter.jira_base_url.name
    freshservice_api_key = aws_ssm_parameter.freshservice_api_key.name
  }
}

output "cloudwatch_log_group" {
  description = "CloudWatch Log Group for Lambda"
  value       = aws_cloudwatch_log_group.lambda_logs.name
}

output "estimated_monthly_cost" {
  description = "Estimated monthly cost breakdown"
  value       = "~$1-3/month (Lambda Function URL: FREE, SSM Parameters: FREE, Lambda compute: ~$1-2, CloudWatch Logs 7-day retention: ~$0.50)"
}
