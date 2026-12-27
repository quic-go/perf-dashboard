provider "azapi" {
  subscription_id  = var.azure_subscription_id
  default_location = var.location
  default_tags = {
    ManagedBy = "perf-dashboard"
    RunId     = var.name
  }
}
