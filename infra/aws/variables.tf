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

variable "aws_source_region" {
  type    = string
  default = "us-west-2"
}
