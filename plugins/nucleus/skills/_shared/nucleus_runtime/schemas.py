"""Schema and JSON helpers for packaged Nucleus Skill runtime."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

try:
    from jsonschema import Draft202012Validator
except ModuleNotFoundError:
    Draft202012Validator = None  # type: ignore[assignment]

from .blockers import RunnerError


ROOT = Path(__file__).resolve().parent
CONTEXT_SCHEMA = ROOT / "embedded_schemas" / "nucleus-context.schema.json"
RESULT_SCHEMA = ROOT / "embedded_schemas" / "Nucleus-result.schema.json"


def load_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def validation_available() -> bool:
    return Draft202012Validator is not None


def validate_schema(schema_path: Path, data: Any, label: str) -> None:
    if Draft202012Validator is None:
        raise RunnerError(
            "RUNTIME_DEPENDENCY_MISSING",
            "缺少 Python 依赖 jsonschema，无法校验 Nucleus runtime 产物。",
        )
    schema = load_json(schema_path)
    errors = sorted(Draft202012Validator(schema).iter_errors(data), key=lambda error: list(error.path))
    if errors:
        first = errors[0]
        raise RunnerError("SCHEMA_VALIDATION_FAILED", f"{label} schema error at {list(first.path)}: {first.message}")
