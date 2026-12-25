variable "name" {
  type = string
}

variable "location" {
  type = string
}

variable "machine_type" {
  type    = string
  default = "e2-medium"
}

variable "image" {
  type    = string
  default = "quic-perf-runner"
}

variable "architecture" {
  type    = string
  default = "amd64"
}

variable "gcp_project_id" {
  type = string
}
