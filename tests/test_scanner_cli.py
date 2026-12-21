import json
import subprocess
import sys
from pathlib import Path

from pydantic import TypeAdapter

from common.models import Finding
from scanner.cli import main

FINDINGS_ADAPTER = TypeAdapter(list[Finding])


def _write_demo_like_repo(root: Path) -> None:
    (root / "k8s").mkdir()
    (root / "k8s" / "cronjob.yaml").write_text(
        "apiVersion: batch/v1beta1\nkind: CronJob\nmetadata:\n  name: report\n",
        encoding="utf-8",
    )
    (root / "terraform").mkdir()
    (root / "terraform" / "main.tf").write_text(
        (
            "terraform {\n"
            "  required_providers {\n"
            "    aws = {\n"
            '      source  = "hashicorp/aws"\n'
            '      version = "~> 3.76.0"\n'
            "    }\n"
            "  }\n"
            "}\n"
        ),
        encoding="utf-8",
    )
    (root / ".github" / "workflows").mkdir(parents=True)
    (root / ".github" / "workflows" / "ci.yml").write_text(
        "jobs:\n  build:\n    steps:\n      - uses: actions/checkout@v2\n",
        encoding="utf-8",
    )


def test_cli_scan_prints_valid_findings_json(tmp_path: Path, capsys) -> None:
    _write_demo_like_repo(tmp_path)

    exit_code = main(["scan", str(tmp_path)])
    assert exit_code == 0

    stdout = capsys.readouterr().out
    findings = FINDINGS_ADAPTER.validate_json(stdout)
    assert len(findings) == 1
    assert findings[0].file_path == "k8s/cronjob.yaml"
    assert findings[0].current_version == "batch/v1beta1"


def test_cli_scan_with_events_file_and_module_invocation(tmp_path: Path) -> None:
    repo = tmp_path / "demo-repo"
    repo.mkdir()
    _write_demo_like_repo(repo)

    events_file = tmp_path / "events.json"
    events_file.write_text(
        json.dumps(
            [
                {
                    "ecosystem": "kubernetes",
                    "source": "k8s_deprecations",
                    "name": "batch/v1beta1 CronJob",
                    "from_version": "1.21.0",
                    "to_version": "1.25.0",
                    "kind": "breaking",
                    "notes_text": "Use batch/v1.",
                    "source_url": "https://kubernetes.io/docs/reference/using-api/deprecation-guide/",
                },
                {
                    "ecosystem": "terraform",
                    "source": "terraform_registry",
                    "name": "hashicorp/aws",
                    "from_version": "3.76.1",
                    "to_version": "5.0.0",
                    "kind": "breaking",
                    "notes_text": "Remove acl from aws_s3_bucket.",
                    "source_url": "https://github.com/hashicorp/terraform-provider-aws/blob/HEAD/CHANGELOG.md",
                },
                {
                    "ecosystem": "github_actions",
                    "source": "github_releases",
                    "name": "actions/checkout",
                    "from_version": None,
                    "to_version": "v4.2.0",
                    "kind": "breaking",
                    "notes_text": "Requires Node 20.",
                    "source_url": "https://github.com/actions/checkout/releases/tag/v4.2.0",
                },
            ]
        ),
        encoding="utf-8",
    )

    proc = subprocess.run(
        [sys.executable, "-m", "scanner", "scan", str(repo), "--events", str(events_file)],
        capture_output=True,
        text=True,
        check=True,
    )
    findings = FINDINGS_ADAPTER.validate_json(proc.stdout)
    assert len(findings) == 3
    assert {f.file_path for f in findings} == {
        ".github/workflows/ci.yml",
        "k8s/cronjob.yaml",
        "terraform/main.tf",
    }


def test_cli_scan_missing_repo_returns_error(tmp_path: Path, capsys) -> None:
    exit_code = main(["scan", str(tmp_path / "does-not-exist")])
    assert exit_code == 2
    assert "not found" in capsys.readouterr().err
