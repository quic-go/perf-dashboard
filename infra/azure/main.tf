data "azapi_resource_list" "image_versions" {
  type      = "Microsoft.Compute/galleries/images/versions@2023-07-03"
  parent_id = "${local.resource_group_id}/providers/Microsoft.Compute/galleries/quicperfrunner/images/${var.image}-${var.architecture}"
  response_export_values = {
    selected = (var.azure_image_version == "latest"
      ? "max_by(value[?properties.publishingProfile.excludeFromLatest == `false`], &properties.publishingProfile.publishedDate)"
      : "value[?name == '${var.azure_image_version}'] | [0]"
    )
  }
}

locals {
  resource_group_id  = "/subscriptions/${var.azure_subscription_id}/resourceGroups/${var.azure_resource_group}"
  source_image       = data.azapi_resource_list.image_versions.output.selected
  needs_image_copy   = var.location != local.source_image.location
  vm_source_image_id = local.needs_image_copy ? azapi_resource.image_version[0].id : local.source_image.id
}

resource "azapi_resource" "gallery" {
  count     = local.needs_image_copy ? 1 : 0
  type      = "Microsoft.Compute/galleries@2023-07-03"
  parent_id = local.resource_group_id
  name      = "quicperfrunner${substr(md5(var.name), 0, 12)}"
  location  = local.source_image.location

  # Azure can take a few seconds to notice that the nested resource is gone
  retry = { error_message_regex = ["CannotDeleteResource"] }
}

resource "azapi_resource" "image" {
  count     = local.needs_image_copy ? 1 : 0
  type      = "Microsoft.Compute/galleries/images@2023-07-03"
  parent_id = azapi_resource.gallery[0].id
  name      = "quic-perf-runner"
  location  = local.source_image.location

  body = {
    properties = {
      osType           = "Linux"
      osState          = "Generalized"
      hyperVGeneration = "V2"
      architecture     = var.architecture == "arm64" ? "Arm64" : "x64"
      # Like the definition in packer.yml, so that NVMe-only sizes such as Dsv6 can boot the copy.
      features   = [{ name = "DiskControllerTypes", value = "SCSI, NVMe" }]
      identifier = { publisher = "quic-go", offer = "perf-dashboard", sku = "runner" }
    }
  }

  retry = { error_message_regex = ["CannotDeleteResource"] }
}

resource "azapi_resource" "image_version" {
  count     = local.needs_image_copy ? 1 : 0
  type      = "Microsoft.Compute/galleries/images/versions@2023-07-03"
  parent_id = azapi_resource.image[0].id
  name      = "1.0.0"
  location  = local.source_image.location

  body = {
    properties = {
      storageProfile = { source = { id = local.source_image.id } }
      publishingProfile = {
        replicaCount       = 1
        storageAccountType = "Standard_LRS"
        targetRegions      = [for region in [local.source_image.location, var.location] : { name = region }]
      }
      safetyProfile = { allowDeletionOfReplicatedLocations = true }
    }
  }

  timeouts {
    # leave time for VM creation and state upload before the GitHub Actions job's limit
    create = "20m"
    delete = "2h"
  }
}

resource "azapi_resource" "network" {
  type      = "Microsoft.Network/virtualNetworks@2025-07-01"
  parent_id = local.resource_group_id
  name      = "${var.name}-vnet"

  body = {
    properties = {
      addressSpace = { addressPrefixes = ["10.42.0.0/16"] }
      subnets      = [{ name = "default", properties = { addressPrefix = "10.42.0.0/24" } }]
    }
  }
}

resource "azapi_resource" "public_ip" {
  type      = "Microsoft.Network/publicIPAddresses@2025-07-01"
  parent_id = local.resource_group_id
  name      = "${var.name}-ip"

  body = {
    sku        = { name = "Standard" }
    properties = { publicIPAllocationMethod = "Static" }
  }

  response_export_values = { address = "properties.ipAddress" }
}

resource "azapi_resource" "network_interface" {
  type      = "Microsoft.Network/networkInterfaces@2025-07-01"
  parent_id = local.resource_group_id
  name      = "${var.name}-nic"

  body = {
    properties = {
      enableAcceleratedNetworking = true
      networkSecurityGroup        = { id = azapi_resource.security_group.id }
      ipConfigurations = [{
        name = "primary"
        properties = {
          subnet          = { id = "${azapi_resource.network.id}/subnets/default" }
          publicIPAddress = { id = azapi_resource.public_ip.id }
        }
      }]
    }
  }
}

resource "azapi_resource" "security_group" {
  type      = "Microsoft.Network/networkSecurityGroups@2025-07-01"
  parent_id = local.resource_group_id
  name      = "${var.name}-nsg"

  body = {
    properties = {
      securityRules = [{
        name = "allow-inbound"
        properties = {
          priority                 = 100
          direction                = "Inbound"
          access                   = "Allow"
          protocol                 = "*"
          sourcePortRange          = "*"
          destinationPortRange     = "*"
          sourceAddressPrefix      = "*"
          destinationAddressPrefix = "*"
        }
      }]
    }
  }
}

resource "azapi_resource" "node" {
  type      = "Microsoft.Compute/virtualMachines@2024-03-01"
  parent_id = local.resource_group_id
  name      = var.name

  body = {
    properties = {
      hardwareProfile = { vmSize = var.machine_type }
      networkProfile  = { networkInterfaces = [{ id = azapi_resource.network_interface.id }] }
      osProfile = {
        computerName  = var.name
        adminUsername = "perf"
        linuxConfiguration = {
          disablePasswordAuthentication = true
          ssh                           = { publicKeys = [{ path = "/home/perf/.ssh/authorized_keys", keyData = var.ssh_public_key }] }
        }
      }
      storageProfile = {
        imageReference = { id = local.vm_source_image_id }
        osDisk = {
          name         = "${var.name}-osdisk"
          caching      = "ReadWrite"
          createOption = "FromImage"
          deleteOption = "Delete"
          managedDisk  = { storageAccountType = "Standard_LRS" }
        }
      }
    }
  }

  delete_query_parameters = { forceDeletion = ["true"] }

  timeouts {
    create = "10m"
  }
}
