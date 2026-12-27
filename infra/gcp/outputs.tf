output "nodes" {
  value = { for role, node in module.node : role => node.node }
}
