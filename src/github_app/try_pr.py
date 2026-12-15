"""Manual check: fix one file, push a branch and open a PR (only once)."""

import difflib

from dotenv import load_dotenv

from github_app.auth import get_installation_token
from github_app.pr import find_existing_pr, make_client, open_pull_request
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
KEY = "demo-cronjob-batch-v1"
BRANCH = "drift-agent/cronjob-batch-v1"

if __name__ == "__main__":
    load_dotenv()
    token = get_installation_token(REPO).token
    with make_client(token) as client:
        existing = find_existing_pr(client, REPO, KEY)
    if existing:
        print(f"Already open, nothing to do: {existing['html_url']}")
        raise SystemExit(0)

    with clone_repo(repo_url(REPO), token) as repo:
        old = (repo / FILE).read_bytes().decode("utf-8").splitlines(keepends=True)
        new = [line.replace("batch/v1beta1", "batch/v1") for line in old]
        diff = "".join(difflib.unified_diff(old, new, f"a/{FILE}", f"b/{FILE}"))
        create_branch(repo, BRANCH)
        apply_diff(repo, diff)
        commit_all(repo, "fix: CronJob apiVersion batch/v1beta1 -> batch/v1")
        push_branch(repo, BRANCH, token)

    result = open_pull_request(
        token,
        REPO,
        BRANCH,
        "fix: CronJob apiVersion batch/v1beta1 -> batch/v1",
        "Automated fix by InfraDriftAgent: batch/v1beta1 CronJob was removed in Kubernetes 1.25.",
        KEY,
    )
    print(f"Opened PR #{result['number']}: {result['url']}")
