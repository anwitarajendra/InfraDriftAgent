"""Multi-document Kubernetes YAML parser returning file, line range, and snippet."""

from dataclasses import dataclass
from pathlib import Path

import yaml

from scanner.parsers.base import ParsedItem, extract_snippet


@dataclass(frozen=True)
class K8sResourceUsage(ParsedItem):
    """One Kubernetes manifest document extracted from YAML."""

    api_version: str
    kind: str
    name: str | None = None
    namespace: str | None = None


def _mapping_value(node: yaml.MappingNode, key: str) -> yaml.Node | None:
    for k_node, v_node in node.value:
        if isinstance(k_node, yaml.ScalarNode) and k_node.value == key:
            return v_node
    return None


def _scalar_str(node: yaml.Node | None) -> str | None:
    if isinstance(node, yaml.ScalarNode) and node.value != "":
        return str(node.value)
    return None


def parse_k8s_yaml(content: str, file_path: str) -> list[K8sResourceUsage]:
    """Parse single- or multi-document Kubernetes YAML into :class:`K8sResourceUsage` items."""
    lines = content.splitlines()
    usages: list[K8sResourceUsage] = []

    try:
        docs = list(yaml.compose_all(content))
    except yaml.YAMLError:
        return []

    for doc in docs:
        if not isinstance(doc, yaml.MappingNode):
            continue
        api_version = _scalar_str(_mapping_value(doc, "apiVersion"))
        kind = _scalar_str(_mapping_value(doc, "kind"))
        if not api_version or not kind:
            continue

        meta_node = _mapping_value(doc, "metadata")
        meta_name: str | None = None
        meta_ns: str | None = None
        if isinstance(meta_node, yaml.MappingNode):
            meta_name = _scalar_str(_mapping_value(meta_node, "name"))
            meta_ns = _scalar_str(_mapping_value(meta_node, "namespace"))

        line_start = doc.start_mark.line + 1
        # PyYAML end_mark.line points to the next line after a trailing newline.
        end_line_raw = doc.end_mark.line
        if doc.end_mark.column > 0:
            end_line_raw += 1
        line_end = max(line_start, min(len(lines), end_line_raw))

        usages.append(
            K8sResourceUsage(
                file_path=file_path,
                line_start=line_start,
                line_end=line_end,
                snippet=extract_snippet(lines, line_start, line_end),
                api_version=api_version,
                kind=kind,
                name=meta_name,
                namespace=meta_ns,
            )
        )

    return usages


def parse_k8s_file(path: Path, *, root: Path | None = None) -> list[K8sResourceUsage]:
    """Read a YAML file from disk and parse Kubernetes manifest documents."""
    rel = str(path.relative_to(root)) if root else str(path)
    return parse_k8s_yaml(path.read_text(encoding="utf-8"), rel.replace("\\", "/"))
