terraform {
  required_version = ">= 1.15.0"

  required_providers {
    azapi = {
      source  = "Azure/azapi"
      version = "~> 2.14.0"
    }
  }
}
