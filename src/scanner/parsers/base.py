"""Shared location and snippet helpers for scanner parsers."""

from dataclasses import dataclass
from pathlib import Path

IGNORED_DIRS = frozenset({".git", ".terraform", ".venv", "venv", "node_modules", "__pycache__"})


@dataclass(frozen=True)
class ParsedItem:
    """Base location fields returned by every scanner parser."""

    file_path: str
    line_start: int
    line_end: int
    snippet: str

    @property
    def line(self) -> int:
        """Primary 1-based line number for convenience."""
        return self.line_start


def extract_snippet(lines: list[str], line_start: int, line_end: int) -> str:
    """Return 1-based inclusive line range ``[line_start, line_end]`` joined cleanly."""
    if not lines:
        return ""
    start_idx = max(0, line_start - 1)
    end_idx = min(len(lines), max(line_start, line_end))
    return "\n".join(lines[start_idx:end_idx])


def iter_repo_files(root: Path) -> list[Path]:
    """Return sorted regular files under ``root``, skipping VCS and cache directories."""
    files: list[Path] = []
    for path in sorted(root.rglob("*")):
        if not path.is_file():
            continue
        rel_parts = path.relative_to(root).parts
        if any(part in IGNORED_DIRS for part in rel_parts):
            continue
        files.append(path)
    return files
