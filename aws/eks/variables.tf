variable "region" {
  description = "AWS region."
  type        = string
  default     = "eu-central-1"
}

variable "name" {
  description = "Name prefix for all resources."
  type        = string
  default     = "open-ops-lab"
}

variable "vpc_cidr" {
  type    = string
  default = "10.20.0.0/16"
}

variable "kubernetes_version" {
  type    = string
  default = "1.31"
}

variable "node_instance_types" {
  description = "Small instances keep the hourly cost low; set to a GPU type only for P4 experiments."
  type        = list(string)
  default     = ["t3.medium"]
}

variable "node_desired_size" {
  type    = number
  default = 2
}

variable "monthly_budget_usd" {
  description = "Monthly cost cap; alerts are sent at 50%, 80% and 100% of actual spend."
  type        = number
  default     = 30
}

variable "budget_alert_emails" {
  description = "Recipients of budget notifications."
  type        = list(string)
}
