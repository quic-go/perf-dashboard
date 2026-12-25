# quic-go Performance Dashboard

Infrastructure for running and publishing quic-go performance benchmarks.

The setup keeps runs repeatable by building AWS, GCP, and Azure runner images up front with [quic-go/perf](https://github.com/quic-go/perf) and [MsQuic](https://github.com/microsoft/msquic) installed. Each benchmark then creates short-lived server and client nodes from those images, runs every quic-go and MsQuic client/server pairing, and destroys the nodes afterward.

## Workflows

- [`.github/workflows/packer.yml`](.github/workflows/packer.yml) builds amd64 and arm64 runner images in parallel on AWS, GCP and Azure.
- [`.github/workflows/benchmark.yml`](.github/workflows/benchmark.yml) creates temporary server and client nodes and runs the implementation matrix.
- [`.github/workflows/nightly.yml`](.github/workflows/nightly.yml) runs the dashboard's benchmarks after the nightly image build, if quic-go has new commits.
- [`.github/workflows/experiment.yml`](.github/workflows/experiment.yml) compares quic-go patches with master, without publishing the results.
- [`.github/workflows/cleanup.yml`](.github/workflows/cleanup.yml) retains the newest image for each architecture and deletes older images and abandoned benchmark resources.

## Testing image builds from a Pull Request

To test image builds from a pull request, open the PR normally, then go to GitHub Actions, select the `Build images` workflow, click `Run workflow`, and choose the PR branch. The AWS, GCP, and Azure build jobs then wait for approval from the `cloud-test` GitHub Environment before getting cloud credentials.

When testing changes to the workflow itself before they are merged to `master`, trigger the workflow from the CLI instead:

```bash
gh workflow run packer.yml --ref <branch-name>
```

## Comparing quic-go changes

Save each change as `<name>.patch`, build an image with them, and pass the version Packer prints to the experiment:

```bash
packer build -only=azure-arm.ubuntu \
  -var architecture=arm64 \
  -var build_commit="$(git rev-parse HEAD)" \
  -var azure_resource_group="$(gh variable get AZURE_RESOURCE_GROUP)" \
  -var ssh_public_key_primary="$(gh variable get SSH_PUBLIC_KEY_PRIMARY)" \
  -var quic_go_patches=<directory> .
gh workflow run experiment.yml -f azure_image_version=<version> -f variants="<name> <name>"
```
