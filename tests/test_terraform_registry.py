from pathlib import Path

import httpx
import pytest

from watcher.sources.terraform_registry import (
    fetch_provider_changes,
    parse_changelog_between,
    parse_semver,
)

WATCHER_FIXTURES = Path(__file__).parent / "fixtures" / "watcher"


def _make_registry_handler(
    *,
    changelog_status: int = 200,
) -> httpx.MockTransport:
    versions_json = (WATCHER_FIXTURES / "terraform_aws_versions.json").read_text(encoding="utf-8")
    provider_json = (WATCHER_FIXTURES / "terraform_aws_provider.json").read_text(encoding="utf-8")
    changelog_md = (WATCHER_FIXTURES / "terraform_aws_changelog.md").read_text(encoding="utf-8")

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if url.endswith("/v1/providers/hashicorp/aws/versions"):
            return httpx.Response(
                200, text=versions_json, headers={"Content-Type": "application/json"}
            )
        if url.endswith("/v1/providers/hashicorp/aws"):
            return httpx.Response(
                200, text=provider_json, headers={"Content-Type": "application/json"}
            )
        if url.endswith("/hashicorp/terraform-provider-aws/HEAD/CHANGELOG.md"):
            if changelog_status == 200:
                return httpx.Response(200, text=changelog_md)
            return httpx.Response(404, text="Not Found")
        if "/repos/hashicorp/terraform-provider-aws/releases" in url:
            return httpx.Response(
                200,
                json=[
                    {
                        "tag_name": "v5.0.0",
                        "name": "v5.0.0",
                        "draft": False,
                        "prerelease": False,
                        "body": "BREAKING: Remove `acl` from `aws_s3_bucket`.",
                    }
                ],
            )
        return httpx.Response(404, text=f"Unexpected URL: {url}")

    return httpx.MockTransport(handler)


def test_fetch_provider_changes_between_two_versions() -> None:
    with httpx.Client(transport=_make_registry_handler()) as client:
        result = fetch_provider_changes(
            "hashicorp/aws",
            from_version="3.76.1",
            to_version="5.0.0",
            client=client,
        )

    assert result.provider == "hashicorp/aws"
    assert result.repo == "hashicorp/terraform-provider-aws"
    assert result.from_version == "3.76.1"
    assert result.to_version == "5.0.0"
    assert result.versions == ["4.0.0", "5.0.0"]
    assert [entry.version for entry in result.entries] == ["4.0.0", "5.0.0"]
    assert "Deprecate inline `acl`" in result.changelog_text
    assert "Remove deprecated `acl` argument" in result.changelog_text
    assert "5.1.0" not in result.changelog_text
    assert "3.76.1" not in result.changelog_text
    assert (
        result.source_url
        == "https://github.com/hashicorp/terraform-provider-aws/blob/HEAD/CHANGELOG.md"
    )


def test_fetch_provider_changes_defaults_to_latest_stable_version() -> None:
    with httpx.Client(transport=_make_registry_handler()) as client:
        result = fetch_provider_changes("hashicorp/aws", from_version="4.0.0", client=client)

    assert result.to_version == "5.1.0"
    assert result.versions == ["5.0.0", "5.1.0"]
    assert [entry.version for entry in result.entries] == ["5.0.0", "5.1.0"]


def test_fetch_provider_changes_falls_back_to_github_releases() -> None:
    with httpx.Client(transport=_make_registry_handler(changelog_status=404)) as client:
        result = fetch_provider_changes(
            "hashicorp/aws",
            from_version="3.76.1",
            to_version="5.0.0",
            client=client,
        )

    assert [entry.version for entry in result.entries] == ["5.0.0"]
    assert "Remove `acl`" in result.changelog_text
    assert result.source_url == "https://github.com/hashicorp/terraform-provider-aws/releases"


def test_semver_and_changelog_range_edge_cases() -> None:
    assert parse_semver("5.0.0-rc1") < parse_semver("5.0.0")
    changelog_md = (WATCHER_FIXTURES / "terraform_aws_changelog.md").read_text(encoding="utf-8")
    assert parse_changelog_between(changelog_md, "5.0.0", "4.0.0") == []

    with pytest.raises(ValueError, match="namespace/type"):
        fetch_provider_changes("aws", from_version="1.0.0")
