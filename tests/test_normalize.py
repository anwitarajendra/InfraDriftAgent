from pathlib import Path

import httpx

from common.models import ChangeEvent, ChangeKind, Ecosystem, Source
from watcher.normalize import (
    classify_change_kind,
    normalize_github_releases,
    normalize_helm_changes,
    normalize_k8s_deprecation,
    normalize_k8s_deprecations,
    normalize_terraform_changes,
)
from watcher.sources.github_releases import fetch_releases
from watcher.sources.helm_charts import check_chart_updates, fetch_newer_chart_versions
from watcher.sources.k8s_deprecations import find_deprecation, get_removed_apis
from watcher.sources.terraform_registry import fetch_provider_changes

WATCHER_FIXTURES = Path(__file__).parent / "fixtures" / "watcher"


def test_normalize_github_releases_from_fixture() -> None:
    recorded_json = (WATCHER_FIXTURES / "github_releases.json").read_text(encoding="utf-8")

    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, text=recorded_json, headers={"Content-Type": "application/json"})

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        result = fetch_releases("actions/checkout", client=client)

    events = normalize_github_releases(result, from_version="v2")
    assert len(events) == 2
    first = events[0]
    assert isinstance(first, ChangeEvent)
    assert first.ecosystem == Ecosystem.GITHUB_ACTIONS
    assert first.source == Source.GITHUB_RELEASES
    assert first.name == "actions/checkout"
    assert first.from_version == "v2"
    assert first.to_version == "v4.2.0"
    assert first.kind == ChangeKind.DEPRECATION
    assert first.source_url == "https://github.com/actions/checkout/releases/tag/v4.2.0"
    assert ChangeEvent.model_validate_json(first.model_dump_json()) == first


def test_normalize_terraform_registry_from_fixture() -> None:
    versions_json = (WATCHER_FIXTURES / "terraform_aws_versions.json").read_text(encoding="utf-8")
    provider_json = (WATCHER_FIXTURES / "terraform_aws_provider.json").read_text(encoding="utf-8")
    changelog_md = (WATCHER_FIXTURES / "terraform_aws_changelog.md").read_text(encoding="utf-8")

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if url.endswith("/versions"):
            return httpx.Response(200, text=versions_json)
        if url.endswith("/hashicorp/aws"):
            return httpx.Response(200, text=provider_json)
        return httpx.Response(200, text=changelog_md)

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        result = fetch_provider_changes(
            "hashicorp/aws", from_version="3.76.1", to_version="5.0.0", client=client
        )

    event = normalize_terraform_changes(result)
    assert event.ecosystem == Ecosystem.TERRAFORM
    assert event.source == Source.TERRAFORM_REGISTRY
    assert event.name == "hashicorp/aws"
    assert event.from_version == "3.76.1"
    assert event.to_version == "5.0.0"
    assert event.kind == ChangeKind.BREAKING
    assert "aws_s3_bucket" in event.notes_text
    assert ChangeEvent.model_validate_json(event.model_dump_json()) == event


def test_normalize_helm_charts_from_fixture() -> None:
    index_yaml = (WATCHER_FIXTURES / "helm_index.yaml").read_text(encoding="utf-8")

    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, text=index_yaml)

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        changes = check_chart_updates(WATCHER_FIXTURES / "Chart.yaml", client=client)
        up_to_date = fetch_newer_chart_versions(
            "kube-prometheus-stack",
            "60.1.0",
            "https://prometheus-community.github.io/helm-charts",
            client=client,
        )

    event = normalize_helm_changes(changes[0])
    assert event is not None
    assert event.ecosystem == Ecosystem.HELM
    assert event.source == Source.HELM_REPO
    assert event.name == "kube-prometheus-stack"
    assert event.from_version == "58.2.0"
    assert event.to_version == "60.1.0"
    assert event.kind == ChangeKind.BREAKING
    assert ChangeEvent.model_validate_json(event.model_dump_json()) == event

    assert normalize_helm_changes(up_to_date) is None


def test_normalize_k8s_deprecations() -> None:
    removed = get_removed_apis("1.31")
    events = normalize_k8s_deprecations(removed, target_version="1.31")
    assert len(events) == len(removed)

    cron = find_deprecation("batch/v1beta1", "CronJob", target_version="1.31")
    assert cron is not None
    cron_event = normalize_k8s_deprecation(cron, target_version="1.31")
    assert cron_event.ecosystem == Ecosystem.KUBERNETES
    assert cron_event.source == Source.K8S_DEPRECATIONS
    assert cron_event.name == "batch/v1beta1 CronJob"
    assert cron_event.from_version == "1.21.0"
    assert cron_event.to_version == "1.25.0"
    assert cron_event.kind == ChangeKind.BREAKING
    assert "batch/v1" in cron_event.notes_text
    assert ChangeEvent.model_validate_json(cron_event.model_dump_json()) == cron_event

    # Entry deprecated in 1.31 but not removed until 1.32 should normalize as DEPRECATION for target 1.31.
    v1beta3_plc = find_deprecation(
        "flowcontrol.apiserver.k8s.io/v1beta3",
        "PriorityLevelConfiguration",
        target_version="1.31",
    )
    assert v1beta3_plc is not None
    dep_event = normalize_k8s_deprecation(v1beta3_plc, target_version="1.31")
    assert dep_event.kind == ChangeKind.DEPRECATION


def test_classify_change_kind() -> None:
    assert classify_change_kind("BREAKING CHANGE: dropped flag") == ChangeKind.BREAKING
    assert classify_change_kind("Deprecated foo; will be removed later") == ChangeKind.BREAKING
    assert classify_change_kind("This option is deprecated.") == ChangeKind.DEPRECATION
    assert classify_change_kind("Added new dashboard metric.") == ChangeKind.FEATURE
