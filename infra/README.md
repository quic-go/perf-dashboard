# Benchmark Infrastructure

This directory contains one Terraform root per cloud provider. Each creates the nodes located in that cloud. The code for a single node is in the `node` module.

- `infra/aws`: launches an EC2 node from the latest `quic-perf-runner-<architecture>` AMI in `aws_source_region`, copying it to `location` when needed.
- `infra/gcp`: launches a Compute Engine node from the `quic-perf-runner-<architecture>` image family.
- `infra/azure`: launches an Azure VM from the latest published version of `quic-perf-runner-<architecture>` in the `quicperfrunner` Compute Gallery, creating a temporary regional copy when needed. If both nodes are in Azure, they are connected over a private network.

Common variables:

- `run`: unique suffix for the names of the nodes and temporary resources.
- `nodes`: the nodes by role (`server`, `client`), each with
  - `location`: AWS region, GCP zone, or Azure region.
  - `machine_type`: VM type.
  - `architecture`: `amd64` or `arm64`. The create-nodes action detects this from the selected machine type.

Provider variables:

- `aws_source_region`: AWS source AMI region, defaults to `us-west-2`.
- `gcp_project_id`: GCP project ID.
- `azure_subscription_id`: Azure subscription ID.
- `azure_resource_group`: Azure resource group containing retained Packer images.
- `ssh_public_key`: Azure admin SSH public key; AWS and GCP use SSH keys baked into the image.

Outputs:

- `nodes`: the nodes by role, each with provider, region, zone, machine type, image ID, and public IP. If the two nodes are connected by a private network, also the private IP.
