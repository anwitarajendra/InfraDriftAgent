"""CLI entry point for ``python -m scanner``."""

import argparse
import json
import sys
from collections.abc import Sequence
from pathlib import Path

from pydantic import TypeAdapter

from common.models import ChangeEvent, ChangeKind, Ecosystem, Finding, Source
from scanner.match import match_events
from watcher.sources.k8s_deprecations import get_removed_apis

_EVENTS_ADAPTER = TypeAdapter(list[ChangeEvent])


def _default_k8s_events(target_version: str) -> list[ChangeEvent]:
    events: list[ChangeEvent] = []
    for entry in get_removed_apis(target_version):
        label = f"{entry.api_version} {entry.kind}".strip()
        replacement = (
            f"use {entry.replacement_api}" if entry.replacement_api else "no direct replacement API"
        )
        events.append(
            ChangeEvent(
                ecosystem=Ecosystem.KUBERNETES,
                source=Source.K8S_DEPRECATIONS,
                name=label,
                from_version=entry.deprecated_in or None,
                to_version=entry.removed_in or target_version,
                kind=ChangeKind.BREAKING,
                notes_text=f"{label} is removed in {entry.removed_in}; {replacement}.",
                source_url=entry.source_url,
            )
        )
    return events


def load_events_file(events_path: Path) -> list[ChangeEvent]:
    """Load a JSON array of :class:`ChangeEvent` objects from disk."""
    raw = events_path.read_text(encoding="utf-8")
    return _EVENTS_ADAPTER.validate_json(raw)


def scan_repo(
    repo_path: Path,
    *,
    events_path: Path | None = None,
    k8s_version: str = "1.31",
) -> list[Finding]:
    """Scan ``repo_path`` against events from ``events_path`` or built-in K8s deprecations."""
    events = load_events_file(events_path) if events_path else _default_k8s_events(k8s_version)
    return match_events(repo_path, events)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="scanner",
        description="Scan an infrastructure repository for drift and breaking upgrade usages.",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    scan_parser = subparsers.add_parser("scan", help="Scan a repository directory")
    scan_parser.add_argument("repo", type=Path, help="Path to the target repository")
    scan_parser.add_argument(
        "--events",
        type=Path,
        default=None,
        help="Optional JSON file containing a list of ChangeEvent objects",
    )
    scan_parser.add_argument(
        "--k8s-version",
        default="1.31",
        help="Target Kubernetes version for built-in deprecation checks (default: 1.31)",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(list(argv) if argv is not None else None)

    if args.command == "scan":
        repo_path: Path = args.repo
        if not repo_path.is_dir():
            print(f"Error: repository directory not found: {repo_path}", file=sys.stderr)
            return 2
        if args.events is not None and not args.events.is_file():
            print(f"Error: events file not found: {args.events}", file=sys.stderr)
            return 2

        findings = scan_repo(
            repo_path,
            events_path=args.events,
            k8s_version=args.k8s_version,
        )
        payload = [f.model_dump(mode="json") for f in findings]
        print(json.dumps(payload, indent=2))
        return 0

    return 1


if __name__ == "__main__":
    raise SystemExit(main())
