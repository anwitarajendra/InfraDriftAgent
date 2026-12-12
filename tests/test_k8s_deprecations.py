import pytest

from watcher.sources.k8s_deprecations import (
    find_deprecation,
    get_deprecated_apis,
    get_removed_apis,
    load_k8s_deprecations,
    parse_k8s_version,
)


def test_target_1_31_returns_right_removals() -> None:
    removed_131 = get_removed_apis("1.31")
    pairs = {(item.api_version, item.kind) for item in removed_131}

    # Removed in <= 1.31
    assert ("extensions/v1beta1", "Ingress") in pairs
    assert ("networking.k8s.io/v1beta1", "Ingress") in pairs
    assert ("batch/v1beta1", "CronJob") in pairs
    assert ("policy/v1beta1", "PodSecurityPolicy") in pairs
    assert ("policy/v1beta1", "PodDisruptionBudget") in pairs
    assert ("autoscaling/v2beta2", "HorizontalPodAutoscaler") in pairs
    assert ("storage.k8s.io/v1beta1", "CSIStorageCapacity") in pairs
    assert ("flowcontrol.apiserver.k8s.io/v1beta2", "FlowSchema") in pairs
    assert ("flowcontrol.apiserver.k8s.io/v1beta2", "PriorityLevelConfiguration") in pairs

    # Removed after 1.31 (e.g. 1.32, 1.33) must NOT appear as removed for target 1.31
    assert ("flowcontrol.apiserver.k8s.io/v1beta3", "FlowSchema") not in pairs
    assert ("flowcontrol.apiserver.k8s.io/v1beta3", "PriorityLevelConfiguration") not in pairs
    assert ("admissionregistration.k8s.io/v1alpha1", "ValidatingAdmissionPolicy") not in pairs

    # *List kinds excluded by default
    assert not any(item.kind.endswith("List") for item in removed_131)
    assert get_removed_apis("v1.31.0") == removed_131


def test_deprecated_but_not_removed_in_1_31() -> None:
    deprecated_only = get_deprecated_apis("1.31", include_removed=False)
    pairs = {(item.api_version, item.kind) for item in deprecated_only}

    assert ("flowcontrol.apiserver.k8s.io/v1beta3", "FlowSchema") in pairs
    assert ("flowcontrol.apiserver.k8s.io/v1beta3", "PriorityLevelConfiguration") in pairs
    assert ("storage.k8s.io/v1alpha1", "VolumeAttributesClass") in pairs
    assert ("batch/v1beta1", "CronJob") not in pairs


def test_find_deprecation_and_catalog_loading() -> None:
    catalog = load_k8s_deprecations()
    assert len(catalog) > 50

    cron = find_deprecation("batch/v1beta1", "CronJob", target_version="1.31")
    assert cron is not None
    assert cron.removed_in == "1.25.0"
    assert cron.replacement_api == "batch/v1"

    # Not yet deprecated/removed in 1.25
    assert (
        find_deprecation(
            "admissionregistration.k8s.io/v1alpha1",
            "ValidatingAdmissionPolicy",
            target_version="1.25",
        )
        is None
    )


def test_parse_k8s_version() -> None:
    assert parse_k8s_version("1.31") == (1, 31, 0)
    assert parse_k8s_version("v1.31.2") == (1, 31, 2)
    with pytest.raises(ValueError, match="Invalid Kubernetes version"):
        parse_k8s_version("latest")
