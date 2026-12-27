output "nodes" {
  value = {
    for role, node in module.node : role => merge(node.node, {
      # only reachable from the other node if their networks are connected
      private_ip = length(var.nodes) == 2 ? node.private_ip : null
    })
  }
}
