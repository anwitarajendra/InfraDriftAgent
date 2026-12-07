# Contributing

Two people work on this repo: Anwita and Jayanth. Every task in the plan is a GitHub issue.

## Workflow

1. Pick your issue from the board. Start from a fresh main: `git switch main`, `git pull`, then `git switch -c <name>/<task-id>-<slug>`, for example `anwita/2.9-github-app-auth` or `jayanth/2.1-releases-source`.
2. Make small commits with a prefix: `feat:`, `fix:`, `docs:`, `test:`, `ci:` or `chore:`.
3. Run `pre-commit install` once after cloning. The hooks run on every commit and catch style problems and committed secrets.
4. Open a PR into `main` with `Closes #<issue>` in the description, so merging closes the issue and moves it to Done.
5. CI must be green before merging. Ask the other person to review anything that changes shared code (`src/common`, the contracts).

## Rules

- Never commit `.env`, keys or tokens. Use `.env.example` to document variables.
- Don't change `docs/CONTRACTS.md` or `src/common/models.py` without both agreeing.
- One branch per task, deleted after merge.
