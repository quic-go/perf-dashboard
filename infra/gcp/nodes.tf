module "node" {
  source   = "./node"
  for_each = var.nodes

  name           = "quic-perf-gcp-${each.key}-${var.run}"
  location       = each.value.location
  machine_type   = each.value.machine_type
  architecture   = each.value.architecture
  image          = var.image
  gcp_project_id = var.gcp_project_id
}
