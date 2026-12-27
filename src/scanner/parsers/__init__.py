"""Scanner parsers for Kubernetes YAML, HCL, GitHub Actions workflows, and Helm."""

from dataclasses import dataclass
from pathlib import Path

from scanner.parsers.base import iter_repo_files
from scanner.parsers.hcl import (
    HclModuleUsage,
    HclParseResult,
    HclProviderUsage,
    HclResourceUsage,
    parse_hcl,
    parse_hcl_file,
)
from scanner.parsers.helm import (
    HelmChartDepUsage,
    HelmValueUsage,
    parse_helm_chart,
    parse_helm_file,
    parse_helm_values,
)
from scanner.parsers.k8s import K8sResourceUsage, parse_k8s_file, parse_k8s_yaml
from scanner.parsers.workflows import (
    WorkflowActionUsage,
    parse_workflow_file,
    parse_workflow_yaml,
)


@dataclass(frozen=True)
class RepoParseResult:
    """Aggregated parsed usages across all supported ecosystems in a repository."""

    k8s_resources: list[K8sResourceUsage]
    tf_providers: list[HclProviderUsage]
    tf_resources: list[HclResourceUsage]
    tf_modules: list[HclModuleUsage]
    workflow_actions: list[WorkflowActionUsage]
    helm_deps: list[HelmChartDepUsage]
    helm_values: list[HelmValueUsage]


def _is_workflow_path(rel_path: str) -> bool:
    norm = rel_path.replace("\\", "/")
    return norm.startswith(".github/workflows/") and norm.endswith((".yml", ".yaml"))


def _is_helm_values_path(path: Path) -> bool:
    name = path.name.lower()
    return name.endswith((".yml", ".yaml")) and "values" in name


def parse_directory(root: Path | str) -> RepoParseResult:
    """Run all ecosystem parsers over a repository directory."""
    repo_root = Path(root)
    k8s_resources: list[K8sResourceUsage] = []
    tf_providers: list[HclProviderUsage] = []
    tf_resources: list[HclResourceUsage] = []
    tf_modules: list[HclModuleUsage] = []
    workflow_actions: list[WorkflowActionUsage] = []
    helm_deps: list[HelmChartDepUsage] = []
    helm_values: list[HelmValueUsage] = []

    for path in iter_repo_files(repo_root):
        rel = str(path.relative_to(repo_root)).replace("\\", "/")
        if _is_workflow_path(rel):
            workflow_actions.extend(parse_workflow_file(path, root=repo_root))
        elif path.suffix == ".tf":
            hcl_res = parse_hcl_file(path, root=repo_root)
            tf_providers.extend(hcl_res.providers)
            tf_resources.extend(hcl_res.resources)
            tf_modules.extend(hcl_res.modules)
        elif path.name == "Chart.yaml":
            deps, _ = parse_helm_file(path, root=repo_root)
            helm_deps.extend(deps)
        elif _is_helm_values_path(path):
            _, vals = parse_helm_file(path, root=repo_root)
            helm_values.extend(vals)
        elif path.suffix in (".yml", ".yaml"):
            k8s_resources.extend(parse_k8s_file(path, root=repo_root))

    return RepoParseResult(
        k8s_resources=k8s_resources,
        tf_providers=tf_providers,
        tf_resources=tf_resources,
        tf_modules=tf_modules,
        workflow_actions=workflow_actions,
        helm_deps=helm_deps,
        helm_values=helm_values,
    )


__all__ = [
    "HclModuleUsage",
    "HclParseResult",
    "HclProviderUsage",
    "HclResourceUsage",
    "HelmChartDepUsage",
    "HelmValueUsage",
    "K8sResourceUsage",
    "RepoParseResult",
    "WorkflowActionUsage",
    "parse_directory",
    "parse_hcl",
    "parse_hcl_file",
    "parse_helm_chart",
    "parse_helm_file",
    "parse_helm_values",
    "parse_k8s_file",
    "parse_k8s_yaml",
    "parse_workflow_file",
    "parse_workflow_yaml",
]
