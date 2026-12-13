"""Terraform / OpenTofu Registry watcher source and provider changelog parser."""

import os
import re
from dataclasses import dataclass
from urllib.parse import urlparse

import httpx

DEFAULT_REGISTRY_URL = "https://registry.terraform.io"
RAW_GITHUB_URL = "https://raw.githubusercontent.com"
GITHUB_API_URL = "https://api.github.com"

_SEMVER_RE = re.compile(r"^v?(\d+)\.(\d+)\.(\d+)(?:-([0-9A-Za-z.-]+))?(?:\+.*)?$")
_CHANGELOG_HEADING_RE = re.compile(
    r"^#{1,3}\s+\[?v?(\d+\.\d+\.\d+(?:-[0-9A-Za-z.-]+)?)\]?(?:\s|$|\()"
)

SemVerKey = tuple[int, int, int, int, str]


@dataclass(frozen=True)
class ChangelogEntry:
    """One version section extracted from a provider changelog."""

    version: str
    heading: str
    body: str


@dataclass(frozen=True)
class ProviderChangesResult:
    """Versions and changelog notes between two Terraform provider releases."""

    provider: str
    repo: str
    from_version: str
    to_version: str
    versions: list[str]
    entries: list[ChangelogEntry]
    changelog_text: str
    source_url: str


def _validate_provider(provider: str) -> tuple[str, str]:
    parts = provider.split("/")
    if len(parts) != 2 or not parts[0] or not parts[1]:
        raise ValueError(f"Expected 'namespace/type' provider format, got {provider!r}")
    return parts[0], parts[1]


def parse_semver(version: str) -> SemVerKey:
    """Parse a semantic version into a sortable tuple (stable > prerelease)."""
    match = _SEMVER_RE.match(version.strip())
    if not match:
        raise ValueError(f"Invalid semantic version: {version!r}")
    major, minor, patch = int(match.group(1)), int(match.group(2)), int(match.group(3))
    prerelease = match.group(4)
    # Stable releases (1) sort after prereleases (0) for the same major.minor.patch.
    is_stable = 1 if prerelease is None else 0
    return (major, minor, patch, is_stable, prerelease or "")


def is_prerelease(version: str) -> bool:
    """Return True if the semantic version carries a prerelease suffix."""
    return parse_semver(version)[3] == 0


def _extract_github_repo(source_url: str) -> str:
    parsed = urlparse(source_url.strip())
    if parsed.netloc.lower() != "github.com":
        raise ValueError(f"Unsupported provider source repository URL: {source_url!r}")
    path = parsed.path.strip("/")
    if path.endswith(".git"):
        path = path[:-4]
    parts = path.split("/")
    if len(parts) < 2 or not parts[0] or not parts[1]:
        raise ValueError(f"Could not extract owner/repo from URL: {source_url!r}")
    return f"{parts[0]}/{parts[1]}"


def parse_changelog_between(
    changelog_text: str,
    from_version: str,
    to_version: str,
    *,
    include_prereleases: bool = False,
) -> list[ChangelogEntry]:
    """Extract changelog entries for versions strictly after ``from_version`` up to ``to_version``."""
    low = parse_semver(from_version)
    high = parse_semver(to_version)
    if high <= low:
        return []

    sections: list[tuple[str, str, list[str]]] = []
    current_version: str | None = None
    current_heading = ""
    current_lines: list[str] = []

    for line in changelog_text.splitlines():
        match = _CHANGELOG_HEADING_RE.match(line.strip())
        if match:
            if current_version is not None:
                sections.append((current_version, current_heading, current_lines))
            current_version = match.group(1)
            current_heading = line.strip()
            current_lines = []
        elif current_version is not None:
            current_lines.append(line)

    if current_version is not None:
        sections.append((current_version, current_heading, current_lines))

    matched: list[ChangelogEntry] = []
    for ver, heading, lines in sections:
        try:
            key = parse_semver(ver)
        except ValueError:
            continue
        if not include_prereleases and key[3] == 0:
            continue
        if low < key <= high:
            matched.append(
                ChangelogEntry(
                    version=ver,
                    heading=heading,
                    body="\n".join(lines).strip(),
                )
            )

    matched.sort(key=lambda entry: parse_semver(entry.version))
    return matched


def fetch_provider_versions(
    provider: str,
    *,
    registry_url: str = DEFAULT_REGISTRY_URL,
    include_prereleases: bool = False,
    client: httpx.Client | None = None,
) -> list[str]:
    """Fetch available versions for ``namespace/type`` sorted ascending."""
    namespace, provider_type = _validate_provider(provider)
    url = f"{registry_url.rstrip('/')}/v1/providers/{namespace}/{provider_type}/versions"

    if client is None:
        with httpx.Client(timeout=15) as owned_client:
            response = owned_client.get(url)
    else:
        response = client.get(url)

    response.raise_for_status()
    raw_versions = response.json().get("versions", [])
    versions: list[str] = []
    for item in raw_versions:
        ver = str(item.get("version") or "").strip()
        if not ver:
            continue
        try:
            if not include_prereleases and is_prerelease(ver):
                continue
            parse_semver(ver)
        except ValueError:
            continue
        versions.append(ver)

    versions.sort(key=parse_semver)
    return versions


def resolve_provider_repo(
    provider: str,
    *,
    registry_url: str = DEFAULT_REGISTRY_URL,
    client: httpx.Client | None = None,
) -> str:
    """Resolve the upstream GitHub ``owner/repo`` from Terraform Registry metadata."""
    namespace, provider_type = _validate_provider(provider)
    url = f"{registry_url.rstrip('/')}/v1/providers/{namespace}/{provider_type}"

    if client is None:
        with httpx.Client(timeout=15) as owned_client:
            response = owned_client.get(url)
    else:
        response = client.get(url)

    response.raise_for_status()
    source = str(response.json().get("source") or "")
    return _extract_github_repo(source)


def _fetch_changelog_entries(
    repo: str,
    from_version: str,
    to_version: str,
    *,
    include_prereleases: bool,
    token: str | None,
    client: httpx.Client,
) -> tuple[list[ChangelogEntry], str]:
    changelog_url = f"{RAW_GITHUB_URL}/{repo}/HEAD/CHANGELOG.md"
    headers: dict[str, str] = {"User-Agent": "InfraDriftAgent-Watcher"}
    auth_token = token if token is not None else os.environ.get("GITHUB_TOKEN")
    if auth_token:
        headers["Authorization"] = f"Bearer {auth_token}"

    resp = client.get(changelog_url, headers=headers)
    if resp.status_code == 200 and resp.text.strip():
        entries = parse_changelog_between(
            resp.text,
            from_version,
            to_version,
            include_prereleases=include_prereleases,
        )
        return entries, f"https://github.com/{repo}/blob/HEAD/CHANGELOG.md"

    # Fallback to GitHub Releases API when CHANGELOG.md is absent.
    releases_url = f"{GITHUB_API_URL}/repos/{repo}/releases"
    api_headers = {
        **headers,
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    rel_resp = client.get(releases_url, headers=api_headers, params={"per_page": 50})
    rel_resp.raise_for_status()
    low = parse_semver(from_version)
    high = parse_semver(to_version)
    entries = []
    for item in rel_resp.json():
        if item.get("draft"):
            continue
        tag = str(item.get("tag_name") or "").lstrip("v")
        if not tag:
            continue
        try:
            key = parse_semver(tag)
        except ValueError:
            continue
        if not include_prereleases and key[3] == 0:
            continue
        if low < key <= high:
            entries.append(
                ChangelogEntry(
                    version=tag,
                    heading=f"## {item.get('name') or tag}",
                    body=str(item.get("body") or "").strip(),
                )
            )
    entries.sort(key=lambda entry: parse_semver(entry.version))
    return entries, f"https://github.com/{repo}/releases"


def fetch_provider_changes(
    provider: str,
    from_version: str,
    to_version: str | None = None,
    *,
    repo: str | None = None,
    registry_url: str = DEFAULT_REGISTRY_URL,
    include_prereleases: bool = False,
    token: str | None = None,
    client: httpx.Client | None = None,
) -> ProviderChangesResult:
    """Fetch provider versions from the registry and changelog notes between two versions."""
    _validate_provider(provider)
    from_key = parse_semver(from_version)

    def _run(http_client: httpx.Client) -> ProviderChangesResult:
        all_versions = fetch_provider_versions(
            provider,
            registry_url=registry_url,
            include_prereleases=include_prereleases,
            client=http_client,
        )
        if not all_versions and to_version is None:
            raise ValueError(f"No versions found in registry for provider {provider!r}")

        target_version = to_version if to_version is not None else all_versions[-1]
        to_key = parse_semver(target_version)

        in_range = [v for v in all_versions if from_key < parse_semver(v) <= to_key]
        provider_repo = (
            repo
            if repo is not None
            else resolve_provider_repo(provider, registry_url=registry_url, client=http_client)
        )

        if to_key <= from_key:
            return ProviderChangesResult(
                provider=provider,
                repo=provider_repo,
                from_version=from_version.lstrip("v"),
                to_version=target_version.lstrip("v"),
                versions=[],
                entries=[],
                changelog_text="",
                source_url=f"https://github.com/{provider_repo}/blob/HEAD/CHANGELOG.md",
            )

        entries, source_url = _fetch_changelog_entries(
            provider_repo,
            from_version,
            target_version,
            include_prereleases=include_prereleases,
            token=token,
            client=http_client,
        )
        changelog_text = "\n\n".join(
            f"{entry.heading}\n{entry.body}".strip() for entry in entries if entry.body
        )
        return ProviderChangesResult(
            provider=provider,
            repo=provider_repo,
            from_version=from_version.lstrip("v"),
            to_version=target_version.lstrip("v"),
            versions=in_range,
            entries=entries,
            changelog_text=changelog_text,
            source_url=source_url,
        )

    if client is None:
        with httpx.Client(timeout=15) as owned_client:
            return _run(owned_client)
    return _run(client)
