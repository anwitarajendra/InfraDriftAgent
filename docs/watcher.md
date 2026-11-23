# Watcher Design Note (Task 1.6)

The Watcher is the upstream discovery component of **InfraDriftAgent**. Its primary responsibility is continuously polling external ecosystem registries, repository feeds, and upstream release sources to identify newly published releases, deprecations, and breaking changes. When upstream changes occur, the Watcher transforms them into standard `ChangeEvent` payloads for downstream reconciliation and remediation pipelines.

---

## Upstream Data Sources

### 1. GitHub Releases
* **Data Source / API**: GitHub REST API (`GET https://api.github.com/repos/{owner}/{repo}/releases` or `.../releases/latest`) and release atom feeds (`https://github.com/{owner}/{repo}/releases.atom`).
* **Inputs Required**: Repository identifier in `{owner}/{repo}` format (e.g., `kubernetes-sigs/kind`, `open-policy-agent/conftest`, `sigstore/cosign`).
* **Outputs / What it Returns**: Release objects containing `tag_name`, `name`, `published_at`, `body` (Markdown changelog and release notes), `html_url`, and release asset links.
* **Polling Interval**: Every **1 hour** (60 minutes) per repository; optimized with conditional HTTP headers (`If-None-Match` / ETag) to conserve API rate limits.

---

### 2. Terraform / OpenTofu Registry & Provider Changelogs
* **Data Source / API**: Registry v1 API (`GET https://registry.terraform.io/v1/providers/{namespace}/{type}/versions` or OpenTofu Registry API `https://get.opentofu.org/v1/providers/{namespace}/{type}/versions`), coupled with the provider's upstream GitHub repository changelog (e.g., `CHANGELOG.md` or GitHub Releases API).
* **Inputs Required**: Provider namespace and provider type (e.g., `hashicorp/aws`, `hashicorp/azurerm`, `hashicorp/kubernetes`).
* **Outputs / What it Returns**: Available provider versions, publication timestamps, protocol versions supported, and release notes / changelog diffs with upgrade notes, deprecated attributes, and breaking schema changes.
* **Polling Interval**: Every **6 hours** (or daily / every 24 hours for stable providers with low release velocity).

---

### 3. Helm Chart Repositories
* **Data Source / API**: Standard Helm repository `index.yaml` index file (`GET {repo_url}/index.yaml`) or OCI Artifact Registry API (e.g., OCI tags list `GET /v2/{chart_path}/tags/list`).
* **Inputs Required**: Helm chart repository URL (or OCI registry path) and Chart name (e.g., `https://prometheus-community.github.io/helm-charts` with chart `kube-prometheus-stack`).
* **Outputs / What it Returns**: Parsed YAML containing chart metadata: list of `entries[chart_name]` with `version` (chart semver), `appVersion` (workload version), `created` timestamp, `annotations`, `description`, and `urls` pointing to the packaged `.tgz`.
* **Polling Interval**: Every **2 to 4 hours** (repositories publish chart updates asynchronously).

---

### 4. Kubernetes API Deprecations
* **Data Source / API**: Upstream Kubernetes release notes, OpenAPI / discovery schema deprecation markers, and structured deprecation catalogs (such as Kubernetes upstream release announcements or OpenAPI / swagger definitions for minor version transitions like `1.30` -> `1.31`).
* **Inputs Required**: Target Kubernetes minor version or current cluster version range (e.g., `1.30`, `1.31`, `1.32`).
* **Outputs / What it Returns**: Deprecation and removal schedules: Group/Version/Kind (GVK) tuples, replacement GVKs, deprecation version, final removal version, and migration advice.
* **Polling Interval**: Once **weekly** (or on cluster upgrade / minor Kubernetes version release notifications, as K8s releases follow a 4-month cadence).

---

## ChangeEvent Schema

Every detected change from any of the four sources is normalized into a standard `ChangeEvent` structure:

| Field | Type | Description | Example |
| :--- | :--- | :--- | :--- |
| `ecosystem` | `string` | The target infrastructure or tool ecosystem (`github_release`, `terraform_provider`, `helm_chart`, `kubernetes_api`). | `"terraform_provider"` |
| `name` | `string` | Canonical name or coordinate of the monitored artifact. | `"hashicorp/aws"` |
| `from_version` | `string` | Current or baseline version currently referenced/installed (or `null` / baseline state). | `"5.45.0"` |
| `to_version` | `string` | Newly discovered upstream version or target version. | `"5.46.0"` |
| `kind` | `string` | Classification of the detected change: `breaking`, `deprecation`, or `feature`. | `"breaking"` |
| `notes_text` | `string` | Extracted release notes, changelog summary, or migration instructions. | `"Removed deprecated argument 'foo'. Use 'bar' instead."` |
| `source_url` | `string` | Canonical URL to the upstream release notes, announcement, or pull request. | `"https://github.com/hashicorp/terraform-provider-aws/releases/tag/v5.46.0"` |
