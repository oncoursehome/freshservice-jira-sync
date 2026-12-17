variable "aws_region" {
  description = "AWS region for resources"
  type        = string
  default     = "us-east-1"
}

variable "environment" {
  description = "Environment name (dev, staging, prod)"
  type        = string
  default     = "prod"
}

variable "jira_project_key" {
  description = "Jira project key to create issues in"
  type        = string
  default     = "PE"
}

variable "freshservice_base_url" {
  description = "Freshservice instance base URL"
  type        = string
  default     = "https://oncoursehome.freshservice.com"
}

variable "alarm_sns_topic_arn" {
  description = "SNS topic ARN for CloudWatch alarms (optional)"
  type        = string
  default     = ""
}

variable "enable_signature_validation" {
  description = "Enable webhook signature validation for security"
  type        = bool
  default     = true
}
