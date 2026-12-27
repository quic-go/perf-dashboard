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

variable "azure_subscription_id" {
  type = string
}

variable "azure_resource_group" {
  type = string
}

variable "ssh_public_key" {
  type = string
}

variable "azure_image_version" {
  type    = string
  default = "latest"
}
