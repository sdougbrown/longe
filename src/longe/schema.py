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
    )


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
