"""Helm chart repository watcher source (Chart.yaml + repo index.yaml)."""

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import httpx
import yaml

_SEMVER_RE = re.compile(r"^v?(\d+)\.(\d+)\.(\d+)(?:-([0-9A-Za-z.-]+))?(?:\+.*)?$")
_GH_RELEASE_DL_RE = re.compile(r"^/([^/]+/[^/]+)/releases/download/([^/]+)/")

SemVerKey = tuple[int, int, int, int, str]


@dataclass(frozen=True)
class ChartDependency:
    """One chart dependency declared in Chart.yaml."""

    name: str
    version: str
    repository: str


@dataclass(frozen=True)
class ChartMetadata:
    """Parsed metadata from a local Chart.yaml file."""

    name: str
    version: str
    app_version: str | None = None
    dependencies: tuple[ChartDependency, ...] = ()


@dataclass(frozen=True)
class HelmChartRelease:
    """One newer chart release found in a Helm repository index.yaml."""

    name: str
    version: str
    app_version: str | None
    created: str | None
    notes_text: str
    release_notes_url: str


@dataclass(frozen=True)
class HelmChangesResult:
    """Newer chart versions and release notes link for a Helm chart."""

    chart: str
    repo_url: str
    current_version: str
    latest_version: str | None
    newer_versions: list[HelmChartRelease]
    release_notes_url: str


def _parse_semver(version: str) -> SemVerKey:
    match = _SEMVER_RE.match(version.strip())
    if not match:
        raise ValueError(f"Invalid semantic version: {version!r}")
    major, minor, patch = int(match.group(1)), int(match.group(2)), int(match.group(3))
    prerelease = match.group(4)
    is_stable = 1 if prerelease is None else 0
    return (major, minor, patch, is_stable, prerelease or "")


def parse_chart_yaml(content: str) -> ChartMetadata:
    """Parse ``Chart.yaml`` text into :class:`ChartMetadata`."""
    data = yaml.safe_load(content)
    if not isinstance(data, dict):
        raise ValueError("Chart.yaml must parse to a YAML mapping")

    name = str(data.get("name") or "").strip()
    version = str(data.get("version") or "").strip()
    if not name or not version:
        raise ValueError("Chart.yaml must define both 'name' and 'version'")

    raw_app_ver = data.get("appVersion")
    app_version = str(raw_app_ver).strip() if raw_app_ver is not None else None

    deps: list[ChartDependency] = []
    raw_deps = data.get("dependencies") or []
    if isinstance(raw_deps, list):
        for dep in raw_deps:
            if not isinstance(dep, dict):
                continue
            dep_name = str(dep.get("name") or "").strip()
            dep_ver = str(dep.get("version") or "").strip()
            dep_repo = str(dep.get("repository") or "").strip()
            if dep_name and dep_ver and dep_repo:
                deps.append(ChartDependency(name=dep_name, version=dep_ver, repository=dep_repo))

    return ChartMetadata(
        name=name,
        version=version,
        app_version=app_version,
        dependencies=tuple(deps),
    )


def read_chart_yaml(chart_path: Path | str) -> ChartMetadata:
    """Read and parse a ``Chart.yaml`` file from disk."""
    path = Path(chart_path)
    return parse_chart_yaml(path.read_text(encoding="utf-8"))


def _extract_release_notes_url(entry: dict[str, Any], repo_url: str) -> str:
    annotations = entry.get("annotations")
    if isinstance(annotations, dict):
        for key in ("artifacthub.io/links", "release-notes", "changelog"):
            raw_links = annotations.get(key)
            if isinstance(raw_links, str):
                # artifacthub.io/links is often a YAML-encoded list of {name, url}
                try:
                    parsed_links = yaml.safe_load(raw_links)
                except yaml.YAMLError:
                    parsed_links = None
                if isinstance(parsed_links, list):
                    for link in parsed_links:
                        if isinstance(link, dict):
                            link_name = str(link.get("name") or "").lower()
                            link_url = str(link.get("url") or "").strip()
                            if link_url and any(
                                word in link_name for word in ("changelog", "release", "notes")
                            ):
                                return link_url
                elif raw_links.startswith(("http://", "https://")):
                    return raw_links

    urls = entry.get("urls")
    if isinstance(urls, list):
        for pkg_url in urls:
            if isinstance(pkg_url, str):
                parsed = urlparse(pkg_url.strip())
                if parsed.netloc.lower() == "github.com":
                    match = _GH_RELEASE_DL_RE.match(parsed.path)
                    if match:
                        return f"https://github.com/{match.group(1)}/releases/tag/{match.group(2)}"

    sources = entry.get("sources")
    if isinstance(sources, list):
        for src in sources:
            if isinstance(src, str) and src.startswith(("http://", "https://")):
                return src.strip()

    home = entry.get("home")
    if isinstance(home, str) and home.startswith(("http://", "https://")):
        return home.strip()

    return f"{repo_url.rstrip('/')}/index.yaml"


def _extract_notes_text(entry: dict[str, Any]) -> str:
    annotations = entry.get("annotations")
    if isinstance(annotations, dict):
        changes = annotations.get("artifacthub.io/changes")
        if isinstance(changes, str) and changes.strip():
            return changes.strip()
    description = entry.get("description")
    return str(description).strip() if description else ""


def fetch_repo_index(
    repo_url: str,
    *,
    client: httpx.Client | None = None,
) -> dict[str, Any]:
    """Fetch and parse ``index.yaml`` from a Helm chart repository."""
    if not repo_url.startswith(("http://", "https://")):
        raise ValueError(f"Expected http(s) Helm repository URL, got {repo_url!r}")
    index_url = f"{repo_url.rstrip('/')}/index.yaml"

    if client is None:
        with httpx.Client(timeout=20, follow_redirects=True) as owned_client:
            response = owned_client.get(index_url)
    else:
        response = client.get(index_url)

    response.raise_for_status()
    data = yaml.safe_load(response.text)
    if not isinstance(data, dict):
        raise ValueError(f"Expected YAML mapping in {index_url}, got {type(data).__name__}")
    return data


def fetch_newer_chart_versions(
    chart_name: str,
    current_version: str,
    repo_url: str,
    *,
    include_prereleases: bool = False,
    client: httpx.Client | None = None,
) -> HelmChangesResult:
    """Query ``repo_url/index.yaml`` and return versions newer than ``current_version``."""
    if not chart_name.strip():
        raise ValueError("chart_name must not be empty")
    current_key = _parse_semver(current_version)

    index_data = fetch_repo_index(repo_url, client=client)
    entries_map = index_data.get("entries")
    if not isinstance(entries_map, dict):
        entries_map = {}

    raw_entries = entries_map.get(chart_name) or []
    if not isinstance(raw_entries, list):
        raw_entries = []

    newer: list[HelmChartRelease] = []
    for entry in raw_entries:
        if not isinstance(entry, dict):
            continue
        ver = str(entry.get("version") or "").strip()
        if not ver:
            continue
        try:
            ver_key = _parse_semver(ver)
        except ValueError:
            continue
        if not include_prereleases and ver_key[3] == 0:
            continue
        if ver_key <= current_key:
            continue

        raw_app_ver = entry.get("appVersion")
        raw_created = entry.get("created")
        newer.append(
            HelmChartRelease(
                name=chart_name,
                version=ver,
                app_version=str(raw_app_ver).strip() if raw_app_ver is not None else None,
                created=str(raw_created).strip() if raw_created is not None else None,
                notes_text=_extract_notes_text(entry),
                release_notes_url=_extract_release_notes_url(entry, repo_url),
            )
        )

    newer.sort(key=lambda item: _parse_semver(item.version))
    latest_release = newer[-1] if newer else None
    return HelmChangesResult(
        chart=chart_name,
        repo_url=repo_url.rstrip("/"),
        current_version=current_version.lstrip("v"),
        latest_version=latest_release.version if latest_release else None,
        newer_versions=newer,
        release_notes_url=(
            latest_release.release_notes_url
            if latest_release
            else f"{repo_url.rstrip('/')}/index.yaml"
        ),
    )


def check_chart_updates(
    chart_path: Path | str,
    repo_url: str | None = None,
    *,
    include_prereleases: bool = False,
    client: httpx.Client | None = None,
) -> list[HelmChangesResult]:
    """Read ``Chart.yaml`` and check for newer versions in its repo or dependencies."""
    metadata = read_chart_yaml(chart_path)
    results: list[HelmChangesResult] = []

    if repo_url is not None:
        results.append(
            fetch_newer_chart_versions(
                metadata.name,
                metadata.version,
                repo_url,
                include_prereleases=include_prereleases,
                client=client,
            )
        )

    for dep in metadata.dependencies:
        if not dep.repository.startswith(("http://", "https://")):
            continue
        try:
            _parse_semver(dep.version)
        except ValueError:
            # Skip unpinned range constraints like ">=58.0.0" if non-exact.
            continue
        results.append(
            fetch_newer_chart_versions(
                dep.name,
                dep.version,
                dep.repository,
                include_prereleases=include_prereleases,
                client=client,
            )
        )

    return results
