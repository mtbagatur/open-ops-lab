variable "region" {
  description = "AWS region."
  type        = string
  default     = "eu-north-1"
}

variable "name" {
  description = "Name prefix for all resources."
  type        = string
  default     = "open-ops-lab"
}

variable "instance_type" {
  description = "Graviton (arm64). The AWS Free plan only allows a few types; t4g.small (2 GiB) plus swap runs k3s and a trimmed monitoring stack."
  type        = string
  default     = "t4g.small"
}

variable "root_volume_gb" {
  type    = number
  default = 30
}

variable "ssh_public_key_path" {
  type    = string
  default = "~/.ssh/id_ed25519.pub"
}

variable "ssh_allowed_cidrs" {
  description = "Who may reach port 22. Set to your own /32; never 0.0.0.0/0."
  type        = list(string)
}

variable "grafana_domain" {
  description = "Public hostname for read-only Grafana (DNS A record points at the Elastic IP). Empty = nothing public yet."
  type        = string
  default     = ""
}
