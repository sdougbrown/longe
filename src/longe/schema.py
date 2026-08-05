"""Score schemas — field-type primitives + target evaluator.

longe core ships primitives, not opinionated schemas (per the plan's Decision 23).
Domain vocabulary (issues_spotted, conflicts_resolved, etc.) is consumer-owned.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import BaseModel, Field

FIELD_TYPES = ("count", "score", "bool", "duration", "classification", "classification_set")
FieldType = Literal["count", "score", "bool", "duration", "classification", "classification_set"]

TARGET_OPS = {"gte", "lte", "gt", "lt", "eq", "ne"}


class ScoreFieldDef(BaseModel):
    """One field inside a score schema."""

    type: FieldType
    range: list[float] | None = None
    target: dict[str, Any] | None = None
    classes: list[str] | None = None  # only meaningful for classification / classification_set


class ScoreSchema(BaseModel):
    """A score schema declares the shape of one fixture's scoring surface."""

    name: str = ""
    fields: dict[str, ScoreFieldDef] = Field(default_factory=dict)
    scoring: dict[str, Any] = Field(default_factory=dict)
    judge_prompt: str | None = None
    # Absolute path of the schema yaml this was loaded from (None when the
    # model is built programmatically). Used to resolve judge_prompt relative
    # to the schema file.
    path: Path | None = None

    @property
    def source_dir(self) -> Path:
        """Directory containing the schema yaml (for judge_prompt resolution)."""
        if self.path is None:
            raise ValueError("ScoreSchema has no known on-disk path")
        return self.path.parent


def load_schema(path: str | Path) -> ScoreSchema:
    """Parse a schema yaml file."""
    p = Path(path).resolve()
    raw = yaml.safe_load(p.read_text()) or {}
    name = raw.pop("name", p.stem)
    fields = {k: ScoreFieldDef(**v) for k, v in raw.pop("fields", {}).items()}
    return ScoreSchema(
        name=name,
        fields=fields,
        scoring=raw.pop("scoring", {}),
        judge_prompt=raw.pop("judge_prompt", None),
        path=p,
    )


def judge_prompt_path(schema: ScoreSchema) -> Path | None:
    """Resolve ``judge_prompt:`` relative to the schema yaml, per Decision 17."""
    if not schema.judge_prompt:
        return None
    return (schema.source_dir / schema.judge_prompt).resolve()


def resolve_schema_path(score_schema_ref: str, fixture_dir: Path) -> Path:
    """Resolve a fixture's ``score_schema:`` to a schema yaml path.

    Mirrors the CLI's existing behaviour: try the schemas registry short-ref
    first, then fall back to a path relative to the fixture directory.
    """
    from longe.registry import resolve

    p = resolve(score_schema_ref, kind="schemas")
    if not p.exists():
        rel = (fixture_dir / score_schema_ref).resolve()
        if rel.exists():
            p = rel
    return p


def validate_scores(
    schema: ScoreSchema,
    scores: dict[str, Any],
    required: set[str] | None = None,
) -> list[str]:
    """Validate a judge-returned score object against the schema.

    Returns a list of human-readable errors (empty = valid). Checks field
    names, per-type value shapes, ``classification`` membership, and numeric
    ``range`` bounds. ``required`` is an optional set of field names that must
    be present.
    """
    errors: list[str] = []
    if required is not None:
        for missing in sorted(required - set(scores)):
            errors.append(f"missing field: {missing}")
    for name, value in scores.items():
        field_def = schema.fields.get(name)
        if field_def is None:
            errors.append(f"unknown field: {name!r}")
            continue
        errors.extend(_validate_field_value(name, field_def, value))
    return errors


def _validate_field_value(name: str, field_def: ScoreFieldDef, value: Any) -> list[str]:
    t = field_def.type
    problems: list[str] = []
    if t == "count":
        if isinstance(value, bool) or not isinstance(value, int):
            return [f"{name}: expected an int count, got {_type_of(value)}"]
        if value < 0:
            problems.append(f"{name}: count must be >= 0, got {value}")
    elif t == "score":
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            return [f"{name}: expected a numeric score, got {_type_of(value)}"]
    elif t == "duration":
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            return [f"{name}: expected a numeric duration, got {_type_of(value)}"]
        if value < 0:
            problems.append(f"{name}: duration must be >= 0, got {value}")
    elif t == "bool":
        if not isinstance(value, bool):
            return [f"{name}: expected a bool, got {_type_of(value)}"]
    elif t == "classification":
        problems.extend(_validate_classification(name, field_def, value))
    elif t == "classification_set":
        if not isinstance(value, list):
            return [f"{name}: expected a list, got {_type_of(value)}"]
        for i, item in enumerate(value):
            problems.extend(_validate_classification(f"{name}[{i}]", field_def, item))
    else:
        return [f"{name}: unhandled field type {t!r}"]

    if (
        field_def.range is not None
        and not isinstance(value, bool)
        and isinstance(value, (int, float))
    ):
        lo, hi = field_def.range
        if value < lo or value > hi:
            problems.append(f"{name}: value {value} outside range [{lo}, {hi}]")
    return problems


def _validate_classification(
    name: str, field_def: ScoreFieldDef, value: Any
) -> list[str]:
    if not isinstance(value, dict):
        return [f"{name}: expected an object, got {_type_of(value)}"]
    predicted = value.get("predicted", value.get("class"))
    if not isinstance(predicted, str) or not predicted:
        return [f"{name}: expected a non-empty predicted or class value"]
    classes = field_def.classes or []
    if classes and predicted not in classes:
        return [f"{name}: expected one of {classes}, got {predicted!r}"]
    if "correct" in value and not isinstance(value["correct"], bool):
        return [f"{name}.correct: expected a bool, got {_type_of(value['correct'])}"]
    return []


def _type_of(value: Any) -> str:
    return type(value).__name__


def evaluate_target(
    target: dict[str, Any],
    value: float | int | bool,
    expected_scores: dict[str, float | int | bool] | None = None,
    field_name: str | None = None,
) -> bool:
    """Check whether *value* satisfies *target*.

    A target is an object of {op: scalar-or-"expected"}; operators within one
    target object AND together. The literal string "expected" resolves from
    ``expected_scores[field_name]``.
    """
    for op, raw in target.items():
        if op not in TARGET_OPS:
            raise ValueError(f"unknown target operator: {op}")
        operand = _resolve_operand(raw, expected_scores, field_name)
        if not _compare(op, value, operand):
            return False
    return True


def _resolve_operand(
    raw: Any,
    expected_scores: dict[str, float | int | bool] | None,
    field_name: str | None,
) -> Any:
    if raw != "expected":
        return raw
    if expected_scores is None or field_name is None or field_name not in expected_scores:
        raise ValueError(
            f'target uses "expected" sentinel for field {field_name!r} '
            "but no matching expected_scores entry was found"
        )
    return expected_scores[field_name]


def _compare(op: str, value: Any, operand: Any) -> bool:
    if op == "gte":
        return value >= operand
    if op == "lte":
        return value <= operand
    if op == "gt":
        return value > operand
    if op == "lt":
        return value < operand
    if op == "eq":
        return value == operand
    if op == "ne":
        return value != operand
    raise ValueError(f"unreachable: unknown operator {op}")


def template_for_manual(schema: ScoreSchema) -> dict[str, Any]:
    """Build the JSON template that the manual evaluator opens in $EDITOR."""
    out: dict[str, Any] = {}
    for field_name, field_def in schema.fields.items():
        if field_def.type == "count":
            out[field_name] = 0
        elif field_def.type == "score":
            out[field_name] = 0.0
        elif field_def.type == "bool":
            out[field_name] = False
        elif field_def.type == "duration":
            out[field_name] = 0.0
        elif field_def.type == "classification":
            out[field_name] = {"class": "", "expected": "", "correct": False}
        elif field_def.type == "classification_set":
            out[field_name] = []
    return out
