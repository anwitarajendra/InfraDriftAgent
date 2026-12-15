import json

import httpx

from github_app.pr import API, open_pull_request


def fake_github(state: dict) -> httpx.Client:
    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if request.method == "GET" and path.endswith("/pulls"):
            return httpx.Response(200, json=state["open_prs"])
        if request.method == "POST" and path.endswith("/pulls"):
            sent = json.loads(request.content)
            pr = {"number": 7, "html_url": "https://github.com/o/r/pull/7", "body": sent["body"]}
            state["open_prs"].append(pr)
            state["created"] += 1
            return httpx.Response(201, json=pr)
        if request.method == "POST" and "/issues/7/labels" in path:
            state["labels"] = json.loads(request.content)["labels"]
            return httpx.Response(200, json=[])
        if request.method == "POST" and path.endswith("/labels"):
            return httpx.Response(201, json={})
        return httpx.Response(404)

    return httpx.Client(base_url=API, transport=httpx.MockTransport(handler))


def run(state: dict, key: str) -> dict:
    return open_pull_request(
        "unused", "o/r", "drift-agent/x", "fix: thing", "body", key, client=fake_github(state)
    )


def test_creates_pr_with_labels():
    state = {"open_prs": [], "created": 0}
    result = run(state, "k1")
    assert result["created"] is True
    assert state["labels"] == ["drift-agent", "automated"]


def test_same_key_does_not_create_duplicate():
    state = {"open_prs": [], "created": 0}
    run(state, "k1")
    again = run(state, "k1")
    assert again["created"] is False
    assert state["created"] == 1


def test_different_key_creates_new_pr():
    state = {"open_prs": [], "created": 0}
    run(state, "k1")
    assert run(state, "k2")["created"] is True
    assert state["created"] == 2
