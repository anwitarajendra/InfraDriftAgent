"""Normalize upstream watcher source payloads into shared ChangeEvent models."""

import re

from common.models import ChangeEvent, ChangeKind, Ecosystem, Source
from watcher.sources.github_releases import GitHubRelease, ReleasesFetchResult
from watcher.sources.helm_charts import HelmChangesResult
from watcher.sources.k8s_deprecations import K8sDeprecation, parse_k8s_version
from watcher.sources.terraform_registry import ProviderChangesResult

_BREAKING_RE = re.compile(
    r"\b(breaking(?:\s+changes?)?|removed|remove|incompatible|no\s+longer\s+supported|dropped\s+support)\b",
    re.IGNORECASE,
)
_DEPRECATION_RE = re.compile(r"\bdeprecat(?:e|ed|es|ing|ion|ions)\b", re.IGNORECASE)


def classify_change_kind(
    notes_text: str,
    *,
    default: ChangeKind = ChangeKind.FEATURE,
) -> ChangeKind:
    """Infer breaking / deprecation / feature classification from release notes text."""
    if _BREAKING_RE.search(notes_text):
        return ChangeKind.BREAKING
    if _DEPRECATION_RE.search(notes_text):
        return ChangeKind.DEPRECATION
    return default


def normalize_github_release(
    release: GitHubRelease,
    *,
    ecosystem: Ecosystem = Ecosystem.GITHUB_ACTIONS,
    from_version: str | None = None,
) -> ChangeEvent:
    """Convert a single :class:`GitHubRelease` into a :class:`ChangeEvent`."""
    notes = release.body.strip() or release.name.strip() or release.tag_name
    kind = classify_change_kind(f"{release.name}\n{release.body}")
    return ChangeEvent(
        ecosystem=ecosystem,
        source=Source.GITHUB_RELEASES,
        name=release.repo,
        from_version=from_version,
        to_version=release.tag_name,
        kind=kind,
        notes_text=notes,
        source_url=release.html_url,
    )


def normalize_github_releases(
    result: ReleasesFetchResult,
    *,
    ecosystem: Ecosystem = Ecosystem.GITHUB_ACTIONS,
    from_version: str | None = None,
) -> list[ChangeEvent]:
    """Convert a :class:`ReleasesFetchResult` into :class:`ChangeEvent` models."""
    if result.not_modified:
        return []
    return [
        normalize_github_release(release, ecosystem=ecosystem, from_version=from_version)
        for release in result.releases
    ]


def normalize_terraform_changes(result: ProviderChangesResult) -> ChangeEvent:
    """Convert a :class:`ProviderChangesResult` into a :class:`ChangeEvent`."""
    notes = (
        result.changelog_text.strip()
        or f"Updated {result.provider} from {result.from_version} to {result.to_version}."
    )
    return ChangeEvent(
        ecosystem=Ecosystem.TERRAFORM,
        source=Source.TERRAFORM_REGISTRY,
        name=result.provider,
        from_version=result.from_version,
        to_version=result.to_version,
        kind=classify_change_kind(result.changelog_text),
        notes_text=notes,
        source_url=result.source_url,
    )


def normalize_helm_changes(result: HelmChangesResult) -> ChangeEvent | None:
    """Convert a :class:`HelmChangesResult` into a :class:`ChangeEvent`, or None if up to date."""
    if result.latest_version is None or not result.newer_versions:
        return None

    parts = [
        f"{rel.version}: {rel.notes_text}".strip()
        for rel in result.newer_versions
        if rel.notes_text
    ]
    notes = (
        "\n\n".join(parts)
        or f"Updated Helm chart {result.chart} from {result.current_version} to {result.latest_version}."
    )
    return ChangeEvent(
        ecosystem=Ecosystem.HELM,
        source=Source.HELM_REPO,
        name=result.chart,
        from_version=result.current_version,
        to_version=result.latest_version,
        kind=classify_change_kind(notes),
        notes_text=notes,
        source_url=result.release_notes_url,
    )


def normalize_k8s_deprecation(
    entry: K8sDeprecation,
    *,
    target_version: str | None = None,
) -> ChangeEvent:
    """Convert a :class:`K8sDeprecation` entry into a :class:`ChangeEvent`."""
    is_removed = bool(entry.removed_in)
    if target_version is not None and entry.removed_in:
        is_removed = parse_k8s_version(entry.removed_in) <= parse_k8s_version(target_version)

    kind = ChangeKind.BREAKING if is_removed else ChangeKind.DEPRECATION
    api_label = f"{entry.api_version} {entry.kind}".strip()
    replacement_hint = (
        f"use {entry.replacement_api}" if entry.replacement_api else "no direct replacement API"
    )
    if is_removed:
        notes_text = f"{api_label} is removed in {entry.removed_in}; {replacement_hint}."
    else:
        dep_ver = entry.deprecated_in or (target_version or "upcoming")
        notes_text = f"{api_label} is deprecated in {dep_ver}; {replacement_hint}."

    to_version = entry.removed_in or target_version or entry.deprecated_in
    return ChangeEvent(
        ecosystem=Ecosystem.KUBERNETES,
        source=Source.K8S_DEPRECATIONS,
        name=api_label,
        from_version=entry.deprecated_in or None,
        to_version=to_version,
        kind=kind,
        notes_text=notes_text,
        source_url=entry.source_url,
    )


def normalize_k8s_deprecations(
    entries: list[K8sDeprecation],
    *,
    target_version: str | None = None,
) -> list[ChangeEvent]:
    """Convert a list of :class:`K8sDeprecation` entries into :class:`ChangeEvent` models."""
    return [normalize_k8s_deprecation(entry, target_version=target_version) for entry in entries]
