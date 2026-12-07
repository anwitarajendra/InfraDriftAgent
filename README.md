# InfraDriftAgent

An agent that detects breaking infrastructure upgrades (Terraform providers, Kubernetes APIs, Helm charts, GitHub Actions), generates a fix, validates it in a sandbox, and opens a pull request with signed evidence.

Status: early development. Built by Anwita and Jayanth.

## Setup

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate    Mac/Linux: source .venv/bin/activate
pip install -e ".[dev]"
pre-commit install
make doctor
```

`make doctor` checks that all required CLI tools are installed.

## Layout

- `src/` agent code, one folder per component (watcher, scanner, patcher, validator, github_app, orchestrator, evidence, common)
- `policies/` OPA/Rego guardrails
- `dashboard/` run history UI
- `docs/` design notes
- `scripts/` helper scripts
