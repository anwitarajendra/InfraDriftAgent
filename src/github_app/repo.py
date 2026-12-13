"""Git operations for the agent: clone, branch, apply a diff, commit, push."""

import base64
import subprocess
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

BOT_NAME = "infra-drift-agent[bot]"
BOT_EMAIL = "infra-drift-agent@users.noreply.github.com"


class GitError(RuntimeError):
    pass


def repo_url(repo: str) -> str:
    """'owner/name' -> HTTPS clone URL."""
    return f"https://github.com/{repo}.git"


def _auth_args(token: str | None) -> list[str]:
    """Pass the token for one command only, so it is never saved in .git/config."""
    if not token:
        return []
    basic = base64.b64encode(f"x-access-token:{token}".encode()).decode()
    return ["-c", f"http.https://github.com/.extraheader=AUTHORIZATION: basic {basic}"]


def git(args: list[str], cwd: Path | None = None, token: str | None = None) -> str:
    cmd = [
        "git",
        *_auth_args(token),
        "-c",
        f"user.name={BOT_NAME}",
        "-c",
        f"user.email={BOT_EMAIL}",
        *args,
    ]
    result = subprocess.run(
        cmd, cwd=cwd, capture_output=True, text=True, encoding="utf-8", errors="replace"
    )
    if result.returncode != 0:
        raise GitError(f"git {args[0]} failed: {result.stderr.strip()}")
    return result.stdout.strip()


@contextmanager
def clone_repo(url: str, token: str | None = None) -> Iterator[Path]:
    """Clone into a temporary folder that is deleted afterwards."""
    with tempfile.TemporaryDirectory(prefix="drift-", ignore_cleanup_errors=True) as tmp:
        dest = Path(tmp) / "repo"
        # autocrlf off so patches made with LF line endings apply on Windows too
        git(["clone", "--quiet", "--config", "core.autocrlf=false", url, str(dest)], token=token)
        yield dest


def create_branch(path: Path, name: str) -> None:
    git(["switch", "-c", name], cwd=path)


def apply_diff(path: Path, diff: str) -> None:
    """Apply a unified diff. It is checked first, so a bad patch changes nothing."""
    patch = path / ".drift.patch"
    patch.write_text(diff, encoding="utf-8", newline="\n")
    try:
        git(["apply", "--check", str(patch)], cwd=path)
        git(["apply", str(patch)], cwd=path)
    finally:
        patch.unlink(missing_ok=True)


def commit_all(path: Path, message: str) -> bool:
    """Commit everything. Returns False if there was nothing to commit."""
    git(["add", "-A"], cwd=path)
    if not git(["status", "--porcelain"], cwd=path):
        return False
    git(["commit", "--quiet", "-m", message], cwd=path)
    return True


def push_branch(path: Path, branch: str, token: str | None = None) -> None:
    git(["push", "--quiet", "origin", branch], cwd=path, token=token)
