from pathlib import Path

import httpx
import pytest

from watcher.sources.github_releases import fetch_releases

FIXTURE = Path(__file__).parent / "fixtures" / "watcher" / "github_releases.json"


def test_fetch_releases_with_recorded_fixture_and_etag_cache() -> None:
    recorded_json = FIXTURE.read_text(encoding="utf-8")
    seen_if_none_match: list[str | None] = []

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/repos/actions/checkout/releases"
        if_none_match = request.headers.get("If-None-Match")
        seen_if_none_match.append(if_none_match)
        if if_none_match == 'W/"release-etag-1"':
            return httpx.Response(304, headers={"ETag": 'W/"release-etag-1"'})
        return httpx.Response(
            200,
            text=recorded_json,
            headers={"ETag": 'W/"release-etag-1"', "Content-Type": "application/json"},
        )

    cache: dict[str, str] = {}
    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        first = fetch_releases("actions/checkout", etag_cache=cache, client=client)
        second = fetch_releases("actions/checkout", etag_cache=cache, client=client)

    assert seen_if_none_match == [None, 'W/"release-etag-1"']
    assert first.not_modified is False
    assert first.etag == 'W/"release-etag-1"'
    assert cache["actions/checkout"] == 'W/"release-etag-1"'
    assert [r.tag_name for r in first.releases] == ["v4.2.0", "v4.1.7"]
    assert first.releases[0].html_url == "https://github.com/actions/checkout/releases/tag/v4.2.0"
    assert "Node 20" in first.releases[0].body

    assert second.not_modified is True
    assert second.releases == []
    assert second.etag == 'W/"release-etag-1"'


def test_fetch_releases_include_prereleases() -> None:
    recorded_json = FIXTURE.read_text(encoding="utf-8")

    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            text=recorded_json,
            headers={"Content-Type": "application/json"},
        )

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        result = fetch_releases("actions/checkout", include_prereleases=True, client=client)

    assert [r.tag_name for r in result.releases] == ["v4.2.0", "v4.1.7", "v5.0.0-rc.1"]


def test_fetch_releases_validates_repo_and_raises_http_errors() -> None:
    with pytest.raises(ValueError, match="owner/repo"):
        fetch_releases("invalid-repo")

    def not_found(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(404, json={"message": "Not Found"})

    with httpx.Client(transport=httpx.MockTransport(not_found)) as client:
        with pytest.raises(httpx.HTTPStatusError):
            fetch_releases("actions/does-not-exist", client=client)
