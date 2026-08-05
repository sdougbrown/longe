"""Schema loader + target evaluator tests."""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from longe.schema import (
    ScoreFieldDef,
    ScoreSchema,
    evaluate_target,
    judge_prompt_path,
    load_schema,
    template_for_manual,
    validate_scores,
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


def _schema() -> ScoreSchema:
    return ScoreSchema(
        fields={
            "issues_spotted": ScoreFieldDef(type="count"),
            "overall_quality": ScoreFieldDef(type="score", range=[0, 100]),
            "blocking_only": ScoreFieldDef(type="bool"),
            "disposition": ScoreFieldDef(
                type="classification", classes=["accepted", "deferred"]
            ),
        }
    )


def test_validate_scores_accepts_valid_object() -> None:
    s = _schema()
    assert (
        validate_scores(
            s, {"issues_spotted": 3, "overall_quality": 82, "blocking_only": True}
        )
        == []
    )


def test_validate_scores_rejects_unknown_field_and_bad_types() -> None:
    s = _schema()
    errors = validate_scores(
        s, {"nope": 1, "overall_quality": "high", "blocking_only": 1}
    )
    assert any("unknown field" in e for e in errors)
    assert any("expected a numeric score" in e for e in errors)
    assert any("expected a bool" in e for e in errors)


def test_validate_scores_enforces_range_and_classification() -> None:
    s = _schema()
    errors = validate_scores(
        s,
        {
            "overall_quality": 150,
            "disposition": {"class": "wrong"},
            "issues_spotted": -1,
        },
    )
    assert any("outside range" in e for e in errors)
    assert any("expected one of ['accepted', 'deferred']" in e for e in errors)
    assert any("must be >= 0" in e for e in errors)


def test_validate_scores_required_missing() -> None:
    s = _schema()
    errors = validate_scores(s, {"issues_spotted": 1}, required={"overall_quality"})
    assert any(e == "missing field: overall_quality" for e in errors)


def test_validate_scores_bool_is_not_an_int_count() -> None:
    s = ScoreSchema(fields={"issues_spotted": ScoreFieldDef(type="count")})
    assert any(
        "expected an int count" in e
        for e in validate_scores(s, {"issues_spotted": True})
    )


def test_validate_scores_classification_objects_match_manual_shape() -> None:
    s = ScoreSchema(
        fields={
            "disposition": ScoreFieldDef(
                type="classification", classes=["accepted", "deferred"]
            ),
            "items": ScoreFieldDef(
                type="classification_set", classes=["accepted", "deferred"]
            ),
        }
    )
    scores = {
        "disposition": {"class": "accepted", "expected": "accepted", "correct": True},
        "items": [{"id": "a", "predicted": "deferred", "correct": False}],
    }
    assert validate_scores(s, scores) == []


def test_judge_prompt_resolved_relative_to_schema_yaml(tmp_path: Path) -> None:
    schema_dir = tmp_path / "schemas"
    schema_dir.mkdir()
    (schema_dir / "judges").mkdir()
    p = schema_dir / "s.yaml"
    p.write_text("fields: {}")
    raw = yaml.safe_load(p.read_text())
    raw["judge_prompt"] = "judges/judge.md"
    p.write_text(yaml.safe_dump(raw))
    s = load_schema(p)
    assert judge_prompt_path(s) == (schema_dir / "judges" / "judge.md").resolve()
