variable "name" {
  type = string
}

variable "location" {
  type = string
}

variable "node_locations" {
  type = map(string)
}

variable "machine_type" {
  type    = string
  default = "Standard_D2s_v5"
}

variable "image" {
  type    = string
  default = "quic-perf-runner"
}

variable "architecture" {
  type    = string
  default = "amd64"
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
