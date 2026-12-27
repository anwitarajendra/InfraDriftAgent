"""GitHub Actions workflow parser returning action uses, line range, and snippet."""

from dataclasses import dataclass
from pathlib import Path

import yaml

from scanner.parsers.base import ParsedItem, extract_snippet


@dataclass(frozen=True)
class WorkflowActionUsage(ParsedItem):
    """One ``uses: owner/action@ref`` reference inside a GitHub Actions workflow."""

    uses: str
    action: str
    ref: str
    job_id: str | None = None


def _mapping_value(node: yaml.MappingNode, key: str) -> yaml.Node | None:
    for k_node, v_node in node.value:
        if isinstance(k_node, yaml.ScalarNode) and k_node.value == key:
            return v_node
    return None


def _split_uses(raw_uses: str) -> tuple[str, str] | None:
    uses = raw_uses.strip()
    if not uses or uses.startswith(("./", "docker://")) or "@" not in uses:
        return None
    action_part, ref = uses.rsplit("@", 1)
    # Strip optional sub-path (e.g. github/codeql-action/upload-sarif -> github/codeql-action)
    parts = action_part.split("/")
    if len(parts) < 2 or not parts[0] or not parts[1] or not ref:
        return None
    return f"{parts[0]}/{parts[1]}", ref


def _record_uses(
    usages: list[WorkflowActionUsage],
    *,
    lines: list[str],
    file_path: str,
    uses_node: yaml.Node,
    container_node: yaml.MappingNode,
    job_id: str | None,
) -> None:
    if not isinstance(uses_node, yaml.ScalarNode):
        return
    parsed = _split_uses(str(uses_node.value))
    if not parsed:
        return
    action, ref = parsed
    line_start = uses_node.start_mark.line + 1
    end_raw = container_node.end_mark.line
    if container_node.end_mark.column > 0:
        end_raw += 1
    line_end = max(line_start, min(len(lines), end_raw))
    usages.append(
        WorkflowActionUsage(
            file_path=file_path,
            line_start=line_start,
            line_end=line_end,
            snippet=extract_snippet(lines, line_start, line_end),
            uses=str(uses_node.value).strip(),
            action=action,
            ref=ref,
            job_id=job_id,
        )
    )


def parse_workflow_yaml(content: str, file_path: str) -> list[WorkflowActionUsage]:
    """Parse a GitHub Actions workflow YAML file for ``uses: owner/action@ref`` entries."""
    lines = content.splitlines()
    try:
        doc = yaml.compose(content)
    except yaml.YAMLError:
        return []

    if not isinstance(doc, yaml.MappingNode):
        return []

    jobs_node = _mapping_value(doc, "jobs")
    if not isinstance(jobs_node, yaml.MappingNode):
        return []

    usages: list[WorkflowActionUsage] = []
    for job_key, job_val in jobs_node.value:
        if not isinstance(job_key, yaml.ScalarNode) or not isinstance(job_val, yaml.MappingNode):
            continue
        job_id = str(job_key.value)

        # Reusable workflow call at job level
        job_uses = _mapping_value(job_val, "uses")
        if job_uses is not None:
            _record_uses(
                usages,
                lines=lines,
                file_path=file_path,
                uses_node=job_uses,
                container_node=job_val,
                job_id=job_id,
            )

        steps_node = _mapping_value(job_val, "steps")
        if not isinstance(steps_node, yaml.SequenceNode):
            continue
        for step_node in steps_node.value:
            if not isinstance(step_node, yaml.MappingNode):
                continue
            step_uses = _mapping_value(step_node, "uses")
            if step_uses is not None:
                _record_uses(
                    usages,
                    lines=lines,
                    file_path=file_path,
                    uses_node=step_uses,
                    container_node=step_node,
                    job_id=job_id,
                )

    return usages


def parse_workflow_file(path: Path, *, root: Path | None = None) -> list[WorkflowActionUsage]:
    """Read a workflow file from disk and extract GitHub Action usages."""
    rel = str(path.relative_to(root)) if root else str(path)
    return parse_workflow_yaml(path.read_text(encoding="utf-8"), rel.replace("\\", "/"))
