from pathlib import Path

import httpx
import pytest

from watcher.sources.helm_charts import (
    check_chart_updates,
    fetch_newer_chart_versions,
    parse_chart_yaml,
    read_chart_yaml,
)

WATCHER_FIXTURES = Path(__file__).parent / "fixtures" / "watcher"


def _make_helm_transport() -> httpx.MockTransport:
    index_yaml = (WATCHER_FIXTURES / "helm_index.yaml").read_text(encoding="utf-8")

    def handler(request: httpx.Request) -> httpx.Response:
        if str(request.url) == "https://prometheus-community.github.io/helm-charts/index.yaml":
            return httpx.Response(200, text=index_yaml, headers={"Content-Type": "text/yaml"})
        return httpx.Response(404, text="Not Found")

    return httpx.MockTransport(handler)


def test_read_chart_yaml_and_check_updates() -> None:
    chart_path = WATCHER_FIXTURES / "Chart.yaml"
    meta = read_chart_yaml(chart_path)
    assert meta.name == "monitoring-stack"
    assert meta.version == "0.1.0"
    assert len(meta.dependencies) == 1
    assert meta.dependencies[0].name == "kube-prometheus-stack"

    with httpx.Client(transport=_make_helm_transport()) as client:
        results = check_chart_updates(chart_path, client=client)

    assert len(results) == 1
    res = results[0]
    assert res.chart == "kube-prometheus-stack"
    assert res.current_version == "58.2.0"
    assert res.latest_version == "60.1.0"
    assert [rel.version for rel in res.newer_versions] == ["59.0.0", "60.1.0"]
    assert (
        res.newer_versions[0].release_notes_url
        == "https://github.com/prometheus-community/helm-charts/releases/tag/kube-prometheus-stack-59.0.0"
    )
    assert (
        res.release_notes_url
        == "https://github.com/prometheus-community/helm-charts/releases/tag/kube-prometheus-stack-60.1.0"
    )
    assert "alertmanager.config.receivers" in res.newer_versions[1].notes_text


def test_fetch_newer_chart_versions_up_to_date_and_prereleases() -> None:
    with httpx.Client(transport=_make_helm_transport()) as client:
        up_to_date = fetch_newer_chart_versions(
            "kube-prometheus-stack",
            "60.1.0",
            "https://prometheus-community.github.io/helm-charts",
            client=client,
        )
        with_rc = fetch_newer_chart_versions(
            "kube-prometheus-stack",
            "60.1.0",
            "https://prometheus-community.github.io/helm-charts",
            include_prereleases=True,
            client=client,
        )

    assert up_to_date.latest_version is None
    assert up_to_date.newer_versions == []
    assert [rel.version for rel in with_rc.newer_versions] == ["61.0.0-rc.1"]


def test_helm_validation_errors() -> None:
    with pytest.raises(ValueError, match="name"):
        parse_chart_yaml("description: missing name and version\n")

    with pytest.raises(ValueError, match="http"):
        fetch_newer_chart_versions("nginx", "1.0.0", "oci://registry-1.docker.io/bitnamicharts")
