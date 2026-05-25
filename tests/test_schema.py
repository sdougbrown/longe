"""Schema loader + target evaluator tests."""
from __future__ import annotations

from pathlib import Path

import pytest

from longe.schema import (
    ScoreFieldDef,
    ScoreSchema,
    evaluate_target,
    load_schema,
    template_for_manual,
)


def test_load_schema_with_all_field_types(tmp_path: Path) -> None:
    p = tmp_path / "s.yaml"
    p.write_text(
        """
fields:
  issues_spotted: { type: count, target: { gte: 1 } }
  overall_quality: { type: score, range: [0, 100] }
  blocking_only: { type: bool, target: { eq: true } }
  wall_time: { type: duration }
  disposition: { type: classification, classes: [accepted, deferred] }
  findings: { type: classification_set, classes: [a, b] }
"""
    )
    s = load_schema(p)
    assert s.fields["issues_spotted"].type == "count"
    assert s.fields["overall_quality"].range == [0, 100]
    assert s.fields["disposition"].classes == ["accepted", "deferred"]


def test_evaluate_target_operators() -> None:
    assert evaluate_target({"gte": 1}, 3) is True
    assert evaluate_target({"gte": 5}, 3) is False
    assert evaluate_target({"gte": 1, "lte": 10}, 5) is True
    assert evaluate_target({"gte": 1, "lte": 10}, 11) is False
    assert evaluate_target({"eq": True}, True) is True
    assert evaluate_target({"ne": 0}, 5) is True


def test_evaluate_target_expected_sentinel() -> None:
    res = evaluate_target(
        {"gte": "expected"},
        4,
        expected_scores={"issues_spotted": 3},
        field_name="issues_spotted",
    )
    assert res is True


def test_evaluate_target_expected_sentinel_missing() -> None:
    with pytest.raises(ValueError):
        evaluate_target({"gte": "expected"}, 4, expected_scores={}, field_name="x")


def test_template_for_manual() -> None:
    s = ScoreSchema(
        fields={
            "issues_spotted": ScoreFieldDef(type="count"),
            "quality": ScoreFieldDef(type="score"),
            "is_good": ScoreFieldDef(type="bool"),
            "findings": ScoreFieldDef(type="classification_set", classes=["a", "b"]),
        }
    )
    t = template_for_manual(s)
    assert t == {
        "issues_spotted": 0,
        "quality": 0.0,
        "is_good": False,
        "findings": [],
    }
