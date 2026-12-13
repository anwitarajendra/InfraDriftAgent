"""Manual check: log in, clone the demo repo, fix one file on a new branch, push it."""

import difflib
import time

from dotenv import load_dotenv

from github_app.auth import get_installation_token
from github_app.repo import (
    apply_diff,
    clone_repo,
    commit_all,
    create_branch,
    push_branch,
    repo_url,
)

REPO = "anwitarajendra/infra-drift-demo"
FILE = "k8s/cronjob.yaml"

if __name__ == "__main__":
    load_dotenv()
    token = get_installation_token(REPO).token
    branch = f"drift-agent/test-{int(time.time())}"
    with clone_repo(repo_url(REPO), token) as repo:
        old = (repo / FILE).read_bytes().decode("utf-8").splitlines(keepends=True)
        new = [line.replace("batch/v1beta1", "batch/v1") for line in old]
        diff = "".join(difflib.unified_diff(old, new, f"a/{FILE}", f"b/{FILE}"))
        create_branch(repo, branch)
        apply_diff(repo, diff)
        commit_all(repo, "fix: CronJob apiVersion batch/v1beta1 -> batch/v1")
        push_branch(repo, branch, token)
    print(f"Pushed {branch} to {REPO}")
