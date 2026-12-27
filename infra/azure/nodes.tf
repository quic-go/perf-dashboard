module "node" {
  source   = "./node"
  for_each = var.nodes

  name                 = "quic-perf-azure-${each.key}-${var.run}"
  location             = each.value.location
  address_space        = { server = "10.42.0.0/24", client = "10.42.1.0/24" }[each.key]
  machine_type         = each.value.machine_type
  architecture         = each.value.architecture
  image                = var.image
  azure_image_version  = var.azure_image_version
  azure_resource_group = var.azure_resource_group
  ssh_public_key       = var.ssh_public_key
}

# Connects the networks of the two nodes, so that the benchmark doesn't need to use the public IPs.
resource "azurerm_virtual_network_peering" "node" {
  for_each = length(var.nodes) == 2 ? { server = "client", client = "server" } : {}

  name                      = each.value
  resource_group_name       = var.azure_resource_group
  virtual_network_name      = module.node[each.key].network.name
  remote_virtual_network_id = module.node[each.value].network.id
}
