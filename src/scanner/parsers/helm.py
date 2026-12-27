"""Helm Chart.yaml and values.yaml parser returning file, line range, and snippet."""

from dataclasses import dataclass
from pathlib import Path

import yaml

from scanner.parsers.base import ParsedItem, extract_snippet


@dataclass(frozen=True)
class HelmChartDepUsage(ParsedItem):
    """One chart or dependency entry extracted from ``Chart.yaml``."""

    name: str
    version: str
    repository: str | None = None


@dataclass(frozen=True)
class HelmValueUsage(ParsedItem):
    """One leaf value path extracted from a Helm ``values.yaml`` file."""

    key_path: str
    value: str


def _walk_values(
    node: yaml.Node,
    *,
    prefix: str,
    lines: list[str],
    file_path: str,
    out: list[HelmValueUsage],
) -> None:
    if isinstance(node, yaml.MappingNode):
        for k_node, v_node in node.value:
            if not isinstance(k_node, yaml.ScalarNode):
                continue
            key = str(k_node.value)
            next_prefix = f"{prefix}.{key}" if prefix else key
            if isinstance(v_node, yaml.ScalarNode):
                line_start = k_node.start_mark.line + 1
                end_raw = v_node.end_mark.line
                if v_node.end_mark.column > 0:
                    end_raw += 1
                line_end = max(line_start, min(len(lines), end_raw))
                out.append(
                    HelmValueUsage(
                        file_path=file_path,
                        line_start=line_start,
                        line_end=line_end,
                        snippet=extract_snippet(lines, line_start, line_end),
                        key_path=next_prefix,
                        value=str(v_node.value),
                    )
                )
            else:
                _walk_values(
                    v_node,
                    prefix=next_prefix,
                    lines=lines,
                    file_path=file_path,
                    out=out,
                )
    elif isinstance(node, yaml.SequenceNode):
        for idx, item in enumerate(node.value):
            next_prefix = f"{prefix}[{idx}]"
            if isinstance(item, yaml.ScalarNode):
                line_start = item.start_mark.line + 1
                end_raw = item.end_mark.line
                if item.end_mark.column > 0:
                    end_raw += 1
                line_end = max(line_start, min(len(lines), end_raw))
                out.append(
                    HelmValueUsage(
                        file_path=file_path,
                        line_start=line_start,
                        line_end=line_end,
                        snippet=extract_snippet(lines, line_start, line_end),
                        key_path=next_prefix,
                        value=str(item.value),
                    )
                )
            else:
                _walk_values(
                    item,
                    prefix=next_prefix,
                    lines=lines,
                    file_path=file_path,
                    out=out,
                )


def parse_helm_values(content: str, file_path: str) -> list[HelmValueUsage]:
    """Parse a Helm ``values.yaml`` file into key paths with exact lines and snippets."""
    lines = content.splitlines()
    try:
        doc = yaml.compose(content)
    except yaml.YAMLError:
        return []
    if not isinstance(doc, yaml.MappingNode):
        return []

    usages: list[HelmValueUsage] = []
    _walk_values(doc, prefix="", lines=lines, file_path=file_path, out=usages)
    return usages


def parse_helm_chart(content: str, file_path: str) -> list[HelmChartDepUsage]:
    """Parse ``Chart.yaml`` dependencies (with exact line range and snippet)."""
    lines = content.splitlines()
    try:
        doc = yaml.compose(content)
    except yaml.YAMLError:
        return []
    if not isinstance(doc, yaml.MappingNode):
        return []

    usages: list[HelmChartDepUsage] = []
    for k_node, v_node in doc.value:
        if (
            not isinstance(k_node, yaml.ScalarNode)
            or k_node.value != "dependencies"
            or not isinstance(v_node, yaml.SequenceNode)
        ):
            continue
        for item in v_node.value:
            if not isinstance(item, yaml.MappingNode):
                continue
            fields: dict[str, str] = {}
            for dk, dv in item.value:
                if isinstance(dk, yaml.ScalarNode) and isinstance(dv, yaml.ScalarNode):
                    fields[str(dk.value)] = str(dv.value)
            name = fields.get("name", "").strip()
            version = fields.get("version", "").strip()
            if not name or not version:
                continue
            line_start = item.start_mark.line + 1
            end_raw = item.end_mark.line
            if item.end_mark.column > 0:
                end_raw += 1
            line_end = max(line_start, min(len(lines), end_raw))
            usages.append(
                HelmChartDepUsage(
                    file_path=file_path,
                    line_start=line_start,
                    line_end=line_end,
                    snippet=extract_snippet(lines, line_start, line_end),
                    name=name,
                    version=version,
                    repository=fields.get("repository", "").strip() or None,
                )
            )
    return usages


def parse_helm_file(
    path: Path, *, root: Path | None = None
) -> tuple[list[HelmChartDepUsage], list[HelmValueUsage]]:
    """Parse either a Helm ``Chart.yaml`` or ``values*.yaml`` file from disk."""
    rel = (str(path.relative_to(root)) if root else str(path)).replace("\\", "/")
    content = path.read_text(encoding="utf-8")
    if path.name == "Chart.yaml":
        return parse_helm_chart(content, rel), []
    return [], parse_helm_values(content, rel)
