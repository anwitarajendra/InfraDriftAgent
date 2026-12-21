from pathlib import Path

from scanner.parsers import (
    parse_directory,
    parse_hcl,
    parse_helm_chart,
    parse_helm_values,
    parse_k8s_yaml,
    parse_workflow_yaml,
)


def test_parse_multidoc_k8s_yaml() -> None:
    content = (
        "apiVersion: batch/v1beta1\n"
        "kind: CronJob\n"
        "metadata:\n"
        "  name: report\n"
        "  namespace: ops\n"
        "---\n"
        "apiVersion: extensions/v1beta1\n"
        "kind: Ingress\n"
        "metadata:\n"
        "  name: web\n"
        "---\n"
        "not_a_k8s_manifest: true\n"
    )
    usages = parse_k8s_yaml(content, "k8s/manifests.yaml")
    assert len(usages) == 2

    first, second = usages
    assert first.file_path == "k8s/manifests.yaml"
    assert first.api_version == "batch/v1beta1"
    assert first.kind == "CronJob"
    assert first.name == "report"
    assert first.namespace == "ops"
    assert first.line_start == 1
    assert first.line_end == 5
    assert "apiVersion: batch/v1beta1" in first.snippet

    assert second.api_version == "extensions/v1beta1"
    assert second.kind == "Ingress"
    assert second.line_start == 7
    assert second.line_end == 10
    assert "kind: Ingress" in second.snippet


def test_parse_hcl_providers_resources_and_modules() -> None:
    tf = (
        "terraform {\n"
        '  required_version = ">= 1.0"\n'
        "  required_providers {\n"
        "    aws = {\n"
        '      source  = "hashicorp/aws"\n'
        '      version = "~> 3.76.0"\n'
        "    }\n"
        "  }\n"
        "}\n\n"
        'resource "aws_s3_bucket" "artifacts" {\n'
        '  bucket = "infra-drift-demo-artifacts"\n'
        '  acl    = "private" # deprecated in 4.0\n'
        "}\n\n"
        'module "vpc" {\n'
        '  source  = "terraform-aws-modules/vpc/aws"\n'
        '  version = "5.1.0"\n'
        "}\n"
    )
    result = parse_hcl(tf, "terraform/main.tf")
    assert len(result.providers) == 1
    prov = result.providers[0]
    assert prov.file_path == "terraform/main.tf"
    assert prov.local_name == "aws"
    assert prov.source == "hashicorp/aws"
    assert prov.version == "~> 3.76.0"
    assert prov.line_start == 4
    assert prov.line_end == 7
    assert 'source  = "hashicorp/aws"' in prov.snippet

    assert len(result.resources) == 1
    res = result.resources[0]
    assert res.resource_type == "aws_s3_bucket"
    assert res.resource_name == "artifacts"
    assert res.line_start == 11
    assert res.line_end == 14
    assert res.attributes["acl"] == ("private", 13)

    assert len(result.modules) == 1
    mod = result.modules[0]
    assert mod.module_name == "vpc"
    assert mod.source == "terraform-aws-modules/vpc/aws"
    assert mod.version == "5.1.0"


def test_parse_workflow_yaml_actions() -> None:
    wf = (
        "name: CI\n"
        "on: [push]\n"
        "jobs:\n"
        "  build:\n"
        "    runs-on: ubuntu-latest\n"
        "    steps:\n"
        "      - uses: actions/checkout@v2\n"
        "      - uses: ./local-action\n"
        "      - uses: docker://alpine:3.19\n"
        "      - name: Upload\n"
        "        uses: actions/upload-artifact@v3\n"
        "        with:\n"
        "          name: out\n"
        "  reusable:\n"
        "    uses: org/shared/.github/workflows/lint.yml@v1.2.0\n"
    )
    actions = parse_workflow_yaml(wf, ".github/workflows/ci.yml")
    assert len(actions) == 3

    assert actions[0].file_path == ".github/workflows/ci.yml"
    assert actions[0].action == "actions/checkout"
    assert actions[0].ref == "v2"
    assert actions[0].line_start == 7
    assert "actions/checkout@v2" in actions[0].snippet

    assert actions[1].action == "actions/upload-artifact"
    assert actions[1].ref == "v3"
    assert actions[1].line_start == 11

    assert actions[2].action == "org/shared"
    assert actions[2].ref == "v1.2.0"
    assert actions[2].job_id == "reusable"


def test_parse_helm_values_and_chart() -> None:
    values_yaml = (
        "replicaCount: 2\n"
        "image:\n"
        "  repository: nginx\n"
        '  tag: "1.25.0"\n'
        "alertmanager:\n"
        "  config:\n"
        "    receivers:\n"
        "      - name: default\n"
    )
    vals = parse_helm_values(values_yaml, "charts/app/values.yaml")
    by_path = {v.key_path: v for v in vals}
    assert by_path["replicaCount"].value == "2"
    assert by_path["replicaCount"].line_start == 1
    assert by_path["image.tag"].value == "1.25.0"
    assert by_path["image.tag"].line_start == 4
    assert by_path["alertmanager.config.receivers[0].name"].value == "default"

    chart_yaml = (
        "apiVersion: v2\n"
        "name: monitoring\n"
        "version: 0.1.0\n"
        "dependencies:\n"
        "  - name: kube-prometheus-stack\n"
        '    version: "58.2.0"\n'
        '    repository: "https://prometheus-community.github.io/helm-charts"\n'
    )
    deps = parse_helm_chart(chart_yaml, "charts/monitoring/Chart.yaml")
    assert len(deps) == 1
    assert deps[0].name == "kube-prometheus-stack"
    assert deps[0].version == "58.2.0"
    assert deps[0].line_start == 5
    assert "kube-prometheus-stack" in deps[0].snippet


def test_parse_directory_demo_layout(tmp_path: Path) -> None:
    (tmp_path / "k8s").mkdir()
    (tmp_path / "k8s" / "cronjob.yaml").write_text(
        "apiVersion: batch/v1beta1\nkind: CronJob\nmetadata:\n  name: report\n",
        encoding="utf-8",
    )
    (tmp_path / "terraform").mkdir()
    (tmp_path / "terraform" / "main.tf").write_text(
        'terraform {\n  required_providers {\n    aws = {\n      source = "hashicorp/aws"\n      version = "~> 3.76.0"\n    }\n  }\n}\n',
        encoding="utf-8",
    )
    (tmp_path / ".github" / "workflows").mkdir(parents=True)
    (tmp_path / ".github" / "workflows" / "ci.yml").write_text(
        "on: [push]\njobs:\n  build:\n    runs-on: ubuntu-latest\n    steps:\n      - uses: actions/checkout@v2\n",
        encoding="utf-8",
    )
    (tmp_path / "helm").mkdir()
    (tmp_path / "helm" / "values.yaml").write_text("image:\n  tag: v1.0.0\n", encoding="utf-8")

    # Ignored directory must be skipped
    (tmp_path / ".terraform").mkdir()
    (tmp_path / ".terraform" / "cached.tf").write_text(
        'resource "null_resource" "ignored" {}\n', encoding="utf-8"
    )

    repo = parse_directory(tmp_path)
    assert len(repo.k8s_resources) == 1
    assert len(repo.tf_providers) == 1
    assert len(repo.tf_resources) == 0
    assert len(repo.workflow_actions) == 1
    assert len(repo.helm_values) == 1
