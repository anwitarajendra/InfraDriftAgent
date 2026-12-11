"""GitHub App authentication: private key -> JWT -> installation access token."""

import os
import time
from dataclasses import dataclass
from pathlib import Path

import httpx
import jwt

API = "https://api.github.com"
HEADERS = {
    "Accept": "application/vnd.github+json",
    "X-GitHub-Api-Version": "2022-11-28",
}


@dataclass(frozen=True)
class InstallationToken:
    token: str
    expires_at: str


def make_app_jwt(app_id: str, private_key_path: str) -> str:
    """Short-lived JWT that proves we are the app (GitHub allows 10 minutes at most)."""
    now = int(time.time())
    payload = {"iat": now - 60, "exp": now + 9 * 60, "iss": app_id}
    key = Path(private_key_path).read_text()
    return jwt.encode(payload, key, algorithm="RS256")


def get_installation_token(repo: str) -> InstallationToken:
    """Return a 1-hour token for the app's installation on `repo` ("owner/name").

    Reads GITHUB_APP_ID and GITHUB_APP_PRIVATE_KEY_PATH from the environment.
    """
    app_jwt = make_app_jwt(
        os.environ["GITHUB_APP_ID"],
        os.environ["GITHUB_APP_PRIVATE_KEY_PATH"],
    )
    headers = {**HEADERS, "Authorization": f"Bearer {app_jwt}"}
    with httpx.Client(base_url=API, headers=headers, timeout=15) as client:
        response = client.get(f"/repos/{repo}/installation")
        response.raise_for_status()
        installation_id = response.json()["id"]

        response = client.post(f"/app/installations/{installation_id}/access_tokens")
        response.raise_for_status()
        data = response.json()
    return InstallationToken(token=data["token"], expires_at=data["expires_at"])
