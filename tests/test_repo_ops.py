import subprocess
from pathlib import Path

import pytest

from github_app.repo import (
    GitError,
    apply_diff,
    clone_repo,
    commit_all,
    create_branch,
    push_branch,
)

DIFF = """--- a/k8s/cron.yaml
+++ b/k8s/cron.yaml
@@ -1 +1 @@
-apiVersion: batch/v1beta1
+apiVersion: batch/v1
"""


def sh(*args, cwd=None):
    subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True)


@pytest.fixture
def remote(tmp_path: Path) -> str:
    seed = tmp_path / "seed"
    (seed / "k8s").mkdir(parents=True)
    (seed / "k8s" / "cron.yaml").write_text("apiVersion: batch/v1beta1\n", newline="\n")
    sh("init", "-b", "main", cwd=seed)
    sh("add", "-A", cwd=seed)
    sh("-c", "user.name=t", "-c", "user.email=t@t", "commit", "-m", "seed", cwd=seed)
    bare = tmp_path / "remote.git"
    sh("clone", "--bare", str(seed), str(bare))
    return str(bare)


def test_clone_branch_patch_commit_push(remote):
    with clone_repo(remote) as repo:
        create_branch(repo, "drift-agent/test")
        apply_diff(repo, DIFF)
        assert commit_all(repo, "fix: update apiVersion") is True
        push_branch(repo, "drift-agent/test")
    shown = subprocess.run(
        ["git", "--git-dir", remote, "show", "drift-agent/test:k8s/cron.yaml"],
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    assert "batch/v1\n" in shown


def test_bad_diff_changes_nothing(remote):
    with clone_repo(remote) as repo:
        with pytest.raises(GitError):
            apply_diff(repo, DIFF.replace("beta1", "beta9"))
        assert commit_all(repo, "noop") is False
