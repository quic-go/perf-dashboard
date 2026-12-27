module "node" {
  source   = "./node"
  for_each = var.nodes

  name              = "quic-perf-aws-${each.key}-${var.run}"
  location          = each.value.location
  machine_type      = each.value.machine_type
  architecture      = each.value.architecture
  image             = var.image
  aws_source_region = var.aws_source_region
}
