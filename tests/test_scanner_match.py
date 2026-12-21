from pathlib import Path

from common.models import ChangeEvent, ChangeKind, Ecosystem, Finding, Source
from scanner.match import match_events


def _demo_events() -> list[ChangeEvent]:
    return [
        ChangeEvent(
            ecosystem=Ecosystem.KUBERNETES,
            source=Source.K8S_DEPRECATIONS,
            name="batch/v1beta1 CronJob",
            from_version="1.21.0",
            to_version="1.25.0",
            kind=ChangeKind.BREAKING,
            notes_text="batch/v1beta1 CronJob is removed in 1.25.0; use batch/v1.",
            source_url="https://kubernetes.io/docs/reference/using-api/deprecation-guide/",
        ),
        ChangeEvent(
            ecosystem=Ecosystem.KUBERNETES,
            source=Source.K8S_DEPRECATIONS,
            name="extensions/v1beta1 Ingress",
            from_version="1.14.0",
            to_version="1.22.0",
            kind=ChangeKind.BREAKING,
            notes_text="extensions/v1beta1 Ingress is removed in 1.22.0; use networking.k8s.io/v1.",
            source_url="https://kubernetes.io/docs/reference/using-api/deprecation-guide/",
        ),
        ChangeEvent(
            ecosystem=Ecosystem.KUBERNETES,
            source=Source.K8S_DEPRECATIONS,
            name="policy/v1beta1 PodDisruptionBudget",
            from_version="1.21.0",
            to_version="1.25.0",
            kind=ChangeKind.BREAKING,
            notes_text="policy/v1beta1 PodDisruptionBudget is removed in 1.25.0; use policy/v1.",
            source_url="https://kubernetes.io/docs/reference/using-api/deprecation-guide/",
        ),
        ChangeEvent(
            ecosystem=Ecosystem.TERRAFORM,
            source=Source.TERRAFORM_REGISTRY,
            name="hashicorp/aws",
            from_version="3.76.1",
            to_version="5.0.0",
            kind=ChangeKind.BREAKING,
            notes_text="resource/aws_s3_bucket: Remove deprecated `acl` argument; use `aws_s3_bucket_acl`.",
            source_url="https://github.com/hashicorp/terraform-provider-aws/blob/HEAD/CHANGELOG.md",
        ),
        ChangeEvent(
            ecosystem=Ecosystem.GITHUB_ACTIONS,
            source=Source.GITHUB_RELEASES,
            name="actions/checkout",
            from_version=None,
            to_version="v4.2.0",
            kind=ChangeKind.BREAKING,
            notes_text="Requires Node 20 runner.",
            source_url="https://github.com/actions/checkout/releases/tag/v4.2.0",
        ),
    ]


def test_match_finds_all_three_planted_problem_categories(tmp_path: Path) -> None:
    (tmp_path / "k8s").mkdir()
    (tmp_path / "k8s" / "cronjob.yaml").write_text(
        "apiVersion: batch/v1beta1\nkind: CronJob\nmetadata:\n  name: report\n",
        encoding="utf-8",
    )
    (tmp_path / "k8s" / "ingress.yaml").write_text(
        "apiVersion: extensions/v1beta1\nkind: Ingress\nmetadata:\n  name: web\n",
        encoding="utf-8",
    )
    (tmp_path / "k8s" / "pdb.yaml").write_text(
        "apiVersion: policy/v1beta1\nkind: PodDisruptionBudget\nmetadata:\n  name: web\n",
        encoding="utf-8",
    )
    (tmp_path / "terraform").mkdir()
    (tmp_path / "terraform" / "main.tf").write_text(
        (
            "terraform {\n"
            "  required_providers {\n"
            "    aws = {\n"
            '      source  = "hashicorp/aws"\n'
            '      version = "~> 3.76.0"\n'
            "    }\n"
            "  }\n"
            "}\n"
        ),
        encoding="utf-8",
    )
    (tmp_path / ".github" / "workflows").mkdir(parents=True)
    (tmp_path / ".github" / "workflows" / "ci.yml").write_text(
        (
            "name: CI\n"
            "on: [push]\n"
            "jobs:\n"
            "  build:\n"
            "    runs-on: ubuntu-latest\n"
            "    steps:\n"
            "      - uses: actions/checkout@v2\n"
            "      - uses: actions/upload-artifact@v4\n"
        ),
        encoding="utf-8",
    )

    findings = match_events(tmp_path, _demo_events())
    assert len(findings) == 5
    assert all(isinstance(f, Finding) for f in findings)

    ecosystems = {f.event.ecosystem for f in findings}
    assert ecosystems == {Ecosystem.KUBERNETES, Ecosystem.TERRAFORM, Ecosystem.GITHUB_ACTIONS}

    by_file = {f.file_path: f for f in findings}
    assert by_file["k8s/cronjob.yaml"].current_version == "batch/v1beta1"
    assert by_file["k8s/ingress.yaml"].current_version == "extensions/v1beta1"
    assert by_file["k8s/pdb.yaml"].current_version == "policy/v1beta1"
    assert by_file["terraform/main.tf"].current_version == "~> 3.76.0"
    assert by_file[".github/workflows/ci.yml"].current_version == "v2"
    assert by_file[".github/workflows/ci.yml"].line_start == 7


def test_match_skips_up_to_date_usages_and_matches_helm(tmp_path: Path) -> None:
    (tmp_path / "k8s").mkdir()
    (tmp_path / "k8s" / "cronjob.yaml").write_text(
        "apiVersion: batch/v1\nkind: CronJob\nmetadata:\n  name: ok\n",
        encoding="utf-8",
    )
    (tmp_path / ".github" / "workflows").mkdir(parents=True)
    (tmp_path / ".github" / "workflows" / "ci.yml").write_text(
        "jobs:\n  build:\n    steps:\n      - uses: actions/checkout@v4.2.0\n",
        encoding="utf-8",
    )
    (tmp_path / "helm").mkdir()
    (tmp_path / "helm" / "Chart.yaml").write_text(
        (
            "apiVersion: v2\n"
            "name: stack\n"
            "version: 0.1.0\n"
            "dependencies:\n"
            "  - name: kube-prometheus-stack\n"
            '    version: "58.2.0"\n'
            '    repository: "https://prometheus-community.github.io/helm-charts"\n'
        ),
        encoding="utf-8",
    )

    helm_event = ChangeEvent(
        ecosystem=Ecosystem.HELM,
        source=Source.HELM_REPO,
        name="kube-prometheus-stack",
        from_version="58.2.0",
        to_version="60.1.0",
        kind=ChangeKind.BREAKING,
        notes_text="Breaking rename of alertmanager.config.receivers field",
        source_url="https://github.com/prometheus-community/helm-charts/releases/tag/kube-prometheus-stack-60.1.0",
    )

    findings = match_events(tmp_path, [*_demo_events(), helm_event])
    assert len(findings) == 1
    assert findings[0].event.ecosystem == Ecosystem.HELM
    assert findings[0].file_path == "helm/Chart.yaml"
    assert findings[0].current_version == "58.2.0"
