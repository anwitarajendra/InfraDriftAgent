"""Shared data contracts. Changing a model here needs both Anwita and Jayanth to agree."""

from datetime import UTC, datetime
from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, Field


class Ecosystem(StrEnum):
    KUBERNETES = "kubernetes"
    TERRAFORM = "terraform"
    HELM = "helm"
    GITHUB_ACTIONS = "github_actions"


class Source(StrEnum):
    """Where a ChangeEvent was learned from (not what it affects)."""

    GITHUB_RELEASES = "github_releases"
    TERRAFORM_REGISTRY = "terraform_registry"
    HELM_REPO = "helm_repo"
    K8S_DEPRECATIONS = "k8s_deprecations"


class ChangeKind(StrEnum):
    BREAKING = "breaking"
    DEPRECATION = "deprecation"
    FEATURE = "feature"


class RunState(StrEnum):
    DETECTED = "detected"
    PATCHED = "patched"
    VALIDATED = "validated"
    SIGNED = "signed"
    PR_OPENED = "pr_opened"
    NEEDS_HUMAN = "needs_human"


class ChangeEvent(BaseModel):
    """Produced by the watcher: one upstream change that may break users."""

    ecosystem: Ecosystem
    source: Source
    name: str
    from_version: str | None = None
    to_version: str
    kind: ChangeKind
    notes_text: str
    source_url: str


class Finding(BaseModel):
    """Produced by the scanner: where a ChangeEvent hits a file in a repo."""

    id: str
    event: ChangeEvent
    file_path: str
    line_start: int
    line_end: int
    snippet: str
    confidence: float = Field(ge=0, le=1)
    current_version: str | None = None


class Patch(BaseModel):
    """Produced by the patcher."""

    finding_id: str
    unified_diff: str
    explanation: str
    risk: Literal["low", "medium", "high"]
    source: Literal["rules", "llm"]


class CheckResult(BaseModel):
    name: str
    passed: bool
    log: str = ""
    duration_s: float = 0.0


class ValidationResult(BaseModel):
    """Produced by the validator."""

    finding_id: str
    passed: bool
    checks: list[CheckResult] = Field(default_factory=list)


class EvidenceBundle(BaseModel):
    finding_id: str
    markdown: str
    sha256: str
    signature_path: str | None = None


class Run(BaseModel):
    id: str
    repo: str
    state: RunState = RunState.DETECTED
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    finding_ids: list[str] = Field(default_factory=list)
