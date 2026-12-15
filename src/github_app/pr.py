"""Open pull requests for the agent: labels and duplicate protection."""

import httpx

API = "https://api.github.com"
MARKER = "drift-agent:key="
DEFAULT_LABELS = ["drift-agent", "automated"]


def make_client(token: str) -> httpx.Client:
    return httpx.Client(
        base_url=API,
        headers={
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
            "Authorization": f"Bearer {token}",
        },
        timeout=15,
    )


def marker(key: str) -> str:
    """Hidden HTML comment stored in the PR body so we can recognise our own PRs."""
    return f"<!-- {MARKER}{key} -->"


def find_existing_pr(client: httpx.Client, repo: str, key: str) -> dict | None:
    response = client.get(f"/repos/{repo}/pulls", params={"state": "open", "per_page": 100})
    response.raise_for_status()
    for pr in response.json():
        if marker(key) in (pr.get("body") or ""):
            return pr
    return None


def ensure_labels(client: httpx.Client, repo: str, labels: list[str]) -> None:
    for name in labels:
        response = client.post(f"/repos/{repo}/labels", json={"name": name, "color": "1d76db"})
        if response.status_code not in (201, 422):  # 422 means it already exists
            response.raise_for_status()


def open_pull_request(
    token: str,
    repo: str,
    head: str,
    title: str,
    body: str,
    key: str,
    base: str = "main",
    labels: list[str] | None = None,
    client: httpx.Client | None = None,
) -> dict:
    """Open a PR from `head` into `base`, unless one for `key` is already open."""
    owns_client = client is None
    http = client or make_client(token)
    try:
        existing = find_existing_pr(http, repo, key)
        if existing:
            return {"number": existing["number"], "url": existing["html_url"], "created": False}

        response = http.post(
            f"/repos/{repo}/pulls",
            json={"title": title, "head": head, "base": base, "body": f"{body}\n\n{marker(key)}"},
        )
        response.raise_for_status()
        pr = response.json()

        names = labels or DEFAULT_LABELS
        ensure_labels(http, repo, names)
        http.post(
            f"/repos/{repo}/issues/{pr['number']}/labels", json={"labels": names}
        ).raise_for_status()
        return {"number": pr["number"], "url": pr["html_url"], "created": True}
    finally:
        if owns_client:
            http.close()
