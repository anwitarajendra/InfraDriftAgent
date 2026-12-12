"""GitHub Releases watcher source with ETag caching."""

import os
from collections.abc import MutableMapping
from dataclasses import dataclass

import httpx

API = "https://api.github.com"
DEFAULT_HEADERS = {
    "Accept": "application/vnd.github+json",
    "X-GitHub-Api-Version": "2022-11-28",
    "User-Agent": "InfraDriftAgent-Watcher",
}


@dataclass(frozen=True)
class GitHubRelease:
    """Normalized subset of a GitHub Release payload."""

    repo: str
    tag_name: str
    name: str
    body: str
    html_url: str
    published_at: str | None = None
    prerelease: bool = False


@dataclass(frozen=True)
class ReleasesFetchResult:
    """Result of polling GitHub Releases for a repository."""

    repo: str
    releases: list[GitHubRelease]
    etag: str | None
    not_modified: bool


def _validate_repo(repo: str) -> None:
    parts = repo.split("/")
    if len(parts) != 2 or not parts[0] or not parts[1]:
        raise ValueError(f"Expected 'owner/repo' format, got {repo!r}")


def _parse_releases(
    repo: str,
    payload: list[dict[str, object]],
    *,
    include_prereleases: bool,
) -> list[GitHubRelease]:
    releases: list[GitHubRelease] = []
    for item in payload:
        if bool(item.get("draft")):
            continue
        prerelease = bool(item.get("prerelease"))
        if prerelease and not include_prereleases:
            continue
        tag_name = str(item.get("tag_name") or "")
        if not tag_name:
            continue
        published_raw = item.get("published_at")
        releases.append(
            GitHubRelease(
                repo=repo,
                tag_name=tag_name,
                name=str(item.get("name") or tag_name),
                body=str(item.get("body") or ""),
                html_url=str(item.get("html_url") or ""),
                published_at=str(published_raw) if published_raw is not None else None,
                prerelease=prerelease,
            )
        )
    return releases


def fetch_releases(
    repo: str,
    *,
    etag: str | None = None,
    etag_cache: MutableMapping[str, str] | None = None,
    token: str | None = None,
    per_page: int = 30,
    include_prereleases: bool = False,
    client: httpx.Client | None = None,
) -> ReleasesFetchResult:
    """Fetch releases for ``owner/repo`` using httpx and ETag conditional requests."""
    _validate_repo(repo)

    cached_etag = (
        etag if etag is not None else (etag_cache.get(repo) if etag_cache is not None else None)
    )
    auth_token = token if token is not None else os.environ.get("GITHUB_TOKEN")

    headers = dict(DEFAULT_HEADERS)
    if cached_etag:
        headers["If-None-Match"] = cached_etag
    if auth_token:
        headers["Authorization"] = f"Bearer {auth_token}"

    url = f"{API}/repos/{repo}/releases"
    params = {"per_page": per_page}

    if client is None:
        with httpx.Client(timeout=15) as owned_client:
            response = owned_client.get(url, headers=headers, params=params)
    else:
        response = client.get(url, headers=headers, params=params)

    if response.status_code == 304:
        return ReleasesFetchResult(
            repo=repo,
            releases=[],
            etag=response.headers.get("ETag") or cached_etag,
            not_modified=True,
        )

    response.raise_for_status()
    new_etag = response.headers.get("ETag")
    if new_etag and etag_cache is not None:
        etag_cache[repo] = new_etag

    raw_payload = response.json()
    if not isinstance(raw_payload, list):
        raise ValueError(
            f"Expected list of releases from GitHub API, got {type(raw_payload).__name__}"
        )

    releases = _parse_releases(repo, raw_payload, include_prereleases=include_prereleases)
    return ReleasesFetchResult(
        repo=repo,
        releases=releases,
        etag=new_etag,
        not_modified=False,
    )
