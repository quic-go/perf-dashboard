module "node" {
  source   = "./node"
  for_each = var.nodes

  name                 = "quic-perf-azure-${each.key}-${var.run}"
  location             = each.value.location
  machine_type         = each.value.machine_type
  architecture         = each.value.architecture
  image                = var.image
  azure_image_version  = var.azure_image_version
  azure_resource_group = var.azure_resource_group
  ssh_public_key       = var.ssh_public_key
}
