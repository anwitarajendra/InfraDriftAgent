import pytest
from pydantic import ValidationError

from common.models import ChangeEvent, ChangeKind, Ecosystem, Finding, Source


def make_event() -> ChangeEvent:
    return ChangeEvent(
        ecosystem=Ecosystem.KUBERNETES,
        source=Source.K8S_DEPRECATIONS,
        name="batch/v1beta1 CronJob",
        from_version="1.24",
        to_version="1.25",
        kind=ChangeKind.BREAKING,
        notes_text="batch/v1beta1 CronJob is removed; use batch/v1.",
        source_url="https://kubernetes.io/docs/reference/using-api/deprecation-guide/",
    )


def test_finding_roundtrip():
    finding = Finding(
        id="abc123",
        event=make_event(),
        file_path="k8s/cron.yaml",
        line_start=1,
        line_end=3,
        snippet="apiVersion: batch/v1beta1",
        confidence=0.9,
    )
    assert Finding.model_validate_json(finding.model_dump_json()) == finding


def test_confidence_out_of_range_rejected():
    with pytest.raises(ValidationError):
        Finding(
            id="x",
            event=make_event(),
            file_path="f",
            line_start=1,
            line_end=1,
            snippet="",
            confidence=1.5,
        )
