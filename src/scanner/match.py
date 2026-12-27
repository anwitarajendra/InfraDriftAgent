"""Rule-first matcher converting parsed repo usages + ChangeEvents into Finding models."""

import hashlib
import re
from collections.abc import Sequence
from pathlib import Path

from common.models import ChangeEvent, Ecosystem, Finding
from scanner.parsers import RepoParseResult, parse_directory
from scanner.parsers.hcl import HclProviderUsage
from scanner.parsers.helm import HelmChartDepUsage
from scanner.parsers.k8s import K8sResourceUsage
from scanner.parsers.workflows import WorkflowActionUsage

_SEMVER_PREFIX_RE = re.compile(r"^v?(\d+)(?:\.(\d+))?(?:\.(\d+))?(?:[-+].*)?$")
_CONSTRAINT_CLAUSE_RE = re.compile(r"^\s*(~>|>=|<=|!=|=|>|<)?\s*v?(\d+(?:\.\d+){0,2})\s*$")


def _make_finding_id(event: ChangeEvent, file_path: str, line_start: int) -> str:
    raw = f"{event.ecosystem}|{event.source}|{event.name}|{file_path}|{line_start}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:12]


def _parse_version_tuple(version: str) -> tuple[int, int, int, int] | None:
    """Return ``(major, minor, patch, specificity)`` or None if not version-like."""
    match = _SEMVER_PREFIX_RE.match(version.strip())
    if not match:
        return None
    major = int(match.group(1))
    minor_raw, patch_raw = match.group(2), match.group(3)
    if minor_raw is None:
        return (major, 0, 0, 1)
    if patch_raw is None:
        return (major, int(minor_raw), 0, 2)
    return (major, int(minor_raw), int(patch_raw), 3)


def _version_lt(left: str, right: str) -> bool:
    l_tup = _parse_version_tuple(left)
    r_tup = _parse_version_tuple(right)
    if l_tup is None or r_tup is None:
        return False
    return l_tup[:3] < r_tup[:3]


def _satisfies_clause(version: tuple[int, int, int], op: str, target_raw: str) -> bool:
    parsed = _parse_version_tuple(target_raw)
    if parsed is None:
        return False
    t_ver = parsed[:3]
    specificity = parsed[3]

    if op == "=" or op == "":
        if specificity == 1:
            return version[0] == t_ver[0]
        if specificity == 2:
            return version[0] == t_ver[0] and version[1] == t_ver[1]
        return version == t_ver
    if op == "!=":
        return version != t_ver
    if op == ">":
        return version > t_ver
    if op == ">=":
        return version >= t_ver
    if op == "<":
        return version < t_ver
    if op == "<=":
        return version <= t_ver
    if op == "~>":
        if specificity <= 2:
            # ~> 3.76 allows >= 3.76.0 and < 4.0.0
            upper = (t_ver[0] + 1, 0, 0)
        else:
            # ~> 3.76.0 allows >= 3.76.0 and < 3.77.0
            upper = (t_ver[0], t_ver[1] + 1, 0)
        return t_ver <= version < upper
    return False


def _constraint_allows(constraint: str, version_str: str) -> bool | None:
    parsed = _parse_version_tuple(version_str)
    if parsed is None:
        return None
    ver = parsed[:3]
    clauses = [c for c in constraint.split(",") if c.strip()]
    if not clauses:
        return None
    for clause in clauses:
        match = _CONSTRAINT_CLAUSE_RE.match(clause)
        if not match:
            return None
        op = match.group(1) or "="
        if not _satisfies_clause(ver, op, match.group(2)):
            return False
    return True


def _is_terraform_constraint_affected(constraint: str | None, event: ChangeEvent) -> bool:
    if not constraint:
        return True
    allows_to = _constraint_allows(constraint, event.to_version)
    if allows_to is False:
        # Pinned to an older constraint that excludes the new release (e.g., "~> 3.76.0" vs "5.0.0").
        return True
    if event.from_version:
        allows_from = _constraint_allows(constraint, event.from_version)
        if allows_from is True:
            return True
    return False


def _split_k8s_event_name(name: str) -> tuple[str, str | None]:
    parts = name.strip().split(None, 1)
    if len(parts) == 2:
        return parts[0], parts[1]
    return parts[0], None


def _match_k8s(event: ChangeEvent, resources: Sequence[K8sResourceUsage]) -> list[Finding]:
    target_api, target_kind = _split_k8s_event_name(event.name)
    findings: list[Finding] = []
    for res in resources:
        if res.api_version != target_api:
            continue
        if target_kind is not None and res.kind != target_kind:
            continue
        findings.append(
            Finding(
                id=_make_finding_id(event, res.file_path, res.line_start),
                event=event,
                file_path=res.file_path,
                line_start=res.line_start,
                line_end=res.line_end,
                snippet=res.snippet,
                confidence=0.98 if target_kind is not None else 0.9,
                current_version=res.api_version,
            )
        )
    return findings


def _match_terraform(
    event: ChangeEvent,
    providers: Sequence[HclProviderUsage],
) -> list[Finding]:
    target = event.name.strip().lower()
    findings: list[Finding] = []
    for prov in providers:
        source_norm = prov.source.strip().lower()
        if source_norm != target and not source_norm.endswith(f"/{target}"):
            continue
        if not _is_terraform_constraint_affected(prov.version, event):
            continue
        findings.append(
            Finding(
                id=_make_finding_id(event, prov.file_path, prov.line_start),
                event=event,
                file_path=prov.file_path,
                line_start=prov.line_start,
                line_end=prov.line_end,
                snippet=prov.snippet,
                confidence=0.95 if prov.version else 0.8,
                current_version=prov.version,
            )
        )
    return findings


def _match_actions(
    event: ChangeEvent,
    actions: Sequence[WorkflowActionUsage],
) -> list[Finding]:
    target = event.name.strip().lower()
    findings: list[Finding] = []
    for usage in actions:
        if usage.action.lower() != target:
            continue
        # Match if pinned ref is an older version (or explicitly matches from_version).
        is_older = _version_lt(usage.ref, event.to_version)
        matches_from = event.from_version is not None and usage.ref == event.from_version
        if not (is_older or matches_from):
            continue
        findings.append(
            Finding(
                id=_make_finding_id(event, usage.file_path, usage.line_start),
                event=event,
                file_path=usage.file_path,
                line_start=usage.line_start,
                line_end=usage.line_end,
                snippet=usage.snippet,
                confidence=0.96,
                current_version=usage.ref,
            )
        )
    return findings


def _match_helm(
    event: ChangeEvent,
    deps: Sequence[HelmChartDepUsage],
) -> list[Finding]:
    target = event.name.strip().lower()
    findings: list[Finding] = []
    for dep in deps:
        if dep.name.strip().lower() != target:
            continue
        if not _version_lt(dep.version, event.to_version):
            continue
        findings.append(
            Finding(
                id=_make_finding_id(event, dep.file_path, dep.line_start),
                event=event,
                file_path=dep.file_path,
                line_start=dep.line_start,
                line_end=dep.line_end,
                snippet=dep.snippet,
                confidence=0.92,
                current_version=dep.version,
            )
        )
    return findings


def match_events(
    repo: Path | str | RepoParseResult,
    events: Sequence[ChangeEvent],
) -> list[Finding]:
    """Match a sequence of :class:`ChangeEvent` objects against a repository."""
    parsed = repo if isinstance(repo, RepoParseResult) else parse_directory(repo)
    findings: list[Finding] = []
    seen_ids: set[str] = set()

    for event in events:
        if event.ecosystem == Ecosystem.KUBERNETES:
            matched = _match_k8s(event, parsed.k8s_resources)
        elif event.ecosystem == Ecosystem.TERRAFORM:
            matched = _match_terraform(event, parsed.tf_providers)
        elif event.ecosystem == Ecosystem.GITHUB_ACTIONS:
            matched = _match_actions(event, parsed.workflow_actions)
        elif event.ecosystem == Ecosystem.HELM:
            matched = _match_helm(event, parsed.helm_deps)
        else:
            matched = []

        for finding in matched:
            if finding.id not in seen_ids:
                seen_ids.add(finding.id)
                findings.append(finding)

    findings.sort(key=lambda item: (item.file_path, item.line_start, item.id))
    return findings
