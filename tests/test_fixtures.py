from pathlib import Path

import pytest
from pydantic import BaseModel

from common.models import (
    ChangeEvent,
    CheckResult,
    EvidenceBundle,
    Finding,
    Patch,
    Run,
    ValidationResult,
)

FIXTURES_DIR = Path(__file__).parent / "fixtures"

MODEL_FIXTURES: list[tuple[str, type[BaseModel]]] = [
    ("change_event.json", ChangeEvent),
    ("finding.json", Finding),
    ("patch.json", Patch),
    ("check_result.json", CheckResult),
    ("validation_result.json", ValidationResult),
    ("evidence_bundle.json", EvidenceBundle),
    ("run.json", Run),
]


@pytest.mark.parametrize(("filename", "model_cls"), MODEL_FIXTURES)
def test_fixture_loads_into_model(filename: str, model_cls: type[BaseModel]) -> None:
    raw = (FIXTURES_DIR / filename).read_text(encoding="utf-8")
    instance = model_cls.model_validate_json(raw)
    assert isinstance(instance, model_cls)
    assert model_cls.model_validate_json(instance.model_dump_json()) == instance


def test_every_model_has_fixture() -> None:
    expected = {filename for filename, _ in MODEL_FIXTURES}
    actual = {path.name for path in FIXTURES_DIR.glob("*.json")}
    assert actual == expected
