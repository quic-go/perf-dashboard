output "node" {
  value = {
    provider     = "azure"
    region       = var.location
    zone         = ""
    machine_type = var.machine_type
    image_id     = local.vm_source_image_id
    public_ip    = azapi_resource.public_ip.output.address
  }
}
