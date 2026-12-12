"""Kubernetes API deprecations and removals watcher source (Pluto reference catalog)."""

import json
import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

DEFAULT_DATA_PATH = Path(__file__).with_name("k8s_deprecations.json")
DEPRECATION_GUIDE_URL = "https://kubernetes.io/docs/reference/using-api/deprecation-guide/"

_K8S_VERSION_RE = re.compile(r"^v?(\d+)\.(\d+)(?:\.(\d+))?(?:[-+].*)?$")

K8sVersion = tuple[int, int, int]


@dataclass(frozen=True)
class K8sDeprecation:
    """One deprecated or removed Kubernetes API version + Kind entry."""

    api_version: str
    kind: str
    deprecated_in: str
    removed_in: str
    replacement_api: str
    replacement_available_in: str = ""
    source_url: str = DEPRECATION_GUIDE_URL


def parse_k8s_version(version: str) -> K8sVersion:
    """Parse a Kubernetes version like ``1.31`` or ``v1.31.0`` into ``(major, minor, patch)``."""
    match = _K8S_VERSION_RE.match(version.strip())
    if not match:
        raise ValueError(f"Invalid Kubernetes version: {version!r}")
    major = int(match.group(1))
    minor = int(match.group(2))
    patch = int(match.group(3)) if match.group(3) is not None else 0
    return (major, minor, patch)


@lru_cache(maxsize=4)
def _load_cached(resolved_path: str) -> tuple[K8sDeprecation, ...]:
    raw = json.loads(Path(resolved_path).read_text(encoding="utf-8"))
    entries = raw.get("entries", []) if isinstance(raw, dict) else raw
    result: list[K8sDeprecation] = []
    for item in entries:
        result.append(
            K8sDeprecation(
                api_version=str(item["api_version"]),
                kind=str(item["kind"]),
                deprecated_in=str(item.get("deprecated_in") or ""),
                removed_in=str(item.get("removed_in") or ""),
                replacement_api=str(item.get("replacement_api") or ""),
                replacement_available_in=str(item.get("replacement_available_in") or ""),
            )
        )
    return tuple(result)


def load_k8s_deprecations(data_path: Path | None = None) -> list[K8sDeprecation]:
    """Load the static Kubernetes API deprecation catalog."""
    path = (data_path or DEFAULT_DATA_PATH).resolve()
    return list(_load_cached(str(path)))


def get_removed_apis(
    target_version: str,
    *,
    include_lists: bool = False,
    data_path: Path | None = None,
) -> list[K8sDeprecation]:
    """Return Kubernetes APIs removed on or before ``target_version``."""
    target = parse_k8s_version(target_version)
    removed: list[K8sDeprecation] = []
    for entry in load_k8s_deprecations(data_path):
        if not include_lists and entry.kind.endswith("List"):
            continue
        if not entry.removed_in:
            continue
        if parse_k8s_version(entry.removed_in) <= target:
            removed.append(entry)
    return removed


def get_deprecated_apis(
    target_version: str,
    *,
    include_lists: bool = False,
    include_removed: bool = True,
    data_path: Path | None = None,
) -> list[K8sDeprecation]:
    """Return Kubernetes APIs deprecated on or before ``target_version``."""
    target = parse_k8s_version(target_version)
    deprecated: list[K8sDeprecation] = []
    for entry in load_k8s_deprecations(data_path):
        if not include_lists and entry.kind.endswith("List"):
            continue
        if not entry.deprecated_in:
            continue
        if parse_k8s_version(entry.deprecated_in) > target:
            continue
        if (
            not include_removed
            and entry.removed_in
            and parse_k8s_version(entry.removed_in) <= target
        ):
            continue
        deprecated.append(entry)
    return deprecated


def find_deprecation(
    api_version: str,
    kind: str,
    *,
    target_version: str | None = None,
    data_path: Path | None = None,
) -> K8sDeprecation | None:
    """Look up a deprecation/removal entry by ``api_version`` and ``kind``."""
    target = parse_k8s_version(target_version) if target_version is not None else None
    for entry in load_k8s_deprecations(data_path):
        if entry.api_version == api_version and entry.kind == kind:
            if target is None:
                return entry
            is_removed = bool(entry.removed_in) and parse_k8s_version(entry.removed_in) <= target
            is_deprecated = (
                bool(entry.deprecated_in) and parse_k8s_version(entry.deprecated_in) <= target
            )
            if is_removed or is_deprecated:
                return entry
    return None
