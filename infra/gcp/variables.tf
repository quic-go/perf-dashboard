variable "run" {
  type = string
}

variable "nodes" {
  type = map(object({
    location     = string
    machine_type = string
    architecture = string
  }))
}

variable "image" {
  type    = string
  default = "quic-perf-runner"
}

variable "gcp_project_id" {
  type = string
}
